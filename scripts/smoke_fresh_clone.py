#!/usr/bin/env python3
"""Clone committed files and exercise the demo with no keys, weights or shared venv."""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.hrefs.append(dict(attrs).get('href', ''))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='.')
    parser.add_argument('--revision', default='HEAD')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='pa-fresh-') as temporary:
        root = Path(temporary)
        clone = root / 'clone'
        subprocess.run(['git','clone','--no-local',args.repo,str(clone)],check=True)
        subprocess.run(['git','checkout','--detach',args.revision],cwd=clone,check=True)
        env = {k:v for k,v in os.environ.items() if k not in ('VIRTUAL_ENV','UV_PROJECT_ENVIRONMENT') and not k.endswith('API_KEY')}
        env.update(UV_CACHE_DIR=str(root/'uv-cache'),HF_HOME=str(root/'hf-cache'),HF_HUB_OFFLINE='1',
                   PA_LLM_KEY_FILE=str(root/'no-key'))
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            port = listener.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        def get(path):
            with urlopen(origin+path,timeout=5) as response:
                return response.read().decode()
        with (root/'server.log').open('w+') as log:
            server = subprocess.Popen(['./demo.sh','--port',str(port)],cwd=clone,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(120):
                    if server.poll() is not None:
                        raise RuntimeError('Demo exited before serving')
                    try:
                        html = get('/')
                        break
                    except (URLError,TimeoutError):
                        time.sleep(1)
                else:
                    raise RuntimeError('Demo did not start in 120 seconds')
                assert 'Initial prompt' in html
                for name in ('retries','revisits','corrections','profile'):
                    result = subprocess.check_output([str(clone/'.venv/bin/pa'),'query',name,'--store','demo/store'],cwd=clone,env=env,text=True)
                    assert json.loads(result),name
                    assert json.loads(get('/api/query/'+name)),name
                    print('PASS README CLI + HTTP query:',name,flush=True)
                subprocess.run([str(clone/'.venv/bin/pa'),'status','--store','demo/store'],cwd=clone,env=env,check=True)
                assert 'lineage-graph' in get('/lineage')
                lineage = json.loads(get('/api/lineage'))
                assert any(n['id']=='fact:synthetic-checkout-current' for n in lineage['nodes'])
                nav = Links();nav.feed(get('/wiki'))
                page = next(h for h in nav.hrefs if 'page=checkout-lineage' in h)
                citations = Links();citations.feed(get(page))
                sources = [h for h in citations.hrefs if '/conversation/synthetic-' in h]
                assert len(sources)==5
                for source in sources:
                    assert 'synthetic-' in source and 'user' in get(source).lower()
                print('PASS fresh clone: demo, lineage, wiki navigation, five source citations; clean uv/HF caches, no model calls',flush=True)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill();server.wait()
                log.seek(0);print(log.read())


if __name__ == '__main__':
    main()

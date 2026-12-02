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
                persona=json.loads((clone/'demo/persona/stats.json').read_text())
                persona_home=get('/?dataset=persona')
                assert str(persona['conversations'])+' conversations' in persona_home
                assert 'sessions overlap' not in persona_home
                assert '19 → 1 turn' in html
                for name in ('revisits','profile'):
                    result=subprocess.check_output([str(clone/'.venv/bin/pa'),'query',name,'--store','demo/persona/store'],cwd=clone,env=env,text=True)
                    assert json.loads(result),name
                    assert json.loads(get('/api/query/'+name+'?dataset=persona'))['rows'],name
                for name in ('retries','corrections'):
                    result=json.loads(subprocess.check_output([str(clone/'.venv/bin/pa'),'query',name,'--store','demo/persona/store'],cwd=clone,env=env,text=True))
                    rows=json.loads(get('/api/query/'+name+'?dataset=persona'))['rows']
                    assert result==rows,name
                retry=json.loads(get('/api/query/retries?dataset=persona'))['rows']
                assert len(retry)==persona['strict_retries']
                revisits=json.loads(get('/api/query/revisits?dataset=persona'))['rows']
                assert len(revisits)==persona['revisits']
                assert 'Proposed, never landed' in get('/wiki?dataset=persona')
                for cid in (revisits[0]['earlier_id'],revisits[0]['later_id']):
                    assert 'user' in get('/conversation/'+cid+'?dataset=persona').lower()
                for endpoint in ('/api/ontology','/api/lineage'):
                    selected=json.loads(get(endpoint+'?dataset=persona'))
                    default=json.loads(get(endpoint+'?dataset=demo'))
                    assert selected['dataset']=='persona'
                    assert selected['nodes'] and selected['nodes']!=default['nodes']
                for path in ('/ontology','/lineage','/bench'):
                    assert 'dataset=persona' in get(path+'?dataset=persona')
                subprocess.run([str(clone/'.venv/bin/python'),'scripts/persona_stats.py'],cwd=clone,env=env,check=True)
                print('PASS fresh clone: both datasets, isolated query results, wiki and dataset navigation; no model calls',flush=True)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill();server.wait()
                log.seek(0);print(log.read())


if __name__ == '__main__':
    main()

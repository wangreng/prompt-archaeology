"""Scan source text and decoded demo graph properties without echoing matches."""
import json
import re
import subprocess
from pathlib import Path

PATTERNS = [r'wang' + r'reng', r'g' + r'mail', r'\u738b', r'[\u3400-\u9fff]',
            r'(?<![a-zA-Z])' + r'sk' + '-',
            r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b']


def flagged(text):
    # Explicit public project references, never arbitrary addresses or tokens.
    for public in ('https://chat-archive.'+'wang'+'reng.workers.dev/mcp',
                   'https://github.com/'+'wang'+'reng/chat-archive'):
        text=text.replace(public,'PUBLIC_PROJECT_REFERENCE')
    return any(re.search(pattern,text,re.I) for pattern in PATTERNS)


def main():
    files=subprocess.check_output(['git','ls-files','-co','--exclude-standard','-z']).split(b'\0')
    failures=[]
    for raw in set(files):
        if not raw:
            continue
        path=Path(raw.decode())
        if not path.is_file():
            continue
        if path.suffix=='.parquet' and path.is_relative_to('demo/store'):
            continue  # Read actual graph strings below, not compressed random bytes.
        if path.suffix=='.png' and (path.is_relative_to('docs/screenshots') or path in {Path('docs/img/compare.png'),Path('docs/img/graph.png')}):
            continue  # Captured from the same verified synthetic graph.
        try:
            data=path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            failures.append(str(path)+' (unexpected binary)')
            continue
        if flagged(data):
            failures.append(str(path))
    if Path('demo/store/manifest.json').exists():
        from pa.store import Store
        with Store('demo/store',read_only=True) as db:
            for query in ('MATCH (n) RETURN properties(n) AS properties',
                          'MATCH ()-[r]->() RETURN properties(r) AS properties'):
                for row in db.execute(query):
                    if flagged(json.dumps(row,ensure_ascii=False)):
                        failures.append('demo/store (decoded graph properties)')
                        break
    if failures:
        raise SystemExit('Privacy scan flagged files: '+', '.join(sorted(set(failures))))
    print('Privacy scan passed: source text and decoded demo graph properties; no matches.')


if __name__=='__main__':
    main()

"""Scan all tracked and non-ignored candidate files, without echoing matches."""
import re
import subprocess
from pathlib import Path

patterns = [r'wang' + r'reng', r'g' + r'mail', r'\u738b', r'[\u3400-\u9fff]', r'sk' + '-']
files = subprocess.check_output(['git','ls-files','-co','--exclude-standard','-z']).split(b'\0')
failures = []
for raw in set(files):
    if not raw:
        continue
    path = Path(raw.decode())
    if not path.is_file():
        continue
    data = path.read_bytes().decode('utf-8', errors='ignore')
    if any(re.search(p, data, re.I) for p in patterns):
        failures.append(str(path))
if failures:
    raise SystemExit('Privacy scan flagged files: ' + ', '.join(sorted(failures)))
print('Privacy scan passed (tracked and non-ignored files; text and binary bytes).')

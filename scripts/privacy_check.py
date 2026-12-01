"""Scan source text and decoded graph properties without echoing matched values."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Generic signatures only. Personal identifiers belong in an external denylist.
PATTERNS = [
    r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9_])',
    r'(?<!\d\.)(?<![A-Za-z0-9])(?:\+?86[- ]?)?1[3-9]\d(?:[ -]\d{4}[ -]?\d{4}|\d{4}[ -]\d{4})(?![A-Za-z0-9])|(?<!\d\.)(?<![A-Za-z0-9])(?:\+?86[- ]?)?1[3-9]\d{9}(?![A-Za-z0-9])',
    r'(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16})(?![A-Za-z0-9])',
    r'(?<!\d)[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![A-Za-z0-9])',
    r'(?i)(?<![A-Za-z0-9])(?:api[_ -]?key|access[_ -]?token|auth[_ -]?token|secret|password|token|密钥|令牌)["\x27]?\s*[:=：]\s*["\x27]?[A-Za-z0-9_+/=-]{24,}',
    r'(?i)\bBearer\s+[A-Za-z0-9._-]{20,}',
]
# Both phone hyphens distinguish inline/quoted lists from decimal columns.
PATTERNS.append(r'(?<=\d\.)(?:\+?86-?)?1[3-9]\d-\d{4}-\d{4}(?![A-Za-z0-9])')
COMPILED = [re.compile(p) for p in PATTERNS]
PHONE = re.compile(r'(?<![A-Za-z0-9])\+[1-9](?:[ ()-]*\d){6,14}(?![A-Za-z0-9]|[ ()-]*\d)')
LOCAL_PHONE = re.compile(r'(?<!\d)(?:\(\d{3}\)|\d{3})[- .]\d{3}[- .]\d{4}(?!\d)')
CARD = re.compile(r'(?<![A-Za-z0-9.])[2-6][ -]?(?:\d[ -]?){11,17}\d(?![A-Za-z0-9]|\.\d|[ -]?\d)')
URL = re.compile(r'https?://[^\s<>"\x27]+',re.I)
USER_PATH = re.compile(r'(?:^|/)(?:users?|u|home|profile|profiles|people)/[^/?#]+|(?:^|/)[@~][^/?#]+',re.I)


def load_denylist(path=None):
    """Literal, case-insensitive lines; never put the private file in git."""
    path = path or os.environ.get('PA_PRIVACY_DENYLIST')
    if not path:
        return []
    terms = []
    for line in Path(path).expanduser().read_text(encoding='utf-8-sig').splitlines():
        term = unicodedata.normalize('NFKC',line.strip())
        if not term or term.startswith('#'):
            continue
        left = r'(?<![A-Za-z0-9_])' if re.match(r'[A-Za-z0-9_]',term[0]) else ''
        right = r'(?![A-Za-z0-9_])' if re.match(r'[A-Za-z0-9_]',term[-1]) else ''
        terms.append(re.compile(left+re.escape(term)+right,re.I))
    return terms


def luhn(digits):
    if not 13 <= len(digits) <= 19 or len(set(digits))==1:
        return False
    total = 0
    for i,char in enumerate(reversed(digits)):
        value = int(char)*(2 if i%2 else 1)
        total += value-9 if value>9 else value
    return total%10==0


def flagged(text,denylist=()):
    text = unicodedata.normalize('NFKC',text)
    if any(p.search(text) for p in [*COMPILED,*denylist]) or PHONE.search(text) or LOCAL_PHONE.search(text):
        return True
    card_text = re.sub(r'(?<=\d)[ -]+(?:0?[1-9]|1[0-2])/(?:\d{4}|\d{2})(?!\d)', ' EXPIRY', text)
    for match in (m for candidate in (text,card_text) for m in CARD.finditer(candidate)):
        digits = re.sub(r'\D','',match.group())
        issuer = digits[0] in '3456' or len(digits)==16 and 2221 <= int(digits[:4]) <= 2720
        if issuer and luhn(digits):
            return True
    for match in URL.finditer(text):
        try:
            if USER_PATH.search(unquote(urlsplit(match.group()).path)):
                return True
        except ValueError:
            continue
    return False


def flagged_value(value,denylist):
    """Inspect decoded values without JSON newline/unicode escape artifacts."""
    if isinstance(value,str):
        return flagged(value,denylist)
    if isinstance(value,int) and not isinstance(value,bool):
        return flagged(str(value),denylist)
    if isinstance(value,(float,Decimal)):
        exact = Decimal.from_float(value) if isinstance(value,float) else value
        # Bound expansion before integral conversion/formatting (e.g. 1e100000000).
        if exact.is_finite() and 0 <= exact.adjusted() < 128 and exact==exact.to_integral_value():
            return flagged(format(exact.to_integral_value(),'f'),denylist)
    if isinstance(value,list):
        return any(flagged_value(item,denylist) for item in value)
    if isinstance(value,dict):
        for key,item in value.items():
            if flagged(str(key),denylist) or flagged_value(item,denylist):
                return True
            # Preserve assignment context for otherwise anonymous hex/base64 values.
            if isinstance(item,(str,int)) and flagged(str(key)+': '+str(item),denylist):
                return True
    return False


def parse_decimal(token):
    """Keep scanning sibling JSON fields when an exponent exceeds Decimal's range."""
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def flagged_source(data,denylist):
    if flagged(data,denylist):
        return True
    try:
        decoded = json.loads(data.removeprefix('\ufeff'),parse_float=parse_decimal)
    except (ValueError,TypeError):
        return False
    return flagged_value(decoded,denylist)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',action='append',type=Path,help='File or directory; repeatable. Default: git source files.')
    parser.add_argument('--store',action='append',type=Path,help='Decoded graph; repeatable. Default: bundled demo stores if present.')
    parser.add_argument('--denylist',help='Local literal terms; defaults to PA_PRIVACY_DENYLIST. Never commit this file.')
    args = parser.parse_args(argv)
    try:
        denylist = load_denylist(args.denylist)
    except (OSError,UnicodeError):
        parser.error('Cannot read configured local denylist.')
    if args.source:
        files = set()
        for source in args.source:
            source = source.expanduser()
            if not source.exists():
                parser.error('A requested source path does not exist.')
            files.update(p for p in source.rglob('*') if not any(part in ('.git','.venv','__pycache__') for part in p.relative_to(source).parts)) if source.is_dir() else files.add(source)
    else:
        files = {Path(raw.decode()) for raw in subprocess.check_output(['git','ls-files','-co','--exclude-standard','-z']).split(b'\0') if raw}
    stores = [p.expanduser() for p in args.store] if args.store else []
    if not args.store or not args.source:
        for bundled in (Path('demo/store'),Path('demo/persona/store')):
            if (bundled/'manifest.json').exists() and bundled not in stores:
                stores.append(bundled)
    deny_path = args.denylist or os.environ.get('PA_PRIVACY_DENYLIST')
    if deny_path and args.source:
        configured = Path(deny_path).expanduser().resolve()
        files = {p for p in files if p.resolve()!=configured}
    failures = []
    for path in files:
        if not path.is_file():
            continue
        if path.suffix=='.parquet' and any(path.resolve().is_relative_to(store.resolve()) for store in stores):
            continue  # Decode graph properties, never scan compressed random bytes.
        relative = path.resolve().relative_to(Path.cwd()) if path.resolve().is_relative_to(Path.cwd()) else path
        if path.suffix=='.png' and (relative.is_relative_to('docs/screenshots') or relative in {Path('docs/img/compare.png'),Path('docs/img/graph.png')}):
            continue  # Captured from the same verified synthetic graph.
        try:
            data = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            failures.append(str(path)+' (unexpected binary)')
            continue
        if flagged_source(data,denylist):
            failures.append(str(path))
    from pa.store import Store
    for store in stores:
        if not (store/'manifest.json').exists():
            if args.store:
                parser.error('A requested store has no manifest.')
            continue
        with Store(store,read_only=True) as db:
            for query in ('MATCH (n) RETURN properties(n) AS properties',
                          'MATCH ()-[r]->() RETURN properties(r) AS properties'):
                for row in db.execute(query):
                    if flagged_value(row,denylist):
                        failures.append(str(store)+' (decoded graph properties)')
                        break
    if failures:
        raise SystemExit('Privacy scan flagged files: '+', '.join(sorted(set(failures))))
    print('Privacy scan passed: source text and decoded graph properties; no matches.')


if __name__=='__main__':
    main()

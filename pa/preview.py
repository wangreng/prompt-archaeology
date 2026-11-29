"""Read-only import previews: no locks, temporary files, embeddings or providers."""
from contextlib import nullcontext
from pathlib import Path
from hashlib import sha256
import json
from .store import Store


def counts(unit='conversations'):
    return dict(found=0,new=0,updated=0,skipped=0,unit=unit,dry_run=True,
                message='Nothing written yet — re-run without --dry-run to import.')


def existing_store(store):
    target=Path(store).expanduser().resolve()
    return Store(target,read_only=True) if (target/'manifest.json').exists() else nullcontext(None)


def normalized(rows,store,offline=True):
    result=counts()
    if not offline:
        result['analysis']='Not previewed: online enrichment may reanalyze even skipped records after provider, model or analysis-version changes. Counts cover source records only.'
    with existing_store(store) as db:
        existing={r['id']:r['fingerprint'] for r in db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.fingerprint AS fingerprint')} if db else {}
    seen=set()
    for c in rows:
        if c is None:continue
        result['found']+=1
        if c['id'] in seen:
            result['skipped']+=1;continue
        seen.add(c['id'])
        fingerprint=sha256(json.dumps([4,offline,c],sort_keys=True).encode()).hexdigest()
        result['new' if c['id'] not in existing else 'skipped' if existing[c['id']]==fingerprint else 'updated']+=1
        existing[c['id']]=fingerprint
    return result

"""Read-only import previews: no locks, temporary files, embeddings or providers."""
from contextlib import nullcontext
from pathlib import Path
from .store import Store
from .branches import same_active, branch_metadata, same_branches, select_projection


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
        existing={r['id']:r for r in db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.fingerprint AS fingerprint,c.active_fingerprint AS active_fingerprint')} if db else {}
        seen=set()
        for c in rows:
            if c is None:continue
            result['found']+=1
            if c['id'] in seen:
                result['skipped']+=1;continue
            seen.add(c['id'])
            old=existing.get(c['id'])
            if old:old={**old,**db.execute('MATCH(c:Conversation {id:$id}) RETURN c.branch_metadata AS branch_metadata',{'id':c['id']})[0]}
            if not old:result['new']+=1;continue
            c=select_projection(db,c,old)
            metadata=branch_metadata(db,c)
            unchanged=same_active(db,c,old) and same_branches(db,c,old,metadata)
            result['skipped' if unchanged else 'updated']+=1
    return result

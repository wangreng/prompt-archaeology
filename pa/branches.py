"""Branch provenance is independent of active-content analysis and embeddings."""
from hashlib import sha256
import json
from datetime import datetime
from collections import Counter


def fingerprint(value):
    return sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def active_content(c):
    return {**{k:v for k,v in c.items() if not k.startswith('_') and k not in ('branches_complete','messages','legacy_flattened','branch_projection')},
            'messages':[{k:v for k,v in t.items() if k not in ('revisions','regenerations','source_id')} for t in c['messages']]}


def same_active(db,c,old):
    if _same_active(db,c,old):return True
    # Correction heuristics are derived labels, not a source-content change.
    # Recognize fingerprints from the previous English-only normalizer too.
    from .corrections import CORRECTION
    legacy={**c,'messages':[{**t,'is_correction':bool(i and CORRECTION.search(t['text'].strip()))} for i,t in enumerate(c['messages'])]}
    legacy['corrections']=sum(t['is_correction'] for t in legacy['messages'])
    legacy['patterns']=sorted(set(p for p in c['patterns'] if p!='correction-loop') | ({'correction-loop'} if legacy['corrections'] else set()))
    return _same_active(db,legacy,old)


def _same_active(db,c,old):
    if not old or not old['fingerprint']:return False
    active=active_content(c)
    if old['active_fingerprint'] is not None:
        return old['active_fingerprint']==fingerprint(active)
    # Historical normalizers added platform and activity fields independently.
    # Recompute the original source projection; enrichment overwrites graph
    # properties, so stored corrections/patterns are not fingerprint inputs.
    for drop in ((),('platform',),('last_activity_at','activity_source'),('platform','last_activity_at','activity_source')):
        projection={k:v for k,v in active.items() if k not in drop}
        for version in (4,3,2,1):
            for mode in (False,True):
                if old['fingerprint']==fingerprint([version,mode,projection]):return True
    mixed={k:v for k,v in c.items() if not k.startswith('_') and k not in ('branches_complete','branch_projection','legacy_flattened','messages')}
    mixed['messages']=[{k:v for k,v in t.items() if k!='source_id'} for t in c['messages']]
    if old['fingerprint'] in {fingerprint([4,mode,mixed]) for mode in (True,False)}:return True
    # The first PR hashed branches too. Reconstruct its active-only source
    # projection, not the enriched corrections/patterns that replaced it.
    from .ingest import normalize
    rows=db.execute('MATCH(c:Conversation {id:$id}) RETURN properties(c) AS props',{'id':c['id']})
    if not rows:return False
    props=rows[0]['props']
    turns=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) RETURN t.text AS text ORDER BY t.position,t.id',{'id':c['id']})
    restored=normalize({'uuid':c['id'],'name':props.get('title'),'platform':props.get('platform'),
                        'created_at':props.get('created_at'),'model':props.get('model'),
                        'chat_messages':[{'sender':'human','text':t['text']} for t in turns]})
    if restored is None:return False
    for key in ('last_activity_at','activity_source'):restored[key]=props.get(key)
    return active==restored


def select_projection(db,c,old):
    legacy=c.get('_legacy_flat')
    if legacy and old:
        rows=db.execute('MATCH(c:Conversation {id:$id}) RETURN c.branch_projection AS projection,c.legacy_flattened AS flat',{'id':c['id']})
        # Before tree ingestion, every Claude importer retained the flat export,
        # including on the first import whose active content actually changed.
        if rows and (rows[0]['flat'] or rows[0]['projection']!='selected'):return legacy
    return c


def same_branches(db,c,old,metadata):
    if not metadata and old['branch_metadata'] is None:
        retained=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t) WHERE t:Revision OR t.regenerations IS NOT NULL RETURN count(t) AS n',{'id':c['id']})
        return retained[0]['n']==0
    if old['branch_metadata']!=json.dumps(metadata,sort_keys=True):return False
    stored=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) RETURN t.position AS position,t.source_id AS source_id',{'id':c['id']})
    sources={t['position']:t['source_id'] for t in stored}
    return all(not t.get('source_id') or t['source_id']==sources.get(i) for i,t in enumerate(c['messages']))


def branch_metadata(db,c):
    """Full snapshots replace provenance; partial captures cannot delete it."""
    incoming=[{k:t[k] for k in ('source_id','text','revisions','regenerations') if k in t}
              for t in c['messages'] if t.get('revisions') or t.get('regenerations')]
    def mark_ambiguous(groups,texts):
        repeated={text for text,n in Counter(texts).items() if n>1}
        for group in groups:
            ambiguous=set(group.get('ambiguous_texts',[])) | (repeated & ({group['text']} | {v['text'] for v in group.get('revisions',[])}))
            if ambiguous:group['ambiguous_texts']=sorted(ambiguous)
        return groups
    if c.get('branches_complete'):return mark_ambiguous(incoming,[t['text'] for t in c['messages']])
    rows=db.execute('MATCH(c:Conversation {id:$id}) RETURN c.branch_metadata AS metadata',{'id':c['id']})
    if rows and rows[0]['metadata'] is not None:
        saved=json.loads(rows[0]['metadata'])
    else:
        # Upgrade stores written by the first revision importer, before source IDs
        # were retained on active Turns. Unique text is the only safe fallback.
        saved=[]
        turns=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) RETURN t.id AS id,t.text AS text,t.source_id AS source_id,t.regenerations AS regenerations',{'id':c['id']})
        for turn in turns:
            revisions=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(r:Revision {active_turn_id:$tid}) RETURN r.id AS id,r.source_id AS source_id,r.text AS text,r.created_at AS created_at,r.off_branch AS off_branch',{'id':c['id'],'tid':turn['id']})
            if not revisions and not turn['regenerations']:continue
            matches=[t for t in c['messages'] if t['text']==turn['text']]
            source=turn['source_id'] or (matches[0].get('source_id') if len(matches)==1 else None)
            group={'text':turn['text'],'source_id':source,'regenerations':turn['regenerations']}
            if revisions:
                revisions.append({'id':turn['id'],'source_id':source,'text':turn['text'],'created_at':None,'off_branch':False})
                by_id={r['id']:r for r in revisions}
                links=db.execute('MATCH(a)-[:REVISED_TO]->(b) WHERE a.id IN $ids AND b.id IN $ids RETURN a.id AS a,b.id AS b',{'ids':list(by_id)})
                successors={r['a']:r['b'] for r in links}
                current=next((rid for rid in by_id if rid not in successors.values()),None)
                ordered=[]
                while current in by_id:
                    ordered.append(by_id.pop(current));current=successors.get(current)
                group['revisions']=[{k:v for k,v in r.items() if k!='id'} for r in ordered+list(by_id.values())]
            saved.append(group)
    context=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) RETURN t.text AS text',{'id':c['id']})
    mark_ambiguous(saved,[t['text'] for t in context])
    for group in incoming:
        old=next((old for old in saved if group.get('source_id') and group['source_id']==old.get('source_id')),None)
        if old is None:saved.append(group);continue
        if 'revisions' in group:
            versions={v['source_id']:v for v in old.get('revisions',[])}
            versions.update({v['source_id']:v for v in group['revisions']})
            group={**group,'revisions':sorted(versions.values(),key=lambda v:(v.get('created_at') is not None,datetime.fromisoformat(v['created_at']) if v.get('created_at') else None,v['source_id'] or ''))}
        old.update(group)
    return saved


def write_branches(db,c,metadata):
    """Caller owns the transaction. Never change active text or analyzed labels."""
    cid=c['id']
    db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(r:Revision) DETACH DELETE r',{'id':cid})
    db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) SET t.regenerations=null',{'id':cid})
    for i,turn in enumerate(c['messages']):
        if turn.get('source_id'):
            db.execute('MATCH(t:Turn {id:$id}) SET t.source_id=$source',{'id':cid+':'+str(i),'source':turn['source_id']})
    for group in metadata:
        versions=group.get('revisions',[])
        sources={v['source_id'] for v in versions if v.get('source_id')} | {group.get('source_id')}
        matches=[(i,t) for i,t in enumerate(c['messages']) if t.get('source_id') and t['source_id'] in sources]
        if not matches:
            # Older extension versions have no IDs. Never guess by position or
            # attach to a different known source that happens to repeat text.
            texts={group['text']} | {v['text'] for v in versions}
            matches=[(i,t) for i,t in enumerate(c['messages']) if t['text'] in texts and (not t.get('source_id') or not group.get('source_id'))]
            if len(matches)==1 and matches[0][1]['text'] in group.get('ambiguous_texts',[]):matches=[]
        if c.get('legacy_flattened') and len(matches)>1:
            matches=[(i,t) for i,t in matches if t.get('source_id')==group.get('source_id')]
        active=matches[0] if len(matches)==1 else None
        tid=cid+':'+str(active[0]) if active else None
        same_prompt=active and (active[1].get('source_id')==group.get('source_id') if active[1].get('source_id') and group.get('source_id') else active[1]['text']==group['text'])
        if tid and same_prompt and group.get('regenerations'):
            db.execute('MATCH(t:Turn {id:$id}) SET t.regenerations=$n',{'id':tid,'n':group['regenerations']})
        ids=[]
        for version in versions:
            selected=active and (version.get('source_id')==active[1].get('source_id') if version.get('source_id') and active[1].get('source_id') else version['text']==active[1]['text'] and sum(v['text']==version['text'] for v in versions)==1)
            rid=tid if selected else cid+':revision:'+str(version['source_id'] or fingerprint(version))
            if not selected:
                props={**version,'id':rid,'off_branch':True,'role':'user','active_turn_id':tid}
                db.execute('MATCH(c:Conversation {id:$id}) MERGE(r:Revision {id:$rid}) SET r += $props MERGE(c)-[:CONTAINS]->(r)',{'id':cid,'rid':rid,'props':props})
            ids.append(rid)
        for older,newer in zip(ids,ids[1:]):
            db.execute('MATCH(a {id:$a}),(b {id:$b}) WHERE (a:Turn OR a:Revision) AND (b:Turn OR b:Revision) MERGE(a)-[:REVISED_TO]->(b)',{'a':older,'b':newer})
    if c.get('branch_projection'):
        db.execute('MATCH(c:Conversation {id:$id}) SET c.branch_projection=$projection',{'id':cid,'projection':c['branch_projection']})
    if c.get('legacy_flattened'):
        db.execute('MATCH(c:Conversation {id:$id}) SET c.legacy_flattened=true',{'id':cid})
    db.execute('MATCH(c:Conversation {id:$id}) SET c.branch_metadata=$metadata,c.active_fingerprint=$fingerprint',
               {'id':cid,'metadata':json.dumps(metadata,sort_keys=True),'fingerprint':c['active_fingerprint']})

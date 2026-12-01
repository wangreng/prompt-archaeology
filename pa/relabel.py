"""Add deterministic friction labels without reimporting or discarding analysis."""
from .corrections import is_chinese_correction


def relabel(db):
    rows = db.execute('MATCH(c:Conversation)-[:CONTAINS]->(t:Turn) WHERE t.position>0 RETURN c.id AS cid,t.id AS id,t.text AS text,t.followup_kind AS kind,t.is_correction AS flag ORDER BY c.id,t.position,t.id')
    additions = [row for row in rows if not row['flag'] and is_chinese_correction(row['text'] or '')]
    changed = sorted({row['cid'] for row in additions})
    if not additions:
        return {'added_corrections':0,'conversations':0}
    db.begin()
    try:
        for row in additions:
            turn = {'id':row['id'],'followup_kind':row['kind']}
            props = {'is_correction':True, 'followup_kind':'correction', 'correction_rule':'deterministic-v1'}
            if turn.get('followup_kind') is not None:
                props['previous_followup_kind'] = turn['followup_kind']
            db.execute('MATCH(t:Turn {id:$id}) SET t += $props', {'id':turn['id'],'props':props})
        for cid in changed:
            turns = db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) RETURN t.is_correction AS correction,t.followup_kind AS kind', {'id':cid})
            old = db.execute('MATCH(c:Conversation {id:$id}) RETURN properties(c) AS p', {'id':cid})[0]['p']
            props = {'corrections':max(old.get('corrections') or 0,sum(bool(t['correction']) for t in turns)),
                     'patterns':sorted(set(old.get('patterns') or []) | {'correction-loop'})}
            for key,kind in [('refinements','refinement'),('new_questions','new-question')]:
                if key in old:
                    props[key] = sum(t['kind']==kind for t in turns)
            db.execute('MATCH(c:Conversation {id:$id}) SET c += $props', {'id':cid,'props':props})
            db.execute('MATCH(c:Conversation {id:$id}) MERGE(p:Pattern {id:"correction-loop"}) MERGE(c)-[:USES_PATTERN]->(p)', {'id':cid})
        edges = db.execute('MATCH(a:Conversation)-[r:RETRIED_AS|REVISITED_AS]->(b:Conversation) WHERE a.id IN $ids OR b.id IN $ids RETURN a.id AS a,b.id AS b,a.turns AS turns,a.corrections AS old,b.corrections AS new,r.turns_delta AS delta,properties(r) AS props', {'ids':changed})
        for edge in edges:
            delta = (edge['new'] or 0)-(edge['old'] or 0)
            props = {'corrections_delta':delta}
            if 'broke_before' in edge['props']:
                props['broke_before'] = bool(edge['props']['broke_before'] or (edge['turns'] or 0)>=8 or (edge['old'] or 0)>=3)
            if 'friction_signal' in edge['props']:
                props['friction_signal'] = ('back-and-forth went down' if (edge['delta'] or 0)<0 and delta<=0 else
                                            'corrections went down' if edge['delta']==0 and delta<0 else 'no reduction in back-and-forth')
            if 'model_signal' in edge['props']:
                from .ingest import classify_pair
                endpoints=[]
                for cid in (edge['a'],edge['b']):
                    endpoints.append(db.execute('MATCH(c:Conversation {id:$id}) RETURN c.created_at AS created_at,c.last_activity_at AS last_activity_at,c.model AS model,c.model_era AS model_era,c.prompt AS prompt,c.turns AS turns,c.corrections AS corrections,c.patterns AS patterns', {'id':cid})[0])
                hypothesis=classify_pair(*endpoints,edge['props'].get('prompt_similarity') or 0)
                props['model_signal']=('model-era improvement signal (inferred)' if hypothesis.startswith('model got better') and 'inferred' in hypothesis else
                                       'model-change improvement signal' if hypothesis=='model got better' else 'no isolated model signal')
            db.execute('MATCH(a:Conversation {id:$a})-[r:RETRIED_AS|REVISITED_AS]->(b:Conversation {id:$b}) SET r += $props', {'a':edge['a'],'b':edge['b'],'props':props})
        # Keep derived artifacts and all enrichment; compile explicitly to refresh them.
        db.execute('MATCH(p:Profile) SET p.correction_labels_stale=true')
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {'added_corrections':len(additions),'conversations':len(changed)}

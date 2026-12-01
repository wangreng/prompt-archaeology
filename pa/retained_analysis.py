"""Offline source updates retain analyzed evidence instead of replacing it with guesses."""
from collections import Counter


def retain_analysis(db,c):
    rows=db.execute('MATCH(c:Conversation {id:$id}) WHERE c.analysis_version IS NOT NULL RETURN properties(c) AS props',{'id':c['id']})
    if not rows:return None
    old=rows[0]['props']
    turns=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) RETURN properties(t) AS props ORDER BY t.position,t.id',{'id':c['id']})
    by_source={t['props']['source_id']:t['props'] for t in turns if t['props'].get('source_id')}
    counts=Counter(t['props']['text'] for t in turns)
    incoming=Counter(t['text'] for t in c['messages'])
    by_text={t['props']['text']:t['props'] for t in turns if counts[t['props']['text']]==1}
    prefix=[t['props']['text'] for t in turns]==[t['text'] for t in c['messages'][:len(turns)]]
    for i,turn in enumerate(c['messages']):
        previous=by_source.get(turn.get('source_id'))
        if previous is None and prefix and i<len(turns):
            candidate=turns[i]['props']
            if not turn.get('source_id') or not candidate.get('source_id'):previous=candidate
        if previous is None and incoming[turn['text']]==1:
            candidate=by_text.get(turn['text'])
            if candidate and (not turn.get('source_id') or not candidate.get('source_id')):previous=candidate
        if previous and previous['text']==turn['text']:
            for key in ('followup_kind','label_source','is_correction','previous_followup_kind','correction_rule'):
                if key in previous:turn[key]=previous[key]
    enriched=('summary','intent','semantic_embedding','intent_embedding','analysis_version','analysis_fingerprint',
              'label_source','patterns','model_era','model_era_start','model_inferred','era_source')
    c.update({k:old[k] for k in enriched if k in old})
    c['analysis_stale']=True
    c['intent_stale']=bool(old.get('intent_stale') or old.get('prompt')!=c['prompt'])
    c['corrections']=sum(t['is_correction'] for t in c['messages'])
    c['refinements']=sum(t.get('followup_kind')=='refinement' for t in c['messages'])
    c['new_questions']=sum(t.get('followup_kind')=='new-question' for t in c['messages'])
    c['patterns']=[p for p in c['patterns'] if p!='correction-loop']
    if c['corrections']:c['patterns'].append('correction-loop')
    memberships=db.execute('MATCH(c:Conversation {id:$id})-[r:ABOUT]->(t:TaskIntent) RETURN t.id AS id,properties(r) AS props',{'id':c['id']})

    if c['intent_stale']:
        for membership in memberships:
            props=membership['props']
            props['previously_verified']=bool(props.get('previously_verified') or props.get('intent_verified'))
            props['intent_verified']=False
    return memberships

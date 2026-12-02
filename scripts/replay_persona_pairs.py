"""Local replay only: no agy calls, rewrites, timestamp edits, or paid keys."""
import hashlib,json
from pathlib import Path
from pa.store import Store
from pa.ingest import rebuild_edges
ROOT=Path(__file__).resolve().parents[1]/'demo/persona'


def main():
    cs=json.loads((ROOT/'conversations.json').read_text());byid={c['uuid']:c for c in cs}
    results=json.loads((ROOT/'pair-judgments.json').read_text())
    assert all(p['a'] in byid and p['b'] in byid for p in results)
    approved={frozenset((p['a'],p['b'])) for p in results if p['same_task']}
    groups=[]
    for cid in sorted(byid,key=lambda cid:(byid[cid]['created_at'],cid)):
        group=next((g for g in groups if all(frozenset((cid,old)) in approved for old in g)),None)
        if group is None:groups.append([cid])
        else:group.append(cid)
    with Store(ROOT/'store') as db:
        db.begin()
        try:
            # Clear only memberships managed by a previous replay. Withdrawn
            # approvals return to unverified singletons before applying this file.
            managed=db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) WHERE t.id STARTS WITH "persona-agy-" RETURN c.id AS id,c.title AS title,c.prompt AS prompt,c.embedding AS embedding')
            for c in managed:
                tid='persona-unverified-'+c['id']
                db.execute('MATCH(c:Conversation {id:$id})-[r:ABOUT]->() DELETE r',{'id':c['id']})
                db.execute('MERGE(t:TaskIntent {id:$tid}) SET t.label=$label,t.embedding=$embedding,t.verified=false',{'tid':tid,'label':c['title'] or c['prompt'],'embedding':c['embedding']})
                db.execute('MATCH(c:Conversation {id:$id}),(t:TaskIntent {id:$tid}) CREATE(c)-[:ABOUT {intent_verified:false}]->(t)',{'id':c['id'],'tid':tid})
            for group in groups:
                if len(group)<2:continue
                tid='persona-agy-'+hashlib.sha256('|'.join(group).encode()).hexdigest()[:20]
                anchor=db.execute('MATCH(c:Conversation {id:$id})-[:ABOUT]->(t:TaskIntent) RETURN t.label AS label,t.embedding AS embedding',{'id':group[0]})[0]
                db.execute('MERGE(t:TaskIntent {id:$id}) SET t.label=$label,t.embedding=$embedding,t.verified=true,t.analyzed=true,t.verification_source=$source',{'id':tid,**anchor,'source':'agy gemini-4-neon-high pair judgments; source-selected candidates only'})
                for cid in group:
                    db.execute('MATCH(c:Conversation {id:$id})-[r:ABOUT]->() DELETE r',{'id':cid})
                    db.execute('MATCH(c:Conversation {id:$cid}),(t:TaskIntent {id:$tid}) CREATE(c)-[:ABOUT {intent_verified:true}]->(t)',{'cid':cid,'tid':tid})
            db.execute('MATCH(t:TaskIntent) WHERE NOT ()-[:ABOUT]->(t) DETACH DELETE t')
            count=rebuild_edges(db,transaction=False)
            db.execute('MATCH()-[r:RETRIED_AS|REVISITED_AS]->() SET r.similarity_basis="initial prompt (offline embedding)"')
            db.commit()
        except Exception:db.rollback();raise
    print(json.dumps({'cached_reviewed_pairs':len(results),'approved_pairs':len(approved),'multi_conversation_groups':sum(len(g)>1 for g in groups),'history_edges':count,'new_agy_calls':0}))


if __name__=='__main__':main()

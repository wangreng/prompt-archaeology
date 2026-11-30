"""Add an authored wiki history to the existing synthetic checkout bench example."""
import argparse
from pa.store import Store


def build(store):
    with Store(store) as db:
        sessions=db.execute('MATCH(s:Session) WHERE s.id IN ["synthetic-checkout-a","synthetic-checkout-b"] RETURN s.id AS id,s.source AS source')
        if len(sessions)!=2 or any(s['source']!='synthetic-codex' for s in sessions):
            raise ValueError('Requires the authored synthetic checkout sessions from demo/build_bench.py')
        facts=[
            ('synthetic-checkout-old','The first checkout patch still returns the first 502.','synthetic-checkout-a',False,'superseded'),
            ('synthetic-checkout-current','Checkout recovery uses bounded retries and preserves client errors.','synthetic-checkout-b',True,'current'),
            ('synthetic-checkout-conflict','The failed attempt reports an unresolved retry-budget test.','synthetic-checkout-a',True,'conflict'),
        ]
        db.begin()
        try:
            db.execute('MERGE(p:WikiPage {slug:"checkout-lineage"}) SET p.title="Synthetic checkout observations"')
            for fid,statement,sid,active,status in facts:
                db.execute('MATCH(s:Session {id:$sid}),(p:WikiPage {slug:"checkout-lineage"}) MERGE(f:Fact {id:$fid}) SET f.statement=$statement,f.active=$active,f.status=$status,f.page="checkout-lineage",f.source="synthetic-codex",f.metric="checkout_recovery",f.value=$statement,f.period_start="2025-01-02",f.period_end="2025-01-02",f.timezone="UTC",f.generation=1,f.evidence_count=1 MERGE(f)-[:EVIDENCED_BY]->(s) MERGE(p)-[:HAS_FACT]->(f)',dict(sid=sid,fid=fid,statement=statement,active=active,status=status))
            db.execute('MATCH(a:Fact {id:"synthetic-checkout-old"}),(b:Fact {id:"synthetic-checkout-current"}),(c:Fact {id:"synthetic-checkout-conflict"}) MERGE(a)-[:SUPERSEDED_BY]->(b) MERGE(c)-[r:CONTRADICTS]->(b) SET r.reason="Authored comparison of failed and recovered checkout attempts; not a new extraction."')
            db.commit()
        except Exception:
            db.rollback();raise


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--store',required=True)
    build(parser.parse_args().store)

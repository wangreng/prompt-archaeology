"""Add three authored synthetic local-agent sessions; no real transcripts or models."""
import argparse
import json
from pathlib import Path

from pa.bench import git, mine
from pa.bench_fixtures import repository
from pa.store import Store

SESSIONS=[
    ('synthetic-checkout-a','checkout','Diagnose checkout 502s after an upstream deploy',
     'Checkout returns 502 after the upstream deploy. Find the cause without retrying client errors.',
     ['No, the first patch still returns the first 502. Keep the retry budget bounded.',
      'The retry-budget test still fails. Save this failed attempt for the next session.'],False),
    ('synthetic-checkout-b','checkout','Recover checkout after transient gateway failures',
     'Continue the failed checkout investigation. Retry 502, 503 and 504 up to three sends, return the last response on exhaustion, and leave 4xx responses alone.',
     ['Reject a zero retry budget before sending a request. Keep all four checkout tests passing.'],True),
    ('synthetic-csv','csv','Parse quoted CSV fields in inventory imports',
     'The inventory importer splits quoted commas into extra columns. Support quoted commas, escaped quotes and empty trailing fields while preserving ordinary records.',
     ['A quoted 12-inch screen name contains an escaped quote. Keep that quote in the parsed field.'],True),
]


def build(store):
    with Store(store) as db:
        allowed={s[0] for s in SESSIONS}
        if any(r['id'] not in allowed for r in db.execute('MATCH(s:Session) RETURN s.id AS id')):
            raise ValueError('Demo builder requires a store with only authored synthetic sessions')
        for sid,name,title,prompt,followups,recovered in SESSIONS:
            reference='synthetic:'+name
            with repository(reference) as repo:
                base=git(repo,'rev-parse','HEAD~1').decode().strip()
                final=git(repo,'rev-parse','HEAD').decode().strip() if recovered else ''
            db.execute('MERGE(s:Session {id:$sid}) SET s.title=$title,s.prompt=$prompt,s.source="synthetic-codex",s.created_at="2025-01-02",s.corrections=$corrections,s.base_commit=$base,s.final_commit=$final MERGE(p:Project {id:$project}) SET p.path=$repo MERGE(s)-[:IN_PROJECT]->(p) MERGE(m:Model {id:"demo-coding-model"}) MERGE(s)-[:USED_MODEL]->(m)',
                       {'sid':sid,'title':title,'prompt':prompt,'corrections':len(followups),'base':base,'final':final,'project':'synthetic-'+name,'repo':reference})
            # Keep the initial task title concise while retaining the full instruction.
            for index,text in enumerate([prompt]+followups):
                db.execute('MATCH(s:Session {id:$sid}) MERGE(t:Turn {id:$id}) SET t.role="user",t.text=$text,t.position=$position,t.is_correction=$correction MERGE(s)-[:CONTAINS]->(t) MERGE(s)-[:HAS_TURN]->(t)',
                           {'sid':sid,'id':sid+'-turn-'+str(index),'text':text,'position':index,'correction':index>0})
        db.execute('MATCH(a:Session {id:"synthetic-checkout-a"}),(b:Session {id:"synthetic-checkout-b"}) MERGE(a)-[r:RETRIED_AS]->(b) SET r.intent_verified=true,r.reason="Authored synthetic continuation of the same checkout failure"')
    rows=mine(store,sources=[])
    titles={sid:title for sid,_,title,*_ in SESSIONS}
    with Store(store) as db:
        for row in rows:
            if row['session'] not in titles:continue
            row['title']=titles[row['session']]
            db.execute('MATCH(b:BenchTask {id:$id}) SET b.title=$title,b.evidence=$evidence',
                       {'id':row['id'],'title':row['title'],'evidence':json.dumps(row)})
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--store',required=True)
    print(len(build(parser.parse_args().store)),'synthetic candidates')

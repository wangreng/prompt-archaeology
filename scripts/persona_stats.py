"""Derive the README's persona figures from the bundled graph, without model calls."""
import argparse
import json
from pathlib import Path
from pa.store import Store
from pa.query import run_query
from pa.wiki import stale_proposals

ROOT=Path(__file__).resolve().parents[1]
START='<!-- persona-stats:start -->'
END='<!-- persona-stats:end -->'


def collect(store):
    with Store(store,read_only=True) as db:
        queries={
            'conversations':'MATCH(c:Conversation) RETURN count(c) AS n',
            'intent_groups':'MATCH(t:TaskIntent) WHERE EXISTS {MATCH(:Conversation)-[:ABOUT]->(t)} RETURN count(t) AS n',
            'verified_intent_groups':'MATCH(t:TaskIntent) WHERE t.verified=true AND EXISTS {MATCH(:Conversation)-[:ABOUT]->(t)} RETURN count(t) AS n',
            'revision_conversations':'MATCH(c:Conversation)-[:CONTAINS]->(:Revision) RETURN count(DISTINCT c) AS n',
            'revision_chains':'MATCH(:Conversation)-[:CONTAINS]->(r:Revision) RETURN count(DISTINCT r.active_turn_id) AS n',
            'revision_nodes':'MATCH(r:Revision) RETURN count(r) AS n',
            'proposals':'MATCH(f:Fact) WHERE f.active=true AND f.commitment="proposed" RETURN count(f) AS n',
        }
        stats={k:db.execute(q)[0]['n'] for k,q in queries.items()}
        retries=run_query(db,'retries');stats['strict_retries']=len(retries)
        stats['revisits']=len(run_query(db,'revisits'))
        stale=stale_proposals(db);ages=[p['age_days'] for p in stale['proposals']]
        stats.update(stale=len(ages),stale_age_range=[min(ages),max(ages)] if ages else [],as_of=stale['as_of'])
        stats['retry_pairs']=[{k:r[k] for k in ('task_id','earlier_id','later_id','earlier_turns','later_turns','earlier_corrections','later_corrections')} for r in retries]
        return stats


def section(s):
    ages='–'.join(map(str,s['stale_age_range']))
    retries_label=f"{s['strict_retries']} strict {'retry' if s['strict_retries']==1 else 'retries'}"
    revisits_label=f"{s['revisits']} {'revisit' if s['revisits']==1 else 'revisits'}"
    if s['retry_pairs']:
        pairs='; '.join(f"{p['earlier_turns']} → {p['later_turns']} user turns, {p['earlier_corrections']} → {p['later_corrections']} corrections" for p in s['retry_pairs'])
        retry_note=f"\n\nStrict retry pairs: **{pairs}**. Shorter chats do not establish answer quality."
    else:
        retry_note="\n\nUnder the strict non-overlapping retry rule, overlapping sessions (including the 9 → 3 turn wristband/handwashing pair) remain grouped under a shared verified task intent without a `RETRIED_AS` edge."
    return f'''{START}
## Second dataset: persona (real structure)

The default homepage remains the synthetic demo. Choose **Persona · real structure** in the dataset switcher, or run `./demo.sh` and open **http://127.0.0.1:8000/?dataset=persona**.

The persona store contains **{s['conversations']} conversations**, **{s['intent_groups']} intent groups** ({s['verified_intent_groups']} verified), **{retries_label}**, **{revisits_label}**, and **{s['revision_chains']} revision chains** across {s['revision_conversations']} conversations ({s['revision_nodes']} revision nodes). Its wiki has **{s['proposals']} active proposals**, **{s['stale']} stale**, aged **{ages} days** as of **{s['as_of']}** (the latest stored conversation date).{retry_note}

Content was rewritten into a fictional engineer with two daughters; timestamps, turn counts, branches and edits/regenerations retain real chat structure. Identifying conversations were dropped. See [derivation and privacy checks](docs/PERSONA_DEMO.md). These figures are generated from the built store by `uv run python scripts/persona_stats.py --write`; CI checks them against the store.
{END}'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    stats=collect(ROOT/'demo/persona/store');block=section(stats)
    readme=ROOT/'README.md';text=readme.read_text()
    snapshot=ROOT/'demo/persona/stats.json'
    if args.write:
        if START in text:
            a=text.index(START);b=text.index(END,a)+len(END);text=text[:a]+block+text[b:]
        else:text=text.rstrip()+'\n\n'+block+'\n'
        readme.write_text(text);snapshot.write_text(json.dumps(stats,ensure_ascii=False,indent=2)+'\n')
    else:
        assert START in text and text[text.index(START):text.index(END)+len(END)]==block,'README persona figures are stale'
        assert json.loads(snapshot.read_text())==stats,'Persona stats snapshot is stale'
    print(json.dumps(stats,ensure_ascii=False,indent=2))


if __name__=='__main__':main()

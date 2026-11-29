"""Build only the synthetic demo with disclosed author labels and local embeddings.

No provider/key needed. Real imports still require LLM intent matching.
"""
import argparse
import json
from pathlib import Path
import runpy
from pa.ingest import ingest
from pa.enrich import enrich


class SyntheticAnalyst:
    base='synthetic-author';model='authored synthetic fixture'
    def __init__(self,annotations):
        self.annotations=annotations
    def analyze(self,c):
        a=self.annotations[c['id']]
        if a['base_prompt'] not in c['prompt'] or len(a['labels'])!=len(c['messages'])-1:
            raise ValueError('Fixture no longer matches authored analysis')
        return {**c,'analysis':a,'turn_labels':a['labels']}
    def match(self,batch):
        # Concrete repeated input, operation and deliverable must all agree.
        return [pair for pair,a,b in batch
                if self.annotations[a['id']]['base_prompt']==self.annotations[b['id']]['base_prompt']
                and a['intent']==b['intent']]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--store',required=True)
    args=parser.parse_args()
    target=Path(args.store).expanduser().resolve()
    if target.exists():
        raise SystemExit('Use a new output directory; existing stores are never overwritten.')
    root=Path(__file__).resolve().parent
    fixture=runpy.run_path(str(root/'gen.py'))
    ingest([root/'conversations.json'],target,offline=True)
    print(json.dumps(enrich(target,analyst=SyntheticAnalyst(fixture['DEMO_ANALYSIS']))))
    from pa.store import Store
    from pa.profile import build_profile
    with Store(target) as db:
        # Authored source contexts illustrate disagreement without changing turns/timing.
        db.execute('MATCH(c:Conversation) SET c.source=CASE WHEN c.turns=1 THEN "synthetic-quick-chat" ELSE "synthetic-threaded-chat" END')
        build_profile(db)
        from pa.wiki import wiki_stats
        print(json.dumps(wiki_stats(db)))

    from build_bench import build
    build(target)


if __name__=='__main__': main()

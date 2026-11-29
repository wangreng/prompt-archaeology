"""Write an owner-only report from a private graph. Never place output in the repo."""
import argparse
from collections import defaultdict
from pathlib import Path
from pa.store import Store
from pa.ingest import classify_pair, cosine

parser=argparse.ArgumentParser()
parser.add_argument('--store',required=True)
parser.add_argument('--output',required=True)
args=parser.parse_args()
output=Path(args.output).expanduser().resolve()
repo=Path(__file__).resolve().parents[1]
if output.is_relative_to(repo):
    raise SystemExit('Private insights must be written outside the repository.')
with Store(args.store,read_only=True) as db:
    rows=db.execute('MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN t.label AS task,c.id AS id,c.summary AS summary,c.created_at AS date,c.model AS model,c.turns AS turns,c.corrections AS corrections,c.patterns AS patterns,c.embedding AS embedding ORDER BY c.created_at,c.id')
groups=defaultdict(list)
for row in rows:
    groups[row['task']].append(row)
chosen=sorted((v for v in groups.values() if len(v)>=2),key=lambda v:len(v),reverse=True)[:5]
lines=['# Private Prompt Archaeology insights','',
       'Real Claude export analysis. Private: do not commit or publish.', '',
       'The exports omit model identifiers. Unknown models are preserved; model-vs-user attribution cannot be established. '
       'Turns count user prompts; corrections use a conservative English-prefix heuristic, so multilingual/implicit corrections are undercounted. '
       'Shorter conversations are a friction proxy, not a measurement of answer quality. '
       'Task clusters and summaries come from DeepSeek extraction plus local vector similarity and may need manual review.', '']
for n,group in enumerate(chosen,1):
    a,b=group[0],group[-1]
    verdict=classify_pair(a,b,cosine(a['embedding'],b['embedding']))
    lines += [f'## {n}. {a["task"]} ({len(group)} conversations)', '',
              f'- Earliest: {a["date"]}; ID `{a["id"]}`. {a["summary"]}',
              f'- Latest: {b["date"]}; ID `{b["id"]}`. {b["summary"]}',
              f'- Models: {a["model"]} → {b["model"]}.',
              f'- User turns: {a["turns"]} → {b["turns"]}; detected corrections: {a["corrections"]} → {b["corrections"]}.',
              f'- Patterns: {", ".join(a["patterns"]) or "none detected"} → {", ".join(b["patterns"]) or "none detected"}.',
              f'- Verdict: **{verdict}**. Model metadata is absent; these records show changes in interaction, not their cause.', '']
output.write_text('\n'.join(lines))
output.chmod(0o600)
print(f'Wrote {len(chosen)} private examples; content not printed.')

"""Write an owner-only report; real excerpts never enter the repository."""
import argparse
from collections import defaultdict
from pathlib import Path
from pa.store import Store
from pa.privacy import write_private
from pa.ingest import classify_pair, cosine


def choose_examples(rows,count=5):
    groups=defaultdict(list)
    for row in rows:
        groups[row['cluster']].append(row)
    candidates=[]
    for group in groups.values():
        if len(group)<2:
            continue
        a,b=group[0],group[-1]
        td=b['turns']-a['turns'];cd=b['corrections']-a['corrections']
        if td==cd==0:
            continue
        similarity=cosine(a['embedding'],b['embedding'])
        if similarity < .92:
            continue
        verdict=classify_pair(a,b,similarity)
        previous=group[-2]
        if classify_pair(previous,b,cosine(previous['embedding'],b['embedding']))=='restarted chat':
            verdict='restarted chat'
        rank=(30 if verdict!='inconclusive' else 0)+4*min(abs(cd),5)+min(abs(td),15)+similarity
        if max(a['turns'],b['turns'])>40:
            rank-=30
        candidates.append((rank,a,b,len(group),similarity,verdict))
    candidates.sort(key=lambda item:(-item[0],item[1]['id']))
    chosen=[];intents=set()
    for item in candidates:
        if item[1]['task'] not in intents:
            chosen.append(item);intents.add(item[1]['task'])
        if len(chosen)==count:
            break
    if len(chosen)<count:
        chosen.extend(item for item in candidates if item not in chosen)
        chosen=chosen[:count]
    if len(chosen)<count:
        raise ValueError(f'Only {len(chosen)} verified task clusters have changed endpoints; refusing to pad the report.')
    return chosen


def excerpt(text,limit=220):
    text=text.strip().replace('```',"'''")
    return text[:limit]+('…' if len(text)>limit else '')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--store',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    output=Path(args.output).expanduser().resolve()
    repo=Path(__file__).resolve().parents[1]
    if output.is_relative_to(repo):
        raise SystemExit('Private insights must be written outside the repository.')
    with Store(args.store,read_only=True) as db:
        rows=db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) WHERE t.verified=true RETURN t.id AS cluster,t.label AS task,t.similarity_threshold AS threshold,c.id AS id,c.prompt AS prompt,c.summary AS summary,c.created_at AS date,c.last_activity_at AS last_activity_at,c.model AS model,c.model_era AS model_era,c.turns AS turns,c.corrections AS corrections,c.refinements AS refinements,c.new_questions AS new_questions,c.patterns AS patterns,c.semantic_embedding AS embedding,c.intent_embedding AS intent_embedding ORDER BY c.created_at,c.id')
        chosen=choose_examples(rows)
        lines=['# Private Prompt Archaeology insights — V2','',
            'Owner-only. Contains short real prompt excerpts; never commit or publish this file.','',
            '## Method and uncertainty','',
            'Each example compares changed endpoints in a tight cluster, additionally requiring initial-summary similarity of at least 0.92. '
            'Every pair in a cluster passes both an LLM concrete-intent match and the cluster-specific local English-intent similarity threshold reported below '
            '(Relate-style rebounded cosine; orthogonal = 0.5). Broad shared topics do not suffice. '
            'DeepSeek classifies every follow-up, including Chinese, as correction, refinement, or new-question. '
            'Excerpts are capped; classifications can be wrong and should be checked against the quoted evidence.','',
            'Model IDs are absent from these exports. The calendar eras below are inferred from public Sonnet/Opus release dates, '
            'not recovered identities or proof of which model served a chat. Same era does not guarantee the same model, and an era change '
            'does not guarantee a model switch. Model-versus-prompting verdicts are therefore explicitly inferred hypotheses. '
            'Fewer turns/corrections do not establish answer quality or causation.','',
            'Release-date source: https://platform.claude.com/docs/en/release-notes/overview','']
        for n,(_,a,b,total,similarity,verdict) in enumerate(chosen,1):
            members=[r for r in rows if r['cluster']==a['cluster']]
            minimum=min(cosine(x['intent_embedding'],y['intent_embedding']) for i,x in enumerate(members) for y in members[i+1:])
            lines += [f'## Example {n}. {a["task"]}', '',
                f'Verified cluster: `{a["cluster"]}`; {total} conversations. Required intent similarity: {a["threshold"]:.3f}; minimum across the cluster: {minimum:.3f}; endpoint task-summary similarity: {similarity:.3f}.','',
                f'**Earlier — {a["date"]}** (`{a["id"]}`)',a['summary'],'','```text',excerpt(a['prompt']),'```','',
                f'**Latest — {b["date"]}** (`{b["id"]}`)',b['summary'],'','```text',excerpt(b['prompt']),'```','',
                f'- Observed model IDs: {a["model"]} → {b["model"]}.',
                f'- Inferred release eras: **{a["model_era"]} → {b["model_era"]}** (date proxy only).',
                f'- User turns: **{a["turns"]} → {b["turns"]}** (delta {b["turns"]-a["turns"]:+d}).',
                f'- LLM-labeled corrections: **{a["corrections"]} → {b["corrections"]}** (delta {b["corrections"]-a["corrections"]:+d}).',
                f'- Refinements: {a["refinements"]} → {b["refinements"]}; new questions: {a["new_questions"]} → {b["new_questions"]}.',
                f'- Initial patterns: {", ".join(p for p in a["patterns"] if p!="correction-loop") or "none detected"} → {", ".join(p for p in b["patterns"] if p!="correction-loop") or "none detected"}.',
                f'- Verdict: **{verdict}**.','']
            if verdict=='restarted chat':
                lines += ['The latest conversation restarts the previous same-intent chat within 24 hours of its last recorded activity after at least eight turns or three corrections. This overrides any apparent endpoint improvement; missing activity timestamps fall back to creation time.','']
            elif verdict.startswith('model got better'):
                lines += ['Similar initial task, a later inferred era, fewer user turns and no increase in corrections. This is compatible with a model-era improvement, but actual model use is unobserved.','']
            elif verdict.startswith('you got better'):
                lines += ['Within the same inferred era, prompt structure changed and corrections fell. This is compatible with improved prompting; the date proxy cannot establish that the model stayed fixed.','']
            else:
                lines += ['The effort changed, but this pair does not isolate prompting or model-era change under the conservative rule. Treat it as a concrete contrast, not a causal attribution.','']
            for label,c in [('Earlier',a),('Latest',b)]:
                examples=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(t:Turn) WHERE t.followup_kind="correction" RETURN t.text AS text ORDER BY t.position LIMIT 1',{'id':c['id']})
                if examples:
                    lines += [f'{label} follow-up labeled **correction**:', '', '```text',excerpt(examples[0]['text'],160),'```','']
    write_private(output,'\n'.join(lines))
    print('Wrote 5 changed, tightly matched private examples with excerpts; report mode 0600. Content not printed.')


if __name__=='__main__':
    main()

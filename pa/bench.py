"""Deterministic personal benchmark mining. Never calls a model or runs session commands."""
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
import shlex
from contextlib import ExitStack
from .bench_fixtures import repository, transcript

from .local_agents import discover, redact
from .store import Store


def clean(text):
    text = re.sub(r'<environment_context>[\s\S]*?</environment_context>', '', text or '')
    text = re.sub(r'</?image\b[^>]*>', '', text)
    text = re.sub(r'\x1b\[[0-9;]*m', '', text)
    return redact(text).strip()


def git(repo, *args):
    result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError('Git evidence unavailable')
    return result.stdout


def commit(repo, value):
    if not re.fullmatch(r'[0-9a-f]{7,40}', value or ''):
        return ''
    try:
        return git(repo, 'rev-parse', '--verify', value + '^{commit}').decode().strip()
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return ''


def source_map(sources=None):
    result = {}
    for source, path in discover() if sources is None else sources:
        path = Path(path).resolve()
        identity = path.with_name('transcript.jsonl') if source == 'antigravity' and path.name == 'transcript_full.jsonl' else path
        sid = 'local:' + sha256((source + ':' + str(identity)).encode()).hexdigest()
        result[sid] = path
    return result


def trajectory(path):
    """Extract bounded evidence in memory only; do not persist tool arguments/results."""
    if not path:
        return '', []
    chunks, pending, passed = [], {}, []
    def command(value):
        if isinstance(value, str):
            try: value = json.loads(value)
            except ValueError: return None
        if not isinstance(value, dict): return None
        value = value.get('cmd') or value.get('command')
        allowed = {'pytest': ['python3', '-m', 'pytest'], 'python -m pytest': ['python3', '-m', 'pytest'], 'python3 -m pytest': ['python3', '-m', 'pytest'], 'npm test': ['npm', 'test'], 'npm run test': ['npm', 'run', 'test']}
        return allowed.get(value.strip()) if isinstance(value,str) else None
    def result(identifier, output, failed=False):
        if identifier not in pending: return
        argv = pending.pop(identifier)
        text = output if isinstance(output,str) else json.dumps(output)
        failed = failed or bool(re.search(r'(?:Process exited with code [1-9]|exit_code[\"\s:]+[1-9]|[1-9][0-9]* (?:failed|errors?))',text))
        success = re.search(r'(?:Process exited with code 0|exit_code[\"\s:]+0|[1-9][0-9]* passed|Tests:.*passed)', text)
        if success and not failed and not re.search(r'\b(?:FAILED|[1-9][0-9]* failed)\b',text):
            if argv not in passed: passed.append(argv)
        elif argv in passed:
            passed.remove(argv)
    try:
        with path.open() as handle:
            for line in handle:
                try: record = json.loads(line)
                except ValueError: continue
                if not isinstance(record,dict): continue
                chunks.append(json.dumps(record, ensure_ascii=False))
                payload = record.get('payload', {})
                if isinstance(payload,dict):
                    if payload.get('type') == 'function_call':
                        argv = command(payload.get('arguments'))
                        if argv: pending[payload.get('call_id')] = argv
                    elif payload.get('type') == 'function_call_output':
                        result(payload.get('call_id'),payload.get('output',''))
                message = record.get('message', {})
                content = message.get('content',[]) if isinstance(message,dict) else []
                for item in content if isinstance(content,list) else []:
                    if not isinstance(item,dict): continue
                    if item.get('type') == 'tool_use':
                        argv=command(item.get('input'))
                        if argv: pending[item.get('id')]=argv
                    elif item.get('type') == 'tool_result':
                        result(item.get('tool_use_id'),item.get('content',''),item.get('is_error',False))
    except OSError:
        return '', []
    return '\n'.join(chunks), passed


def checkpoints(raw):
    pending, hashes, diff = {}, [], ''
    for line in raw.splitlines():
        try: record=json.loads(line)
        except ValueError: continue
        if not isinstance(record,dict): continue
        payload=record.get('payload',{})
        events=[]
        if isinstance(payload,dict):
            if payload.get('type')=='function_call':
                args=payload.get('arguments',{})
                if isinstance(args,str):
                    try: args=json.loads(args)
                    except ValueError: args={}
                if not isinstance(args,dict): args={}
                events.append(('call',payload.get('call_id'),args,False))
            elif payload.get('type')=='function_call_output':
                events.append(('result',payload.get('call_id'),payload.get('output',''),False))
        message=record.get('message',{})
        content=message.get('content',[]) if isinstance(message,dict) else []
        for item in content if isinstance(content,list) else []:
            if not isinstance(item,dict): continue
            if item.get('type')=='tool_use': events.append(('call',item.get('id'),item.get('input',{}),False))
            if item.get('type')=='tool_result': events.append(('result',item.get('tool_use_id'),item.get('content',''),item.get('is_error',False)))
        for kind,identifier,value,failed in events:
            if kind=='call':
                cmd=(value.get('cmd') or value.get('command') or '') if isinstance(value,dict) else ''
                try: argv=shlex.split(cmd)
                except ValueError: continue
                if argv==['git','rev-parse','HEAD']: pending[identifier]='head'
                elif argv in (['git','diff'],['git','diff','HEAD'],['git','diff','--binary','HEAD']): pending[identifier]='diff'
                elif argv[:2]==['git','commit'] and not re.search(r'[;&|`$\n]',cmd): pending[identifier]='commit'
            elif identifier in pending:
                command=pending.pop(identifier)
                if isinstance(value,list): value='\n'.join(v.get('text','') for v in value if isinstance(v,dict))
                if not isinstance(value,str) or failed or re.search(r'(?:Process exited with code [1-9]|exit_code[\"\s:]+[1-9])',value): continue
                if command=='head': hashes.extend(re.findall(r'(?m)^([a-f0-9]{40})$',value))
                elif command=='commit': hashes.extend(re.findall(r'(?m)^\[[^]\n]+ ([a-f0-9]{7,40})\]',value))
                elif command=='diff' and 'diff --git ' in value:
                    diff=value[value.index('diff --git '):]
    return hashes,diff


def mine(store, dry_run=False, sources=None):
    paths = source_map(sources)
    with Store(store, read_only=dry_run) as db, ExitStack() as stack:
        sessions = db.execute('MATCH(s:Session)-[:IN_PROJECT]->(p:Project) RETURN s.id AS sid,s.prompt AS prompt,s.title AS title,s.corrections AS corrections,s.base_commit AS base,s.final_commit AS final,s.final_diff AS final_diff,p.id AS project,p.path AS repo')
        retries = db.execute('MATCH(a:Session)-[:RETRIED_AS]->(b:Session) RETURN a.id AS a,b.id AS b')
        models = db.execute('MATCH(s:Session)-[:USED_MODEL]->(m:Model) RETURN s.id AS sid,m.id AS model')
        called = {r['sid'] for r in db.execute('MATCH(s:Session)-[:HAS_TURN]->(:Turn)-[:CALLED]->(:Tool) RETURN DISTINCT s.id AS sid')}
        candidates = []; repos = {}
        for s in sessions:
            if not clean(s['prompt']):
                continue
            reference=s['repo']
            raw, commands = trajectory(paths.get(s['sid']) or transcript(reference,s['sid']))
            if reference not in repos:repos[reference]=stack.enter_context(repository(reference))
            repo = repos[reference]
            base, final = commit(repo, s['base']), commit(repo, s['final'])
            reasons = []
            try:
                is_repo = git(repo, 'rev-parse', '--is-inside-work-tree').strip() == b'true'
            except (ValueError, OSError, subprocess.TimeoutExpired):
                is_repo = False
            if is_repo:
                reasons.append('local git repository')
                # Checkpoints must come from matched git commands, never prose.
                hashes, final_diff = checkpoints(raw)
                resolved = list(dict.fromkeys(c for h in hashes if (c := commit(repo,h))))
                if not base and resolved: base = resolved[0]
                if not final and len(resolved)>=2: final = resolved[-1]
                if not s['final_diff'] and final_diff: s['final_diff'] = final_diff
            changed = []
            if base and final and base != final:
                try:
                    git(repo, 'merge-base', '--is-ancestor', base, final)
                    changed = git(repo, 'diff', '--name-only', base, final).decode().splitlines()
                except ValueError:
                    base = final = ''
            final_diff = s['final_diff'] or ''
            if base and not changed and final_diff and redact(final_diff)==final_diff:
                from .bench_export import patched_snapshot
                try:
                    before, after = patched_snapshot(repo,base,final_diff)
                    changed = [p for p in before.keys()|after.keys() if before.get(p)!=after.get(p)]
                except (ValueError,OSError):
                    final_diff = ''
            bounded = bool(changed) and len(changed) <= 20
            if changed: reasons.append('identifiable base and final diff')
            if bounded: reasons.append('bounded scope (at most 20 changed files)')
            if commands: reasons.append('test command with matched passing tool result')
            if s['sid'] in called: reasons.append('tool calls in graph')
            retry = any(r['b'] == s['sid'] for r in retries)
            # A patch is recovery evidence, not proof that the original task succeeded.
            if retry and changed: reasons.append('retry followed by a recorded patch (recovery candidate)')
            if (s['corrections'] or 0) >= 3 and changed: reasons.append('high corrections followed by a recorded patch')
            corrections = db.execute('MATCH(:Session {id:$id})-[:CONTAINS]->(t:Turn) WHERE t.is_correction=true RETURN t.text AS text ORDER BY t.position,t.id', {'id':s['sid']})
            row = dict(id='bench-' + sha256(s['sid'].encode()).hexdigest()[:16], title=clean(s.get('title') or s['prompt']).splitlines()[0][:100], instruction=clean(s['prompt']), difficulty='hard' if retry or (s['corrections'] or 0)>=3 else 'medium', category='software-engineering', status='candidate' if bounded else 'needs-evidence', repo=reference, base_commit=base, final_commit=final, final_diff=final_diff if not final else '', session=s['sid'], project=s['project'], score=20*is_repo+25*bool(changed)+15*bounded+10*bool(commands)+25*(retry and bool(changed))+min(s['corrections'] or 0,5)*3, reasons=reasons, commands=commands, hidden_requirements=[clean(r['text']) for r in corrections], models=[m['model'] for m in models if m['sid']==s['sid']])
            candidates.append(row)
        candidates.sort(key=lambda r:(-r['score'],r['id'],r['project']))
        # A session can visit several working directories; keep its strongest evidence.
        unique={}
        for row in candidates: unique.setdefault(row['id'],row)
        candidates=list(unique.values())
        if not dry_run:
            db.begin()
            try:
                for row in candidates:
                    props = {k:row[k] for k in ('id','title','difficulty','category','status','repo','base_commit','score')}
                    props['evidence'] = json.dumps(row,ensure_ascii=False)
                    db.execute('MERGE(b:BenchTask {id:$id}) SET b += $props', {'id':row['id'],'props':props})
                    db.execute('MATCH(b:BenchTask {id:$id})-[r:IN_PROJECT|DERIVED_FROM]->() DELETE r',{'id':row['id']})
                    db.execute('MATCH(b:BenchTask {id:$id}),(s:Session {id:$sid}),(p:Project {id:$pid}) MERGE(b)-[:DERIVED_FROM]->(s) MERGE(b)-[:IN_PROJECT]->(p)', {'id':row['id'],'sid':row['session'],'pid':row['project']})
                    db.execute('MATCH(b:BenchTask {id:$id})-[r:BASELINE_MODEL]->() DELETE r', {'id':row['id']})
                    for prior in retries:
                        if prior['b']==row['session']:
                            db.execute('MATCH(b:BenchTask {id:$id}),(s:Session {id:$sid}) MERGE(b)-[:DERIVED_FROM]->(s)',{'id':row['id'],'sid':prior['a']})
                    for model in row['models']:
                        db.execute('MATCH(b:BenchTask {id:$id}),(m:Model {id:$model}) MERGE(b)-[:BASELINE_MODEL]->(m)', {'id':row['id'],'model':model})
                db.commit()
            except Exception:
                db.rollback(); raise
        return candidates


def export_task(store, task_id, out):
    from .bench_export import emit
    with Store(store, read_only=True) as db:
        rows = db.execute('MATCH(b:BenchTask {id:$id}) RETURN b.evidence AS evidence', {'id':task_id})
    if not rows:
        raise ValueError('Unknown bench task; run pa bench mine first')
    return emit(json.loads(rows[0]['evidence']), out)


def cards(db):
    rows=db.execute('MATCH(b:BenchTask) RETURN b.id AS id,b.title AS title,b.status AS status,b.difficulty AS difficulty,b.score AS score,b.evidence AS evidence ORDER BY score DESC,id')
    sources=db.execute('MATCH(b:BenchTask)-[:DERIVED_FROM]->(s:Session) RETURN b.id AS id,s.id AS session,coalesce(s.title,s.prompt,s.id) AS title ORDER BY session')
    models=db.execute('MATCH(b:BenchTask)-[:BASELINE_MODEL]->(m:Model) RETURN b.id AS id,m.id AS model ORDER BY model')
    for row in rows:
        evidence=json.loads(row.pop('evidence') or '{}')
        row['sessions']=[{'id':s['session'],'title':s['title']} for s in sources if s['id']==row['id']]
        row['session']=next((s['id'] for s in row['sessions']),None)
        row['models']=[m['model'] for m in models if m['id']==row['id']]
        runnable=row['status']=='candidate'
        row['availability']='runnable' if runnable else 'review-only'
        row['reason']=('Bounded base/final patch; '+('recorded passing tests.' if evidence.get('commands') else 'exact-file verifier; behavioral tests need review.')) if runnable else 'Missing a bounded before/after checkpoint pair; exports evidence for review.'
    return rows

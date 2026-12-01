"""Keyless local JSONL connector. Raw tool arguments/results are never persisted."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import fcntl
import json
import os
import re
import threading
from datetime import datetime, timezone

import numpy as np

from .corrections import is_correction
from .ingest import EMBED_MODEL, parse_date, patterns
from .privacy import write_private
from .store import Store

PARSER_VERSION = 5

SOURCES = {
    'claude-code': ('.claude/projects', '**/*.jsonl'),
    'codex': ('.codex/sessions', '**/rollout-*.jsonl'),
    'antigravity': ('.gemini/antigravity-cli/brain', '*/.system_generated/logs/transcript*.jsonl'),
}
SECRET_PATTERNS = [
    r'\b(?:sk\x2d[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|AIza[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16}|xox[baprs]-[A-Za-z0-9-]+)\b',
    r'(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+',
    r'''(?i)--[\w-]*(?:api-key|api_key|token|secret|password|credential)[\w-]*\s+(?:"[^"\n]*"|'[^'\n]*'|[^\s]+)''',
    r'''(?i)(?:[\w-]*(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret|password|credential)[\w-]*|token)\s*["']?\s*[:=]\s*(?:"[^"\n]*"|'[^'\n]*'|[^\s,;}]+)''',
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----',
    r'\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b',
]


def redact(text):
    for pattern in SECRET_PATTERNS:
        text = re.sub(pattern, '[REDACTED]', text)
    return text


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(c.get('text', '') for c in content if isinstance(c, dict) and c.get('type') in ('text', 'input_text', 'output_text') and isinstance(c.get('text'), str))
    return ''


def parse_record(source, raw):
    """Return a small allowlist, stripping secrets before any graph/cache write."""
    if not isinstance(raw, dict):
        return {}
    out = {'timestamp': raw.get('timestamp') or raw.get('created_at'), 'tools': []}
    kind = raw.get('type')
    if source == 'claude-code':
        out['project'] = raw.get('cwd')
        message = raw.get('message')
        if kind in ('user', 'assistant') and isinstance(message, dict):
            out.update(role=message.get('role', kind), text=_text(message.get('content')), model=message.get('model'))
            content = message.get('content')
            if isinstance(content, list):
                out['tools'] = [c['name'] for c in content if isinstance(c, dict) and c.get('type') == 'tool_use' and isinstance(c.get('name'), str)]
            if not out['text'] and not out['tools']:
                out.pop('role', None)  # tool results are not human follow-ups
    elif source == 'codex':
        payload = raw.get('payload')
        if not isinstance(payload, dict):
            return {}
        if kind in ('session_meta', 'turn_context'):
            out.update(project=payload.get('cwd'), model=payload.get('model'))
        elif kind == 'response_item':
            if payload.get('type') == 'message' and payload.get('role') in ('user', 'assistant'):
                text = _text(payload.get('content'))
                if payload['role'] == 'user':
                    if text.lstrip().startswith('# AGENTS.md instructions for '):
                        return out
                    text = re.sub(r'<environment_context>[\s\S]*?</environment_context>', '', text).strip()
                if text:
                    out.update(role=payload['role'], text=text)
            elif payload.get('type') in ('function_call', 'custom_tool_call'):
                out.update(role='assistant', text='', tools=[payload.get('name')])
        # event_msg mirrors response_item; do not count the same turn twice.
    elif source == 'antigravity':
        out.update(model=raw.get('model'), project=raw.get('cwd') or raw.get('workspace'))
        if kind in ('USER_INPUT', 'PLANNER_RESPONSE'):
            out.update(role='user' if kind == 'USER_INPUT' else 'assistant', text=_text(raw.get('content')))
            if kind == 'USER_INPUT':
                request = re.search(r'<USER_REQUEST>([\s\S]*?)</USER_REQUEST>', out['text'])
                if request:
                    out['text'] = request[1].strip()
            calls = raw.get('tool_calls') or []
            if isinstance(calls, list):
                out['tools'] = [c.get('name') for c in calls if isinstance(c, dict)]
        elif kind == 'SYSTEM_MESSAGE':
            match = re.search(r'(?:Workspace|Working directory|cwd)\s*:\s*([^\n]+)', _text(raw.get('content')), re.I)
            if match:
                out['project'] = match[1].strip()
    else:
        raise ValueError('Unsupported local agent source')
    out['tools'] = [redact(t) for t in out['tools'] if isinstance(t, str) and t]
    return {k: redact(v) if isinstance(v, str) else v for k, v in out.items() if isinstance(v, str) or k == 'tools'}


def discover(home=None):
    home = Path(home or Path.home()).expanduser()
    for source, (directory, pattern) in SOURCES.items():
        for path in sorted((home / directory).glob(pattern)):
            if source == 'antigravity' and path.name == 'transcript.jsonl' and path.with_name('transcript_full.jsonl').exists():
                continue
            if path.is_file():
                yield source, path


def state_path(store):
    return Path(str(Path(store).expanduser().resolve()) + '.local-agents.json')


@contextmanager
def _lock(path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open('a') as handle:
        path.chmod(0o600)
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _digest(handle, length):
    h = sha256()
    while length:
        chunk = handle.read(min(length, 1024 * 1024))
        if not chunk:
            break
        h.update(chunk)
        length -= len(chunk)
    return h


def _date(value):
    try:
        return parse_date(value).isoformat() if value else None
    except (ValueError, TypeError, OverflowError):
        return None


def _apply(db, sid, source, record, offset):
    date = _date(record.get('timestamp'))
    db.execute('MERGE(s:Session {id:$id}) SET s.source=$source', {'id': sid, 'source': source})
    if date:
        db.execute('MATCH(s:Session {id:$id}) SET s.created_at=CASE WHEN s.created_at IS NULL OR s.created_at>$date THEN $date ELSE s.created_at END,s.last_activity_at=CASE WHEN s.last_activity_at IS NULL OR s.last_activity_at<$date THEN $date ELSE s.last_activity_at END', {'id': sid, 'date': date})
    if record.get('model') and record['model'] not in ('unknown', '<synthetic>'):
        db.execute('MATCH(s:Session {id:$id}) SET s.model=$model MERGE(m:Model {id:$model}) MERGE(s)-[:USED_MODEL]->(m)', {'id': sid, 'model': record['model']})
    if record.get('project'):
        project = record['project']
        db.execute('MATCH(s:Session {id:$id}) MERGE(p:Project {id:$pid}) SET p.path=$path MERGE(s)-[:IN_PROJECT]->(p)', {'id': sid, 'pid': sha256(project.encode()).hexdigest(), 'path': project})
    if record.get('role') not in ('user', 'assistant') or not (record.get('text') or record.get('tools')):
        return
    text = record.get('text', '')
    tid = sid + ':byte:' + str(offset)
    props = {'role': record['role'], 'text': text, 'length': len(text), 'byte_offset': offset, 'is_correction': False}
    db.execute('MATCH(s:Session {id:$sid}) MERGE(t:Turn {id:$tid}) SET t += $props MERGE(s)-[:HAS_TURN]->(t)', {'sid': sid, 'tid': tid, 'props': props})
    if record['role'] == 'user':
        db.execute('MATCH(s:Session {id:$sid}),(t:Turn {id:$tid}) MERGE(s)-[:CONTAINS]->(t)', {'sid': sid, 'tid': tid})
    for tool in record['tools']:
        db.execute('MATCH(t:Turn {id:$tid}) MERGE(x:Tool {id:$name}) SET x.name=$name MERGE(t)-[:CALLED]->(x)', {'tid': tid, 'name': tool})


def _finish_session(db, sid, embedder):
    turns = db.execute('MATCH(s:Session {id:$id})-[:CONTAINS]->(t:Turn) RETURN t.id AS id,t.text AS text ORDER BY t.byte_offset', {'id': sid})
    if not turns:
        return
    from .ontology import backfill_user_embeddings
    backfill_user_embeddings(db, embedder, sid)
    fingerprint = sha256(json.dumps(turns, sort_keys=True).encode()).hexdigest()
    existing = db.execute('MATCH(s:Session {id:$id}) RETURN s.prompt AS prompt,s.embedding AS embedding,s.fingerprint AS fingerprint', {'id': sid})[0]
    if existing['fingerprint'] == fingerprint:
        refresh_cached_intents(db, sid)
        return
    # Changed user input invalidates semantic claims; assistant-only appends do not.
    db.execute('MATCH(s:Session {id:$id}) SET s.analysis_fingerprint=null,s.analysis_version=null,s.semantic_embedding=null,s.intent_embedding=null,s.intent=null,s.refinements=null,s.new_questions=null', {'id': sid})
    db.execute('MATCH(s:Session {id:$id})-[r:ABOUT]->(:TaskIntent) DELETE r', {'id': sid})
    db.execute('MATCH(s:Session {id:$id})-[r:RETRIED_AS|REVISITED_AS]-() DELETE r', {'id': sid})
    db.execute('MATCH(s:Session {id:$id})-[r:USES_PATTERN]->() DELETE r', {'id': sid})
    corrections = 0
    for i, turn in enumerate(turns):
        correction = bool(i and is_correction(turn['text']))
        corrections += correction
        db.execute('MATCH(t:Turn {id:$id}) SET t.position=$position,t.is_correction=$correction,t.followup_kind=$kind,t.label_source="local heuristic"', {'id': turn['id'], 'position': i, 'correction': correction, 'kind': 'initial' if i == 0 else 'correction' if correction else 'unclassified'})
    db.execute('MATCH(s:Session {id:$id}) SET s:Conversation', {'id': sid})
    prompt = turns[0]['text']
    vector = db.execute('MATCH(t:Turn {id:$id}) RETURN t.embedding AS vector', {'id': turns[0]['id']})[0]['vector']
    vector = [float(v) for v in vector]
    props = {'prompt': prompt, 'title': prompt[:120], 'summary': prompt[:240], 'turns': len(turns), 'user_chars': sum(len(t['text']) for t in turns), 'corrections': corrections, 'patterns': sorted(set(patterns(prompt) + (['correction-loop'] if corrections else []))), 'embedding': vector, 'activity_source': 'local log timestamps', 'label_source': 'local heuristic'}
    db.execute('MATCH(s:Session {id:$id}) SET s += $props,s.model=coalesce(s.model,"unknown"),s.started_at=s.created_at,s.fingerprint=$fingerprint', {'id': sid, 'props': props, 'fingerprint': fingerprint})
    db.execute('MATCH(t:Turn {id:$id}) SET t.embedding=$vector', {'id': turns[0]['id'], 'vector': vector})
    refresh_cached_intents(db, sid)
    for tag in props['patterns']:
        db.execute('MATCH(s:Session {id:$id}) MERGE(p:Pattern {id:$tag}) MERGE(s)-[:USES_PATTERN]->(p)', {'id': sid, 'tag': tag})


def refresh_cached_intents(db, sid=None):
    """Reassociate unambiguous caches without replacing independent analysis."""
    sessions = [{'id': sid}] if sid else db.execute('MATCH(s:Session:Conversation) RETURN s.id AS id')
    for session in sessions:
        sid = session['id']
        db.execute('MATCH(s:Session {id:$id})-[r:ABOUT]->(:TaskIntent) WHERE r.source="cached exact prompt" DELETE r', {'id': sid})
        independent = db.execute('MATCH(s:Session {id:$id})-[r:ABOUT]->(:TaskIntent) RETURN count(r) AS n', {'id': sid})[0]['n']
        if independent:
            continue
        cached = db.execute('MATCH(s:Session {id:$id}),(c:Conversation)-[a:ABOUT]->(t:TaskIntent) WHERE c.prompt=s.prompt AND coalesce(c.intent_stale,false)=false AND c.id<>s.id AND coalesce(a.source,"")<>"cached exact prompt" RETURN DISTINCT t.id AS id', {'id': sid})
        if len(cached) == 1:
            db.execute('MATCH(s:Session {id:$id}),(t:TaskIntent {id:$task}) CREATE(s)-[:ABOUT {intent_verified:false,source:"cached exact prompt"}]->(t)', {'id': sid, 'task': cached[0]['id']})


def rebuild_local_edges(db):
    """Nearest preceding initial prompt; heuristic links never claim verified intent."""
    rows = db.execute('MATCH(c:Conversation) WHERE c.embedding IS NOT NULL AND c.created_at IS NOT NULL RETURN c.id AS id,c.source AS source,c.created_at AS date,c.last_activity_at AS end,c.embedding AS embedding,c.turns AS turns,c.corrections AS corrections ORDER BY c.created_at,c.id')
    db.execute('MATCH()-[r:RETRIED_AS|REVISITED_AS]->() WHERE r.source="local-agents" DELETE r')
    count = 0
    vectors = {}
    for row in rows:
        vector = np.asarray(row['embedding'], dtype=float)
        vectors[row['id']] = vector / max(float(np.linalg.norm(vector)), 1e-12)
    for i, new in enumerate(rows):
        candidates = []
        for old in rows[:i]:
            if not (new['source'] in SOURCES or old['source'] in SOURCES) or len(old['embedding']) != len(new['embedding']):
                continue
            gap = (parse_date(new['date']) - parse_date(old['end'] or old['date'])).total_seconds() / 60
            if gap < 0:
                continue
            score = float((1 + np.dot(vectors[old['id']], vectors[new['id']])) / 2)
            if score >= .97:
                candidates.append((score, old['date'], old['id'], gap, old))
        if not candidates:
            continue
        score, _, _, gap, old = max(candidates)
        relation = 'RETRIED_AS' if gap <= 1440 else 'REVISITED_AS'
        props = {'source': 'local-agents', 'intent_verified': False, 'schema_version': 3, 'similarity_basis': 'local initial-prompt embedding', 'prompt_similarity': score, 'gap_minutes': gap, 'gap_basis': 'last activity', 'turns_delta': (new['turns'] or 0) - (old['turns'] or 0), 'corrections_delta': (new['corrections'] or 0) - (old['corrections'] or 0)}
        # Preserve any independently verified relation between this pair.
        exists = db.execute(f'MATCH(a:Conversation {{id:$a}})-[r:{relation}]->(b:Conversation {{id:$b}}) RETURN count(r) AS n', {'a': old['id'], 'b': new['id']})[0]['n']
        if not exists:
            db.execute(f'MATCH(a:Conversation {{id:$a}}),(b:Conversation {{id:$b}}) CREATE(a)-[r:{relation}]->(b) SET r += $props', {'a': old['id'], 'b': new['id'], 'props': props})
            count += 1
    return count


def preview(store, files=None, home=None):
    from .preview import counts, existing_store
    result=counts('source files')
    checkpoint=state_path(store)
    state=json.loads(checkpoint.read_text()) if checkpoint.exists() else {'version':1,'files':{}}
    if state.get('version')!=1:raise ValueError('Unsupported local-agents checkpoint version')
    with existing_store(store) as db:
        markers={r['id']:r for r in db.execute('MATCH(f:LocalAgentFile) RETURN f.id AS id,f.offset AS offset,f.hash AS hash,f.variant AS variant')} if db else {}
    seen=set()
    for source,path in (files if files is not None else discover(home)):
        path=Path(path).expanduser().resolve()
        identity=path.with_name('transcript.jsonl') if source=='antigravity' and path.name=='transcript_full.jsonl' else path
        key=sha256((source+':'+str(identity)).encode()).hexdigest()
        if key in seen:continue
        seen.add(key);result['found']+=1
        previous=state['files'].get(key,{})
        marker=markers.get(key)
        variant='full' if identity!=path else 'compact' if source=='antigravity' and path.name=='transcript.jsonl' else 'single'
        if variant=='compact' and (previous.get('variant')=='full' or marker and marker['variant']=='full'):
            result['skipped']+=1;continue
        digest=sha256();offset=0
        with path.open('rb') as handle:
            for line in handle:
                if not line.endswith(b'\n'):break
                digest.update(line);offset+=len(line)
        unchanged=bool(marker and marker['offset']==offset and marker['hash']==digest.hexdigest()
                       and previous.get('offset')==offset and previous.get('hash')==digest.hexdigest()
                       and previous.get('parser_version') in (4,PARSER_VERSION))
        result['skipped' if unchanged else 'updated' if marker else 'new']+=1
    return result


def sync(store, files=None, home=None, embedder=None, dry_run=False):
    if dry_run:return preview(store,files,home)
    target = Path(store).expanduser().resolve()
    checkpoint = state_path(target)
    with _lock(checkpoint.with_suffix('.lock')):
        target.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.chmod(0o700)
        state = json.loads(checkpoint.read_text()) if checkpoint.exists() else {'version': 1, 'files': {}}
        if state.get('version') != 1:
            raise ValueError('Unsupported local-agents checkpoint version')
        result = {'files': 0, 'records': 0, 'malformed': 0, 'history_edges': 0}
        with Store(target) as db:
            from .ontology import ensure_schema
            ensure_schema(db)
            for source, path in (files if files is not None else discover(home)):
                path = Path(path).expanduser().resolve()
                identity = path.with_name('transcript.jsonl') if source == 'antigravity' and path.name == 'transcript_full.jsonl' else path
                key = sha256((source + ':' + str(identity)).encode()).hexdigest()
                sid = 'local:' + key
                previous = state['files'].get(key, {})
                stat = path.stat()
                signature = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
                marker = db.execute('MATCH(f:LocalAgentFile {id:$id}) RETURN f.offset AS offset,f.hash AS hash,f.variant AS variant', {'id': key})
                variant = 'full' if identity != path else 'compact' if source == 'antigravity' and path.name == 'transcript.jsonl' else 'single'
                if variant == 'compact' and (previous.get('variant') == 'full' or marker and marker[0]['variant'] == 'full'):
                    continue  # Losing a full source must not downgrade the archived session.
                consistent = bool(marker and marker[0]['offset'] == previous.get('offset') and marker[0]['hash'] == previous.get('hash'))
                if consistent and previous.get('signature') == signature and previous.get('parser_version') in (4, PARSER_VERSION):
                    previous.update(parser_version=PARSER_VERSION, variant=variant)
                    if marker[0]['variant'] != variant:
                        db.execute('MATCH(f:LocalAgentFile {id:$id}) SET f.variant=$variant', {'id': key, 'variant': variant})
                    continue
                with path.open('rb') as handle:
                    stat = os.fstat(handle.fileno())
                    signature = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
                    offset = previous.get('offset', 0)
                    digest = _digest(handle, offset)
                    reset = previous.get('parser_version') not in (4, PARSER_VERSION) or stat.st_size < offset or digest.hexdigest() != previous.get('hash') or not consistent
                    if reset:
                        offset = 0
                        digest = sha256()
                    handle.seek(offset)
                    records = []
                    while True:
                        start = handle.tell()
                        line = handle.readline()
                        if not line or not line.endswith(b'\n'):
                            break  # leave an incomplete write for the next poll
                        offset = handle.tell()
                        digest.update(line)
                        try:
                            raw = json.loads(line)
                            record = parse_record(source, raw)
                        except (ValueError, UnicodeError):
                            result['malformed'] += 1
                            continue
                        records.append((start, record))
                    if records or reset or offset != previous.get('offset'):
                        if embedder is None:
                            from fastembed import TextEmbedding
                            embedder = TextEmbedding(EMBED_MODEL, threads=2)
                        db.begin()
                        try:
                            if identity != path:
                                legacy_key = sha256((source + ':' + str(path)).encode()).hexdigest()
                                legacy_id = 'local:' + legacy_key
                                db.execute('MATCH(s:Session {id:$id})-[:HAS_TURN]->(t:Turn) DETACH DELETE t', {'id': legacy_id})
                                db.execute('MATCH(s:Session {id:$id}) DETACH DELETE s', {'id': legacy_id})
                                state['files'].pop(legacy_key, None)
                            if reset:
                                db.execute('MATCH(s:Session {id:$id})-[:HAS_TURN]->(t:Turn) DETACH DELETE t', {'id': sid})
                                db.execute('MATCH(s:Session {id:$id}) DETACH DELETE s', {'id': sid})
                            for start, record in records:
                                _apply(db, sid, source, record, start)
                            db.execute('MATCH(s:Session {id:$id}) SET s.created_at=coalesce(s.created_at,$fallback),s.last_activity_at=coalesce(s.last_activity_at,$fallback)', {'id': sid, 'fallback': datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()})
                            db.execute('MATCH(s:Session {id:$id}) SET s.started_at=s.created_at', {'id': sid})
                            _finish_session(db, sid, embedder)
                            db.execute('MERGE(f:LocalAgentFile {id:$id}) SET f.offset=$offset,f.hash=$hash,f.variant=$variant', {'id': key, 'offset': offset, 'hash': digest.hexdigest(), 'variant': variant})
                            db.commit()
                        except Exception:
                            db.rollback()
                            raise
                        result['files'] += 1
                        result['records'] += len(records)
                    state['files'][key] = {'parser_version': PARSER_VERSION, 'variant': variant, 'offset': offset, 'mtime_ns': stat.st_mtime_ns, 'signature': signature, 'hash': digest.hexdigest()}
            if result['files']:
                from .ingest import rebuild_similarity
                rebuild_similarity(db)
                db.begin()
                try:
                    refresh_cached_intents(db)
                    result['history_edges'] = rebuild_local_edges(db)
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
            if result['files']:
                try:
                    from .profile import build_profile, load_profile
                except ModuleNotFoundError as error:
                    if error.name != 'pa.profile':
                        raise
                else:
                    profile = load_profile(db)
                    build_profile(db, timezone=profile['timezone'] if profile else 'UTC')
        # Graph commits precede checkpoint writes; deterministic IDs make replay safe.
        write_private(checkpoint, json.dumps(state, sort_keys=True))
        return result


def watch(store, home=None, interval=2., stop=None, on_sync=None):
    """watchdog uses inotify on Linux; periodic polling also catches new roots."""
    stop = stop or threading.Event()
    changed = threading.Event()
    observer = None
    try:
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
            class Handler(FileSystemEventHandler):
                def on_any_event(self, event):
                    if event.event_type in ('created', 'modified', 'moved', 'deleted'):
                        changed.set()
            observer = Observer()
            for directory, _ in SOURCES.values():
                root = Path(home or Path.home()) / directory
                if root.exists():
                    observer.schedule(Handler(), str(root), recursive=True)
            observer.start()
        except (ImportError, OSError):
            if observer is not None:
                observer.stop()
            observer = None
        while not stop.is_set():
            changed.clear()
            result = sync(store, home=home)
            if on_sync:
                on_sync(result)
            changed.wait(interval)
    finally:
        if observer is not None:
            observer.stop()
            observer.join()

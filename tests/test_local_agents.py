import json
from pathlib import Path
import numpy as np
import pytest
from pa.local_agents import parse_record, redact, sync, state_path
from pa.store import Store

FIXTURES = Path(__file__).parent / 'fixtures/local_agents'

class Embedder:
    def embed(self, texts):
        for text in texts:
            assert 'synthetic-secret-value' not in text
            yield np.array([1.] + [0.] * 383)

@pytest.mark.parametrize('source,filename,users,tool,model', [
    ('claude-code','claude',2,'Read','claude-sonnet-4-5-20250929'),
    ('codex','codex',1,'exec_command','gpt-5.3-codex'),
    ('antigravity','antigravity',1,'view_file','gemini-3-pro-preview'),
])
def test_formats(source,filename,users,tool,model):
    records=[parse_record(source,json.loads(line)) for line in (FIXTURES/(filename+'.jsonl')).read_text().splitlines()]
    assert sum(r.get('role')=='user' for r in records)==users
    assert tool in [t for r in records for t in r.get('tools',[])]
    assert model in [r.get('model') for r in records]
    assert 'synthetic-secret-value' not in json.dumps(records)

def test_redact():
    text='s'+'k-'+ 'x'*40+' Authorization: Bearer abcdef123456 API_KEY="hello-world" ghp_'+'z'*36
    result=redact(text)
    for secret in ['x'*40,'abcdef123456','hello-world','z'*36]:
        assert secret not in result

def test_incremental_partial_rewrite_and_graph(tmp_path):
    path=tmp_path/'log.jsonl';path.write_bytes((FIXTURES/'claude.jsonl').read_bytes())
    store=tmp_path/'graph'
    def run():return sync(store,files=[('claude-code',path)],embedder=Embedder())
    assert run()['records']==4
    assert run()['records']==0
    partial=b'{"type":"user","timestamp":"2026-01-01T00:04:00Z","message":{"role":"user","content":"Actually, correct it"}}'
    with path.open('ab') as f:f.write(partial)
    assert run()['records']==0
    with path.open('ab') as f:f.write(b'\n')
    assert run()['records']==1
    with Store(store) as db:
        assert db.execute('MATCH(s:Session:Conversation) RETURN s.turns AS n,s.corrections AS c')[0]=={'n':3,'c':2}
        assert db.execute('MATCH(:Session)-[:HAS_TURN]->(:Turn)-[:CALLED]->(:Tool {name:"Read"}) RETURN count(*) AS n')[0]['n']==1
        assert db.execute('MATCH(:Session)-[:IN_PROJECT]->(:Project) RETURN count(*) AS n')[0]['n']==1
        assert db.execute('MATCH(:Session)-[:CONTAINS]->(t:Turn) RETURN count(t) AS n')[0]['n']==3
        assert 'synthetic-secret-value' not in json.dumps(db.execute('MATCH(n) RETURN properties(n) AS p'))
    checkpoint=json.loads(state_path(store).read_text())
    entry=next(iter(checkpoint['files'].values()))
    assert entry['offset']==path.stat().st_size and entry['hash'] and entry['mtime_ns']
    assert 'synthetic-secret-value' not in json.dumps(checkpoint)
    # A stale checkpoint after a graph commit must replay without duplicates.
    state_path(store).unlink()
    run()
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN count(s) AS n')[0]['n']==1
    path.write_text((FIXTURES/'claude.jsonl').read_text().splitlines()[0]+'\n')
    run()
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.turns AS n')[0]['n']==1
        assert db.execute('MATCH(:Session)-[:HAS_TURN]->(:Turn)-[:CALLED]->() RETURN count(*) AS n')[0]['n']==0

def test_cross_source_history_and_no_intent_fabrication(tmp_path):
    files=[(s,FIXTURES/(f+'.jsonl')) for s,f in [('claude-code','claude'),('codex','codex'),('antigravity','antigravity')]]
    sync(tmp_path/'graph',files=files,embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(:TaskIntent) RETURN count(*) AS n')[0]['n']==0
        assert db.execute('MATCH()-[:RETRIED_AS]->() RETURN count(*) AS n')[0]['n']>=1
        assert db.execute('MATCH()-[:REVISITED_AS]->() RETURN count(*) AS n')[0]['n']>=1
        assert db.execute('MATCH()-[r:RETRIED_AS]->() RETURN r.intent_verified AS v')[0]['v'] is False

def test_no_user_metadata_does_not_create_broken_conversation(tmp_path):
    path=tmp_path/'log.jsonl'
    path.write_text('{"type":"session_meta","payload":{"cwd":"/test"}}\n')
    sync(tmp_path/'graph',files=[('codex',path)],embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(:Conversation) RETURN count(*) AS n')[0]['n']==0


def test_refresh_preserves_local_links(tmp_path):
    from pa.ingest import rebuild_edges
    files=[(s,FIXTURES/(f+'.jsonl')) for s,f in [('codex','codex'),('antigravity','antigravity')]]
    sync(tmp_path/'graph',files=files,embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        rebuild_edges(db)
        assert db.execute('MATCH()-[r:REVISITED_AS]->() WHERE r.source="local-agents" RETURN count(*) AS n')[0]['n']==1


def test_malformed_and_same_size_rewrite(tmp_path):
    path=tmp_path/'log.jsonl'
    content=(FIXTURES/'claude.jsonl').read_text()
    path.write_text(content+'bad json\n')
    result=sync(tmp_path/'graph',files=[('claude-code',path)],embedder=Embedder())
    assert result['malformed']==1
    path.write_text(content.replace('Debug','Check')+'bad json\n')
    sync(tmp_path/'graph',files=[('claude-code',path)],embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(c:Conversation) RETURN c.prompt AS p')[0]['p'].startswith('Check')


def test_watch_polling_detects_new_session(tmp_path,monkeypatch):
    import threading
    import pa.local_agents as local
    original=local.sync
    monkeypatch.setattr(local,'sync',lambda store,home:original(store,home=home,embedder=Embedder()))
    stop=threading.Event();results=[]
    def observed(result):
        results.append(result)
        if len(results)==1:
            root=tmp_path/'.codex/sessions';root.mkdir(parents=True)
            (root/'rollout-synthetic.jsonl').write_bytes((FIXTURES/'codex.jsonl').read_bytes())
        else:
            stop.set()
    local.watch(tmp_path/'graph',home=tmp_path,interval=.001,stop=stop,on_sync=observed)
    assert results[0]['records']==0 and results[1]['records']==6

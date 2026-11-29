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

def test_real_injected_envelopes_are_not_prompts():
    def codex(text):
        return parse_record('codex',{'type':'response_item','payload':{'type':'message','role':'user','content':[{'type':'input_text','text':text}]}})
    assert not codex('<environment_context>\n<cwd>/private/path</cwd>\n</environment_context>').get('role')
    assert not codex('# AGENTS.md instructions for /private/project\n\n<INSTRUCTIONS>internal rules</INSTRUCTIONS>').get('role')
    assert codex('<environment_context>metadata</environment_context>\nFix this parser')['text']=='Fix this parser'
    result=parse_record('antigravity',{'type':'USER_INPUT','content':'<USER_REQUEST>Fix this parser</USER_REQUEST><ADDITIONAL_METADATA>private attachment location</ADDITIONAL_METADATA>'})
    assert result['text']=='Fix this parser'
    assert 'private' not in json.dumps(result)

def test_antigravity_full_and_compact_are_one_session(tmp_path):
    from pa.local_agents import discover
    root=tmp_path/'.gemini/antigravity-cli/brain/session/.system_generated/logs'
    root.mkdir(parents=True)
    compact=root/'transcript.jsonl';full=root/'transcript_full.jsonl'
    compact.write_bytes((FIXTURES/'antigravity.jsonl').read_bytes())
    sync(tmp_path/'graph',home=tmp_path,embedder=Embedder())
    full.write_bytes(compact.read_bytes())
    assert list(discover(tmp_path))==[('antigravity',full)]
    sync(tmp_path/'graph',home=tmp_path,embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(s:Session) RETURN count(s) AS n')[0]['n']==1
        assert db.execute('MATCH(s:Conversation) RETURN s.turns AS n')[0]['n']==1

def test_idle_sync_does_not_read_source_bytes(tmp_path,monkeypatch):
    path=tmp_path/'log.jsonl';path.write_bytes((FIXTURES/'codex.jsonl').read_bytes())
    sync(tmp_path/'graph',files=[('codex',path)],embedder=Embedder())
    original=Path.open
    def guarded(self,*args,**kwargs):
        if self==path and args and args[0]=='rb':
            raise AssertionError('unchanged logs must not be reread')
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Path,'open',guarded)
    assert sync(tmp_path/'graph',files=[('codex',path)],embedder=Embedder())['records']==0


def test_crash_after_append_then_truncate_to_old_checkpoint(tmp_path):
    path=tmp_path/'log.jsonl';base=(FIXTURES/'claude.jsonl').read_bytes();path.write_bytes(base)
    store=tmp_path/'graph'
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    old_state=state_path(store).read_bytes()
    with path.open('ab') as handle:
        handle.write(b'{"type":"user","message":{"role":"user","content":"Fix the appended mistake"}}\n')
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    state_path(store).write_bytes(old_state)  # crash before publishing the second checkpoint
    path.write_bytes(base)  # source subsequently reverted to the exact old prefix
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.turns AS n')[0]['n']==2


def test_mutation_during_commit_is_reconciled(tmp_path,monkeypatch):
    import pa.local_agents as local
    path=tmp_path/'log.jsonl';base=(FIXTURES/'claude.jsonl').read_text();path.write_text(base)
    apply=local._apply
    changed=False
    def mutate(*args):
        nonlocal changed
        apply(*args)
        if not changed:
            path.write_text(base.replace('Debug','Check'));changed=True
    monkeypatch.setattr(local,'_apply',mutate)
    store=tmp_path/'graph'
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.prompt AS p')[0]['p'].startswith('Check')

def test_secret_cli_headers_and_structured_metadata():
    text='--api-key "cli-sensitive-value" Authorization: Basic YWxhZGRpbjpvcGVuc2VzYW1l'
    assert 'cli-sensitive-value' not in redact(text)
    assert 'YWxhZGRpbjpvcGVuc2VzYW1l' not in redact(text)
    record=parse_record('antigravity',{'type':'USER_INPUT','content':'hello','model':{'token':'sensitive'},'workspace':{'token':'sensitive'}})
    assert 'model' not in record and 'project' not in record


def test_ambiguous_cached_intent_is_not_copied(tmp_path):
    with Store(tmp_path/'graph') as db:
        for i in ('one','two'):
            db.execute('CREATE(c:Conversation {id:$id,prompt:"Debug this parser",created_at:"2026-01-01T00:00:00Z"}) CREATE(t:TaskIntent {id:$id}) CREATE(c)-[:ABOUT {intent_verified:true}]->(t)',{'id':i})
    sync(tmp_path/'graph',files=[('codex',FIXTURES/'codex.jsonl')],embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(:Session)-[:ABOUT]->(:TaskIntent) RETURN count(*) AS n')[0]['n']==0


def test_unambiguous_cache_is_associated_without_verified_claim(tmp_path):
    with Store(tmp_path/'graph') as db:
        db.execute('CREATE(c:Conversation {id:"cached",prompt:"Debug this parser",created_at:"2026-01-01T00:00:00Z"}) CREATE(t:TaskIntent {id:"task"}) CREATE(c)-[:ABOUT {intent_verified:true}]->(t)')
    sync(tmp_path/'graph',files=[('codex',FIXTURES/'codex.jsonl')],embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(:Session)-[r:ABOUT]->(:TaskIntent) RETURN r.intent_verified AS v')==[{'v':False}]


def test_metadata_only_session_has_started_at(tmp_path):
    path=tmp_path/'log.jsonl';path.write_text('{"type":"session_meta","timestamp":"2026-01-01T00:00:00Z","payload":{}}\n')
    sync(tmp_path/'graph',files=[('codex',path)],embedder=Embedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH(s:Session) RETURN s.started_at AS d')[0]['d']=='2026-01-01T00:00:00+00:00'

def test_sync_rebuilds_profile_and_preserves_timezone(tmp_path):
    from pa.profile import build_profile,load_profile
    store=tmp_path/'graph'
    sync(store,files=[('codex',FIXTURES/'codex.jsonl')],embedder=Embedder())
    with Store(store) as db:
        assert load_profile(db)['total']==1
        build_profile(db,timezone='Asia/Shanghai')
    sync(store,files=[('antigravity',FIXTURES/'antigravity.jsonl')],embedder=Embedder())
    with Store(store) as db:
        profile=load_profile(db)
        assert profile['total']==2 and profile['timezone']=='Asia/Shanghai'

def test_full_transcript_deletion_preserves_archive(tmp_path):
    root=tmp_path/'.gemini/antigravity-cli/brain/session/.system_generated/logs';root.mkdir(parents=True)
    compact=root/'transcript.jsonl';full=root/'transcript_full.jsonl'
    compact.write_bytes((FIXTURES/'antigravity.jsonl').read_bytes())
    full.write_bytes(compact.read_bytes()+b'{"type":"USER_INPUT","content":"More detail"}\n')
    store=tmp_path/'graph'
    sync(store,home=tmp_path,embedder=Embedder())
    full.unlink()
    sync(store,home=tmp_path,embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.turns AS n')[0]['n']==2


class CachedAnalyst:
    base='test';model='test'
    def analyze(self,c):
        return {**c,'analysis':{'intent':'debug parser','summary':'A cached semantic summary.','patterns':['one-liner']},'turn_labels':['refinement']*(len(c['messages'])-1)}
    def match(self,batch):
        return [pair for pair,_,_ in batch]


def test_assistant_append_preserves_enrichment_then_user_invalidates(tmp_path):
    from pa.enrich import enrich
    path=tmp_path/'log.jsonl';path.write_bytes((FIXTURES/'claude.jsonl').read_bytes())
    store=tmp_path/'graph'
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    enrich(store,embedder=Embedder(),analyst=CachedAnalyst())
    with path.open('ab') as f:f.write(b'{"type":"assistant","message":{"role":"assistant","content":"Here is the answer"}}\n')
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.summary AS s,s.corrections AS c')[0]=={'s':'A cached semantic summary.','c':0}
        assert db.execute('MATCH(:Session)-[r:ABOUT]->(:TaskIntent) RETURN r.intent_verified AS v')==[{'v':True}]
        assert db.execute('MATCH(t:Turn) WHERE t.position=1 RETURN t.followup_kind AS k')[0]['k']=='refinement'
    assert enrich(store,embedder=Embedder(),analyst=CachedAnalyst())['processed']==0
    with path.open('ab') as f:f.write(b'{"type":"user","message":{"role":"user","content":"More detail please"}}\n')
    sync(store,files=[('claude-code',path)],embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.analysis_fingerprint AS f,s.analysis_version AS v')[0]=={'f':None,'v':None}
        assert db.execute('MATCH(:Session)-[r:ABOUT]->(:TaskIntent) WHERE r.intent_verified=true RETURN count(*) AS n')[0]['n']==0


def test_cached_membership_does_not_duplicate_rebuilt_intents(tmp_path):
    from pa.enrich import enrich
    store=tmp_path/'graph'
    with Store(store) as db:
        db.execute('CREATE(c:Conversation {id:"export",prompt:"Debug this parser",title:"Debug",fingerprint:"v1",created_at:"2026-01-01T00:00:00Z",model:"unknown",turns:1,corrections:0,patterns:[],embedding:$v}) CREATE(c)-[:CONTAINS]->(:Turn {id:"export:0",position:0,text:"Debug this parser"})',{'v':[1.]+[0.]*383})
    enrich(store,embedder=Embedder(),analyst=CachedAnalyst())
    sync(store,files=[('codex',FIXTURES/'codex.jsonl')],embedder=Embedder())
    enrich(store,embedder=Embedder(),analyst=CachedAnalyst(),selected_ids={'export'})
    with Store(store) as db:
        assert db.execute('MATCH(t:TaskIntent) RETURN count(t) AS n')[0]['n']==1
        assert db.execute('MATCH(:Conversation {id:"export"})-[:ABOUT]->(:TaskIntent) RETURN count(*) AS n')[0]['n']==1
        assert db.execute('MATCH(:Session)-[r:ABOUT]->(:TaskIntent) RETURN r.intent_verified AS v')==[{'v':False}]

def test_exact_prompt_cache_preserves_independent_verification(tmp_path):
    from pa.enrich import enrich
    path=tmp_path/'log.jsonl';path.write_bytes((FIXTURES/'codex.jsonl').read_bytes())
    store=tmp_path/'graph'
    files=[('codex',path),('antigravity',FIXTURES/'antigravity.jsonl')]
    sync(store,files=files,embedder=Embedder())
    enrich(store,embedder=Embedder(),analyst=CachedAnalyst())
    with path.open('ab') as f:f.write(b'{"type":"response_item","payload":{"type":"function_call","name":"read_file"}}\n')
    sync(store,files=files,embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(:Session)-[r:ABOUT]->(:TaskIntent) WHERE r.intent_verified=true RETURN count(*) AS n')[0]['n']==2

def test_checkpoint_metadata_upgrade_preserves_analysis(tmp_path):
    from pa.enrich import enrich
    store=tmp_path/'graph';files=[('claude-code',FIXTURES/'claude.jsonl')]
    sync(store,files=files,embedder=Embedder())
    enrich(store,embedder=Embedder(),analyst=CachedAnalyst())
    state=json.loads(state_path(store).read_text())
    for entry in state['files'].values():
        entry['parser_version']=4;entry.pop('variant',None)
    state_path(store).write_text(json.dumps(state))
    with Store(store) as db:db.execute('MATCH(f:LocalAgentFile) SET f.variant=null')
    sync(store,files=files,embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(s:Session) RETURN s.summary AS s')[0]['s']=='A cached semantic summary.'
        assert db.execute('MATCH(:Session)-[r:ABOUT]->(:TaskIntent) RETURN r.intent_verified AS v')==[{'v':True}]


def test_invalidated_source_clears_unchanged_borrowers(tmp_path):
    from pa.enrich import enrich
    store=tmp_path/'graph';path=tmp_path/'codex.jsonl';path.write_bytes((FIXTURES/'codex.jsonl').read_bytes())
    sync(store,files=[('codex',path)],embedder=Embedder())
    enrich(store,embedder=Embedder(),analyst=CachedAnalyst())
    files=[('codex',path),('antigravity',FIXTURES/'antigravity.jsonl')]
    sync(store,files=files,embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(:Session)-[:ABOUT]->(:TaskIntent) RETURN count(*) AS n')[0]['n']==2
    with path.open('ab') as f:f.write(b'{"type":"response_item","payload":{"type":"message","role":"user","content":[{"type":"input_text","text":"Add more details"}]}}\n')
    sync(store,files=files,embedder=Embedder())
    with Store(store) as db:
        assert db.execute('MATCH(:Session)-[:ABOUT]->(:TaskIntent) RETURN count(*) AS n')[0]['n']==0


def test_followup_vectors_are_local_and_reused(tmp_path):
    class CountingEmbedder(Embedder):
        def __init__(self):self.texts=[]
        def embed(self,texts):
            self.texts.extend(texts)
            return super().embed(texts)
    embedder=CountingEmbedder()
    path=tmp_path/'log.jsonl';path.write_bytes((FIXTURES/'claude.jsonl').read_bytes())
    store=tmp_path/'graph'
    sync(store,files=[('claude-code',path)],embedder=embedder)
    with Store(store) as db:
        assert db.execute('MATCH(:Conversation)-[:CONTAINS]->(t:Turn) WHERE t.embedding IS NOT NULL RETURN count(t) AS n')[0]['n']==2
    initial=list(embedder.texts)
    with path.open('ab') as f:f.write(b'{"type":"user","message":{"role":"user","content":"Use server sent events"}}\n')
    sync(store,files=[('claude-code',path)],embedder=embedder)
    assert embedder.texts==initial+['Use server sent events']


def test_migration_backfills_missing_user_vectors(tmp_path,monkeypatch):
    import pa.search as retrieval
    from pa.ontology import migrate
    monkeypatch.setattr(retrieval,'local_embedder',lambda:Embedder())
    store=tmp_path/'graph'
    sync(store,files=[('claude-code',FIXTURES/'claude.jsonl')],embedder=Embedder())
    with Store(store) as db:db.execute('MATCH(t:Turn) WHERE t.position=1 SET t.embedding=null')
    migrate(store)
    with Store(store) as db:
        assert db.execute('MATCH(:Conversation)-[:CONTAINS]->(t:Turn) WHERE t.embedding IS NOT NULL RETURN count(t) AS n')[0]['n']==2

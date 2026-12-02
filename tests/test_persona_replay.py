import importlib.util
from pathlib import Path
from pa.store import Store

spec=importlib.util.spec_from_file_location('replay',Path(__file__).resolve().parents[1]/'scripts/replay_persona_pairs.py')
replay=importlib.util.module_from_spec(spec);spec.loader.exec_module(replay)


def test_overlapping_pair_does_not_create_retry_edge(tmp_path,monkeypatch):
    import json
    from pa.ingest import ingest
    from pa.query import run_query
    from test_ingest import fixture,TinyEmbedder
    a=fixture('a','2026-01-01T10:00:00Z');a['updated_at']='2026-01-01T10:20:00Z'
    b=fixture('b','2026-01-01T10:05:00Z');b['updated_at']='2026-01-01T10:10:00Z'
    (tmp_path/'conversations.json').write_text(json.dumps([a,b]))
    (tmp_path/'pair-judgments.json').write_text(json.dumps([{'a':'a','b':'b','same_task':True}]))
    ingest([tmp_path/'conversations.json'],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    monkeypatch.setattr(replay,'ROOT',tmp_path)
    replay.main()
    with Store(tmp_path/'store',read_only=True) as db:
        tasks=db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) WHERE t.verified=true RETURN DISTINCT t.id AS id,count(c) AS n')
        assert len(tasks)==1 and tasks[0]['n']==2
        assert db.execute('MATCH()-[r:RETRIED_AS|REVISITED_AS]->() RETURN count(r) AS n')[0]['n']==0
        assert run_query(db,'retries')==[]


def test_replay_withdrawn_approval_removes_verified_edge(tmp_path,monkeypatch):
    import json
    from pa.ingest import ingest
    from test_ingest import fixture,TinyEmbedder
    a=fixture('a','2026-01-01T00:00:00Z');b=fixture('b','2026-01-01T12:00:00Z')
    (tmp_path/'conversations.json').write_text(json.dumps([a,b]))
    pair={'a':'a','b':'b','same_task':True}
    judgments=tmp_path/'pair-judgments.json';judgments.write_text(json.dumps([pair]))
    ingest([tmp_path/'conversations.json'],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    monkeypatch.setattr(replay,'ROOT',tmp_path)
    replay.main()
    with Store(tmp_path/'store',read_only=True) as db:
        assert db.execute('MATCH()-[r:RETRIED_AS]->() RETURN count(r) AS n')[0]['n']==1
    pair['same_task']=False;judgments.write_text(json.dumps([pair]))
    replay.main()
    with Store(tmp_path/'store',read_only=True) as db:
        assert db.execute('MATCH()-[r:RETRIED_AS]->() RETURN count(r) AS n')[0]['n']==0


def test_failed_replay_rolls_back_membership_changes(tmp_path,monkeypatch):
    import json
    import pytest
    from pa.ingest import ingest
    from test_ingest import fixture,TinyEmbedder
    a=fixture('a','2026-01-01T00:00:00Z');b=fixture('b','2026-01-01T12:00:00Z')
    (tmp_path/'conversations.json').write_text(json.dumps([a,b]))
    (tmp_path/'pair-judgments.json').write_text(json.dumps([{'a':'a','b':'b','same_task':True}]))
    ingest([tmp_path/'conversations.json'],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    monkeypatch.setattr(replay,'ROOT',tmp_path)
    def fail(*args,**kwargs):raise RuntimeError('edge rebuild failed')
    monkeypatch.setattr(replay,'rebuild_edges',fail)
    query='MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN c.id AS c,t.id AS t,t.verified AS verified ORDER BY c'
    with Store(tmp_path/'store',read_only=True) as db:before=db.execute(query)
    with pytest.raises(RuntimeError,match='edge rebuild failed'):
        replay.main()
    with Store(tmp_path/'store',read_only=True) as db:
        assert db.execute(query)==before
        assert db.execute('MATCH()-[r:RETRIED_AS]->() RETURN count(r) AS n')[0]['n']==0

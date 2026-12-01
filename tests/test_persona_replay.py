import importlib.util
from pathlib import Path
from pa.store import Store

spec=importlib.util.spec_from_file_location('replay',Path(__file__).resolve().parents[1]/'scripts/replay_persona_pairs.py')
replay=importlib.util.module_from_spec(spec);spec.loader.exec_module(replay)


def test_explicit_overlap_comparison_retains_actual_chronology(tmp_path):
    with Store(tmp_path/'graph') as db:
        db.execute('CREATE(:Conversation {id:"a",created_at:"2026-01-01T10:00:00Z",last_activity_at:"2026-01-01T10:20:00Z",turns:9,corrections:3,embedding:[1.0,0.0]})')
        db.execute('CREATE(:Conversation {id:"b",created_at:"2026-01-01T10:05:00Z",turns:3,corrections:0,embedding:[1.0,0.0]})')
        db.execute('CREATE(:TaskIntent {id:"t",verified:true})')
        db.execute('MATCH(c:Conversation),(t:TaskIntent) CREATE(c)-[:ABOUT {intent_verified:true}]->(t)')
        judgments=[{'a':'a','b':'b','same_task':True}]
        assert replay.add_overlap_comparisons(db,judgments)==0
        judgments[0]['overlap_comparison']=True
        assert replay.add_overlap_comparisons(db,judgments)==1
        row=db.execute('MATCH(a)-[r:RETRIED_AS]->() RETURN a.last_activity_at AS ended,properties(r) AS props')[0]
        assert row['ended']=='2026-01-01T10:20:00Z'
        assert row['props']['sessions_overlap'] is True
        assert not row['props'].get('broke_before')
        assert row['props']['whole_session_friction'] is True
        from pa.query import run_query
        assert len(run_query(db,'retries'))==1
        assert row['props']['gap_minutes']==5
        assert row['props']['corrections_delta']==-3
        assert row['props']['gap_basis']=='creation times; sessions overlap'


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


def test_failed_overlap_validation_rolls_back_membership_changes(tmp_path,monkeypatch):
    import json
    import pytest
    from pa.ingest import ingest
    from test_ingest import fixture,TinyEmbedder
    a=fixture('a','2026-01-01T00:00:00Z');b=fixture('b','2026-01-01T12:00:00Z')
    (tmp_path/'conversations.json').write_text(json.dumps([a,b]))
    (tmp_path/'pair-judgments.json').write_text(json.dumps([{'a':'a','b':'b','same_task':True,'overlap_comparison':True}]))
    ingest([tmp_path/'conversations.json'],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    monkeypatch.setattr(replay,'ROOT',tmp_path)
    query='MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN c.id AS c,t.id AS t,t.verified AS verified ORDER BY c'
    with Store(tmp_path/'store',read_only=True) as db:before=db.execute(query)
    with pytest.raises(ValueError,match='overlapping'):
        replay.main()
    with Store(tmp_path/'store',read_only=True) as db:
        assert db.execute(query)==before
        assert db.execute('MATCH()-[r:RETRIED_AS]->() RETURN count(r) AS n')[0]['n']==0

from pa.store import Store
from pa.profile import build_profile, load_profile
from pa.query import run_query
import pytest

def seed(path):
    with Store(path) as db:
        for i, date, turns, corrections in [(0,'2024-01-07T18:00:00Z',3,1),(1,'2024-02-01T04:00:00Z',1,0)]:
            db.execute('CREATE(c:Conversation) SET c += $p',{'p':{'id':str(i),'created_at':date,'turns':turns,'corrections':corrections,'prompt':'abcd' if i==0 else 'ab','patterns':['one-liner']}})
            db.execute('CREATE(t:TaskIntent) SET t += $p',{'p':{'id':str(i),'label':['write code','plan travel'][i],'embedding':[1.,float(i)]}})
            db.execute('MATCH(c:Conversation {id:$id}),(t:TaskIntent {id:$id}) CREATE(c)-[:ABOUT]->(t)',{'id':str(i)})
        db.execute('MATCH(a:Conversation {id:"0"}),(b:Conversation {id:"1"}) CREATE(a)-[:RETRIED_AS]->(b)')
        for i, kind in enumerate(['correction','refinement']):
            db.execute('CREATE(t:Turn {id:$id,position:1,followup_kind:$kind})',{'id':str(i),'kind':kind})

def test_profile_timezone_denominators_and_idempotence(tmp_path):
    path=tmp_path/'store';seed(path)
    with Store(path) as db:
        p=build_profile(db,'Asia/Shanghai')
        assert p['heatmap'][0][2]==1  # Sunday UTC becomes Monday local.
        assert p['weekday'][0]==1 and p['hours'][12]==1
        assert p['median_prompt_chars']==3 and p['one_shot_share']==.5
        assert p['retry_share']==.5 and p['followups']['correction']==1
        assert p['monthly'][0]['count']==1 and p['monthly'][1]['count']==1
        assert len(p['monthly'])==2
        assert sorted(t['correction_rate'] for t in p['topics'])==[0,.5]
        assert sum(t['count'] for t in p['topics'])==2
        assert len(run_query(db,'profile'))==4
        assert load_profile(db)==p
        build_profile(db,'UTC')
        assert load_profile(db)['heatmap'][6][18]==1
        assert db.execute('MATCH(p:Profile) RETURN count(p) AS n')[0]['n']==1
        assert db.execute('MATCH()-[r:ABOUT]->(:TaskIntent) RETURN count(r) AS n')[0]['n']==2
        assert db.execute('MATCH()-[r:ABOUT]->(:Topic) RETURN count(r) AS n')[0]['n']==2

def test_profile_empty_invalid_timezone_and_missing_vectors(tmp_path):
    with Store(tmp_path/'empty') as db:
        with pytest.raises(ValueError):build_profile(db,'Not/AZone')
        p=build_profile(db,'UTC')
        assert p['total']==0 and p['one_shot_share']==0 and p['topics']==[]
        db.execute('CREATE(c:Conversation {id:"x",created_at:"2025-01-01T00:00:00Z",turns:1,corrections:0,prompt:"x"})')
        p=build_profile(db,'UTC')
        assert p['topics'][0]['label']=='Unclustered'
        assert p['topics'][0]['count']==1

def test_refresh_invalidates_snapshot_without_changing_history_rules(tmp_path):
    from pa.ingest import rebuild_edges
    with Store(tmp_path/'store') as db:
        build_profile(db)
        rebuild_edges(db)
        assert load_profile(db) is None

def test_clusters_are_deterministic_and_labels_are_original_intents():
    from pa.profile import cluster_intents
    import numpy as np
    rng=np.random.default_rng(17)
    intents=[{'id':str(i),'label':f'intent {i}','embedding':rng.normal(size=16).tolist()} for i in range(30)]
    first=cluster_intents(intents)
    assert first==cluster_intents(intents)
    assert len(first[1])==10 and len(first[0])==30
    assert {t['full_label'] for t in first[1]} <= {i['label'] for i in intents}


def test_observed_month_range_partial_future_and_empty(tmp_path):
    from datetime import datetime, timezone
    from pa.profile import profile_view
    with Store(tmp_path/'store') as db:
        assert profile_view(build_profile(db,'UTC'))['monthly']==[]
        for i,date in enumerate(['2026-09-01','2026-11-02','2026-12-01']):
            db.execute('CREATE(c:Conversation {id:$id,created_at:$date,turns:1})',{'id':str(i),'date':date+'T00:00:00Z'})
        p=build_profile(db,'UTC',now=datetime(2026,11,29,tzinfo=timezone.utc))
        assert [m['month'] for m in p['monthly']]==['2026-09','2026-10','2026-11']
        assert p['monthly'][-1]['partial']
        view=profile_view(p)
        assert len(view['partial_sparkline'].split())==2
        assert len(view['sparkline'].split())==2


def test_distinctive_short_topic_labels():
    from pa.profile import cluster_intents
    intents=[{'id':str(i),'label':label,'embedding':vector} for i,(label,vector) in enumerate([
        ('analyze and discuss a custom ai system prompt design',[1.,0.]),
        ('explain a custom ai system prompt behavior',[1.,0.]),
        ('analyze and discuss travel itinerary options',[0.,1.]),
        ('plan travel itinerary details',[0.,1.])])]
    _,topics=cluster_intents(intents,target=2)
    assert all(len(t['label'].split())<=4 for t in topics)
    assert any('system prompt' in t['label'].lower() for t in topics)
    assert any('travel itinerary' in t['label'].lower() for t in topics)
    assert all(t['full_label'] in {i['label'] for i in intents} for t in topics)


def test_break_rate_source_mix_and_models(tmp_path):
    path=tmp_path/'store';seed(path)
    with Store(path) as db:
        db.execute('MATCH(c:Conversation {id:"0"}) SET c.turns=8,c.source="codex",c.model="gpt-test"')
        p=build_profile(db,'UTC')
        assert p['topics'][0]['broken_share']==1 and p['topics'][0]['broken_count']==1
        assert p['sources']==[{'label':'Claude web','count':1},{'label':'Codex','count':1}]
        assert p['models']==[{'label':'gpt-test','count':1}]


def test_old_snapshot_requests_refresh():
    from pa.profile import profile_view
    assert profile_view({'total':1}) is None


def test_topic_labels_exclude_generic_task_scaffolding():
    from pa.profile import cluster_intents
    intents=[{'id':str(i),'label':label,'embedding':[1.,0.]} for i,label in enumerate([
        'determine whether database indexing is useful',
        'determine whether database indexing improves speed',
        'explain the difference between two database indexing approaches'])]
    _,topics=cluster_intents(intents)
    assert topics[0]['label']=='Database indexing'

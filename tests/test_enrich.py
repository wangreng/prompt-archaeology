import pytest
from pa.enrich import infer_era, validate_analysis, tight_groups


def test_release_era_boundaries_are_explicitly_inferred():
    assert infer_era('2025-05-21T23:59:59Z')['label']=='Claude 3.7 Sonnet era'
    era=infer_era('2025-05-22T00:00:00Z')
    assert era['label']=='Claude Sonnet/Opus 4 era'
    assert era['inferred'] is True
    assert infer_era('2025-09-29')['label']=='Claude Sonnet 4.5 era'
    assert infer_era('2025-11-24')['label']=='Claude Opus 4.5 era'


def test_every_followup_requires_a_valid_label():
    good={'intent':'plan family travel itinerary','summary':'Plan a family trip.','patterns':['constraints-list'],
          'labels':['refinement','correction','new-question']}
    assert validate_analysis(good,3)==good
    with pytest.raises(ValueError): validate_analysis({**good,'labels':['correction']},3)
    with pytest.raises(ValueError): validate_analysis({**good,'labels':['maybe']*3},3)


def test_clustering_requires_pairwise_llm_match_and_similarity():
    records=[{'id':s} for s in 'abcd']
    scores={(0,1):.95,(0,2):.98,(1,2):.98,(0,3):.6,(1,3):.6}
    approved={(0,1),(0,3),(1,3)}
    groups=tight_groups(records,scores,approved,.88)
    assert groups==[[0,1],[2],[3]]
    # No transitive chaining through a weak or unverified pair.
    assert tight_groups(records,{(0,1):.95,(1,2):.95},{(0,1),(1,2)},.88)==[[0,1],[2],[3]]


def test_inferred_era_attribution_never_claims_an_observed_model():
    from pa.ingest import classify_pair
    old={'model':'unknown','model_era':'Claude 3.7 Sonnet era','turns':5,'corrections':2,'patterns':['one-liner']}
    new={**old,'model_era':'Claude Sonnet/Opus 4 era','turns':2,'corrections':0}
    assert classify_pair(old,new,.98)=='model got better (inferred era)'
    assert classify_pair(old,{**new,'model_era':old['model_era'],'patterns':['constraints-list']},.9)=='you got better (inferred era)'


def test_enrichment_labels_all_turns_and_rebuilds_verified_graph(tmp_path):
    import json
    from pa.ingest import ingest
    from pa.enrich import enrich
    from pa.store import Store
    from test_ingest import fixture,TinyEmbedder
    old=fixture('old','2025-05-01T00:00:00Z')
    new=fixture('new','2025-06-01T00:00:00Z')
    old['chat_messages'][-1]['text']='\u4e0d\u5bf9\uff0c\u8bf7\u4fee\u6b63'
    new['chat_messages']=new['chat_messages'][:2]
    p=tmp_path/'input.json';p.write_text(json.dumps([old,new]))
    store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    class Analyst:
        base='test';model='test'
        def analyze(self,c):
            return {**c,'analysis':{'intent':'summarize release notes','summary':'Summarize the release notes.','patterns':['one-liner']},'turn_labels':['correction']*(len(c['messages'])-1)}
        def match(self,batch):
            return [pair for pair,_,_ in batch]
    result=enrich(store,embedder=TinyEmbedder(),analyst=Analyst(),workers=2)
    assert result['clusters']==1 and result['history_edges']==1
    with Store(store) as db:
        assert db.execute('MATCH(t:Turn) WHERE t.followup_kind IS NULL RETURN count(t) AS n')[0]['n']==0
        assert db.execute('MATCH(c:Conversation {id:"old"}) RETURN c.corrections AS n')[0]['n']==1
        edge=db.execute('MATCH()-[r:REVISITED_AS]->() RETURN r.model_signal AS signal,r.intent_verified AS verified')[0]
        assert edge=={'signal':'model-era improvement signal (inferred)','verified':True}
    assert enrich(store,embedder=TinyEmbedder(),analyst=Analyst(),workers=2)['processed']==0


def test_analysis_subdivides_when_model_omits_labels(tmp_path,monkeypatch):
    from pa.enrich import Analyst,AnalysisError
    monkeypatch.setenv('PA_LLM_API_KEY','test-key')
    analyst=Analyst(tmp_path/'store')
    calls=[]
    def request(kind,payload,system,validate,max_tokens=1600):
        count=payload.get('followup_count',0);calls.append(count)
        if count>1: raise AnalysisError('schema')
        result={'intent':'revise notes','summary':'Revise the notes.','patterns':[], 'labels':['refinement']*count}
        validate(result)
        return result
    monkeypatch.setattr(analyst,'request',request)
    c={'title':'Notes','prompt':'Revise notes.','messages':[{'position':i,'text':'More detail.'} for i in range(4)]}
    result=analyst.analyze(c)
    assert result['turn_labels']==['refinement']*3
    assert calls==[0,3,1,2,1,1]


def test_initial_intent_cannot_be_rewritten_by_followup_analysis(tmp_path,monkeypatch):
    from pa.enrich import Analyst
    monkeypatch.setenv('PA_LLM_API_KEY','test-key')
    analyst=Analyst(tmp_path/'store')
    def request(kind,payload,system,validate,max_tokens=1600):
        initial=kind=='initial-intent'
        result={'intent':'original task' if initial else 'different later task','summary':'Original task.' if initial else 'Later question.',
                'patterns':[],'labels':[] if initial else ['new-question']}
        validate(result)
        return result
    monkeypatch.setattr(analyst,'request',request)
    result=analyst.analyze({'title':'Ignored summary title','prompt':'Original request','messages':[{'position':0,'text':'Original request'},{'position':1,'text':'Another question'}]})
    assert result['analysis']['intent']=='original task'
    assert result['turn_labels']==['new-question']


def test_failed_reanalysis_invalidates_previous_claims(tmp_path):
    from test_web import make_store
    from test_ingest import TinyAnalyst,TinyEmbedder
    from pa.enrich import enrich
    from pa.store import Store
    store=make_store(tmp_path)
    class Failing(TinyAnalyst):
        model='changed-provider'
        def match(self,batch):
            raise RuntimeError('interrupted verification')
    with pytest.raises(RuntimeError,match='interrupted'):
        enrich(store,analyst=Failing(),embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(t:TaskIntent) WHERE t.verified=true RETURN count(t) AS n')[0]['n']==0
        assert db.execute('MATCH()-[e:RETRIED_AS|REVISITED_AS]->() RETURN count(e) AS n')[0]['n']==0
    assert enrich(store,analyst=TinyAnalyst(),embedder=TinyEmbedder())['history_edges']==1


def test_scoped_enrichment_does_not_send_other_offline_records(tmp_path):
    import json
    from test_ingest import fixture,TinyAnalyst,TinyEmbedder
    from pa.ingest import ingest
    from pa.enrich import enrich
    from pa.store import Store
    p=tmp_path/'input.json';p.write_text(json.dumps([fixture('private'),fixture('selected')]))
    store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    class Recording(TinyAnalyst):
        def analyze(self,c):
            assert c['id']=='selected'
            return super().analyze(c)
        def match(self,batch):
            assert not batch
            return []
    assert enrich(store,analyst=Recording(),embedder=TinyEmbedder(),selected_ids={'selected'})['processed']==1
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation {id:"private"}) RETURN c.analysis_version AS version')[0]['version'] is None
        assert db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN count(c) AS n')[0]['n']==2


def test_custom_threshold_survives_automatic_rebuild(tmp_path):
    from test_web import make_store
    from test_ingest import TinyAnalyst,TinyEmbedder
    from pa.enrich import enrich
    from pa.store import Store
    store=make_store(tmp_path)
    enrich(store,threshold=.95,analyst=TinyAnalyst(),embedder=TinyEmbedder())
    enrich(store,analyst=TinyAnalyst(),embedder=TinyEmbedder(),selected_ids=set())
    with Store(store,read_only=True) as db:
        assert db.execute('MATCH(t:TaskIntent) RETURN t.similarity_threshold AS threshold')[0]['threshold']==.95


def test_online_unchanged_and_incremental_imports_reuse_threshold(tmp_path,monkeypatch):
    import json,math,numpy as np
    import pa.ingest as ingestion
    import pa.enrich as enrichment
    import fastembed
    from test_ingest import fixture,TinyAnalyst,TinyEmbedder
    from pa.store import Store
    original=ingestion.Extractor
    monkeypatch.setattr(ingestion,'Extractor',lambda target,offline:original(target,True))
    class IntentAnalyst(TinyAnalyst):
        def __init__(self,*args): pass
        def analyze(self,c):
            result=super().analyze(c)
            result['analysis']['intent']=c['id']
            return result
    class Vectors(TinyEmbedder):
        def embed(self,texts):
            for text in texts:
                v=[.82,math.sqrt(1-.82**2)] if text=='second' else [1.,0.]
                yield np.array(v+[0.]*382,dtype=np.float32)
    monkeypatch.setattr(enrichment,'Analyst',IntentAnalyst)
    monkeypatch.setattr(fastembed,'TextEmbedding',lambda *a,**k:Vectors())
    p=tmp_path/'input.json';p.write_text(json.dumps([fixture('first'),fixture('second')]))
    store=tmp_path/'graph'
    ingestion.ingest([p],store,embedder=Vectors())
    assert enrichment.enrich(store,threshold=.95,analyst=IntentAnalyst(),embedder=Vectors())['history_edges']==0
    # Simulate a pre-M5 store: custom task thresholds but no global settings node.
    with Store(store) as db:
        db.execute('MATCH(s:AnalysisSettings) DETACH DELETE s')
    assert ingestion.ingest([p],store,embedder=Vectors())['processed']==0
    with Store(store,read_only=True) as db:
        assert db.execute('MATCH()-[e:RETRIED_AS|REVISITED_AS]->() RETURN count(e) AS n')[0]['n']==0
    p.write_text(json.dumps([fixture('first'),fixture('second'),fixture('third')]))
    ingestion.ingest([p],store,embedder=Vectors())
    with Store(store,read_only=True) as db:
        assert all(r['threshold']==.95 for r in db.execute('MATCH(t:TaskIntent) RETURN t.similarity_threshold AS threshold'))
        assert db.execute('MATCH(c:Conversation {id:"second"})-[:ABOUT]->(t)<-[:ABOUT]-(other:Conversation) WHERE c.id<>other.id RETURN count(other) AS n')[0]['n']==0


def test_upgrade_preserves_legacy_task_threshold(tmp_path):
    from test_web import make_store
    from test_ingest import TinyAnalyst,TinyEmbedder
    from pa.enrich import enrich
    from pa.store import Store
    store=make_store(tmp_path)
    with Store(store) as db:
        db.execute('MATCH(s:AnalysisSettings) DETACH DELETE s')
        db.execute('MATCH(t:TaskIntent) SET t.similarity_threshold=0.95')
    enrich(store,analyst=TinyAnalyst(),embedder=TinyEmbedder(),selected_ids=set())
    with Store(store,read_only=True) as db:
        assert db.execute('MATCH(s:AnalysisSettings) RETURN s.threshold AS threshold')[0]['threshold']==.95

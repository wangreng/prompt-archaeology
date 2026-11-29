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
    assert result['clusters']==1 and result['evolution_edges']==1
    with Store(store) as db:
        assert db.execute('MATCH(t:Turn) WHERE t.followup_kind IS NULL RETURN count(t) AS n')[0]['n']==0
        assert db.execute('MATCH(c:Conversation {id:"old"}) RETURN c.corrections AS n')[0]['n']==1
        edge=db.execute('MATCH()-[r:EVOLVED_FROM]->() RETURN r.verdict AS verdict,r.intent_verified AS verified')[0]
        assert edge=={'verdict':'model got better (inferred era)','verified':True}
    assert enrich(store,embedder=TinyEmbedder(),analyst=Analyst(),workers=2)['processed']==0


def test_analysis_subdivides_when_model_omits_labels(tmp_path,monkeypatch):
    from pa.enrich import Analyst,AnalysisError
    monkeypatch.setenv('PA_LLM_API_KEY','test-key')
    analyst=Analyst(tmp_path/'store')
    calls=[]
    def request(kind,payload,system,validate,max_tokens=1600):
        count=payload['followup_count'];calls.append(count)
        if count>1: raise AnalysisError('schema')
        result={'intent':'revise notes','summary':'Revise the notes.','patterns':[], 'labels':['refinement']*count}
        validate(result)
        return result
    monkeypatch.setattr(analyst,'request',request)
    c={'title':'Notes','prompt':'Revise notes.','messages':[{'position':i,'text':'More detail.'} for i in range(4)]}
    result=analyst.analyze(c)
    assert result['turn_labels']==['refinement']*3
    assert calls==[3,1,2,1,1]

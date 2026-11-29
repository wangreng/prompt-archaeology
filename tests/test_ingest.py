import json
from pa.ingest import normalize, read_conversations, classify_pair, patterns


def fixture(id='c1', date='2024-01-01T00:00:00Z'):
    return {'uuid': id, 'name': 'Draft release notes', 'created_at':date, 'chat_messages':[
        {'uuid':'t1','sender':'human','content':[{'type':'text','text':'Summarize the release.'}]},
        {'uuid':'a1','sender':'assistant','text':'A summary'},
        {'uuid':'t2','sender':'human','text':'No, keep the breaking changes.'}]}


def test_parse_content_and_unknown_model():
    c=normalize(fixture())
    assert c['prompt']=='Summarize the release.'
    assert c['model']=='unknown'
    assert c['turns']==2
    assert c['corrections']==1
    assert c['user_chars']==len('Summarize the release.No, keep the breaking changes.')


def test_stream_filters_and_limit(tmp_path):
    p=tmp_path/'export.json'
    p.write_text(json.dumps([fixture(),fixture('c2','2025-01-01T00:00:00Z'),fixture('c3','2026-01-01T00:00:00Z')]))
    assert [c['id'] for c in read_conversations([p],since='2025-01-01',limit=1)]==['c2']


def test_attribution_needs_improvement_and_known_models():
    old={'model':'sonnet-1','turns':5,'corrections':2,'patterns':['one-liner']}
    new={'model':'sonnet-2','turns':2,'corrections':0,'patterns':['one-liner']}
    assert classify_pair(old,new,.98)=='model got better'
    assert classify_pair(old,{**new,'turns':7,'corrections':3},.98)=='inconclusive'
    assert classify_pair(old,{**new,'model':'sonnet-1','patterns':['constraints-list']},.8)=='you got better'
    assert classify_pair({**old,'model':'unknown'},{**new,'model':'unknown'},.99)=='inconclusive'
    assert classify_pair(old,new,.7)=='inconclusive'


def test_patterns():
    assert 'constraints-list' in patterns('Write notes\n- Keep it short\n- Include risks')
    assert 'role/persona' in patterns('Act as a technical editor')


def test_cache_does_not_prepopulate_relate_directory(tmp_path):
    from pa.ingest import Extractor
    from pa.store import Store
    target=tmp_path/'graph'
    Extractor(target,offline=True)(normalize(fixture()))
    with Store(target) as db:
        assert db.execute('RETURN 1 AS n')[0]['n']==1


class TinyEmbedder:
    def embed(self, texts):
        import numpy as np
        for text in texts:
            yield np.array([1.,0.] + [0.]*382)


class TinyAnalyst:
    base='test'
    model='test'
    def analyze(self,c):
        return {**c,'analysis':{'intent':'summarize release notes','summary':'Summarize the release.','patterns':['one-liner']},'turn_labels':['correction']*(len(c['messages'])-1)}
    def match(self,batch):
        return [pair for pair,_,_ in batch]


def test_ingestion_idempotence_and_evolution_order(tmp_path):
    from pa.ingest import ingest
    from pa.store import Store
    path=tmp_path/'export.json'
    early=fixture('early','2024-01-01T00:00:00Z')
    late=fixture('late','2025-01-01T00:00:00Z')
    early['model']='claude-old'
    late['model']='claude-new'
    late['chat_messages']=late['chat_messages'][:2]
    path.write_text(json.dumps([late,early]))
    store=tmp_path/'graph'
    assert ingest([path],store,offline=True,embedder=TinyEmbedder())['processed']==2
    from pa.enrich import enrich
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    result=ingest([path],store,offline=True,embedder=TinyEmbedder())
    assert result=={'processed':0,'skipped':2,'history_edges':1}
    with Store(store) as db:
        row=db.execute('MATCH (a)-[r:REVISITED_AS]->(b) RETURN b.id AS newer,a.id AS older,r.gap_minutes AS minutes,r.model_signal AS signal')[0]
        assert row=={'newer':'late','older':'early','minutes':527040.,'signal':'model-change improvement signal'}
        assert db.execute('MATCH (t:Turn) RETURN count(t) AS n')[0]['n']==3
    # A changed source updates rather than duplicating a conversation and its turns.
    late['chat_messages'].append({'sender':'human','text':'No, make it shorter.'})
    path.write_text(json.dumps([late,early]))
    assert ingest([path],store,offline=True,embedder=TinyEmbedder())['processed']==1
    with Store(store) as db:
        assert db.execute('MATCH (t:Turn) RETURN count(t) AS n')[0]['n']==4


def test_failed_extraction_never_writes_a_partial_conversation(tmp_path, monkeypatch):
    import pytest
    from pa.ingest import ingest, Extractor
    from pa.store import Store
    p=tmp_path/'export.json'
    p.write_text(json.dumps([fixture()]))
    def fail(self,c):
        raise RuntimeError('Provider unavailable')
    monkeypatch.setattr(Extractor,'__call__',fail)
    with pytest.raises(RuntimeError,match='Provider unavailable'):
        ingest([p],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH (c:Conversation) RETURN count(c) AS n')[0]['n']==0


def test_task_aliases_group_recurring_work_without_merging_domains():
    from pa.ingest import canonical_task
    assert canonical_task('fix postgres window query')==canonical_task('debug sql left join query')=='debug sql queries'
    assert canonical_task('write regex for sql parsing')=='construct regular expressions'
    assert canonical_task('refactor react modal component')==canonical_task('refactor react form state')
    assert canonical_task('plan travel itinerary')!=canonical_task('draft engineering prd')


def test_plural_requirement_alias():
    from pa.ingest import canonical_task
    assert canonical_task('write product requirements document')=='draft product specifications'


def test_overlapping_export_revisions_do_not_oscillate(tmp_path):
    from pa.ingest import ingest
    from pa.store import Store
    early=fixture()
    later=fixture()
    later['chat_messages'].append({'sender':'human','text':'Add the migration steps.'})
    paths=[tmp_path/'first.json',tmp_path/'second.json']
    for p,raw in zip(paths,[early,later]):
        p.write_text(json.dumps([raw]))
    store=tmp_path/'graph'
    assert ingest(paths,store,offline=True,embedder=TinyEmbedder())['processed']==1
    for _ in range(2):
        result=ingest(paths,store,offline=True,embedder=TinyEmbedder())
        assert result['processed']==0
        assert result['skipped']==2
        with Store(store,read_only=True) as db:
            assert db.execute('MATCH(c:Conversation) RETURN c.turns AS n')[0]['n']==2


def test_cache_permissions_are_private(tmp_path):
    from pa.ingest import Extractor
    extractor=Extractor(tmp_path/'store',offline=True)
    extractor(normalize(fixture()))
    assert extractor.cache.stat().st_mode & 0o777==0o700
    assert extractor.cache.parent.stat().st_mode & 0o777==0o700
    assert all(p.stat().st_mode & 0o777==0o600 for p in extractor.cache.glob('*.json'))


def test_concurrent_identical_payloads_publish_cache_atomically(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from pathlib import Path
    from pa.ingest import Extractor
    import requests
    monkeypatch.setenv('PA_LLM_API_KEY','test-key')
    extractor=Extractor(tmp_path/'store')
    response_barrier=Barrier(2)
    replace_barrier=Barrier(2)
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {'choices':[{'message':{'content':json.dumps({'task':'draft release notes','summary':'Summarize the release.'})}}]}
    def post(*args,**kwargs):
        response_barrier.wait(timeout=5)
        return Response()
    original=Path.replace
    def replace(self,target):
        replace_barrier.wait(timeout=5)
        return original(self,target)
    monkeypatch.setattr(requests,'post',post)
    monkeypatch.setattr(Path,'replace',replace)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(extractor,[normalize(fixture('a')),normalize(fixture('b'))]))
    assert len(results)==2
    cached=list(extractor.cache.glob('*.json'))
    assert len(cached)==1
    assert json.loads(cached[0].read_text())['task']=='draft release notes'


def test_similarity_refresh_preserves_incoming_links_on_update(tmp_path):
    from pa.ingest import ingest
    from pa.store import Store
    p=tmp_path/'export.json'
    a,b=fixture('a'),fixture('b')
    p.write_text(json.dumps([a,b]))
    store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    a['name']='Updated release notes title'
    p.write_text(json.dumps([a,b]))
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        rows=db.execute('MATCH(a:Turn)-[:SIMILAR_TO]->(b:Turn) RETURN a.id AS a,b.id AS b')
        assert {'a':'b:0','b':'a:0'} in rows
        assert {'a':'a:0','b':'b:0'} in rows


def test_followups_do_not_crowd_out_initial_prompt_neighbors(tmp_path):
    from pa.ingest import ingest
    from pa.store import Store
    p=tmp_path/'export.json'
    a,b=fixture('a'),fixture('b')
    a['chat_messages'] += [{'sender':'human','text':'More detail please.'} for _ in range(12)]
    p.write_text(json.dumps([a,b]))
    store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        rows=db.execute('MATCH(a:Turn)-[:SIMILAR_TO]->(b:Turn) RETURN a.id AS a,b.id AS b')
        assert {'a':'a:0','b':'b:0'} in rows
        assert {'a':'b:0','b':'a:0'} in rows


def test_unverified_offline_groups_do_not_create_evolution_edges(tmp_path):
    from pa.ingest import ingest
    from pa.store import Store
    p=tmp_path/'export.json';p.write_text(json.dumps([fixture('a'),fixture('b')]))
    ingest([p],tmp_path/'graph',offline=True,embedder=TinyEmbedder())
    with Store(tmp_path/'graph') as db:
        assert db.execute('MATCH()-[r:RETRIED_AS|REVISITED_AS]->() RETURN count(r) AS n')[0]['n']==0


def test_identical_prompt_cannot_signal_better_prompting():
    from pa.ingest import classify_pair
    old={'model':'same','turns':4,'corrections':2,'patterns':[],'prompt':'Same exact request.'}
    new={**old,'turns':1,'corrections':0,'patterns':['one-liner']}
    assert classify_pair(old,new,1)=='inconclusive'


def test_restart_precedes_improvement_and_has_time_boundaries():
    from pa.ingest import classify_pair
    a={'model':'old','turns':8,'corrections':3,'patterns':['one-liner'],'prompt':'Repeat request','created_at':'2025-06-01T10:00:00Z'}
    b={**a,'model':'new','turns':1,'corrections':0,'created_at':'2025-06-02T10:00:00Z'}
    assert classify_pair(a,b,1)=='restarted chat'
    assert classify_pair(a,{**b,'created_at':'2025-06-02T10:00:01Z'},1)=='model got better'
    assert classify_pair({**a,'turns':3,'corrections':0},b,1)=='inconclusive'
    assert classify_pair(a,{**b,'created_at':'2025-05-31T10:00:00Z'},1)=='inconclusive'
    assert classify_pair({**a,'model':'unknown'},{**b,'model':'unknown'},1)=='restarted chat'


def test_restart_uses_last_activity_and_does_not_require_a_short_result():
    old={'model':'old','turns':8,'corrections':3,'patterns':['one-liner'],'prompt':'Original request',
         'created_at':'2025-05-01T00:00:00Z','last_activity_at':'2025-06-01T10:00:00Z'}
    new={**old,'model':'new','turns':6,'corrections':1,'prompt':'Paraphrased request',
         'created_at':'2025-06-01T11:00:00Z','last_activity_at':'2025-06-01T11:30:00Z'}
    assert classify_pair(old,new,1)=='restarted chat'
    assert classify_pair(old,{**new,'created_at':'2025-06-01T09:00:00Z'},1)=='inconclusive'
    raw=fixture();raw['chat_messages'][-1]['created_at']='2024-02-01T12:00:00Z'
    assert normalize(raw)['last_activity_at']=='2024-02-01T12:00:00+00:00'

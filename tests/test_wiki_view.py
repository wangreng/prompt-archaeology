from pa.wiki_view import present_wiki


def fact(id,source='all',value='one-shot',period='2026-07-01',**extra):
    return dict(id=id,source=source,value=value,period_start=period,period_end='2026-12-31',metric='chat_style',page='habits',statement='Most chats: '+value,status='current',active=True,superseded=False,evidence=[],evidence_count=3,generation=1,**extra)


def test_history_and_source_agreement_are_folded_but_conflicts_remain():
    old=fact('old',value='back-and-forth',period='2026-01-01');old['superseded']=True
    data={'facts':[old,fact('new'),fact('agree','source: a'),fact('disagree','source: b',value='back-and-forth')], 'links':[{'kind':'CONTRADICTS','a':'agree','b':'disagree'}]}
    view=present_wiki(data)
    assert len(view)==1
    assert view[0]['lead']['id']=='new'
    assert [f['id'] for f in view[0]['history']]==['old']
    assert len(view[0]['conflicts'])==1
    assert {f['id'] for f in view[0]['conflicts'][0]}=={'agree','disagree'}
    assert not view[0]['sources']
    data['links']=[]
    view=present_wiki(data)
    assert {f['id'] for f in view[0]['sources']}=={'agree','disagree'}


def test_source_only_search_and_distinct_topics_are_not_lost():
    a=fact('a','source: a');b=fact('b','source: b');b['page']='topic-other'
    view=present_wiki({'facts':[a,b],'links':[]})
    assert len(view)==2
    assert {r['lead']['id'] for r in view}=={'a','b'}


def test_replacement_annual_is_lead_after_retiring_halves():
    half=fact('half');half['active']=False;half['superseded']=True
    year=fact('year',period='2026-01-01')
    row=present_wiki({'facts':[half,year],'links':[]})[0]
    assert row['lead']['id']=='year'
    assert row['history'][0]['id']=='half'


def test_multi_year_evidence_keeps_full_date_range():
    f=fact('tool',period='2024-01-15');f['period_end']='2026-12-31'
    assert present_wiki({'facts':[f],'links':[]})[0]['lead']['period_label']=='2024-01-15 – 2026-12-31'


def test_displayed_phrase_search_and_mixed_timezone_history(tmp_path):
    from test_wiki import fixture
    from pa.store import Store
    from pa.profile import build_profile
    from pa.web import create_app
    store=fixture(tmp_path)
    with Store(store) as db:
        build_profile(db,'UTC')
        build_profile(db,'Asia/Shanghai')
    client=create_app(store).test_client()
    response=client.get('/wiki?q=Chats+peaked+at')
    assert b'Chats peaked at' in response.data
    assert b'No compiled facts match' not in response.data
    habits=client.get('/wiki?page=habits').text
    assert 'H1' in habits or '2025' in habits
    assert '2025 (UTC)' in habits and '2025 (Asia/Shanghai)' in habits


def test_backfill_history_prioritizes_direct_predecessor():
    first=fact('first',period='2026-01-01');first.update(active=False,superseded=True,generation=1)
    previous=fact('previous',period='2025-01-01');previous.update(active=False,superseded=True,generation=2)
    current=fact('current',period='2024-01-01');current['generation']=3
    data={'facts':[first,previous,current],'links':[{'kind':'SUPERSEDED_BY','a':'first','b':'previous'},{'kind':'SUPERSEDED_BY','a':'previous','b':'current'}]}
    assert present_wiki(data)[0]['history'][0]['id']=='previous'


def test_filtered_old_timezone_keeps_context_label():
    old=fact('old');old['timezone']='UTC'
    row=present_wiki({'facts':[old],'links':[],'mixed_timezones':True})[0]
    assert row['lead']['period_label']=='H2 2026 (UTC)'

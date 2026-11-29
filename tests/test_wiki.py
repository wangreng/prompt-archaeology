from pa.store import Store
from pa.wiki import compile_wiki, read_wiki


def fixture(tmp_path):
    path=tmp_path/'store'
    with Store(path) as db:
        for year,hour in [(2025,9),(2026,18)]:
            for source,turns in [('alpha',1),('beta',9)]:
                for i in range(3):
                    db.execute('CREATE(c:Conversation) SET c += $p',{'p':{'id':f'{year}-{source}-{i}','created_at':f'{year}-03-0{i+1}T{hour:02}:00:00Z','source':source,'turns':turns,'corrections':0,'model':'old' if year==2025 else 'new','patterns':[],'prompt':'Synthetic prompt'}})
    return path


def test_compile_provenance_conflict_history_and_idempotence(tmp_path):
    with Store(fixture(tmp_path)) as db:
        result=compile_wiki(db)
        assert result['facts']>0 and result['superseded']>0 and result['conflicts']>0
        assert not db.execute('MATCH(f:Fact) OPTIONAL MATCH(f)-[:EVIDENCED_BY]->(c:Conversation) WITH f,count(DISTINCT c) AS n WHERE n<>f.evidence_count OR n=0 RETURN f.id')
        assert not db.execute('MATCH(f:Fact) WHERE f.page="habits" AND f.evidence_count<3 RETURN f.id')
        links=db.execute('MATCH(a:Fact)-[:SUPERSEDED_BY]->(b:Fact) WHERE a.metric="peak_hour" RETURN a.value AS old,b.value AS new')
        assert {'old':'09:00','new':'18:00'} in links
        conflicts=db.execute('MATCH(a:Fact)-[r:CONTRADICTS]->(b:Fact) RETURN a.period_start AS a,b.period_start AS b,r.reason AS reason')
        assert conflicts and all(r['a']==r['b'] and r['reason'] for r in conflicts)
        before=db.execute('MATCH(f:Fact) RETURN f.id AS id,f.statement AS statement ORDER BY id')
        assert compile_wiki(db)==result
        assert db.execute('MATCH(f:Fact) RETURN f.id AS id,f.statement AS statement ORDER BY id')==before
        db.execute('CREATE(:Conversation {id:"extra",created_at:"2026-03-10T18:00:00Z",source:"alpha",turns:1,corrections:0,model:"new",prompt:"Extra synthetic"})')
        compile_wiki(db)
        assert all(r in db.execute('MATCH(f:Fact) RETURN f.id AS id,f.statement AS statement') for r in before)


def test_wiki_reads_compiled_only_and_unknown_page(tmp_path):
    with Store(fixture(tmp_path)) as db:
        assert read_wiki(db)['facts']==[]
        compile_wiki(db)
        assert read_wiki(db,page='habits')['facts']
        assert read_wiki(db,query='peak hour')['facts']
        assert read_wiki(db,query='no such synthetic term')['facts']==[]
        assert read_wiki(db,page='missing')['facts']==[]


def test_compiled_http_profile_and_search_are_read_only(tmp_path):
    from pa.profile import build_profile
    from pa.web import create_app
    from test_preview import snapshot
    store=fixture(tmp_path)
    with Store(store) as db:
        build_profile(db,'UTC')
        compile_wiki(db)
        db.execute('MATCH(p:Profile) SET p.payload="invalid upstream snapshot"')
    before=snapshot(tmp_path);client=create_app(store).test_client()
    assert client.get('/').status_code==200
    response=client.get('/wiki?page=habits')
    assert response.status_code==200 and b'conflict' in response.data and b'2025' in response.data
    assert b'/conversation/' in response.data
    assert client.get('/api/wiki?q=peak%20hour').json['facts']
    assert client.get('/wiki?page=missing').status_code==404
    assert snapshot(tmp_path)==before


def test_period_gate_ties_and_three_conversation_support(tmp_path):
    with Store(tmp_path/'store') as db:
        for month in (1,8):
            for i in range(6):
                db.execute('CREATE(:Conversation {id:$id,created_at:$date,turns:1,source:"synthetic",model:"recorded",patterns:[]})',{'id':f'{month}-{i}','date':f'2025-{month:02}-01T{9 if i<3 else 10:02}:00:00Z'})
        compile_wiki(db)
        assert db.execute('MATCH(f:Fact) WHERE f.metric="peak_hour" RETURN count(f) AS n')[0]['n']==0
        assert {r['start'] for r in db.execute('MATCH(f:Fact) RETURN DISTINCT f.period_start AS start')}=={'2025-01-01','2025-07-01'}
        assert all(r['n']==6 for r in db.execute('MATCH(f:Fact) WHERE f.page="habits" RETURN f.evidence_count AS n'))
    with Store(tmp_path/'small') as db:
        for i in range(2):db.execute('CREATE(:Conversation {id:$id,created_at:"2025-01-01T09:00:00Z",turns:1,patterns:["one-liner"]})',{'id':str(i)})
        compile_wiki(db)
        assert db.execute('MATCH(f:Fact) WHERE f.page="habits" RETURN count(f) AS n')[0]['n']==0


def test_reverting_source_records_never_creates_supersession_cycle(tmp_path):
    with Store(fixture(tmp_path)) as db:
        compile_wiki(db)
        db.execute('MATCH(c:Conversation) WHERE c.source="alpha" SET c.turns=2')
        compile_wiki(db)
        db.execute('MATCH(c:Conversation) WHERE c.source="alpha" SET c.turns=1')
        result=compile_wiki(db)
        assert not db.execute('MATCH(a:Fact)-[:SUPERSEDED_BY]->(b:Fact)-[:SUPERSEDED_BY]->(a) RETURN a.id')
        assert compile_wiki(db)==result


def test_wiki_search_keeps_disagreeing_peer_visible(tmp_path):
    with Store(fixture(tmp_path)) as db:
        compile_wiki(db)
        result=read_wiki(db,query='Most chats: one-shot')
        assert any(f['value']=='back-and-forth' and f['status']=='conflict' for f in result['facts'])


def test_reimport_preserves_compiled_evidence_versions(tmp_path):
    import json
    from pa.ingest import ingest
    from test_ingest import fixture as chat,TinyEmbedder
    from pa.web import create_app
    path=tmp_path/'store';source=tmp_path/'input.json'
    records=[chat(str(i)) for i in range(3)]
    source.write_text(json.dumps(records));ingest([source],path,offline=True,embedder=TinyEmbedder())
    with Store(path) as db:
        fact=db.execute('MATCH(f:Fact) WHERE f.metric="conversation_count" RETURN f.id AS id')[0]['id']
    records[0]['name']='Revised title';records[0]['chat_messages'][0]['content'][0]['text']='Changed synthetic prompt'
    source.write_text(json.dumps(records));ingest([source],path,offline=True,embedder=TinyEmbedder())
    with Store(path) as db:
        assert db.execute('MATCH(f:Fact {id:$id})-[:EVIDENCED_BY]->(c:Conversation) RETURN count(c) AS n',{'id':fact})[0]['n']==3
    response=create_app(path).test_client().get('/conversation/0',query_string={'fact':fact})
    assert b'Summarize the release.' in response.data and b'Changed synthetic prompt' not in response.data


def test_period_split_and_tie_retire_old_observations(tmp_path):
    with Store(tmp_path/'s') as db:
        for i in range(11):
            db.execute('CREATE(:Conversation {id:$id,created_at:$date,turns:1})',{'id':str(i),'date':f'2025-{1 if i<6 else 8:02}-01T09:00:00Z'})
        compile_wiki(db)
        old=db.execute('MATCH(f:Fact) WHERE f.metric="conversation_count" RETURN f.id AS id')[0]['id']
        db.execute('CREATE(:Conversation {id:"split",created_at:"2025-08-01T09:00:00Z",turns:1})')
        compile_wiki(db)
        assert db.execute('MATCH(f:Fact {id:$id}) RETURN f.status AS status',{'id':old})[0]['status']=='superseded'
        assert db.execute('MATCH(f:Fact {id:$id})-[:SUPERSEDED_BY]->() RETURN count(*) AS n',{'id':old})[0]['n']==2
        ids=[r['id'] for r in db.execute('MATCH(f:Fact) WHERE f.metric="chat_style" RETURN f.id AS id')]
        db.execute('MATCH(c:Conversation) WHERE c.id IN ["0","1","2","6","7","8"] SET c.turns=2')
        compile_wiki(db)
        assert not db.execute('MATCH(f:Fact) WHERE f.id IN $ids AND f.status="current" RETURN f.id',{'ids':ids})


def test_search_only_expands_actual_conflict_component(tmp_path):
    with Store(fixture(tmp_path)) as db:
        compile_wiki(db)
        db.execute('MATCH(c:Conversation) WHERE c.source="alpha" SET c.created_at=replace(c.created_at,"09:00","11:00")')
        db.execute('MATCH(c:Conversation) WHERE c.source="beta" SET c.created_at=replace(c.created_at,"09:00","12:00")')
        compile_wiki(db)
        # An isolated historical dispute with identical metadata must stay separate.
        db.execute('CREATE(a:Fact {id:"historic-a",page:"habits",metric:"peak_hour",period_start:"2025-01-01",period_end:"2025-12-31",statement:"Peak hour: 07:00",value:"07:00",status:"conflict",source:"source: first"}) CREATE(b:Fact {id:"historic-b",page:"habits",metric:"peak_hour",period_start:"2025-01-01",period_end:"2025-12-31",statement:"Peak hour: 08:00",value:"08:00",status:"conflict",source:"source: second"}) CREATE(a)-[:CONTRADICTS]->(b) WITH a,b MATCH(p:WikiPage {slug:"habits"}) CREATE(p)-[:HAS_FACT]->(a) CREATE(p)-[:HAS_FACT]->(b)')
        result=read_wiki(db,query='Peak hour: 07:00')
        assert {f['value'] for f in result['facts']}=={'07:00','08:00'}


def test_repeated_ties_and_revisions_have_linear_same_period_history(tmp_path):
    with Store(fixture(tmp_path)) as db:
        compile_wiki(db)
        for turns in [2,1,2,1,2,1]:
            db.execute('MATCH(c:Conversation) WHERE c.source="alpha" SET c.turns=$turns',{'turns':turns})
            compile_wiki(db)
        assert not db.execute('MATCH(a:Fact)-[:SUPERSEDED_BY]->(b:Fact)-[:SUPERSEDED_BY]->(a) RETURN a.id')
        assert not db.execute('MATCH(a:Fact)-[:SUPERSEDED_BY]->(b:Fact) WHERE a.page=b.page AND a.metric=b.metric AND a.source=b.source AND a.period_start=b.period_start AND a.period_end=b.period_end WITH a,count(b) AS n WHERE n>1 RETURN a.id')


def test_current_fact_uses_updated_evidence_while_original_is_retained(tmp_path):
    import json
    from pa.ingest import ingest
    from test_ingest import fixture as chat,TinyEmbedder
    from pa.web import create_app
    path=tmp_path/'store';source=tmp_path/'input.json'
    rows=[chat(str(i)) for i in range(3)];source.write_text(json.dumps(rows))
    ingest([source],path,offline=True,embedder=TinyEmbedder())
    with Store(path) as db:old=db.execute('MATCH(f:Fact) WHERE f.metric="conversation_count" RETURN f.id AS id')[0]['id']
    rows[0]['chat_messages'][0]['content'][0]['text']='Updated synthetic evidence'
    source.write_text(json.dumps(rows));ingest([source],path,offline=True,embedder=TinyEmbedder())
    with Store(path) as db:
        current=db.execute('MATCH(f:Fact) WHERE f.metric="conversation_count" AND f.active=true RETURN f.id AS id')[0]['id']
        assert current!=old
    client=create_app(path).test_client()
    assert b'Updated synthetic evidence' in client.get('/conversation/0',query_string={'fact':current}).data
    assert b'Summarize the release.' in client.get('/conversation/0',query_string={'fact':old}).data


def test_refresh_invalidates_compiled_profile_snapshot(tmp_path):
    from pa.profile import build_profile,invalidate_profile
    from pa.wiki import compiled_profile
    with Store(fixture(tmp_path)) as db:
        build_profile(db,'UTC');assert compiled_profile(db)
        invalidate_profile(db)
        assert compiled_profile(db) is None
        assert read_wiki(db)['facts']


def test_period_merge_links_retiring_halves(tmp_path):
    from pa.profile import build_profile
    with Store(tmp_path/'store') as db:
        for i in range(12):
            date='2025-01-01T09:00:00Z' if i<6 else ('2025-06-30T20:00:00Z' if i==6 else '2025-08-01T09:00:00Z')
            db.execute('CREATE(:Conversation {id:$id,created_at:$date,turns:1})',{'id':str(i),'date':date})
        build_profile(db,'UTC')
        build_profile(db,'Asia/Shanghai')
        halves=[r['id'] for r in db.execute('MATCH(f:Fact) WHERE f.active=true AND f.metric="conversation_count" RETURN f.id AS id')]
        assert len(halves)==2
        build_profile(db,'UTC')
        for fid in halves:
            assert db.execute('MATCH(:Fact {id:$id})-[:SUPERSEDED_BY]->(f:Fact) WHERE f.active=true AND f.period_end="2025-12-31" RETURN f.id',{'id':fid})


def test_tied_split_keeps_annual_predecessor(tmp_path):
    with Store(tmp_path/'store') as db:
        for month,count in [(1,5),(8,6)]:
            for i in range(count):
                db.execute('CREATE(:Conversation {id:$id,created_at:$date,turns:1,model:$model})',{'id':f'{month}-{i}','date':f'2025-{month:02}-01T09:00:00Z','model':'A' if i<3 else 'B'})
        compile_wiki(db)
        annual=db.execute('MATCH(f:Fact) WHERE f.metric="dominant_model" AND f.source="all" RETURN f.id AS id')[0]['id']
        db.execute('CREATE(:Conversation {id:"tie",created_at:"2025-01-01T09:00:00Z",turns:1,model:"B"})')
        compile_wiki(db)
        db.execute('CREATE(:Conversation {id:"winner",created_at:"2025-08-01T09:00:00Z",turns:1,model:"A"})')
        compile_wiki(db)
        assert db.execute('MATCH(:Fact {id:$id})-[:SUPERSEDED_BY]->(f:Fact) WHERE f.active=true AND f.period_start="2025-07-01" RETURN f.id',{'id':annual})


def test_retired_halves_from_different_generations_both_link_to_year(tmp_path):
    with Store(tmp_path/'store') as db:
        for month in (1,8):
            for i in range(6):
                db.execute('CREATE(:Conversation {id:$id,created_at:$date,turns:1,model:"A"})',{'id':f'{month}-{i}','date':f'2025-{month:02}-01T09:00:00Z'})
        compile_wiki(db)
        db.execute('MATCH(c:Conversation) WHERE c.id STARTS WITH "1-" SET c.model="B"')
        compile_wiki(db)
        halves=[r['id'] for r in db.execute('MATCH(f:Fact) WHERE f.metric="dominant_model" AND f.source="all" AND f.active=true RETURN f.id AS id')]
        db.execute('MATCH(c:Conversation) SET c.model=null')
        compile_wiki(db)
        db.execute('MATCH(c:Conversation {id:"1-0"}) DETACH DELETE c')
        db.execute('MATCH(c:Conversation) SET c.model="A"')
        compile_wiki(db)
        for fid in halves:
            assert db.execute('MATCH(:Fact {id:$id})-[:SUPERSEDED_BY]->(f:Fact) WHERE f.active=true AND f.period_start="2025-01-01" AND f.period_end="2025-12-31" RETURN f.id',{'id':fid})

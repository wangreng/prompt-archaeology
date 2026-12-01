import json
import pytest
from pa.store import Store
from pa.wiki import classify_commitment, compile_wiki, stale_proposals


@pytest.mark.parametrize('text,want',[
    ('Maybe we could try caching.', 'proposed'),('Should we cache?', 'proposed'),
    ('\u8981\u4e0d\u8003\u8651\u7f13\u5b58', 'proposed'),('\u60f3\u8bd5\u7f13\u5b58', 'proposed'),
    ('We decided on caching.', 'decided'),('Going with caching.', 'decided'),
    ('We switched to caching.', 'decided'),('\u5df2\u7ecf\u7528\u4e86\u7f13\u5b58，\u5b9a\u4e86', 'decided'),
    ('We have not decided on caching.', 'unknown'),('Maybe we decided too soon.', 'unknown'),
    ('The undecided option', 'unknown'),('Explain caching', 'unknown'),
])
def test_classifier(text,want):
    assert classify_commitment(text)==want


def populate(db):
    rows=[('old','2025-01-01','Maybe try caching','cache','user'),
          ('land','2025-02-01','We decided on caching','cache','user'),
          ('stale','2025-01-01','\u8981\u4e0d\u8003\u8651 CSV','csv','user'),
          ('assistant','2025-02-02','\u5df2\u7ecf\u7528\u4e86 CSV','csv','assistant'),
          ('boundary','2025-02-01','Could try a queue','queue','user'),
          ('future','2025-03-03','Hello','other','user'),
          ('invalid','bad','Maybe try invalid','other','user')]
    for cid,date,text,subject,role in rows:
        db.execute('CREATE(c:Conversation {id:$id,title:$id,created_at:$date,turns:1}) CREATE(t:Turn {id:$id,text:$text,position:0,role:$role}) CREATE(c)-[:CONTAINS]->(t) MERGE(s:TaskIntent {id:$subject}) SET s.label=$subject MERGE(c)-[:ABOUT]->(s)',dict(id=cid,date=date+'T00:00:00Z' if date!='bad' else date,text=text,subject=subject,role=role))


def test_stale_links_boundary_versions_and_readonly_ui(tmp_path,monkeypatch,capsys):
    from pa.cli import main
    from pa.web import create_app
    path=tmp_path/'store'
    with Store(path) as db:
        populate(db);compile_wiki(db)
        result=stale_proposals(db)
        assert result['as_of']=='2025-03-03'
        assert [f['subject'] for f in result['proposals']]==['csv']
        assert result['proposals'][0]['age_days']==61
        links=db.execute('MATCH(a:Fact)-[:LANDED_AS]->(b:Fact) RETURN a.commitment AS a,b.commitment AS b')
        assert links==[{'a':'proposed','b':'decided'}]
        assert compile_wiki(db)==compile_wiki(db)
    client=create_app(path).test_client()
    response=client.get('/wiki').text
    section=response.split('Proposed, never landed')[1].split('Compiled period observations')[0]
    assert 'CSV' in section and 'caching' not in section and '/conversation/stale?fact=' in section
    monkeypatch.setattr('sys.argv',['pa','lint','--stale-proposals','--json','--store',str(path)])
    main();assert json.loads(capsys.readouterr().out)==result
    with Store(path) as db:
        db.execute('MATCH(t:Turn {id:"land"}) SET t.text="Explain caching"')
        compile_wiki(db)
        assert {f['subject'] for f in stale_proposals(db)['proposals']}=={'cache','csv'}


def test_backfill_keeps_one_current_landing_and_orders_dst_instants(tmp_path):
    with Store(tmp_path/'store') as db:
        populate(db)
        db.execute('MATCH(c:Conversation {id:"old"}) SET c.created_at="2025-11-02T01:45:00-04:00"')
        db.execute('MATCH(c:Conversation {id:"land"}) SET c.created_at="2025-11-02T01:30:00-05:00"')
        db.execute('CREATE(:Profile {id:"local",payload:$payload})',{'payload':json.dumps({'timezone':'America/New_York'})})
        compile_wiki(db)
        assert db.execute('MATCH(:Fact)-[:LANDED_AS]->() RETURN count(*) AS n')[0]['n']==1
        db.execute('CREATE(c:Conversation {id:"backfill",created_at:"2025-11-02T01:50:00-04:00",turns:1}) CREATE(t:Turn {id:"backfill",text:"We decided on caching",role:"user",position:0}) CREATE(c)-[:CONTAINS]->(t) WITH c MATCH(s:TaskIntent {id:"cache"}) CREATE(c)-[:ABOUT]->(s)')
        compile_wiki(db)
        links=db.execute('MATCH(a:Fact)-[:LANDED_AS]->(b:Fact) WHERE a.active=true AND b.active=true RETURN b.conversation_id AS cid')
        assert links==[{'cid':'backfill'}]


def test_same_chat_order_ambiguous_subject_and_empty_archive(tmp_path):
    with Store(tmp_path/'store') as db:
        compile_wiki(db)
        assert stale_proposals(db)=={'as_of':None,'proposals':[]}
        populate(db)
        db.execute('MATCH(c:Conversation {id:"stale"}) CREATE(t:Turn {id:"same-chat",role:"user",position:1,text:"We decided on CSV"}) CREATE(c)-[:CONTAINS]->(t)')
        compile_wiki(db)
        assert stale_proposals(db)['proposals']==[]
        assert db.execute('MATCH(a:Fact)-[:LANDED_AS]->(b:Fact) WHERE b.turn_id="same-chat" RETURN a.subject AS subject')==[{'subject':'csv'}]
        db.execute('MATCH(c:Conversation {id:"stale"}) MERGE(s:TaskIntent {id:"ambiguous"}) CREATE(c)-[:ABOUT]->(s)')
        compile_wiki(db)
        assert not db.execute('MATCH(f:Fact) WHERE f.active=true AND f.conversation_id="stale" RETURN f.id')


def test_legacy_unknown_observations_keep_content_identity(tmp_path):
    from test_wiki import fixture
    from pa.wiki import _id
    with Store(fixture(tmp_path)) as db:
        compile_wiki(db)
        facts=db.execute('MATCH(f:Fact) RETURN properties(f) AS f')
        # Legacy hashes had no commitment property: adding the dimension must not revise them.
        for row in facts:
            f=row['f']
            props={k:v for k,v in f.items() if k not in ('id','content_id','generation','active','commitment')}
            props['status']='current'
            evidence=db.execute('MATCH(:Fact {id:$id})-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN e.cid AS cid,e.id AS vid ORDER BY cid',{'id':f['id']})
            assert f['content_id']==_id([props,[(e['cid'],e['vid']) for e in evidence]])

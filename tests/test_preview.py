import json
from pathlib import Path
from pa.local_agents import sync as local_sync
from pa.connectors.chat_archive import sync as archive_sync
from test_chat_archive import MCP,rows


def snapshot(root):
    return {str(p.relative_to(root)):(p.read_bytes(),p.stat().st_mtime_ns) for p in root.rglob('*') if p.is_file()}


def test_local_preview_missing_store_and_partial_tail(tmp_path):
    source=tmp_path/'session.jsonl'
    source.write_text('{"type":"user","message":{"role":"user","content":"Synthetic"}}\n')
    before=snapshot(tmp_path)
    result=local_sync(tmp_path/'absent/store',files=[('claude-code',source)],dry_run=True)
    assert {k:result[k] for k in ('found','new','updated','skipped')}==dict(found=1,new=1,updated=0,skipped=0)
    assert snapshot(tmp_path)==before and not (tmp_path/'absent').exists()


def test_local_preview_existing_rewrite_and_no_writes(tmp_path):
    from test_ingest import TinyEmbedder
    source=tmp_path/'session.jsonl';source.write_text('{"type":"user","timestamp":"2025-01-01T00:00:00Z","message":{"role":"user","content":"Synthetic question"}}\n')
    store=tmp_path/'store';local_sync(store,files=[('claude-code',source)],embedder=TinyEmbedder())
    before=snapshot(tmp_path)
    assert local_sync(store,files=[('claude-code',source)],dry_run=True)['skipped']==1
    assert snapshot(tmp_path)==before
    source.write_text(source.read_text()+'{"incomplete":')
    assert local_sync(store,files=[('claude-code',source)],dry_run=True)['skipped']==1
    source.write_text(source.read_text().splitlines()[0].replace('question','revision')+'\n')
    before=snapshot(tmp_path)
    assert local_sync(store,files=[('claude-code',source)],dry_run=True)['updated']==1
    assert snapshot(tmp_path)==before


def test_archive_preview_metadata_only_and_checkpoint_unchanged(tmp_path):
    store=tmp_path/'store';client=MCP(rows());before=snapshot(tmp_path)
    assert archive_sync(store,client=client,dry_run=True,page_size=2)['new']==3
    assert all(name=='list_conversations' for name,_ in client.calls)
    assert snapshot(tmp_path)==before
    archive_sync(store,client=client,ingester=lambda *a,**k:{'processed':3})
    client.rows[0]['updated_at']='2026-01-01T00:00:00Z'
    before=snapshot(tmp_path);result=archive_sync(store,client=client,dry_run=True)
    assert result['updated']==1 and result['skipped']==2
    assert snapshot(tmp_path)==before


def test_file_preview_no_temp_store_or_model(tmp_path,monkeypatch):
    from pa.connectors.file_importers import import_files
    from pa.ingest import ingest
    from test_ingest import TinyEmbedder
    fixture=Path(__file__).parent/'fixtures/importers/gemini.json'
    before=snapshot(tmp_path)
    assert import_files('gemini',[fixture],tmp_path/'missing/store',dry_run=True)['new']==2
    assert snapshot(tmp_path)==before and not (tmp_path/'missing').exists()
    monkeypatch.setattr('pa.ingest.ingest',lambda paths,store,offline:ingest(paths,store,offline=offline,embedder=TinyEmbedder()))
    import_files('gemini',[fixture],tmp_path/'store')
    before=snapshot(tmp_path)
    assert import_files('gemini',[fixture],tmp_path/'store',dry_run=True)['skipped']==2
    assert snapshot(tmp_path)==before


def test_browser_preview_does_not_create_checkpoint(tmp_path):
    from pa.web import create_app
    from pa.connectors.browser_extension import pairing_token
    from test_browser_connector import payload
    store=tmp_path/'store';token=pairing_token(store);before=snapshot(tmp_path)
    result=create_app(store).test_client().post('/api/ingest?dry_run=1',json=payload(),headers={'Authorization':'Bearer '+token})
    assert result.json['new']==1 and result.json['found']==1
    assert snapshot(tmp_path)==before


def test_topic_graph_limits_membership_and_rejects_missing(tmp_path):
    from test_web import make_store
    from pa.web import create_app
    from pa.store import Store
    from pa.profile import build_profile
    store=make_store(tmp_path)
    with Store(store) as db:
        build_profile(db)
        topic=db.execute('MATCH(t:Topic) RETURN t.id AS id')[0]['id']
        expected={r['id'] for r in db.execute('MATCH(c:Conversation)-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(:Topic {id:$id}) RETURN c.id AS id',{'id':topic})}
    client=create_app(store).test_client()
    response=client.get('/api/graph',query_string={'topic':topic})
    assert {r['id'] for r in response.json['rows'] if r['kind']=='conversation'}==expected
    assert client.get('/api/graph?topic=missing').status_code==404
    wiki_html=client.get('/wiki?page=profile').data
    assert b'data-investigate-topic' in wiki_html
    assert f'topic={topic}'.encode() in wiki_html
    assert client.get('/?topic='+topic).status_code==200
    assert client.get('/?topic=missing').status_code==404


def test_claude_cli_preview_filters_duplicates_and_updates(tmp_path,monkeypatch,capsys):
    from pa.cli import main
    from pa.ingest import ingest
    from test_ingest import fixture,TinyEmbedder
    source=tmp_path/'export.json';store=tmp_path/'store'
    source.write_text(json.dumps([fixture(),fixture()]))
    monkeypatch.setattr('sys.argv',['pa','ingest',str(source),'--store',str(store),'--offline','--dry-run'])
    before=snapshot(tmp_path);main();result=json.loads(capsys.readouterr().out)
    assert (result['found'],result['new'],result['skipped'])==(2,1,1)
    assert snapshot(tmp_path)==before
    ingest([source],store,offline=True,embedder=TinyEmbedder());capsys.readouterr()
    before=snapshot(tmp_path);main();result=json.loads(capsys.readouterr().out)
    assert result['skipped']==2 and snapshot(tmp_path)==before
    raw=fixture();raw['name']='Updated synthetic title';source.write_text(json.dumps([raw]))
    before=snapshot(tmp_path);main();result=json.loads(capsys.readouterr().out)
    assert result['updated']==1 and snapshot(tmp_path)==before


def test_chatgpt_preview_zip_and_malformed_no_writes(tmp_path):
    import zipfile
    import pytest
    from pa.connectors.file_importers import import_files,ImportError
    fixture=Path(__file__).parent/'fixtures/extension/chatgpt.json'
    source=tmp_path/'export.zip'
    with zipfile.ZipFile(source,'w') as archive:
        archive.writestr('conversations.json','['+fixture.read_text()+']')
    before=snapshot(tmp_path)
    assert import_files('chatgpt',[source],tmp_path/'store',dry_run=True)['new']==1
    assert snapshot(tmp_path)==before
    source.write_bytes(b'not a ZIP');before=snapshot(tmp_path)
    with pytest.raises(ImportError):import_files('chatgpt',[source],tmp_path/'store',dry_run=True)
    assert snapshot(tmp_path)==before


def test_topic_graph_reads_legacy_profile_links(tmp_path):
    from test_web import make_store
    from pa.web import create_app
    from pa.store import Store
    from pa.profile import build_profile
    store=make_store(tmp_path)
    with Store(store) as db:
        build_profile(db)
        topic=db.execute('MATCH(t:Topic) RETURN t.id AS id')[0]['id']
        expected={r['id'] for r in db.execute('MATCH(c:Conversation)-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(:Topic {id:$id}) RETURN c.id AS id',{'id':topic})}
        db.execute('MATCH(c:Conversation)-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(t:Topic) MERGE(c)-[:ABOUT]->(t)')
        db.execute('MATCH()-[r:IN_TOPIC]->() DELETE r')
    before=snapshot(tmp_path)
    response=create_app(store).test_client().get('/api/graph',query_string={'topic':topic})
    assert {r['id'] for r in response.json['rows'] if r['kind']=='conversation'}==expected
    assert snapshot(tmp_path)==before


def test_online_preview_discloses_unestimated_analysis(tmp_path):
    from pa.preview import normalized
    result=normalized([],tmp_path/'absent',offline=False)
    assert result['found']==0 and 'even skipped records' in result['analysis']
    assert not (tmp_path/'absent').exists()

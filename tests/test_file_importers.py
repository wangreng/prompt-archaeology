import io
import json
import zipfile
from pathlib import Path
import pytest
from pa.connectors.file_importers import records, chatgpt, conversations, import_files, ImportError

FIXTURES = Path(__file__).parent/'fixtures'


def test_chatgpt_active_branch_and_model():
    raw=json.loads((FIXTURES/'extension/chatgpt.json').read_text())
    result=chatgpt(raw)
    assert result['platform']=='chatgpt'
    assert result['model']=='gpt-test'
    assert all('discarded' not in m['text'].lower() for m in result['chat_messages'])
    raw['mapping'][raw['current_node']]['parent']=raw['current_node']
    with pytest.raises(ImportError):chatgpt(raw)


def test_streaming_array_does_not_read_entire_archive():
    class Bounded(io.BytesIO):
        def read(self,size=-1):
            assert size>=0
            return super().read(min(size,64))
        def readinto(self,b):
            return super().readinto(memoryview(b)[:64])
    stream=Bounded(b'[{"id":1},'+b' '*100000+b'BROKEN]')
    assert next(records(stream))=={'id':1}
    assert stream.tell()<100000


def test_gemini_activity_sort_dedupe_and_missing_answers(tmp_path):
    path=FIXTURES/'importers/gemini.json'
    stats={}
    result=list(conversations('gemini',[path],tmp_path,stats))
    threaded=next(c for c in result if c['uuid']=='gemini:thread-1')
    assert [m['text'] for m in threaded['chat_messages']]==['First prompt','Visible answer','Second prompt']
    assert threaded['model']=='unknown'
    assert len(result)==2
    assert stats['duplicates']==1 and stats['without_response']==2
    assert stats['skipped_non_gemini']==1
    raw=json.loads(path.read_text());reverse=tmp_path/'reverse.json';reverse.write_text(json.dumps(raw[::-1]))
    assert result==list(conversations('gemini',[reverse],tmp_path,{}))


def test_zip_and_wrapper(tmp_path):
    raw=json.loads((FIXTURES/'extension/chatgpt.json').read_text())
    path=tmp_path/'export.zip'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('../../conversations.json',json.dumps([raw]))
        z.writestr('other.json','not JSON')
    assert len(list(conversations('chatgpt',[path],tmp_path,{})))==1
    assert not (tmp_path.parent/'conversations.json').exists()
    gem=tmp_path/'rich.json'
    gem.write_text(json.dumps({'conversations':[{'id':'rich','create_time':'2025-01-01T00:00:00Z','messages':[{'role':'user','text':'Question'},{'role':'assistant','text':'Answer'}]}]}))
    result=list(conversations('gemini',[gem],tmp_path,{}))[0]
    assert len(result['chat_messages'])==2
    assert result['uuid']=='gemini:rich'


def test_import_offline_cleanup_and_malformed_atomicity(tmp_path,monkeypatch):
    seen=[]
    def capture(paths,store,offline):
        assert offline
        assert Path(paths[0]).stat().st_mode&0o777==0o600
        seen.extend(json.loads(Path(paths[0]).read_text()))
        return {'processed':len(seen)}
    monkeypatch.setattr('pa.ingest.ingest',capture)
    result=import_files('gemini',[FIXTURES/'importers/gemini.json'],tmp_path/'store')
    assert result['processed']==2
    assert not list(tmp_path.glob('.pa-import-*'))
    bad=tmp_path/'bad.json';bad.write_text('[{"header":"Search"}, BROKEN]')
    with pytest.raises(ImportError):import_files('gemini',[bad],tmp_path/'store')
    assert len(seen)==2
    assert not list(tmp_path.glob('.pa-import-*'))


def test_missing_timestamps_and_ambiguous_branch_rejected():
    raw=json.loads((FIXTURES/'extension/chatgpt.json').read_text())
    raw.pop('current_node')
    with pytest.raises(ImportError):chatgpt(raw)
    raw=json.loads((FIXTURES/'extension/chatgpt.json').read_text())
    raw['create_time']=None
    raw['mapping']['u']['message']['create_time']=None
    with pytest.raises(ImportError):chatgpt(raw)


def test_gemini_zip_all_parts_and_offline_graph(tmp_path,monkeypatch):
    from pa.ingest import ingest
    from pa.store import Store
    from test_ingest import TinyEmbedder
    archive=tmp_path/'takeout.zip'
    raw=json.loads((FIXTURES/'importers/gemini.json').read_text())
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('Takeout/Gemini Apps/part1.json',json.dumps(raw[:2]))
        z.writestr('Takeout/Gemini Apps/part2.json',json.dumps(raw[2:]))
        z.writestr('Takeout/Other/irrelevant.json','BROKEN')
    monkeypatch.setattr('pa.ingest.ingest',lambda paths,store,offline:ingest(paths,store,offline=offline,embedder=TinyEmbedder()))
    result=import_files('gemini',[archive],tmp_path/'graph')
    assert result['processed']==2
    with Store(tmp_path/'graph',read_only=True) as db:
        rows=db.execute('MATCH(c:Conversation) RETURN c.platform AS platform,c.model_era AS era,c.turns AS turns')
        assert sorted(r['turns'] for r in rows)==[1,2]
        assert all(r['platform']=='gemini' and r['era']=='unknown era' for r in rows)


def test_chatgpt_revisions_preserve_active_graph_and_metrics(tmp_path):
    from pa.ingest import ingest, normalize
    from pa.store import Store
    from pa.profile import load_profile
    from test_ingest import TinyEmbedder
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    parsed=chatgpt(raw)
    assert [m['text'] for m in parsed['chat_messages']]==[
        'Summarize the release in three bullets.','Active reply','Include the migration steps.']
    assert normalize(parsed)['messages'][0]['regenerations']==1
    path=tmp_path/'export.json';path.write_text(json.dumps([parsed]))
    store=tmp_path/'graph'
    assert ingest([path],store,offline=True,embedder=TinyEmbedder())['processed']==1
    with Store(store) as db:
        assert db.execute('MATCH(t:Turn) RETURN t.id AS id,t.text AS text ORDER BY id')==[
            {'id':'chatgpt:edits:0','text':'Summarize the release in three bullets.'},
            {'id':'chatgpt:edits:1','text':'Include the migration steps.'}]
        assert db.execute('MATCH(a)-[:NEXT]->(b) RETURN a.id AS a,b.id AS b')==[{'a':'chatgpt:edits:0','b':'chatgpt:edits:1'}]
        assert db.execute('MATCH(a:Revision)-[:REVISED_TO]->(b:Turn) RETURN a.text AS old,b.text AS new,a.off_branch AS off_branch,b.regenerations AS regenerations')==[
            {'old':'No, obsoleteword: write everything.','new':'Summarize the release in three bullets.','off_branch':True,'regenerations':1}]
        assert db.execute('MATCH(c:Conversation) RETURN c.turns AS turns,c.corrections AS corrections')==[{'turns':2,'corrections':0}]
        assert db.execute('MATCH(t:SearchTurn) RETURN count(t) AS n')==[{'n':2}]
        assert db.execute('MATCH()-[r:RETRIED_AS|REVISITED_AS]->() RETURN count(r) AS n')==[{'n':0}]
        profile=load_profile(db)
    assert ingest([path],store,offline=True,embedder=TinyEmbedder())['skipped']==1
    # Removing the branches must leave the same metrics/profile and clean up revisions.
    for node in ('old','answer-old','unrelated'):raw['mapping'].pop(node)
    path.write_text(json.dumps([chatgpt(raw)]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':0}]
        assert load_profile(db)==profile


@pytest.mark.parametrize('active_time', [1735689601.5,1735689603])
def test_revision_order_uses_time_not_selected_branch(active_time):
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    raw['mapping']['new']['message']['create_time']=active_time
    versions=chatgpt(raw)['chat_messages'][0]['revisions']
    assert [v['source_id'] for v in versions]==['old','new']
    raw['mapping']['old']['message']['create_time']=active_time+1
    versions=chatgpt(raw)['chat_messages'][0]['revisions']
    assert [v['source_id'] for v in versions]==['new','old']


def test_conversation_discloses_escaped_revisions(tmp_path):
    from pa.ingest import ingest
    from pa.web import create_app
    from test_ingest import TinyEmbedder
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    raw['mapping']['old']['message']['content']['parts']=['<script>earlier prompt</script>']
    path=tmp_path/'export.json';path.write_text(json.dumps([chatgpt(raw)]))
    store=tmp_path/'graph'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    response=create_app(store).test_client().get('/conversation/chatgpt:edits')
    assert response.status_code==200
    assert 'edited ×1' in response.text
    assert '&lt;script&gt;earlier prompt&lt;/script&gt;' in response.text
    assert '<script>earlier prompt</script>' not in response.text


def test_multiple_revisions_and_selection_changes(tmp_path):
    from copy import deepcopy
    from pa.ingest import ingest
    from pa.store import Store
    from pa.search import search
    from test_ingest import TinyEmbedder
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    for i in range(8):
        node=deepcopy(raw['mapping']['old'])
        node['message']['create_time']=1735689610+i
        raw['mapping'][f'later-{i}']=node
    path=tmp_path/'export.json';store=tmp_path/'graph'
    for selected in ('followup','old','followup'):
        raw['current_node']=selected
        path.write_text(json.dumps([chatgpt(raw)]))
        ingest([path],store,offline=True,embedder=TinyEmbedder())
        with Store(store) as db:
            assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':9}]
            assert db.execute('MATCH()-[r:REVISED_TO]->() RETURN count(r) AS n')==[{'n':9}]
            assert db.execute('MATCH(a:Revision {source_id:"later-0"})-[:REVISED_TO]->(b:Revision) RETURN b.source_id AS id')==[{'id':'later-1'}]
            assert db.execute('MATCH(c:Conversation) RETURN c.turns AS turns,c.corrections AS corrections')==[{'turns':1 if selected=='old' else 2,'corrections':0}]
            hits=search(db,'obsoleteword',embedder=TinyEmbedder())
            assert all(':revision:' not in hit['turn_id'] for hit in hits)
            if selected!='old':assert all(hit['fulltext_rank'] is None for hit in hits)


def test_equal_time_revision_order_survives_branch_selection():
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    raw['mapping']['old']['message']['create_time']=raw['mapping']['new']['message']['create_time']
    orders=[]
    for selected in ('old','new'):
        raw['current_node']=selected
        orders.append([v['source_id'] for v in chatgpt(raw)['chat_messages'][0]['revisions']])
    assert orders[0]==orders[1]


def test_undated_revision_does_not_reject_dated_active_branch():
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    raw.pop('create_time')
    raw['mapping']['old']['message'].pop('create_time')
    raw['mapping']['unused']=None
    result=chatgpt(raw)
    old=next(v for v in result['chat_messages'][0]['revisions'] if v['off_branch'])
    assert old['created_at'] is None
    assert old['text']=='No, obsoleteword: write everything.'
    assert [v['source_id'] for v in result['chat_messages'][0]['revisions']]==['old','new']


def test_regeneration_with_reasoning_branch_starts():
    raw=json.loads((FIXTURES/'importers/chatgpt_branches.json').read_text())
    for node in ('answer','answer-old'):
        raw['mapping'][node]['message']['channel']='analysis'
    assert chatgpt(raw)['chat_messages'][0]['regenerations']==1

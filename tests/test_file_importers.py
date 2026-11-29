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

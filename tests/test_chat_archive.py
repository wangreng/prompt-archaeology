import json
from pathlib import Path
import pytest
from pa.connectors.chat_archive import sync, ArchiveClient, ArchiveError

class MCP:
    def __init__(self, rows, fail=False):self.rows=rows;self.fail=fail;self.calls=[]
    def call(self,name,args):
        self.calls.append((name,args))
        if name=='list_conversations':
            return [r for r in self.rows if (not args.get('after') or r['created_at']>=args['after']) and (not args.get('before') or r['created_at']<=args['before'])][:args['limit']]
        if self.fail:raise ArchiveError('failed')
        c=next(r for r in self.rows if r['id']==args['id'])
        messages=[{'role':'user','content':'synthetic question','created_at':c['created_at']},{'role':'assistant','content':'synthetic answer','created_at':c['created_at']}]
        return {'conversation':c,'messages':messages[args['offset']:args['offset']+args['limit']]}

def rows(n=3):
    return [{'id':f'claude:{i}','platform':'claude','title':'Synthetic','created_at':f'2025-01-{n-i:02}T00:00:00.000Z','updated_at':f'2025-01-{n-i:02}T00:00:00.000Z','message_count':2} for i in range(n)]

def test_pages_dedupe_and_old_updated_chat(tmp_path):
    seen=[]
    def ingest(paths,store,**kwargs):seen.extend(json.loads(Path(paths[0]).read_text()));return {'processed':len(seen)}
    data=rows();client=MCP(data)
    first=sync(tmp_path/'store',client=client,ingester=ingest,page_size=2)
    assert first['fetched']==3 and len(seen)==3
    assert seen[0]['uuid']=='claude:0'
    assert seen[0]['chat_messages'][0]['sender']=='human'
    assert sync(tmp_path/'store',client=client,ingester=ingest,page_size=2)['fetched']==0
    data[-1]['updated_at']='2026-01-01T00:00:00.000Z'
    assert sync(tmp_path/'store',client=client,ingester=ingest,page_size=2)['fetched']==1
    assert len(seen)==4
    state=tmp_path/'store.pa-sync'/'chat-archive.json'
    assert state.stat().st_mode&0o777==0o600

def test_failure_and_saturated_timestamp_never_advance_checkpoint(tmp_path):
    with pytest.raises(ArchiveError):sync(tmp_path/'store',client=MCP(rows(),True),ingester=lambda *a,**k:None,page_size=2)
    assert not (tmp_path/'store.pa-sync'/'chat-archive.json').exists()
    data=rows()
    for r in data:r['created_at']='2025-01-01T00:00:00.000Z'
    with pytest.raises(ArchiveError,match='timestamp'):sync(tmp_path/'store',client=MCP(data),ingester=lambda *a,**k:None,page_size=2)
    assert not (tmp_path/'store.pa-sync'/'chat-archive.json').exists()

def test_token_required_and_no_redirect_or_error_body_disclosure(monkeypatch):
    monkeypatch.delenv('PA_CHAT_ARCHIVE_TOKEN',raising=False)
    with pytest.raises(ArchiveError):ArchiveClient()
    class Response:
        status_code=302
        def json(self):return {'error':'sensitive'}
    class HTTP:
        def post(self,*a,**kw):
            assert kw['allow_redirects'] is False
            return Response()
    with pytest.raises(ArchiveError,match='HTTP 302') as exc:
        ArchiveClient(token='synthetic-token',http=HTTP()).call('list_conversations',{})
    assert 'sensitive' not in str(exc.value)

"""Independent client for the owner's documented stateless Chat Archive MCP."""
from datetime import datetime, timezone
from pathlib import Path
import fcntl
import json
import os
import tempfile
from urllib.parse import urlparse
import requests

ENDPOINT='https://chat-archive.wangreng.workers.dev/mcp'

class ArchiveError(RuntimeError):
    pass

class ArchiveClient:
    def __init__(self, endpoint=ENDPOINT, token=None, http=None):
        self.endpoint=endpoint
        self.token=token or os.environ.get('PA_CHAT_ARCHIVE_TOKEN','').strip()
        if not self.token:
            raise ArchiveError('Set PA_CHAT_ARCHIVE_TOKEN explicitly; no credential files are searched.')
        if urlparse(endpoint).scheme!='https':
            raise ArchiveError('Chat Archive requires an HTTPS endpoint.')
        self.http=http or requests.Session()
        self.sequence=0

    def call(self,name,args):
        self.sequence+=1
        try:
            response=self.http.post(self.endpoint,headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'},
                json={'jsonrpc':'2.0','id':self.sequence,'method':'tools/call','params':{'name':name,'arguments':args}},
                timeout=60,allow_redirects=False)
            if response.status_code!=200:
                raise ArchiveError(f'Archive HTTP {response.status_code}; credentials and response body omitted.')
            payload=response.json()
            if payload.get('error') or payload.get('result',{}).get('isError'):
                raise ArchiveError('Archive MCP tool failed; response body omitted.')
            content=payload['result']['content']
            return json.loads(next(c['text'] for c in content if c['type']=='text'))
        except (requests.RequestException,ValueError,KeyError,StopIteration,TypeError):
            raise ArchiveError('Invalid or unavailable archive response; checkpoint was not advanced.') from None

def _pages(client, after=None, before=None, page_size=50):
    seen=set()
    while True:
        args={'limit':page_size}
        if after:args['after']=after
        if before:args['before']=before
        rows=client.call('list_conversations',args)
        if not isinstance(rows,list):raise ArchiveError('Invalid archive list.')
        fresh=[r for r in rows if r['id'] not in seen]
        if len(rows)==page_size and not fresh:
            raise ArchiveError('Archive timestamp page is saturated; server needs an ID cursor. No checkpoint advanced.')
        for row in fresh:
            seen.add(row['id'])
            yield row
        if len(rows)<page_size:return
        # Inclusive boundary retains ties. Never subtract a millisecond and silently lose rows.
        before=rows[-1]['created_at']

def _conversation(client,row):
    messages=[];offset=0;conversation=row
    while True:
        data=client.call('get_conversation',{'id':row['id'],'offset':offset,'limit':1000})
        page=data['messages'];conversation=data['conversation']
        messages.extend(page);offset+=len(page)
        if len(page)<1000:break
    # Archive currently does not retain source model IDs; do not infer one here.
    platform=conversation['platform']
    source_id=conversation['id']
    cid=source_id if source_id.startswith(platform+':') else platform+':'+source_id
    return {'uuid':cid,'platform':platform,'name':conversation.get('title') or 'Untitled conversation',
            'created_at':conversation['created_at'],'updated_at':conversation.get('updated_at') or conversation['created_at'],
            'model':conversation.get('model') or 'unknown',
            'chat_messages':[{'sender':'human' if m['role'] in ('user','human') else m['role'],
                              'text':m.get('content') or '', 'created_at':m.get('created_at') or conversation['created_at']}
                             for m in messages]}

def preview(store,endpoint,client,page_size):
    from ..preview import counts
    path=Path(str(Path(store).expanduser().resolve())+'.pa-sync')/'chat-archive.json'
    old=json.loads(path.read_text()) if path.exists() else {}
    if old and old.get('endpoint')!=endpoint:raise ArchiveError('Checkpoint belongs to a different endpoint; use a separate store.')
    revisions=old.get('revisions',{});result=counts()
    for row in _pages(client,page_size=page_size):
        result['found']+=1
        revision=[row.get('updated_at'),row.get('message_count')]
        result['new' if row['id'] not in revisions else 'skipped' if revisions[row['id']]==revision else 'updated']+=1
    return result


def sync(store, *, endpoint=ENDPOINT, client=None, ingester=None, page_size=50, dry_run=False):
    if not 1<=page_size<=50:raise ValueError('page_size must be 1..50')
    client=client or ArchiveClient(endpoint)
    if dry_run:return preview(store,endpoint,client,page_size)
    if ingester is None:
        from ..ingest import ingest
        ingester=ingest
    store=Path(store).expanduser().resolve()
    directory=Path(str(store)+'.pa-sync');directory.mkdir(parents=True,exist_ok=True,mode=0o700);directory.chmod(0o700)
    with (directory/'chat-archive.lock').open('a') as lock:
        os.chmod(lock.name,0o600);fcntl.flock(lock,fcntl.LOCK_EX)
        path=directory/'chat-archive.json'
        old=json.loads(path.read_text()) if path.exists() else {}
        if old and old.get('endpoint')!=endpoint:
            raise ArchiveError('Checkpoint belongs to a different endpoint; use a separate store.')
        revisions=dict(old.get('revisions',{}));watermark=old.get('watermark');listed={}
        # The server filters CREATED time, not UPDATED time. First pull new rows,
        # then reconcile older metadata so edits to old conversations are not missed.
        for row in _pages(client,after=watermark,page_size=page_size):listed[row['id']]=row
        if watermark:
            for row in _pages(client,before=watermark,page_size=page_size):listed[row['id']]=row
        changed=[r for r in listed.values() if revisions.get(r['id'])!=[r.get('updated_at'),r.get('message_count')]]
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',suffix='.json',dir=directory,delete=False) as output:
                temporary=Path(output.name);output.write('[')
                for index,row in enumerate(changed):
                    if index:output.write(',')
                    json.dump(_conversation(client,row),output,ensure_ascii=False)
                output.write(']')
            result=ingester([temporary],store,offline=True) if changed else {'processed':0,'skipped':0}
            for row in listed.values():revisions[row['id']]=[row.get('updated_at'),row.get('message_count')]
            state={'version':1,'endpoint':endpoint,'watermark':max([r['created_at'] for r in listed.values()]+([watermark] if watermark else []),default=None),
                   'revisions':revisions,'completed_at':datetime.now(timezone.utc).isoformat()}
            with tempfile.NamedTemporaryFile(mode='w',dir=directory,delete=False) as out:
                staged=Path(out.name);json.dump(state,out);out.flush();os.fsync(out.fileno())
            staged.replace(path)
            return {'listed':len(listed),'fetched':len(changed),'ingestion':result}
        finally:
            if temporary:temporary.unlink(missing_ok=True)

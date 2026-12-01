"""Streaming offline exports. Parsing adapted from convoviz and gemini-chat-exporter.
See THIRD_PARTY_NOTICES.md for MIT licenses; disk grouping and validation are new.
"""
from contextlib import nullcontext
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import os
import re
import sqlite3
import tempfile
import zipfile
import ijson


class ImportError(ValueError):
    """Safe diagnostic that never includes source conversation text."""


def timestamp(value):
    try:
        if isinstance(value,(int,float)) and not isinstance(value,bool):
            return datetime.fromtimestamp(value,timezone.utc).isoformat()
        date=datetime.fromisoformat(value.replace('Z','+00:00'))
        if date.tzinfo is None:raise ValueError()
        return date.astimezone(timezone.utc).isoformat()
    except (ValueError,TypeError,AttributeError,OverflowError,OSError):
        raise ImportError('Missing or invalid source timestamp.') from None


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=True).encode()).hexdigest()


def records(source):
    """Yield one array item; only inspect events to find a supported wrapper."""
    prefix=None
    for path,event,value in ijson.parse(source,use_float=True):
        if path=='' and event=='start_array':
            prefix='item';break
        if path in ('conversations','items','activities','data') and event=='start_array':
            prefix=path+'.item';break
    if prefix is None:raise ImportError('Expected an export array or supported array wrapper.')
    source.seek(0)
    yield from ijson.items(source,prefix,use_float=True)


def sources(platform,paths):
    def relevant(name):
        p=Path(name)
        if platform=='chatgpt':return p.name.lower()=='conversations.json'
        return p.suffix.lower()=='.json' and any(x in name.lower() for x in ('gemini','bard','myactivity','my activity'))
    for value in paths:
        path=Path(value).expanduser()
        if path.is_dir():
            names=sorted(p for p in path.rglob('*.json') if relevant(str(p.relative_to(path))))
            if not names:raise ImportError('No matching export JSON found in directory.')
            for name in names:
                with name.open('rb') as source:yield source
        elif path.suffix.lower()=='.zip':
            with zipfile.ZipFile(path) as archive:
                names=sorted(n for n in archive.namelist() if relevant(n))
                if not names or platform=='chatgpt' and len(names)!=1:
                    raise ImportError('Archive must contain an unambiguous matching export JSON.')
                for name in names:
                    with archive.open(name) as source:yield source
        else:
            with path.open('rb') as source:yield source


def canonical(platform,cid,title,messages,created=None,updated=None,model=None):
    if not any(m['sender']=='human' for m in messages):
        raise ImportError('Conversation contains no supported user text.')
    created=timestamp(created) if created is not None else min(m['created_at'] for m in messages)
    updated=timestamp(updated) if updated is not None else max(m['created_at'] for m in messages)
    return {'uuid':platform+':'+str(cid),'platform':platform,'name':title or 'Untitled conversation',
            'created_at':created,'updated_at':updated,'model':model or 'unknown','chat_messages':messages}


def chatgpt(raw):
    mapping=raw.get('mapping')
    if not isinstance(mapping,dict) or not mapping:raise ImportError('Missing ChatGPT message tree.')
    current=raw.get('current_node')
    if not current:
        parents={n.get('parent') for n in mapping.values()}
        leaves=set(mapping)-parents
        if len(leaves)!=1:raise ImportError('ChatGPT active branch is ambiguous.')
        current=leaves.pop()
    chain=[];seen=set()
    while current:
        if current in seen or current not in mapping:raise ImportError('Invalid ChatGPT active branch.')
        seen.add(current);node=mapping[current];chain.append(current);current=node.get('parent')
    messages=[];model=raw.get('default_model_slug')
    def visible(message):
        if not isinstance(message,dict):return False
        meta=message.get('metadata') or {}
        return (message.get('author',{}).get('role') in ('user','assistant')
                and not meta.get('is_visually_hidden_from_conversation')
                and message.get('channel') not in ('analysis','commentary')
                and (message.get('content') or {}).get('content_type') in (None,'text','multimodal_text'))
    def content_text(message):
        return '\n'.join(p for p in (message.get('content') or {}).get('parts',[]) if isinstance(p,str)).strip()
    siblings={}
    for nid,node in mapping.items():
        if not isinstance(node,dict):continue
        message=node.get('message')
        # Reasoning messages can be the first node of a regenerated reply.
        if isinstance(message,dict) and (message.get('author',{}).get('role')=='assistant' or visible(message)):
            siblings.setdefault((node.get('parent'),message['author']['role']),[]).append(nid)
    for nid in reversed(chain):
        message=mapping[nid].get('message')
        if not message:continue
        role=message.get('author',{}).get('role');meta=message.get('metadata') or {}
        if role not in ('user','assistant') or meta.get('is_visually_hidden_from_conversation') or message.get('channel') in ('analysis','commentary'):continue
        content=message.get('content') or {}
        if content.get('content_type') not in (None,'text','multimodal_text'):continue
        text='\n'.join(p for p in content.get('parts',[]) if isinstance(p,str)).strip()
        if not text:continue
        date=timestamp(message.get('create_time') if message.get('create_time') is not None else raw.get('create_time'))
        slug=meta.get('model_slug')
        if role=='assistant' and slug:model=slug
        item={'source_id':nid,'sender':'human' if role=='user' else 'assistant','text':text,'created_at':date,'model':slug or 'unknown'}
        if role=='user':
            versions=[]
            for sibling in siblings.get((mapping[nid].get('parent'),'user'),[]):
                other=mapping[sibling]['message'];body=content_text(other)
                if not body or sibling in seen and sibling!=nid:continue
                value=other.get('create_time')
                when=timestamp(value) if value is not None else None
                versions.append({'source_id':sibling,'text':body,'created_at':when,'off_branch':sibling!=nid})
            if len(versions)>1:
                item['revisions']=sorted(versions,key=lambda v:(v['created_at'] is not None,datetime.fromisoformat(v['created_at']) if v['created_at'] else None,v['source_id']))
            # Replies are not Turn nodes; attribute regeneration counts to their prompt.
            replies=siblings.get((nid,'assistant'),[])
            if any(reply in seen for reply in replies) and len(replies)>1:
                item['regenerations']=len(replies)-1
        messages.append(item)
    cid=raw.get('conversation_id') or raw.get('id') or digest(raw)
    return {**canonical('chatgpt',cid,raw.get('title'),messages,raw.get('create_time'),raw.get('update_time'),model),'branches_complete':True}


class VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__();self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.hidden+=1
        if tag in ('p','div','br','li') and not self.hidden:self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.hidden=max(0,self.hidden-1)
        if tag in ('p','div','li') and not self.hidden:self.parts.append('\n')
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)


def answer(raw):
    for key in ('response','answer'):
        if isinstance(raw.get(key),str):return raw[key].strip()
    html=raw.get('safeHtmlItem',[])
    if isinstance(html,dict):html=[html]
    parser=VisibleHTML()
    for item in html:
        if isinstance(item,dict) and isinstance(item.get('html'),str):parser.feed(item['html'])
    return ''.join(parser.parts).strip()


def gemini_thread(raw):
    entries=raw.get('entries') or raw.get('messages') or raw.get('turns') or []
    created=raw.get('create_time') or raw.get('created') or raw.get('time')
    messages=[]
    for entry in entries:
        role=entry.get('role') or entry.get('author')
        if isinstance(role,dict):role=role.get('role')
        if role not in ('user','human','you','model','assistant'):continue
        text=entry.get('text') or entry.get('content')
        if not isinstance(text,str) or not text.strip():continue
        date=timestamp(entry.get('time') or entry.get('created_at') or entry.get('create_time') or created)
        messages.append({'sender':'human' if role in ('user','human','you') else 'assistant','text':text.strip(),'created_at':date})
    cid=raw.get('id') or raw.get('conversation_id') or digest(raw)
    return canonical('gemini',cid,raw.get('title'),messages,created,model=raw.get('model'))


def conversations(platform,paths,workdir,stats):
    """Memory bounded by one conversation. SQLite sorts activity across all files."""
    for key in ('records','conversations','duplicates','without_response','skipped_non_gemini'):
        stats.setdefault(key,0)
    with (tempfile.NamedTemporaryFile(dir=workdir,suffix='.sqlite') if workdir is not None else nullcontext(None)) as spool:
        db=sqlite3.connect(spool.name if spool else ':memory:')
        if spool is None: db.execute('PRAGMA temp_store=MEMORY')
        try:
            db.execute('CREATE TABLE activity (cid TEXT, time TEXT, digest TEXT PRIMARY KEY, prompt TEXT, answer TEXT)')
            for source in sources(platform,paths):
                for raw in records(source):
                    stats['records']+=1
                    if not isinstance(raw,dict):raise ImportError('Export record must be an object.')
                    if platform=='chatgpt':
                        result=chatgpt(raw)
                    elif any(key in raw for key in ('entries','messages','turns')):
                        result=gemini_thread(raw)
                    else:
                        if str(raw.get('header') or '').strip().lower() not in ('','gemini','gemini apps','bard'):
                            stats['skipped_non_gemini']+=1;continue
                        prompt=re.sub(r'^(prompted|asked)\b[:\s]+','',str(raw.get('title') or ''),flags=re.I).strip()
                        if not prompt:raise ImportError('Gemini activity is missing prompt text.')
                        date=timestamp(raw.get('time'));response=answer(raw)
                        match=re.search(r'/app/([\w-]+)',raw.get('titleUrl') or '')
                        identity=digest([date,prompt,response])
                        cid=match.group(1) if match else 'activity-'+identity
                        key=digest([cid,identity])
                        cursor=db.execute('INSERT OR IGNORE INTO activity VALUES (?,?,?,?,?)',(cid,date,key,prompt,response))
                        if not cursor.rowcount:stats['duplicates']+=1
                        elif not response:stats['without_response']+=1
                        continue
                    stats['conversations']+=1
                    yield result
            db.execute('CREATE INDEX activity_order ON activity(cid,time,digest)')
            current=None;messages=[]
            for cid,date,key,prompt,response in db.execute('SELECT * FROM activity ORDER BY cid,time,digest'):
                if current is not None and current!=cid:
                    stats['conversations']+=1
                    yield canonical('gemini',current,messages[0]['text'][:80],messages)
                    messages=[]
                current=cid
                messages.append({'sender':'human','text':prompt,'created_at':date})
                if response:messages.append({'sender':'assistant','text':response,'created_at':date})
            if current is not None:
                stats['conversations']+=1
                yield canonical('gemini',current,messages[0]['text'][:80],messages)
        finally:db.close()


def import_files(platform,paths,store,dry_run=False):
    from ..ingest import ingest
    if platform not in ('chatgpt','gemini'):raise ImportError('Unsupported file importer.')
    if dry_run:
        from ..preview import normalized
        from ..ingest import normalize
        try:
            return normalized((normalize(raw) for raw in conversations(platform,paths,None,{})),store)
        except (ijson.JSONError,zipfile.BadZipFile,KeyError,TypeError,AttributeError):
            raise ImportError("Malformed or unsupported export; nothing imported.") from None
    parent=Path(store).expanduser().resolve().parent
    parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    stats={}
    with tempfile.TemporaryDirectory(prefix='.pa-import-',dir=parent) as directory:
        target=Path(directory)/'normalized.json'
        try:
            with open(target,'x',opener=lambda path,flags: os.open(path,flags,0o600)) as out:
                out.write('[');first=True
                for raw in conversations(platform,paths,directory,stats):
                    if not first:out.write(',')
                    json.dump(raw,out);first=False
                out.write(']')
        except (ijson.JSONError,zipfile.BadZipFile,KeyError,TypeError,AttributeError):
            raise ImportError('Malformed or unsupported export; nothing imported.') from None
        result=ingest([target],store,offline=True) if stats['conversations'] else {'processed':0}
    return {**stats,**result}


def claude(raw):
    """Claude exports omit a selected leaf; the last message is the fallback.

    Keep a flat projection for lossless backfill of older stores that ingested
    every exported prompt. New stores use the selected path.
    """
    entries=raw.get('chat_messages') or []
    if not entries or not all(m.get('uuid') and 'parent_message_uuid' in m for m in entries):return raw
    mapping={m['uuid']:m for m in entries}
    if len(mapping)!=len(entries):raise ImportError('Duplicate Claude message IDs.')
    cid=raw.get('uuid') or sha256(json.dumps(raw,sort_keys=True,default=str).encode()).hexdigest()
    groups={}
    for m in entries:
        groups.setdefault((m.get('parent_message_uuid'),m.get('sender')),[]).append(m)
    current=raw.get('current_leaf_message_uuid') or entries[-1]['uuid']
    if current not in mapping:raise ImportError('Invalid Claude selected leaf.')
    chain=[];seen=set()
    while current in mapping:
        if current in seen:raise ImportError('Invalid Claude message tree.')
        seen.add(current);chain.append(current);current=mapping[current].get('parent_message_uuid')
    # Exports may omit the root/earlier context; an external parent is a boundary.
    def body(m):
        return m.get('text') or '\n'.join(c.get('text','') for c in m.get('content',[]) if isinstance(c,dict) and c.get('type')=='text')
    def versions(group):
        return sorted(({'source_id':m['uuid'],'text':body(m),'created_at':timestamp(m['created_at']) if m.get('created_at') else None,'off_branch':True} for m in group if body(m).strip()),
                      key=lambda v:(v['created_at'] is not None,datetime.fromisoformat(v['created_at']) if v['created_at'] else None,v['source_id']))
    def annotate(selected,flat=False):
        messages=[dict(mapping[nid],source_id=nid) for nid in selected]
        for m in messages:
            if m.get('sender') not in ('human','user'):continue
            siblings=versions(groups.get((m.get('parent_message_uuid'),m['sender']),[]))
            if len(siblings)>1 and (not flat or m['uuid']==siblings[-1]['source_id']):
                m['revisions']=[{**v,'off_branch':v['source_id']!=m['uuid']} for v in siblings]
            replies=groups.get((m['uuid'],'assistant'),[])
            if len(replies)>1:m['regenerations']=len(replies)-1
        return {**raw,'uuid':cid,'chat_messages':messages,'branches_complete':True,'branch_projection':'legacy-flat' if flat else 'selected'}
    result=annotate(reversed(chain))
    if len(chain)!=len(entries):result['_legacy_flat']=annotate([m['uuid'] for m in entries],flat=True)
    return result

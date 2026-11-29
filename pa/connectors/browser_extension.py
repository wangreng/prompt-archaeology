"""Paired loopback receiver; platform sessions never leave the browser tab."""
from pathlib import Path
import fcntl
import hmac
import ipaddress
import json
import os
import re
import secrets
import tempfile
from flask import jsonify, request
from ..privacy import write_private
from ..ingest import parse_date

def pairing_token(store,create=True):
    path=Path(str(Path(store).expanduser().resolve())+'.pair-token')
    if not path.exists() and create:
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as out:out.write(secrets.token_urlsafe(32))
        except FileExistsError:pass
    return path.read_text().strip() if path.exists() else None

def import_capture(raw,store):
    from ..ingest import ingest
    directory=Path(str(store)+'.browser-sync');directory.mkdir(mode=0o700,parents=True,exist_ok=True);directory.chmod(0o700)
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',suffix='.json',dir=directory,delete=False) as out:
            name=Path(out.name);json.dump([raw],out)
        return ingest([name],store,offline=True)
    finally:
        if name:name.unlink(missing_ok=True)

def register(app,store):
    app.config['MAX_CONTENT_LENGTH']=8*1024*1024
    @app.route('/api/ingest',methods=['POST','OPTIONS'])
    def receive():
        try:local=ipaddress.ip_address(request.remote_addr).is_loopback
        except ValueError:local=False
        origin=request.headers.get('Origin','')
        if not local or (origin and not re.fullmatch(r'chrome-extension://[a-p]{32}',origin)):
            return jsonify(error='Only a paired local extension may ingest.'),403
        if request.method=='OPTIONS':
            response=app.make_response(('',204))
            if origin:response.headers['Access-Control-Allow-Origin']=origin
            response.headers['Access-Control-Allow-Headers']='Authorization, Content-Type'
            response.headers['Access-Control-Allow-Methods']='POST'
            response.headers['Access-Control-Allow-Private-Network']='true'
            return response
        token=pairing_token(store,create=False)
        if not token or not hmac.compare_digest(request.headers.get('Authorization',''),'Bearer '+token):
            return jsonify(error='Pair this installation with pa pair --store DIR.'),401
        data=request.get_json(silent=True)
        try:
            platform=data['platform'];cid=data['id'];raw=data['conversation']
            assert platform in ('claude','chatgpt','gemini')
            assert isinstance(cid,str) and 0<len(cid)<=256
            assert raw['uuid']==platform+':'+cid
            updated=parse_date(data['updated_at'])
            parse_date(raw['created_at'])
            assert isinstance(raw['chat_messages'],list) and 0<len(raw['chat_messages'])<=10000
            assert any(m.get('sender') in ('human','user') and isinstance(m.get('text'),str) and m['text'].strip() for m in raw['chat_messages'])
            assert all(isinstance(m,dict) and isinstance(m.get('text',''),str) for m in raw['chat_messages'])
            raw={k:raw[k] for k in ('uuid','name','created_at','model','chat_messages') if k in raw}
            raw['updated_at']=updated.isoformat();raw['platform']=platform
        except (KeyError,TypeError,ValueError,AssertionError,AttributeError):
            return jsonify(error='Invalid normalized conversation.'),400
        if request.args.get('dry_run')=='1':
            from ..preview import counts
            path=Path(str(store)+'.browser-sync')/'revisions.json'
            state=json.loads(path.read_text()) if path.exists() else {}
            result=counts();result['found']=1
            result['new' if raw['uuid'] not in state else 'skipped' if parse_date(state[raw['uuid']])>=updated else 'updated']=1
            result['message']='Nothing written yet — send again without dry_run=1 to import.'
            return jsonify(result)
        directory=Path(str(store)+'.browser-sync');directory.mkdir(parents=True,exist_ok=True,mode=0o700);directory.chmod(0o700)
        with (directory/'lock').open('a') as lock:
            os.chmod(lock.name,0o600);fcntl.flock(lock,fcntl.LOCK_EX)
            path=directory/'revisions.json';state=json.loads(path.read_text()) if path.exists() else {}
            if raw['uuid'] in state and parse_date(state[raw['uuid']])>=updated:
                return jsonify(status='unchanged')
            try:result=import_capture(raw,store)
            except Exception:
                return jsonify(error='Local import failed; retry after checking the store and local embedding installation.'),503
            state[raw['uuid']]=updated.isoformat();write_private(path,json.dumps(state))
        return jsonify(status='imported',processed=result.get('processed',0))

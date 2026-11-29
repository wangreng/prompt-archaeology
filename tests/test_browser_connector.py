import json
from pathlib import Path
from pa.web import create_app
from pa.connectors.browser_extension import pairing_token

def payload():
    return {'platform':'chatgpt','id':'synthetic-1','updated_at':'2025-01-02T00:00:00Z',
            'conversation':{'uuid':'chatgpt:synthetic-1','name':'Synthetic','created_at':'2025-01-01T00:00:00Z','updated_at':'2025-01-02T00:00:00Z','model':'gpt-test',
            'chat_messages':[{'sender':'human','text':'test'}]}}

def test_pairing_auth_dedupe_stale_and_validation(tmp_path,monkeypatch):
    store=tmp_path/'graph';token=pairing_token(store)
    assert token==pairing_token(store)
    assert Path(str(store)+'.pair-token').stat().st_mode&0o777==0o600
    seen=[]
    monkeypatch.setattr('pa.connectors.browser_extension.import_capture',lambda raw,store:seen.append(raw) or {'processed':1})
    client=create_app(store).test_client()
    assert client.post('/api/ingest',json=payload()).status_code==401
    headers={'Authorization':'Bearer '+token}
    assert client.post('/api/ingest',json=payload(),headers=headers,environ_overrides={'REMOTE_ADDR':'203.0.113.1'}).status_code==403
    assert client.post('/api/ingest',json=payload(),headers=headers).json['status']=='imported'
    assert client.post('/api/ingest',json=payload(),headers=headers).json['status']=='unchanged'
    old=payload();old['updated_at']='2024-01-01T00:00:00Z'
    assert client.post('/api/ingest',json=old,headers=headers).json['status']=='unchanged'
    assert len(seen)==1
    bad=payload();bad['conversation']['uuid']='claude:other'
    assert client.post('/api/ingest',json=bad,headers=headers).status_code==400
    assert client.post('/api/ingest',json=payload(),headers={**headers,'Origin':'https://evil.example'}).status_code==403

def test_failed_import_can_retry(tmp_path,monkeypatch):
    store=tmp_path/'graph';token=pairing_token(store);client=create_app(store).test_client()
    def fail(*args):raise RuntimeError('private source text')
    monkeypatch.setattr('pa.connectors.browser_extension.import_capture',fail)
    response=client.post('/api/ingest',json=payload(),headers={'Authorization':'Bearer '+token})
    assert response.status_code==503 and b'private source text' not in response.data
    monkeypatch.setattr('pa.connectors.browser_extension.import_capture',lambda *a:{'processed':1})
    assert client.post('/api/ingest',json=payload(),headers={'Authorization':'Bearer '+token}).json['status']=='imported'

def test_non_claude_capture_does_not_acquire_a_claude_release_era(tmp_path):
    from pa.ingest import ingest
    from pa.store import Store
    from test_ingest import TinyEmbedder
    raw=payload()['conversation'];raw['platform']='chatgpt';raw['model']='unknown'
    source=tmp_path/'capture.json';source.write_text(json.dumps([raw]))
    ingest([source],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    with Store(tmp_path/'store',read_only=True) as db:
        c=db.execute('MATCH(c:Conversation) RETURN c.platform AS platform,c.model_era AS era')[0]
        assert c=={'platform':'chatgpt','era':'unknown era'}

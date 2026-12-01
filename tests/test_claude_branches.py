import json
from pa.ingest import normalize, ingest
from pa.store import Store
from test_ingest import TinyEmbedder


def tree():
    def m(id,parent,role,text,second):
        return {'uuid':id,'parent_message_uuid':parent,'sender':role,'text':text,'created_at':f'2025-01-01T00:00:0{second}Z'}
    return {'uuid':'claude-tree','name':'Synthetic Claude edits','created_at':'2025-01-01T00:00:00Z','current_leaf_message_uuid':'a2','chat_messages':[
        m('old',None,'human','Earlier request',1),m('new',None,'human','Revised request',2),
        m('a1','new','assistant','First reply',3),m('a2','new','assistant','Regenerated reply',4)]}


def test_claude_tree_retains_revisions_but_only_active_turn_metrics(tmp_path):
    raw=tree();c=normalize(raw)
    assert c['turns']==1
    path=tmp_path/'export.json';path.write_text(json.dumps([raw]))
    ingest([path],tmp_path/'store',offline=True,embedder=TinyEmbedder())
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision)-[:REVISED_TO]->(t:Turn) RETURN r.text AS old,t.text AS new,t.regenerations AS n')==[{'old':'Earlier request','new':'Revised request','n':1}]
        assert db.execute('MATCH(t:SearchTurn) RETURN count(t) AS n')==[{'n':1}]


def test_claude_export_without_selected_leaf_uses_last_message_path():
    raw=tree();raw.pop('current_leaf_message_uuid')
    assert normalize(raw)['turns']==1
    assert normalize(raw)['prompt']=='Revised request'


def test_claude_export_can_omit_the_root_message():
    raw=tree()
    for m in raw['chat_messages']:
        if m['parent_message_uuid'] is None:m['parent_message_uuid']='omitted-root'
    assert normalize(raw)['prompt']=='Revised request'


def test_legacy_claude_flat_view_only_adds_revision_evidence(tmp_path):
    from pa.branches import fingerprint, active_content
    from pa.enrich import enrich
    from test_ingest import TinyAnalyst
    raw=tree();legacy=normalize(raw,branch_tree=False)
    plain={**raw,'chat_messages':[{k:v for k,v in m.items() if k!='parent_message_uuid'} for m in raw['chat_messages']]}
    path=tmp_path/'export.json';path.write_text(json.dumps([plain]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:
        fp=fingerprint([4,False,{k:v for k,v in active_content(legacy).items() if k not in ('platform','last_activity_at','activity_source')}])
        db.execute('MATCH(c:Conversation) SET c.fingerprint=$fp,c.active_fingerprint=null,c.branch_metadata=null,c.platform=null,c.last_activity_at=null,c.activity_source=null',{'fp':fp})
        before=db.execute('MATCH(t:Turn) RETURN t.id AS id,properties(t) AS props ORDER BY id')
        conversation=db.execute('MATCH(c:Conversation) RETURN properties(c) AS props')[0]['props']
    path.write_text(json.dumps([raw]));ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        after=db.execute('MATCH(t:Turn) RETURN t.id AS id,properties(t) AS props ORDER BY id')
        assert len(after)==len(before)==2
        for a,b in zip(before,after):assert all(b['props'].get(k)==v for k,v in a['props'].items())
        now=db.execute('MATCH(c:Conversation) RETURN properties(c) AS props')[0]['props']
        assert all(now.get(k)==v for k,v in conversation.items())
        assert db.execute('MATCH(r:Revision)-[:REVISED_TO]->(t:Turn) RETURN r.text AS old,t.text AS new')==[{'old':'Earlier request','new':'Revised request'}]
    assert ingest([path],store,offline=True,embedder=TinyEmbedder())['processed']==0


def test_linear_full_export_removes_deleted_sibling(tmp_path):
    raw=tree();path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    raw['chat_messages']=[m for m in raw['chat_messages'] if m['uuid'] not in ('old','a1')]
    path.write_text(json.dumps([raw]));ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':0}]
        assert db.execute('MATCH(t:Turn) RETURN t.regenerations AS n')==[{'n':None}]


def test_changed_legacy_tree_keeps_flattened_turns_on_first_reimport(tmp_path):
    from pa.enrich import enrich
    from test_ingest import TinyAnalyst
    raw=tree();plain={**raw,'chat_messages':[{k:v for k,v in m.items() if k!='parent_message_uuid'} for m in raw['chat_messages']]}
    path=tmp_path/'export.json';path.write_text(json.dumps([plain]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:db.execute('MATCH(c:Conversation) SET c.active_fingerprint=null,c.branch_metadata=null')
    raw['chat_messages'].append({'uuid':'follow','parent_message_uuid':'a2','sender':'human','text':'Add examples.','created_at':'2025-01-01T00:00:05Z'})
    raw['current_leaf_message_uuid']='follow';path.write_text(json.dumps([raw]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(t:Turn) RETURN count(t) AS n')==[{'n':3}]
        assert db.execute('MATCH(t:Turn) WHERE t.followup_kind IS NOT NULL RETURN count(t) AS n')==[{'n':2}]


def test_uuidless_tree_keeps_original_conversation_identity():
    from hashlib import sha256
    raw=tree();raw.pop('uuid')
    expected=sha256(json.dumps(raw,sort_keys=True,default=str).encode()).hexdigest()
    c=normalize(raw)
    assert c['id']==c['_legacy_flat']['id']==expected


def test_invalid_claude_leaf_and_duplicate_message_ids_rejected():
    import pytest
    from pa.connectors.file_importers import ImportError
    raw=tree();raw['current_leaf_message_uuid']='absent'
    with pytest.raises(ImportError):normalize(raw)
    raw=tree();raw['chat_messages'].append(raw['chat_messages'][0])
    with pytest.raises(ImportError):normalize(raw)

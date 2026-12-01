import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import pytest
from pa.connectors.file_importers import chatgpt
from pa.ingest import ingest, normalize
from pa.store import Store
from pa.enrich import enrich
from test_ingest import TinyEmbedder, TinyAnalyst


def exported():
    return chatgpt(json.loads((Path(__file__).parent/'fixtures/importers/chatgpt_branches.json').read_text()))


def write_import(tmp_path, chats):
    path=tmp_path/'export.json';path.write_text(json.dumps(chats))
    return ingest([path],tmp_path/'store',offline=True,embedder=TinyEmbedder())


def verified(db):
    return [db.execute(query) for query in (
        'MATCH(c:Conversation)-[r:ABOUT]->(t:TaskIntent) WHERE t.verified=true RETURN c.id AS id,t.id AS task,r.intent_verified AS verified ORDER BY id',
        'MATCH(c:Conversation) RETURN c.id AS id,c.corrections AS corrections,c.analysis_fingerprint AS fingerprint ORDER BY id',
        'MATCH(t:Turn) RETURN t.id AS id,t.followup_kind AS kind,t.is_correction AS correction,t.label_source AS source ORDER BY id',
        'MATCH(a)-[r:RETRIED_AS|REVISITED_AS]->(b) RETURN a.id AS a,b.id AS b,type(r) AS kind ORDER BY a,b')]


@pytest.mark.parametrize('legacy_offline', [True,False])
def test_branch_backfill_preserves_enriched_legacy_history(tmp_path,legacy_offline,monkeypatch):
    active=exported()
    active.pop('branches_complete',None)
    for m in active['chat_messages']:
        for key in ('revisions','regenerations','source_id'):m.pop(key,None)
    chats=[]
    for i,date in enumerate(('2025-01-01T00:00:00Z','2025-01-01T12:00:00Z','2025-02-01T00:00:00Z')):
        c=deepcopy(active);c['uuid']=f'chatgpt:{i}';c['created_at']=date
        for m in c['chat_messages']:m['created_at']=date
        chats.append(c)
    write_import(tmp_path,chats)
    enrich(tmp_path/'store',embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(tmp_path/'store') as db:
        before=verified(db)
        assert len(before[0])==3 and {r['kind'] for r in before[3]}=={'RETRIED_AS','REVISITED_AS'}
        for c in chats:
            legacy=sha256(json.dumps([4,legacy_offline,normalize(c)],sort_keys=True).encode()).hexdigest()
            db.execute('MATCH(c:Conversation {id:$id}) SET c.fingerprint=$fp,c.active_fingerprint=null',{'id':c['uuid'],'fp':legacy})
    def no_extraction(self,c):raise AssertionError('Branch metadata must not re-extract active text')
    monkeypatch.setattr('pa.ingest.Extractor.__call__',no_extraction)
    branch=exported()
    for c in chats:
        c['branches_complete']=True
        c['chat_messages'][0].update({k:v for k,v in branch['chat_messages'][0].items() if k in ('revisions','regenerations','source_id')})
    write_import(tmp_path,chats)
    with Store(tmp_path/'store') as db:
        assert verified(db)==before
        assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':3}]
    # Later metadata updates also preserve verified history.
    for c in chats:c['chat_messages'][0]['regenerations']=2
    write_import(tmp_path,chats)
    with Store(tmp_path/'store') as db:
        assert verified(db)==before
        assert db.execute('MATCH(t:Turn {position:0}) RETURN DISTINCT t.regenerations AS n')==[{'n':2}]


def test_partial_capture_preserves_branches_when_positions_change(tmp_path):
    raw=exported();write_import(tmp_path,[raw])
    partial=deepcopy(raw);partial.pop('branches_complete',None)
    for m in partial['chat_messages']:
        for key in ('revisions','regenerations'):m.pop(key,None)
    partial['chat_messages'].insert(0,{'sender':'human','source_id':'inserted','text':'A different initial prompt.'})
    write_import(tmp_path,[partial])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision)-[:REVISED_TO]->(t:Turn) RETURN r.text AS old,t.text AS active,t.position AS position,t.regenerations AS regenerations')==[
            {'old':'No, obsoleteword: write everything.','active':'Summarize the release in three bullets.','position':1,'regenerations':1}]
    # Only a full tree snapshot can remove previously imported revisions.
    partial['branches_complete']=True
    write_import(tmp_path,[partial])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':0}]
        assert db.execute('MATCH(t:Turn) WHERE t.regenerations IS NOT NULL RETURN t.regenerations AS n')==[]


def test_undated_revision_stays_unknown_with_conversation_date():
    raw=json.loads((Path(__file__).parent/'fixtures/importers/chatgpt_branches.json').read_text())
    raw['mapping']['old']['message'].pop('create_time')
    old=next(v for v in chatgpt(raw)['chat_messages'][0]['revisions'] if v['off_branch'])
    assert old['created_at'] is None


def test_partial_selected_sibling_does_not_inherit_other_reply_count(tmp_path):
    raw=exported();write_import(tmp_path,[raw])
    raw['chat_messages']=[{'sender':'human','source_id':'old','text':'No, obsoleteword: write everything.'}]
    raw.pop('branches_complete')
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(t:Turn) RETURN t.regenerations AS n')==[{'n':None}]
        assert db.execute('MATCH(t:Turn)-[:REVISED_TO]->(r:Revision) RETURN r.source_id AS id')==[{'id':'new'}]


def test_old_browser_capture_without_source_ids_keeps_active_anchor(tmp_path):
    raw=exported();write_import(tmp_path,[raw]);raw.pop('branches_complete')
    for m in raw['chat_messages']:
        for key in ('source_id','revisions','regenerations'):m.pop(key,None)
    raw['chat_messages'].append({'sender':'human','text':'Another follow-up.'})
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision)-[:REVISED_TO]->(t:Turn) RETURN r.source_id AS id,t.position AS pos,t.regenerations AS n')==[{'id':'old','pos':0,'n':1}]
        assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':1}]


def test_partial_regeneration_update_does_not_delete_versions(tmp_path):
    raw=exported();write_import(tmp_path,[raw]);raw.pop('branches_complete')
    raw['chat_messages'][0].pop('revisions');raw['chat_messages'][0]['regenerations']=2
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision)-[:REVISED_TO]->(t:Turn) RETURN r.source_id AS id,t.regenerations AS n')==[{'id':'old','n':2}]


def test_unchanged_full_import_previews_as_skipped(tmp_path):
    from pa.preview import normalized
    raw=exported();write_import(tmp_path,[raw])
    assert normalized([normalize(raw)],tmp_path/'store')['skipped']==1


def test_first_pr_store_preserves_revision_order_on_partial_capture(tmp_path):
    raw=exported()
    raw['chat_messages'][0]['revisions'].reverse()  # active version predates off-branch one
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:
        db.execute('MATCH(c:Conversation) SET c.branch_metadata=null')
        db.execute('MATCH(t:Turn) SET t.source_id=null')
    raw.pop('branches_complete')
    for m in raw['chat_messages']:
        for key in ('revisions','regenerations'):m.pop(key,None)
    raw['chat_messages'].append({'sender':'human','source_id':'more','text':'More details.'})
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(t:Turn)-[:REVISED_TO]->(r:Revision) RETURN r.source_id AS id')==[{'id':'old'}]


def test_first_pr_mixed_fingerprint_backfill_preserves_analysis(tmp_path):
    raw=exported();write_import(tmp_path,[raw])
    enrich(tmp_path/'store',embedder=TinyEmbedder(),analyst=TinyAnalyst())
    previous=normalize(raw);previous.pop('branches_complete')
    for t in previous['messages']:t.pop('source_id',None)
    with Store(tmp_path/'store') as db:
        before=verified(db)
        db.execute('MATCH(c:Conversation) SET c.active_fingerprint=null,c.branch_metadata=null,c.fingerprint=$fp',{'fp':sha256(json.dumps([4,True,previous],sort_keys=True).encode()).hexdigest()})
    raw['chat_messages'][0]['regenerations']=3
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:assert verified(db)==before


def test_identical_text_branch_switch_updates_provenance_in_place(tmp_path):
    raw=exported()
    raw['chat_messages'][0]['revisions'][0]['text']=raw['chat_messages'][0]['text']
    write_import(tmp_path,[raw])
    raw.pop('branches_complete')
    raw['chat_messages'][0]['source_id']='old'
    for m in raw['chat_messages']:
        for key in ('revisions','regenerations'):m.pop(key,None)
    write_import(tmp_path,[raw])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(t:Turn {position:0})-[:REVISED_TO]->(r:Revision) RETURN t.source_id AS active,r.source_id AS other,t.regenerations AS n')==[{'active':'old','other':'new','n':None}]


def test_idless_repeated_prompt_does_not_steal_revision_history(tmp_path):
    raw=exported()
    prompt=raw['chat_messages'][0]
    prompt['text']='Try again'
    prompt['revisions'][0]['text']='Make it shorter'
    prompt['revisions'][1]['text']='Try again'
    raw['chat_messages'].insert(0,{'sender':'human','source_id':'unrelated','text':'Try again'})
    write_import(tmp_path,[raw])
    partial=deepcopy(raw);partial.pop('branches_complete')
    partial['chat_messages'][1]['text']='Make it shorter'
    for m in partial['chat_messages']:
        for key in ('source_id','revisions','regenerations'):m.pop(key,None)
    write_import(tmp_path,[partial])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision) WHERE r.active_turn_id IS NOT NULL RETURN r.active_turn_id AS id')==[]
        assert db.execute('MATCH(t:Turn) WHERE t.regenerations IS NOT NULL RETURN t.id AS id')==[]
        assert db.execute('MATCH(r:Revision) RETURN count(r) AS n')==[{'n':2}]
    # Even if the newly selected version was never in the export, the old
    # transcript's repeated text cannot identify the unrelated prompt safely.
    partial['chat_messages'][1]['text']='A newly edited prompt'
    write_import(tmp_path,[partial])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(r:Revision) WHERE r.active_turn_id IS NOT NULL RETURN r.active_turn_id AS id')==[]
    partial['chat_messages'][1]['text']='Make it shorter'
    partial['chat_messages'][0]['source_id']='unrelated'
    partial['chat_messages'][1]['source_id']='old'
    partial['chat_messages'][3]['source_id']='followup'
    write_import(tmp_path,[partial])
    with Store(tmp_path/'store') as db:
        assert db.execute('MATCH(t:Turn)-[:REVISED_TO]->(r:Revision) RETURN t.source_id AS active,r.source_id AS other')==[{'active':'old','other':'new'}]

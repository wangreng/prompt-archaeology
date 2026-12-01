import pytest
from pa.ingest import normalize


@pytest.mark.parametrize('text', [
    '\u4e0d\u5bf9\uff0c\u4fdd\u7559\u6807\u9898', '\u4e0d\u662f\uff0c\u6211\u8bf4\u7684\u662f\u5217\u8868', '\u9519\u4e86\uff01', '\u8fd8\u662f\u4e0d\u884c\u3002', '\u8fd8\u662f\u9519\u7684',
    '\u6ca1\u7528\uff0c\u91cd\u8bd5', '\u4f60\u7406\u89e3\u9519\u4e86\uff0c\u6211\u9700\u8981\u8868\u683c', '\u6211\u8bf4\u7684\u662f\u4e0a\u4e00\u7248', '\u91cd\u65b0\u5199\u4e00\u6b21',
    '\u518d\u6765\uff0c\u6309\u539f\u8981\u6c42', '\u522b\u8fd9\u6837\u5199', '\u4e0d\u8981\u8fd9\u6837\uff0c\u6062\u590d\u539f\u7248', '\u53c8\u9519\u4e86',
    '\u600e\u4e48\u8fd8\u662f\u4e0d\u884c\uff1f', '\u7b97\u4e86\uff0c\u4e0d\u505a\u4e86', '\u4f9d\u7136\u62a5\u9519', '\u4ecd\u7136\u65e0\u6cd5\u8fd0\u884c',
    '\u8fd9\u4e2a\u7ed3\u679c\uff0c\u4f60\u7406\u89e3\u9519\u4e86\uff0c\u91cd\u505a', '\u8f93\u51fa\u6709\u8bef\uff1b\u6211\u8bf4\u7684\u662f\u7b2c\u4e8c\u5217',
    'No, keep it', 'not quite', 'Actually use JSON', 'wrong answer', 'try again',
    'please fix this', 'fix it', "that's not right", 'you missed it', 'instead, use CSV', 'incorrect',
])
def test_correction_followups(text):
    raw={'uuid':'test','created_at':'2025-01-01Z','chat_messages':[
        {'sender':'human','text':'Initial task'}, {'sender':'human','text':text}]}
    assert normalize(raw)['messages'][1]['is_correction'] is True
    raw['chat_messages']=raw['chat_messages'][1:]
    assert normalize(raw)['messages'][0]['is_correction'] is False


@pytest.mark.parametrize('text', [
    '\u4e0d\u662f\u5e94\u8be5\u5148\u5b89\u88c5\u5417\uff1f', '\u4e0d\u662f\u8fd9\u6837\u5417?', '\u8bf7\u89e3\u91ca\u4e0d\u662f\u6240\u6709\u9e1f\u90fd\u4f1a\u98de',
    '\u8bf7\u5199\u4ee3\u7801\uff0c\u4e0d\u8981\u4f7f\u7528\u9012\u5f52', '\u4e0d\u8981\u5305\u542b\u59d3\u540d', '\u4e0d\u8981\u8fd9\u6837\u7684\u95ee\u9898\u51fa\u73b0\u5728\u95ee\u5377\u4e2d',
    '\u4e0d\u5bf9\u79f0\u52a0\u5bc6\u662f\u4ec0\u4e48\uff1f', '\u6ca1\u7528\u8fc7\u8fd9\u4e2a\u5e93\uff0c\u4ecb\u7ecd\u4e00\u4e0b', '\u53c8\u5230\u4e86\u5468\u672b',
    '\u4ecd\u7136\u4fdd\u6301\u8fd9\u4e2a\u683c\u5f0f', '\u4f9d\u7136\u559c\u6b22\u84dd\u8272', '\u91cd\u65b0\u6392\u5e8f\u8fd9\u4e9b\u6570\u5b57', '\u518d\u6765\u4e00\u4e2a\u4f8b\u5b50',
    '\u522b\u5fd8\u4e86\u52a0\u6807\u9898', '\u7b97\u4e86\u7b97\u603b\u4ef7\u662f\u591a\u5c11', 'The error says: wrong input',
    'Can you explain this?', 'Add a table',
])
def test_non_correction_followups(text):
    raw={'uuid':'test','created_at':'2025-01-01Z','chat_messages':[
        {'sender':'human','text':'Initial task'}, {'sender':'human','text':text}]}
    assert normalize(raw)['messages'][1]['is_correction'] is False


def test_relabel_adds_only_and_preserves_enrichment(tmp_path):
    from pa.store import Store
    from pa.relabel import relabel
    from pa.query import run_query
    with Store(tmp_path/'graph') as db:
        db.execute('CREATE(i:TaskIntent {id:"intent",verified:true,label:"task"})')
        for cid,corrections in [('a',1),('b',0)]:
            props={'id':cid,'turns':4 if cid=='a' else 1,'corrections':corrections,
                   'patterns':[], 'summary':'Enriched summary','semantic_embedding':[0.1,0.2],
                   'refinements':2 if cid=='a' else 0, 'new_questions':0}
            db.execute('CREATE(c:Conversation) SET c += $props',{'props':props})
            db.execute('MATCH(c:Conversation {id:$id}),(i:TaskIntent) CREATE(c)-[:ABOUT {intent_verified:true}]->(i)',{'id':cid})
        for i,text,kind,flag in [(0,'Initial','initial',False), (1,'Existing semantic correction','correction',True),
                                 (2,'\u4e0d\u5bf9\uff0c\u91cd\u505a','refinement',False),
                                 (3,'\u8fd8\u662f\u4e0d\u884c','refinement',False)]:
            props={'id':f'a:{i}','position':i,'text':text,'followup_kind':kind,'is_correction':flag,'label_source':'cached analyst'}
            db.execute('MATCH(c:Conversation {id:"a"}) CREATE(c)-[:CONTAINS]->(t:Turn) SET t += $props',{'props':props})
        db.execute('MATCH(a:Conversation {id:"a"}),(b:Conversation {id:"b"}) CREATE(a)-[:RETRIED_AS {schema_version:3,intent_verified:true,broke_before:false,gap_minutes:15,turns_delta:-3,corrections_delta:-1,verification_source:"cached pair"}]->(b)')
        assert run_query(db,'retries')==[]
        assert relabel(db)['added_corrections']==2
        assert len(run_query(db,'retries'))==1
        row=db.execute('MATCH(c:Conversation {id:"a"}) RETURN properties(c) AS p')[0]['p']
        assert row['corrections']==3 and row['refinements']==0
        assert row['summary']=='Enriched summary' and row['semantic_embedding']==[0.1,0.2]
        turn=db.execute('MATCH(t:Turn {id:"a:2"}) RETURN properties(t) AS p')[0]['p']
        assert turn['followup_kind']=='correction' and turn['previous_followup_kind']=='refinement'
        assert turn['label_source']=='cached analyst'
        edge=db.execute('MATCH()-[r:RETRIED_AS]->() RETURN properties(r) AS p')[0]['p']
        assert edge['corrections_delta']==-3 and edge['verification_source']=='cached pair'
        before=db.execute('MATCH(n) RETURN properties(n) AS p')
        assert relabel(db)['added_corrections']==0
        assert db.execute('MATCH(n) RETURN properties(n) AS p')==before


def test_migration_does_not_reclassify_english_semantic_labels(tmp_path):
    from pa.store import Store
    from pa.relabel import relabel
    with Store(tmp_path/'graph') as db:
        db.execute('CREATE(c:Conversation {id:"a",corrections:0})-[:CONTAINS]->(:Turn {id:"a:1",position:1,text:"Actually add a table",is_correction:false,followup_kind:"refinement"})')
        assert relabel(db)['added_corrections']==0


@pytest.mark.parametrize('text', ['\u4e0d\u662f\u4f60\u7406\u89e3\u9519\u4e86\u5417\uff1f', '\u4e0d\u662f\u8fd9\u6837\u5417 \uff1f', '\u8fd8\u662f\u9519\u8fc7\u4e86\u622a\u6b62\u65f6\u95f4\uff0c\u600e\u4e48\u529e\uff1f', '\u8fd8\u662f\u9519\u522b\u5b57\u7684\u4f8b\u5b50\u6bd4\u8f83\u597d\u61c2'])
def test_ambiguous_chinese_is_not_friction(text):
    from pa.corrections import is_correction
    assert not is_correction(text)


def test_old_chinese_fingerprints_remain_noop(tmp_path, monkeypatch):
    import json
    from pa.ingest import ingest
    from pa.branches import active_content, fingerprint
    from pa.store import Store
    from test_ingest import TinyEmbedder
    raw={'uuid':'old','created_at':'2025-01-01Z','chat_messages':[{'sender':'human','text':'Task'}, {'sender':'human','text':'\u4e0d\u5bf9\uff0c\u91cd\u505a'}]}
    path=tmp_path/'input.json';path.write_text(json.dumps([raw]))
    store=tmp_path/'graph'
    import pa.ingest as module
    current=module.is_correction
    monkeypatch.setattr(module,'is_correction',lambda t:False)
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    monkeypatch.setattr(module,'is_correction',current)
    class NoEmbedding:
        def embed(self,*a):raise AssertionError('Unchanged source must not embed')
    for legacy in (False,True):
        with Store(store) as db:
            if legacy:db.execute('MATCH(c:Conversation) SET c.active_fingerprint=null')
        assert ingest([path],store,offline=True,embedder=NoEmbedding())['skipped']==1


@pytest.mark.parametrize('corrected,signal', [('a','model-change improvement signal'),('b','no isolated model signal')])
def test_relabel_refreshes_revisit_model_signal(tmp_path,corrected,signal):
    from pa.store import Store
    from pa.relabel import relabel
    with Store(tmp_path/'graph') as db:
        for cid,turns,count,model in [('a',4,0 if corrected=='a' else 1,'old'),('b',2,1,'new')]:
            db.execute('CREATE(c:Conversation) SET c += $p', {'p':{'id':cid,'turns':turns,'corrections':count,'patterns':[], 'model':model}})
        for i in range(2):
            db.execute('MATCH(c:Conversation {id:$cid}) CREATE(c)-[:CONTAINS]->(:Turn {id:$id,position:1,text:$text,is_correction:false})', {'cid':corrected,'id':f'{corrected}:{i}','text':'\u8fd8\u662f\u4e0d\u884c'})
        db.execute('MATCH(a:Conversation {id:"a"}),(b:Conversation {id:"b"}) CREATE(a)-[:REVISITED_AS {model_signal:$signal,prompt_similarity:0.99,turns_delta:-2}]->(b)', {'signal':'no isolated model signal' if corrected=='a' else 'model-change improvement signal'})
        relabel(db)
        assert db.execute('MATCH()-[r:REVISITED_AS]->() RETURN r.model_signal AS signal')==[{'signal':signal}]


def test_profile_counts_offline_flags_without_semantic_kind(tmp_path):
    from test_profile import seed
    from pa.store import Store
    from pa.profile import build_profile
    store=tmp_path/'graph';seed(store)
    with Store(store) as db:
        db.execute('MATCH(t:Turn {id:"0"}) SET t.followup_kind=null,t.is_correction=true')
        assert build_profile(db,'UTC')['followups']['correction']==1


def test_offline_update_keeps_relabel_provenance(tmp_path):
    from pa.store import Store
    from pa.retained_analysis import retain_analysis
    with Store(tmp_path/'graph') as db:
        db.execute('CREATE(c:Conversation {id:"a",analysis_version:2,prompt:"Task",patterns:[]})-[:CONTAINS]->(:Turn {id:"a:0",position:0,text:"Task"})')
        db.execute('MATCH(c:Conversation) CREATE(c)-[:CONTAINS]->(:Turn {id:"a:1",position:1,text:"Correction",is_correction:true,followup_kind:"correction",previous_followup_kind:"refinement",correction_rule:"deterministic-v1",label_source:"cached analyst"})')
        c={'id':'a','prompt':'Task','patterns':[],'messages':[{'text':'Task','is_correction':False},{'text':'Correction','is_correction':True},{'text':'New context','is_correction':False}]}
        retain_analysis(db,c)
        assert c['messages'][1]['previous_followup_kind']=='refinement'
        assert c['messages'][1]['correction_rule']=='deterministic-v1'
        assert c['messages'][1]['label_source']=='cached analyst'


@pytest.mark.parametrize('text', [
    '\u4e0d\u662f\u8fd9\u4e2a\u98ce\u683c\u5c31\u4f1a\u53d8\u6210\u559c\u5267', '\u4e0d\u662f\u6211\u8bf4\uff0c\u8fd9\u786e\u5b9e\u633a\u597d',
    '\u5982\u679c\u6211\u8bf4\u7684\u662f\u7ec6\u8282\u573a\u666f\uff0c\u5c31\u641c\u7d22\u4e00\u4e0b',
    '\u8bc6\u522b\u73af\u5883\u5f88\u96be\u3002\u6211\u8ddf\u5b69\u5b50\u89e3\u91ca\u4e86\u4e00\u5927\u6bb5\u3002\u6211\u8bf4\u7684\u662f\u4f60\u5148\u505a\u5b8c\u7ec3\u4e60\u5c31\u80fd\u7761\u89c9',
    '> [Edit: \u6211\u8bf4\u7684\u662f\u5b98\u65b9\u670d\u52a1\uff0c\u89c1\u4e0b\u6761\u3002]',
])
def test_reported_speech_and_conditional_negation(text):
    from pa.corrections import is_correction
    assert not is_correction(text)


@pytest.mark.parametrize('prefix', ['\u8fd8\u662f','\u53c8','\u4f9d\u7136','\u4ecd\u7136','\u600e\u4e48\u8fd8\u662f'])
def test_asymmetric_topic_is_not_a_failure(prefix):
    from pa.corrections import is_correction
    assert not is_correction(prefix+'\u4e0d\u5bf9\u79f0\u52a0\u5bc6\u8fd9\u4e2a\u4e3b\u9898\uff0c\u518d\u7ed9\u4e00\u4e2a\u4f8b\u5b50')
    assert is_correction(prefix+'\u4e0d\u5bf9\uff0c\u6362\u4e00\u79cd\u505a\u6cd5')


@pytest.mark.parametrize('punctuation', ['\uff01','\u3002','\uff1b','\uff1a','!', '.', ';', ':'])
def test_punctuated_rejection(punctuation):
    from pa.corrections import is_correction
    assert is_correction('\u4e0d\u662f'+punctuation+'\u4fdd\u7559\u539f\u7248')


@pytest.mark.parametrize('space', ['', ' ', '\n'])
def test_correction_after_rhetorical_question(space):
    from pa.corrections import is_correction
    assert is_correction('\u4e0d\u662f\u5e94\u8be5\u5148\u5b89\u88c5\u5417\uff1f'+space+'\u4e0d\u5bf9\uff0c\u4fdd\u7559\u539f\u7248')


@pytest.mark.parametrize('text', [
    '\u4e0d\u662f...\u800c\u662f... \u8fd9\u4e2a\u53e5\u578b\u600e\u4e48\u7528\uff1f',
    '\u4e0d\u662f..\u800c\u662f.. \u8fd9\u4e2a\u53e5\u578b\u600e\u4e48\u7528\uff1f',
    '\u4e0d\u662f\u2026\u2026\u800c\u662f\u2026\u2026 \u8fd9\u4e2a\u53e5\u578b\u600e\u4e48\u7528\uff1f',
    '\u91cd\u65b0\u751f\u6210\u4e00\u904d\u4f1a\u8986\u76d6\u539f\u6587\u4ef6\u5417\uff1f',
    '\u91cd\u65b0\u751f\u6210\u4e00\u904d \u4f1a\u8986\u76d6\u539f\u6587\u4ef6\u5417\uff1f',
    '\u4e0d\u662f\u8bf4\u53ef\u4ee5\u76f4\u63a5\u5bfc\u51fa\u5417\uff1f \u91cd\u65b0\u751f\u6210\u4e00\u904d\u4f1a\u8986\u76d6\u539f\u6587\u4ef6\u5417\uff1f',
])
def test_grammar_and_informational_redo_questions(text):
    from pa.corrections import is_correction
    assert not is_correction(text)


@pytest.mark.parametrize('text,want', [
    ('\u91cd\u65b0\u5199\u4e00\u904d\u8fd9\u4e2a\u51fd\u6570',True), ('\u91cd\u65b0\u68c0\u67e5\u4e00\u4e0b\u8fd9\u6bb5\u4ee3\u7801',True), ('\u91cd\u65b0\u751f\u6210\u4e00\u6b21\u8fd9\u4efd\u62a5\u544a',True),
    ('\u4e0d\u662f...\u8bf7\u7528\u8868\u683c\uff0c\u4e0d\u8981\u7528\u5217\u8868\u3002',True), ('\u4e0d\u662f\u2026\u2026\u8bf7\u7528\u8868\u683c\uff0c\u4e0d\u8981\u7528\u5217\u8868\u3002',True),
    ('\u91cd\u65b0\u5199\u4e00\u904d\u8fd9\u4e2a\u51fd\u6570\u4f1a\u8986\u76d6\u6587\u4ef6\u5417\uff1f',False), ('\u91cd\u65b0\u751f\u6210\u4e00\u6b21\u8fd9\u4efd\u62a5\u544a\u662f\u4ec0\u4e48\u610f\u601d\uff1f',False),
])
def test_targeted_redo_and_ellipsis_pause(text,want):
    from pa.corrections import is_correction
    assert is_correction(text) is want

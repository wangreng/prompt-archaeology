import re
import shlex
import shutil
import sys
from pathlib import Path
from importlib.resources import files
from flask import Flask, abort, jsonify, redirect, render_template, request, url_for
from .store import Store
from .query import NAMES, query_text, run_query
from .profile import profile_view
from .wiki import compiled_profile, read_wiki, conflict_component

from .recall import _ACRONYMS, _display_label as _display_title


def _page_fact_counts(db):
    rows = db.execute('MATCH(p:WikiPage)-[:HAS_FACT]->(f:Fact) RETURN p.slug AS slug, count(f) AS n')
    return {r['slug']: r['n'] for r in rows}


def _is_synthetic_store(db):
    rows = db.execute('MATCH(c:Conversation) RETURN DISTINCT c.label_source AS src LIMIT 5')
    return bool(rows and all(r['src'] == 'authored synthetic fixture' for r in rows))


def create_app(store):
    app=Flask(__name__)
    @app.template_filter('quantity')
    def quantity(value, unit, signed=False):
        if value is None: return 'Unavailable'
        sign='+' if signed and value>=0 else ''
        return f"{sign}{value:g} {unit}{'' if abs(value)==1 else 's'}"

    @app.template_filter('duration')
    def duration(minutes):
        if minutes is None: return 'Unavailable'
        if minutes < 1: return '<1 min'
        if minutes < 60: return f'{int(minutes+0.5)} min'
        unit, divisor=('hour',60) if minutes < 1440 else ('day',1440)
        return quantity(int(minutes/divisor+0.5),unit)

    @app.template_filter('display_title')
    def display_title(value):
        return _display_title(value)

    app.config['TRUSTED_HOSTS']=['localhost','127.0.0.1','[::1]']
    store=Path(store).expanduser().resolve()
    from .datasets import register as register_datasets, selected_dataset, dataset_url
    register_datasets(app,store)
    from .connectors.browser_extension import register
    register(app,store)
    from .ontology_routes import register as register_ontology
    register_ontology(app,store)

    @app.after_request
    def privacy_headers(response):
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
        return response

    def _mcp_command_for(name, path):
        root = Path(__file__).resolve().parents[1]
        resolved_store = Path(path).expanduser().resolve()
        if (root / 'pyproject.toml').exists() and shutil.which('uv'):
            return f'uv run --directory {shlex.quote(str(root))} pa mcp --store {shlex.quote(str(resolved_store))}'
        return f'{shlex.quote(sys.executable)} -m pa.cli mcp --store {shlex.quote(str(resolved_store))}'

    @app.get('/')
    def index():
        topic_id=request.args.get('topic','').strip()
        ds_name, ds_path = selected_dataset()
        with Store(ds_path,read_only=True) as db:
            from .bench import cards
            bench_tasks=cards(db)
            selected_topic=None
            if topic_id:
                rows=db.execute('MATCH(t:Topic {id:$id}) RETURN t.id AS id,t.label AS label',{'id':topic_id})
                if not rows: abort(404)
                selected_topic=rows[0]
            tasks=db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id,t.label AS label,count(c) AS count,min(c.created_at) AS first,max(c.created_at) AS last ORDER BY count DESC,label')
            retries=run_query(db,'retries')
            revisits=run_query(db,'revisits')
            # Prefer real reduction after a difficult chat; controls stay visible.
            retries.sort(key=lambda p:(p['turns_delta']>=0 or p['corrections_delta']>0,p['turns_delta'],p['corrections_delta'],p['earlier']))
            ranked={p['task_id']:i for i,p in reversed(list(enumerate(retries)))}
            tasks.sort(key=lambda t:(ranked.get(t['id'],len(retries)), -t['count'],t['label']))
            recurring=[t for t in tasks if t['count']>1];unmatched=[t for t in tasks if t['count']==1]
            default=recurring or unmatched
            selected=request.args.get('task',default[0]['id'] if default else '')
            task=next((t for t in tasks if t['id']==selected),None)
            if selected and not task: abort(404)
            conversations=db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent {id:$task}) RETURN c.id AS id,c.prompt AS prompt,c.created_at AS created_at,c.model AS model,c.model_era AS model_era,c.turns AS turns,c.corrections AS corrections,c.patterns AS patterns,c.label_source AS label_source ORDER BY c.created_at,c.id',{'task':selected}) if task else []
            selected_retries=[p for p in retries if p['task_id']==selected]
            primary=selected_retries[0] if selected_retries else None
            if request.args.get('from'):
                primary=next((p for p in selected_retries if p['earlier_id']==request.args['from']),None)
                if primary is None: abort(404)
            selected_revisits=[p for p in revisits if p['task_id']==selected]
            secondary=selected_revisits[0] if selected_revisits else None
            by_id={c['id']:c for c in conversations}
            counts={name:db.execute(f'MATCH()-[r:{name}]->() WHERE r.intent_verified=true AND r.schema_version=3 RETURN count(r) AS n')[0]['n'] for name in ('RETRIED_AS','REVISITED_AS')}
            total=db.execute('MATCH(c:Conversation) RETURN count(c) AS n')[0]['n']
            stale=db.execute('MATCH()-[r:EVOLVED_FROM]->() RETURN count(r) AS n')[0]['n']
        return render_template('index.html',tasks=tasks,task=task,recurring=recurring,unmatched=unmatched,
            conversations=conversations,by_id=by_id,primary=primary,secondary=secondary,retries=selected_retries,
            selected_topic=selected_topic,bench_count=len(bench_tasks),counts=counts,stale=stale,total=total,
            start_retry=retries[0] if retries else None,start_revisit=revisits[0] if revisits else None,
            synthetic=bool(conversations and all(c['label_source']=='authored synthetic fixture' for c in conversations)),
            mcp_command=_mcp_command_for(ds_name, ds_path),
            queries={name:query_text(name) for name in NAMES})

    @app.get('/profile')
    def profile_redirect():
        return redirect(url_for('wiki',page='profile'),code=302)

    @app.get('/bench')
    def bench():
        with Store(selected_dataset()[1],read_only=True) as db:
            from .bench import cards
            bench_tasks=cards(db)
            synthetic=_is_synthetic_store(db) or any(b.get('repo','').startswith('synthetic:') for b in bench_tasks)
            has_lineage=bool(db.execute('MATCH(f:Fact) RETURN f.id AS id LIMIT 1'))
        runnable=sum(1 for b in bench_tasks if b['availability']=='runnable')
        review_only=len(bench_tasks)-runnable
        return render_template('bench.html',bench_tasks=bench_tasks,bench_store=__import__("shlex").quote(str(selected_dataset()[1])),
            runnable_count=runnable,review_only_count=review_only,synthetic=synthetic,has_lineage=has_lineage)

    @app.get('/api/wiki')
    @app.get('/wiki')
    def wiki():
        page=request.args.get('page','profile');q=request.args.get('q','').strip()
        if len(q)>500:abort(400)
        with Store(selected_dataset()[1],read_only=True) as db:
            data=read_wiki(db,page,q)
            if data['pages'] and page not in {p['slug'] for p in data['pages']}:abort(404)
            if request.path.startswith('/api/'):return jsonify(data)
            profile=profile_view(compiled_profile(db)) if page=='profile' and not q else None
            page_counts=_page_fact_counts(db)
            synthetic=_is_synthetic_store(db)
        # Pair conflicting facts visually; each observation is rendered once.
        groups=[];used=set()
        for fact in data['facts']:
            if fact['id'] in used:continue
            ids={fact['id']}
            if fact['status']=='conflict':
                ids=conflict_component(ids,data['links'])
            group=[f for f in data['facts'] if f['id'] in ids and f['id'] not in used]
            used.update(f['id'] for f in group);groups.append(group)
        return render_template('wiki.html',wiki=data,groups=groups,selected=page,q=q,
            profile=profile,page_counts=page_counts,synthetic=synthetic)

    @app.get('/conversation/<path:cid>')
    def conversation(cid):
        matched=request.args.get('turn')
        fact=request.args.get('fact')
        ref=request.args.get('ref','')
        if fact:
            import json
            with Store(selected_dataset()[1],read_only=True) as db:
                saved=db.execute('MATCH(:Fact {id:$fact})-[:EVIDENCE_VERSION]->(e:WikiEvidence {cid:$cid}) RETURN e.payload AS payload',{'fact':fact,'cid':cid})
            if not saved:abort(404)
            evidence=json.loads(saved[0]['payload'])
            return render_template('conversation.html',conversation=evidence['conversation'],turns=evidence['turns'],
                matched=None,tasks=[],snapshot=True,back_url=url_for('wiki'),back_label='← Self-wiki',active_nav='wiki')
        if ref=='bench':
            back_url,back_label,active_nav=url_for('bench'),'← Personal bench','bench'
        elif ref=='wiki':
            back_url,back_label,active_nav=url_for('wiki'),'← Self-wiki','wiki'
        elif matched:
            back_url,back_label,active_nav='/#archive-search','← Topic recall','fieldbook'
        else:
            back_url,back_label,active_nav='/','← Fieldbook','fieldbook'
        with Store(selected_dataset()[1],read_only=True) as db:
            rows=db.execute('MATCH(c {id:$id}) WHERE c:Conversation OR c:Session RETURN coalesce(c.title,c.prompt) AS title,c.created_at AS created_at',{'id':cid})
            if not rows: abort(404)
            turns=db.execute('MATCH(c {id:$id})-[:CONTAINS]->(t:Turn) WHERE coalesce(t.role,"user")="user" RETURN t.id AS id,t.text AS text,t.position AS position ORDER BY position,t.id',{'id':cid})
            revisions=db.execute('MATCH(c:Conversation {id:$id})-[:CONTAINS]->(r:Revision) RETURN r.active_turn_id AS active_turn_id,r.text AS text,r.created_at AS created_at,r.source_id AS source_id',{'id':cid})
            from .ingest import parse_date
            revisions.sort(key=lambda r:(r['created_at'] is not None,parse_date(r['created_at']) if r['created_at'] else None,r['source_id']))
            by_turn={}
            for revision in revisions:by_turn.setdefault(revision['active_turn_id'],[]).append(revision)
            for turn in turns:turn['revisions']=by_turn.get(turn['id'],[])
            if matched and not any(t['id']==matched for t in turns): abort(404)
            tasks=db.execute('MATCH(c {id:$id})-[:ABOUT]->(t:TaskIntent) RETURN DISTINCT t.id AS id,t.label AS label',{'id':cid})
        return render_template('conversation.html',conversation=rows[0],turns=turns,matched=matched,tasks=tasks,
            back_url=dataset_url(back_url),back_label=back_label,active_nav=active_nav)

    @app.get('/api/graph')
    def graph():
        task=request.args.get('task','')
        topic=request.args.get('topic','')
        if task and topic: abort(400)
        with Store(selected_dataset()[1],read_only=True) as db:
            if task and not db.execute('MATCH(t:TaskIntent {id:$id}) RETURN t.id AS id',{'id':task}): abort(404)
            if topic:
                if not db.execute('MATCH(t:Topic {id:$id}) RETURN t.id AS id',{'id':topic}): abort(404)
                # Read pre-ontology profiles without rewriting their legacy topic links.
                ids=db.execute('MATCH(c:Conversation) WHERE EXISTS { MATCH(c)-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(:Topic {id:$topic}) } OR EXISTS { MATCH(c)-[:ABOUT]->(:Topic {id:$topic}) } OR ($topic="topic-unclustered" AND NOT EXISTS { MATCH(c)-[:ABOUT]->(:TaskIntent) }) RETURN c.id AS id ORDER BY c.created_at DESC,c.id LIMIT 200',{'topic':topic})
            else:
                ids = db.execute('MATCH(c:Conversation) WHERE $task="" OR EXISTS { MATCH(c)-[:ABOUT]->(:TaskIntent {id:$task}) } RETURN c.id AS id ORDER BY c.created_at DESC,c.id' + ('' if task else ' LIMIT 200'), {'task':task})
            cypher=files('pa').joinpath('queries','graph.cypher').read_text()
            rows=db.execute(cypher,{'ids':[r['id'] for r in ids]})
        return jsonify({'rows':rows,'cypher':cypher,'limit':None if task else 200})

    @app.post('/api/search')
    def search_api():
        from .search import search
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or not isinstance(payload.get('q'),str):
            return jsonify({'error':'Provide query text as JSON.'}),400
        text = payload['q'].strip()
        if len(text)>500: return jsonify({'error':'Use at most 500 characters.'}),400
        with Store(selected_dataset()[1],read_only=True) as db:
            try:
                rows=search(db,text)
            except ValueError as error:
                return jsonify({'error':str(error)}),400
        return jsonify({'rows':rows})

    @app.post('/api/recall')
    def recall_api():
        from .recall import DEFAULT_TOKEN_BUDGET, MAX_PROMPT_CHARS, MAX_TOKEN_BUDGET, MIN_TOKEN_BUDGET, recall_topic
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or not isinstance(payload.get('q'),str):
            return jsonify({'error':'Provide prompt text as JSON.'}),400
        text=payload['q'].strip()
        if not text:
            return jsonify({'error':'Provide a prompt to recall.'}),400
        if len(text)>MAX_PROMPT_CHARS:
            return jsonify({'error':f'Use at most {MAX_PROMPT_CHARS} characters.'}),400
        max_topics=payload.get('max_topics',2)
        max_conversations=payload.get('max_conversations',6)
        max_tokens=payload.get('max_tokens',DEFAULT_TOKEN_BUDGET)
        if not isinstance(max_topics,int) or isinstance(max_topics,bool) or not 1<=max_topics<=5:
            return jsonify({'error':'max_topics must be between 1 and 5.'}),400
        if not isinstance(max_conversations,int) or isinstance(max_conversations,bool) or not 1<=max_conversations<=20:
            return jsonify({'error':'max_conversations must be between 1 and 20.'}),400
        if not isinstance(max_tokens,int) or isinstance(max_tokens,bool) or not MIN_TOKEN_BUDGET<=max_tokens<=MAX_TOKEN_BUDGET:
            return jsonify({'error':f'max_tokens must be between {MIN_TOKEN_BUDGET} and {MAX_TOKEN_BUDGET}.'}),400
        ds_name, ds_path = selected_dataset()
        with Store(ds_path,read_only=True) as db:
            try:
                data=recall_topic(db,text,max_topics=max_topics,max_conversations=max_conversations,max_tokens=max_tokens)
            except ValueError as error:
                return jsonify({'error':str(error)}),400
        for t in data['topics']:
            t['wiki_url']=dataset_url(url_for('wiki',page=t['wiki_page'])) if t.get('wiki_page') else None
            t['graph_url']=dataset_url(url_for('index',topic=t['id'])) + '#relationship-graph' if not t.get('unclustered') else None
        conv_urls={}
        for c in data['conversations']:
            if c.get('matched_turn_id'):
                c['url']=dataset_url(url_for('conversation',cid=c['id'],turn=c['matched_turn_id'])) + '#matched-turn'
            else:
                c['url']=dataset_url(url_for('conversation',cid=c['id']))
            conv_urls[c['id']]=c['url']
        for corr in data['corrections']:
            corr['url']=dataset_url(url_for('conversation',cid=corr['conversation_id'],turn=corr['turn_id'])) + '#matched-turn'
        brief = data.get('brief') or {}
        handles = brief.get('handles') or {}
        for ch in handles.get('conversations') or []:
            ch['url'] = conv_urls.get(ch['id']) or dataset_url(url_for('conversation',cid=ch['id']))
        for lt in handles.get('neighbor_topics') or []:
            lt['graph_url'] = dataset_url(url_for('index',topic=lt['id'])) + '#relationship-graph'
        data['mcp_command']=_mcp_command_for(ds_name, ds_path)
        if data.get('match_status') == 'unavailable':
            data['error'] = (data.get('brief') or {}).get('message') or 'Topic recall search is unavailable.'
            return jsonify(data), 503
        return jsonify(data)

    @app.get('/api/query/<name>')
    def query(name):
        if name not in NAMES: abort(404)
        with Store(selected_dataset()[1],read_only=True) as db:
            rows=run_query(db,name,request.args.get('task',''))
        return jsonify({'name':name,'rows':rows})
    return app

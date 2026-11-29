from pathlib import Path
from importlib.resources import files
from flask import redirect, Flask, abort, jsonify, render_template, request
from .store import Store
from .query import NAMES, query_text, run_query
from .profile import profile_view
from .wiki import compiled_profile, read_wiki, conflict_component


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

    app.config['TRUSTED_HOSTS']=['localhost','127.0.0.1','[::1]']
    store=Path(store).expanduser().resolve()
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

    @app.get('/profile')
    def profile_page():
        return redirect('/#your-profile')

    @app.get('/bench')
    def bench_page():
        return redirect('/#bench-title')

    @app.get('/')
    def index():
        with Store(store,read_only=True) as db:
            from .bench import cards
            bench_tasks=cards(db)
            profile=profile_view(compiled_profile(db))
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
            bench_store=__import__("shlex").quote(str(store)),bench_tasks=bench_tasks,profile=profile,counts=counts,stale=stale,total=total,
            start_retry=retries[0] if retries else None,start_revisit=revisits[0] if revisits else None,
            synthetic=bool(conversations and all(c['label_source']=='authored synthetic fixture' for c in conversations)),
            queries={name:query_text(name) for name in NAMES})

    @app.get('/api/wiki')
    @app.get('/wiki')
    def wiki():
        page=request.args.get('page','profile');q=request.args.get('q','').strip()
        if len(q)>500:abort(400)
        with Store(store,read_only=True) as db:
            data=read_wiki(db,page,q)
        if data['pages'] and page not in {p['slug'] for p in data['pages']}:abort(404)
        if request.path.startswith('/api/'):return jsonify(data)
        # Pair conflicting facts visually; each observation is rendered once.
        groups=[];used=set()
        for fact in data['facts']:
            if fact['id'] in used:continue
            ids={fact['id']}
            if fact['status']=='conflict':
                ids=conflict_component(ids,data['links'])
            group=[f for f in data['facts'] if f['id'] in ids and f['id'] not in used]
            used.update(f['id'] for f in group);groups.append(group)
        return render_template('wiki.html',wiki=data,groups=groups,selected=page,q=q)

    @app.get('/conversation/<path:cid>')
    def conversation(cid):
        matched=request.args.get('turn')
        fact=request.args.get('fact')
        if fact:
            import json
            with Store(store,read_only=True) as db:
                saved=db.execute('MATCH(:Fact {id:$fact})-[:EVIDENCE_VERSION]->(e:WikiEvidence {cid:$cid}) RETURN e.payload AS payload',{'fact':fact,'cid':cid})
            if not saved:abort(404)
            evidence=json.loads(saved[0]['payload'])
            return render_template('conversation.html',conversation=evidence['conversation'],turns=evidence['turns'],matched=None,tasks=[],snapshot=True)
        with Store(store,read_only=True) as db:
            rows=db.execute('MATCH(c {id:$id}) WHERE c:Conversation OR c:Session RETURN coalesce(c.title,c.prompt) AS title,c.created_at AS created_at',{'id':cid})
            if not rows: abort(404)
            turns=db.execute('MATCH(c {id:$id})-[:CONTAINS]->(t:Turn) WHERE coalesce(t.role,"user")="user" RETURN t.id AS id,t.text AS text,t.position AS position ORDER BY position,t.id',{'id':cid})
            if matched and not any(t['id']==matched for t in turns): abort(404)
            tasks=db.execute('MATCH(c {id:$id})-[:ABOUT]->(t:TaskIntent) RETURN DISTINCT t.id AS id,t.label AS label',{'id':cid})
        return render_template('conversation.html',conversation=rows[0],turns=turns,matched=matched,tasks=tasks)

    @app.get('/api/graph')
    def graph():
        task=request.args.get('task','')
        topic=request.args.get('topic','')
        if task and topic: abort(400)
        with Store(store,read_only=True) as db:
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
        with Store(store,read_only=True) as db:
            try:
                rows=search(db,text)
            except ValueError as error:
                return jsonify({'error':str(error)}),400
        return jsonify({'rows':rows})

    @app.get('/api/query/<name>')
    def query(name):
        if name not in NAMES: abort(404)
        with Store(store,read_only=True) as db:
            rows=run_query(db,name,request.args.get('task',''))
        return jsonify({'name':name,'rows':rows})
    return app

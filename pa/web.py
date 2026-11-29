from pathlib import Path
from importlib.resources import files
from flask import Flask, abort, jsonify, render_template, request
from .store import Store
from .query import NAMES, query_text, run_query
from .ingest import classify_pair, cosine, parse_date


def create_app(store):
    app = Flask(__name__)
    app.config['TRUSTED_HOSTS'] = ['localhost', '127.0.0.1', '[::1]']
    store = Path(store).expanduser().resolve()

    @app.after_request
    def privacy_headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
        return response

    @app.get('/')
    def index():
        with Store(store, read_only=True) as db:
            tasks = db.execute('MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id,t.label AS label,coalesce(t.verified,false) AS verified,count(c) AS count,min(c.created_at) AS first,max(c.created_at) AS last ORDER BY count DESC,label')
            all_conversations = db.execute('MATCH (c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN t.id AS task,c.id AS id,c.prompt AS prompt,c.summary AS summary,c.created_at AS created_at,c.last_activity_at AS last_activity_at,c.model AS model,c.turns AS turns,c.corrections AS corrections,c.patterns AS patterns,coalesce(c.semantic_embedding,c.embedding) AS embedding,c.model_era AS model_era,c.label_source AS label_source ORDER BY c.created_at,c.id')
            groups={t['id']:[] for t in tasks}
            for c in all_conversations:
                groups[c['task']].append(c)
            def chain_verdict(chain):
                if len(chain)<2: return 'inconclusive'
                if classify_pair(chain[-2],chain[-1],cosine(chain[-2]['embedding'],chain[-1]['embedding']))=='restarted chat':
                    return 'restarted chat'
                return classify_pair(chain[0],chain[-1],cosine(chain[0]['embedding'],chain[-1]['embedding']))
            def strength(t):
                chain=groups[t['id']]
                a,b=chain[0],chain[-1]
                v=chain_verdict(chain) if t['verified'] else 'inconclusive'
                meaningful=v.startswith(('model got better','you got better'))
                return (meaningful,v=='restarted chat',abs(b['corrections']-a['corrections']),abs(b['turns']-a['turns']),len(chain))
            tasks.sort(key=strength,reverse=True)
            recurring=[t for t in tasks if t['count']>1]
            unmatched=[t for t in tasks if t['count']==1]
            default=(recurring or unmatched)
            selected = request.args.get('task', default[0]['id'] if default else '')
            task = next((t for t in tasks if t['id']==selected),None)
            if selected and not task:
                abort(404)
            conversations = groups[selected] if task else []
            split = run_query(db,'attribution')
            stale=db.execute('MATCH()-[e:EVOLVED_FROM]->() WHERE coalesce(e.intent_verified,false)=true AND coalesce(e.verdict_version,0)<>2 RETURN count(e) AS n')[0]['n']
        old,new = (conversations[0],conversations[-1]) if conversations else (None,None)
        verdict, explanation, days = 'inconclusive','At least two conversations are needed for a comparison.',0
        if len(conversations)>=2:
            days=(parse_date(new['created_at'])-parse_date(old['created_at'])).days
        if len(conversations)>=2 and not task['verified']:
            explanation='This task grouping needs LLM intent verification before attribution.'
        if len(conversations)>=2 and task['verified']:
            score=cosine(old['embedding'],new['embedding'])
            verdict=chain_verdict(conversations)
            days=(parse_date(new['created_at'])-parse_date(old['created_at'])).days
            inferred='unknown' in (old['model'],new['model']) and all(c.get('model_era') for c in (old,new))
            if verdict=='restarted chat':
                explanation="The latest chat re-asks the same intent within 24 hours of the previous chat's last activity after at least 8 turns or 3 corrections. This restart overrides endpoint improvement; creation time is used when activity timestamps are unavailable."
            elif 'unknown' in (old['model'],new['model']) and not inferred:
                explanation='Model metadata is missing in this export. Changes in prompts and effort are visible; their cause is not established.'
            elif verdict.startswith('model got better'):
                lead='Dates fall in different inferred release eras' if inferred else 'Model changed'
                explanation=f'{lead}, prompt similarity is {score:.0%}, user turns fell and corrections did not rise.'
            elif verdict.startswith('you got better'):
                lead='Dates fall in the same inferred release era' if inferred else 'Model stayed the same'
                explanation=lead+', the initial prompt structure changed, and detected corrections fell.'
            else:
                explanation='The pair does not isolate a model change or a prompting change with lower friction. Both may have changed, or the evidence is too weak.'
            if inferred:
                explanation+=' Calendar eras are inferred from public releases; the actual model choices are unknown.'
        return render_template('index.html',tasks=tasks,task=task,conversations=conversations,old=old,new=new,
            verdict=verdict,explanation=explanation,days=days,split=split,total=sum(t['count'] for t in tasks),
            queries={name:query_text(name) for name in NAMES},recurring=recurring,unmatched=unmatched,stale=stale)

    @app.get('/api/graph')
    def graph():
        task=request.args.get('task','')
        with Store(store,read_only=True) as db:
            if not db.execute('MATCH(t:TaskIntent {id:$id}) RETURN t.id AS id',{'id':task}):
                abort(404)
            cypher=files('pa').joinpath('queries','graph.cypher').read_text()
            rows=db.execute(cypher,{'task':task})
        return jsonify({'rows':rows,'cypher':cypher})

    @app.get('/api/query/<name>')
    def query(name):
        if name not in NAMES:
            abort(404)
        with Store(store,read_only=True) as db:
            rows=run_query(db,name,request.args.get('task',''))
        return jsonify({'name':name,'rows':rows})

    return app

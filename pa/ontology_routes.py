"""Allowlisted dataset routes for ontology exploration; no graph writes."""
from pathlib import Path
import json
from urllib.parse import urlencode, quote
from flask import abort, jsonify, render_template, request, url_for
from .store import Store
from .ontology_view import build_ontology
from .profile import profile_view
from .wiki import compiled_profile, read_wiki, conflict_component


def register(app,store):
    configured=Path(store).expanduser().resolve()
    demo=Path(__file__).resolve().parents[1]/'demo/store'
    datasets={'store':configured,'demo':demo}
    def selected():
        name=request.args.get('dataset','store')
        if name not in datasets:abort(400)
        path=datasets[name]
        if not (path/'manifest.json').exists():abort(404)
        return name,path

    @app.get('/lineage')
    def lineage():
        name,path=selected()
        return render_template('lineage.html',dataset=name,is_demo=path.resolve()==demo.resolve())

    @app.get('/api/lineage')
    def lineage_api():
        from .lineage import build_lineage
        name,path=selected()
        with Store(path,read_only=True) as db:
            data=build_lineage(db)
        return jsonify(dict(data,dataset=name))

    @app.get('/ontology')
    @app.get('/ontology/graph')
    def ontology():
        name,_=selected()
        return render_template('ontology.html',dataset=name,graph=request.path.endswith('/graph'),focus=request.args.get('id',''))

    @app.get('/api/ontology')
    def ontology_api():
        name,path=selected();level=request.args.get('level','domains');identifier=request.args.get('id','');q=request.args.get('q','')
        if len(q)>200 or len(identifier)>1000:abort(400)
        try:
            offset=int(request.args.get('offset','0'))
            if offset<0:raise ValueError()
        except ValueError:abort(400)
        with Store(path,read_only=True) as db:
            model=build_ontology(db)
            try:data=model.view(level,identifier,q,offset)
            except KeyError:abort(404)
            except ValueError:abort(400)
            versions={(r['fact'],r['cid']) for r in db.execute('MATCH(f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN f.id AS fact,e.cid AS cid')}
            wiki_pages={r['slug'] for r in db.execute('MATCH(p:WikiPage) RETURN p.slug AS slug')}
        for n in data['nodes']:
            if n.get('leaf'):
                cid=n['source_id'] if n['kind']!='Fact' else next(iter(n.get('evidence_ids',[])),None)
                n['conversation_url']=url_for('ontology_conversation',cid=cid,dataset=name,**({'fact':n['source_id']} if n['kind']=='Fact' and (n['source_id'],cid) in versions else {})) if cid else None
                n['graph_url']='/ontology/graph?'+urlencode({'dataset':name,'id':n['id']})
                # M15 hook: only link to an existing wiki route/page for this dataset.
                page=n.get('page')
                if not page:
                    topic=next((c['id'] for c in n.get('trail',[]) if c['level']=='types'),None)
                    page='topic-'+topic if topic else None
                n['wiki_url']=None
                if page in wiki_pages:
                    n['wiki_url']=url_for('wiki',page=page) if path==configured else url_for('ontology_wiki',page=page,dataset=name)
                    if n['kind']=='Fact':n['wiki_url']+='#fact-'+quote(n['source_id'],safe='')
                n['lineage_url']=url_for('lineage',fact=n['source_id'],dataset=name) if n['kind']=='Fact' else None
        data['dataset']=name;data['grouping']='Deterministic topic centroids; labels from representative topics.'
        return jsonify(data)

    @app.get('/ontology/wiki')
    def ontology_wiki():
        name,path=selected()
        page=request.args.get('page','profile');q=request.args.get('q','').strip()
        if len(q)>500:abort(400)
        with Store(path,read_only=True) as db:
            data=read_wiki(db,page,q)
            if data['pages'] and page not in {p['slug'] for p in data['pages']}:abort(404)
            profile=profile_view(compiled_profile(db)) if page=='profile' and not q else None
            counts={r['slug']:r['n'] for r in db.execute('MATCH(p:WikiPage)-[:HAS_FACT]->(f:Fact) RETURN p.slug AS slug, count(f) AS n')}
            src_rows=db.execute('MATCH(c:Conversation) RETURN DISTINCT c.label_source AS src LIMIT 5')
            synthetic=bool(src_rows and all(r['src']=='authored synthetic fixture' for r in src_rows))
        groups=[];used=set()
        for fact in data['facts']:
            if fact['id'] in used:continue
            ids=conflict_component({fact['id']},data['links']) if fact['status']=='conflict' else {fact['id']}
            group=[f for f in data['facts'] if f['id'] in ids and f['id'] not in used]
            used.update(f['id'] for f in group);groups.append(group)
        return render_template('wiki.html',wiki=data,groups=groups,selected=page,q=q,
            profile=profile,page_counts=counts,synthetic=synthetic,
            wiki_endpoint='ontology_wiki',conversation_endpoint='ontology_conversation',
            wiki_dataset=name,wiki_back=url_for('ontology',dataset=name))

    @app.get('/ontology/conversation/<path:cid>')
    def ontology_conversation(cid):
        name,path=selected()
        ref=request.args.get('ref','')
        if ref=='lineage':
            back_url,back_label,active_nav=url_for('lineage',dataset=name),'← Lineage','lineage'
        elif ref=='wiki':
            back_url,back_label,active_nav=url_for('ontology_wiki',dataset=name),'← Self-wiki','wiki'
        else:
            back_url,back_label,active_nav=url_for('ontology',dataset=name),'← Ontology map','ontology'
        with Store(path,read_only=True) as db:
            fact=request.args.get('fact')
            if fact:
                saved=db.execute('MATCH(:Fact {id:$fact})-[:EVIDENCE_VERSION]->(e:WikiEvidence {cid:$cid}) RETURN e.payload AS payload',{'fact':fact,'cid':cid})
                if not saved:abort(404)
                evidence=json.loads(saved[0]['payload'])
                return render_template('ontology_conversation.html',conversation=evidence['conversation'],turns=evidence['turns'],
                    dataset=name,snapshot=True,back_url=back_url,back_label=back_label,active_nav=active_nav)
            rows=db.execute('MATCH(c {id:$id}) WHERE c:Conversation OR c:Session RETURN c.title AS title,c.created_at AS created_at',{'id':cid})
            if not rows:abort(404)
            turns=db.execute('MATCH(c {id:$id})-[:CONTAINS|HAS_TURN]->(t:Turn) WHERE coalesce(t.role,"user")="user" RETURN DISTINCT t.id AS id,t.text AS text,coalesce(t.position,t.byte_offset) AS position ORDER BY position,id',{'id':cid})
        return render_template('ontology_conversation.html',conversation=rows[0],turns=turns,
            dataset=name,back_url=back_url,back_label=back_label,active_nav=active_nav)

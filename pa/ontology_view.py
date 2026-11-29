"""Read-only, deterministic semantic hierarchy over retained graph evidence."""
from collections import Counter, defaultdict
from hashlib import sha256
import math
import numpy as np

LIMIT = 24


def vector(value):
    try:
        x=np.asarray(value,dtype=float)
        if x.ndim!=1 or not len(x) or not np.isfinite(x).all() or np.linalg.norm(x)<1e-10:return None
        return x/np.linalg.norm(x)
    except (ValueError,TypeError):return None


def centroid(values):
    vectors=[x for value in values if (x:=vector(value)) is not None]
    if not vectors:return None
    sizes=Counter(len(x) for x in vectors)
    size=min(sizes,key=lambda n:(-sizes[n],n))
    mean=np.mean([x for x in vectors if len(x)==size],axis=0)
    return vector(mean)


def domain_groups(topics):
    """Stable spherical grouping of topic centroids; absent vectors stay explicit."""
    topics=sorted(topics,key=lambda t:t['id'])
    valid=[(t,vector(t.get('vector'))) for t in topics]
    sizes=Counter(len(v) for _,v in valid if v is not None)
    dimension=min(sizes,key=lambda n:(-sizes[n],n)) if sizes else None
    usable=[(t,v) for t,v in valid if v is not None and len(v)==dimension]
    missing=[t['id'] for t,v in valid if v is None or len(v)!=dimension]
    groups=[]
    if usable:
        x=np.array([v for _,v in usable]); centers=[x[0]]
        for _ in range(min(4,math.ceil(math.sqrt(len(x))))-1):
            distance=1-(x @ np.array(centers).T).max(axis=1)
            if distance.max()<1e-8:break
            centers.append(x[int(distance.argmax())])
        centers=np.array(centers)
        for _ in range(40):
            assignment=(x @ centers.T).argmax(axis=1);updated=centers.copy()
            for j in range(len(centers)):
                if np.any(assignment==j):
                    mean=vector(x[assignment==j].mean(axis=0))
                    if mean is not None:updated[j]=mean
            if np.allclose(centers,updated,atol=1e-8):break
            centers=updated
        assignment=(x @ centers.T).argmax(axis=1)
        for j in sorted(set(assignment)):
            indices=np.where(assignment==j)[0]
            anchor=int(indices[(x[indices] @ centers[j]).argmax()])
            members=sorted(usable[int(i)][0]['id'] for i in indices)
            groups.append({'id':'domain-'+sha256('\0'.join(members).encode()).hexdigest()[:16],'label':usable[anchor][0]['label'],'topics':members})
    if missing:groups.append({'id':'domain-unclustered','label':'Unclustered','topics':missing})
    return sorted(groups,key=lambda g:g['id'])


def token(*parts):return sha256('\0'.join(parts).encode()).hexdigest()[:24]


def node(identifier,label,kind,sources=(),**extra):
    evidence=set(sources)
    return {'id':identifier,'label':label or 'Untitled','kind':kind,'count':len(evidence),'_sources':evidence,**extra}


def public(item):return {k:v for k,v in item.items() if not k.startswith('_')}


class Ontology:
    def __init__(self,topics,domains,types,entities,edges):
        self.topics=topics;self.domains=domains;self.types=types;self.entities=entities;self.edges=edges
        self.topic_domain={tid:did for did,d in domains.items() for tid in d['topics']}

    def trail(self,topic=None,type_id=None):
        trail=[{'label':'Domains','level':'domains','id':''}]
        if topic:
            domain=self.domains[self.topic_domain[topic]]
            trail.append({'label':domain['label'],'level':'subdomains','id':domain['id']})
            trail.append({'label':self.topics[topic]['label'],'level':'types','id':topic})
        if type_id:trail.append({'label':self.types[type_id]['label'],'level':'entities','id':type_id})
        return trail

    def entity_items(self,identifier):
        kind=self.types[identifier];items=[]
        for eid in kind['entities']:
            entity=self.entities[eid]
            if entity['kind']=='Fact':
                evidence=entity['_sources'] & kind['_sources']
                entity={**entity,'_sources':evidence,'count':len(evidence),'total_evidence_count':entity['count'],'evidence_ids':sorted(evidence)}
            items.append(entity)
        return sorted(items,key=lambda n:(n['kind']=='Fact',-n['count'],n['label'].casefold(),n['id']))

    def view(self,level,identifier='',q='',offset=0):
        trail=self.trail();links=[]
        if level=='domains':items=list(self.domains.values())
        elif level=='subdomains':
            domain=self.domains[identifier];items=[self.topics[t] for t in domain['topics']]
            trail=trail+[{'label':domain['label'],'level':level,'id':identifier}]
        elif level=='types':
            self.topics[identifier];items=[n for n in self.types.values() if n['topic']==identifier];trail=self.trail(identifier)
        elif level=='entities':
            kind=self.types[identifier];items=self.entity_items(identifier)
            trail=self.trail(kind['topic'],identifier)
        elif level=='search':
            if not q.strip():items=[]
            else:
                items=[];seen=set()
                for n in list(self.domains.values())+list(self.topics.values())+list(self.types.values())+list(self.entities.values()):
                    if n['id'] in seen or q.casefold() not in (n['label']+' '+n['kind']).casefold():continue
                    seen.add(n['id']);items.append(n)
        elif level=='graph':
            focus=self.entities[identifier]
            ids=set(focus['_sources'])
            related=[e for e in self.edges if e['source'] in ids or e['target'] in ids]
            ids.update(e[k] for e in related for k in ('source','target'))
            selected=[n for n in self.entities.values() if n['kind']!='Fact' and n['source_id'] in ids]
            items=sorted(selected,key=lambda n:(n['id']!=identifier,n['id']))[:LIMIT-(focus['kind']=='Fact')]
            if focus['kind']=='Fact':items.insert(0,focus)
            present={n['source_id']:n['id'] for n in items if n['kind']!='Fact'}
            links=[{**e,'source':present[e['source']],'target':present[e['target']]} for e in related if e['source'] in present and e['target'] in present]
            if focus['kind']=='Fact':
                links.extend({'source':focus['id'],'target':present[cid],'label':'EVIDENCED_BY'} for cid in sorted(focus['_sources']&set(present)))
            # Show actual evidence/type associations even without retry edges.
            merged={}
            for n in sorted(self.types.values(),key=lambda n:n['id']):
                identity=(n['kind'],n['source_id'])
                if n['kind']=='Unassigned':continue
                if identity not in merged:merged[identity]={**n,'_sources':set()}
                merged[identity]['_sources'].update(n['_sources'])
            for n in merged.values():
                n['count']=len(n['_sources'])
                if len(items)>=LIMIT:break
                if not (n['_sources'] & focus['_sources']):continue
                items.append(n)
                for cid in sorted(n['_sources'] & set(present)):
                    links.append({'source':n['id'] if n['kind']=='Habit' else present[cid],'target':present[cid] if n['kind']=='Habit' else n['id'],'label':'ABOUT' if n['kind']=='TaskIntent' else 'USES_PATTERN' if n['kind']=='Pattern' else 'EVIDENCED_BY'})
        else:raise ValueError('Unknown ontology level')
        items=sorted(items,key=lambda n:(level=='entities' and n['kind']=='Fact',-n['count'],n['label'].casefold(),n['id']))
        total=len(items);items=items[offset:offset+LIMIT]
        if level in ('domains','subdomains','types'):
            for i,a in enumerate(items):
                for b in items[i+1:]:
                    overlap=len(a['_sources']&b['_sources'])
                    if overlap:links.append({'source':a['id'],'target':b['id'],'label':f'{overlap} shared sources'})
                    elif level in ('domains','subdomains'):
                        av,bv=a.get('_vector'),b.get('_vector')
                        if av is not None and bv is not None and len(av)==len(bv):
                            similarity=float(np.dot(av,bv))
                            if similarity>=.35:links.append({'source':a['id'],'target':b['id'],'label':'Centroid similarity','weight':round(similarity,3)})
        return {'level':level,'id':identifier,'nodes':[public(n) for n in items],'links':links,'breadcrumbs':trail,'total':total,'offset':offset,'limit':LIMIT,'source_count':len(set().union(*(n['_sources'] for n in items))) if items else 0}


def build_ontology(db):
    topics={r['id']:node(r['id'],r['label'],'Topic',next_level='types',_vectors=[]) for r in db.execute('MATCH(t:Topic) RETURN t.id AS id,t.label AS label ORDER BY t.id')}
    sources={r['id']:r for r in db.execute('MATCH(c) WHERE c:Conversation OR c:Session RETURN c.id AS id,coalesce(c.title,c.prompt,c.id) AS label,labels(c) AS labels,c.created_at AS date,coalesce(c.source,c.platform,"unknown") AS source ORDER BY c.id')}
    intents={r['id']:r for r in db.execute('MATCH(t:TaskIntent) RETURN t.id AS id,t.label AS label,t.embedding AS vector ORDER BY t.id')}
    intent_topics=defaultdict(set);intent_sources=defaultdict(set);topic_sources=defaultdict(set)
    for r in db.execute('MATCH(i:TaskIntent)-[:IN_TOPIC]->(t:Topic) RETURN i.id AS intent,t.id AS topic'):
        if r['topic'] in topics:
            intent_topics[r['intent']].add(r['topic'])
            if r['intent'] in intents:topics[r['topic']]['_vectors'].append(intents[r['intent']]['vector'])
    for r in db.execute('MATCH(c)-[:ABOUT]->(i:TaskIntent) WHERE c:Conversation OR c:Session RETURN c.id AS source,i.id AS intent'):
        if r['source'] in sources:intent_sources[r['intent']].add(r['source'])
    for r in db.execute('MATCH(c)-[:ABOUT]->(t:Topic) WHERE c:Conversation OR c:Session RETURN c.id AS source,t.id AS topic'):
        if r['source'] in sources and r['topic'] in topics:topic_sources[r['topic']].add(r['source'])
    for iid,members in intent_sources.items():
        for tid in intent_topics[iid]:topic_sources[tid].update(members)
    assigned=set().union(*topic_sources.values()) if topic_sources else set()
    unassigned=set(sources)-assigned
    orphan_intents=set(intents)-set(k for k,v in intent_topics.items() if v)
    if unassigned or orphan_intents:
        topics.setdefault('topic-unassigned',node('topic-unassigned','Unassigned evidence','Topic',next_level='types',_vectors=[]))
        topic_sources['topic-unassigned'].update(unassigned)
        for iid in orphan_intents:intent_topics[iid].add('topic-unassigned')
    entities={}
    for sid,s in sources.items():
        eid='source-'+token(sid)
        entities[eid]=node(eid,str(s['label'])[:180],'Session' if 'Session' in s['labels'] else 'Conversation',[sid],source_id=sid,date=s['date'],source=s['source'],leaf=True)
    source_entity={n['source_id']:n['id'] for n in entities.values()}
    facts={r['id']:r for r in db.execute('MATCH(f:Fact) RETURN f.id AS id,f.statement AS label,f.page AS page,f.status AS status,f.period_start AS date')}
    fact_sources=defaultdict(set)
    for r in db.execute('MATCH(f:Fact)-[:EVIDENCED_BY]->(c) RETURN f.id AS fact,c.id AS source'):
        if r['source'] in sources:fact_sources[r['fact']].add(r['source'])
    for r in db.execute('MATCH(f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN f.id AS fact,e.cid AS source'):
        if r['source']:fact_sources[r['fact']].add(r['source'])
    for fid,f in facts.items():
        eid='fact-'+token(fid)
        entities[eid]=node(eid,f['label'],'Fact',fact_sources[fid],source_id=fid,page=f['page'],status=f['status'],date=f['date'],leaf=True)
    patterns=defaultdict(set);habits=defaultdict(set)
    for r in db.execute('MATCH(c)-[:USES_PATTERN]->(p:Pattern) RETURN c.id AS source,p.id AS id'):
        if r['source'] in sources:patterns[r['id']].add(r['source'])
    for r in db.execute('MATCH(h:Habit)-[:EVIDENCED_BY]->(c) RETURN c.id AS source,h.name AS id'):
        if r['source'] in sources:habits[r['id']].add(r['source'])
    types={}
    def add_type(tid,kind,iid,label,members):
        key='type-'+token(tid,kind,iid)
        leaves=[source_entity[c] for c in sorted(members)]
        leaves.extend('fact-'+token(fid) for fid,cs in sorted(fact_sources.items()) if cs & members and fid in facts)
        types[key]=node(key,label,kind,members,topic=tid,source_id=iid,next_level='entities',entities=leaves)
    for tid,t in topics.items():
        members=topic_sources[tid];t['_sources']=members;t['count']=len(members);t['_vector']=centroid(t['_vectors'])
        for iid,i in intents.items():
            if tid in intent_topics[iid]:add_type(tid,'TaskIntent',iid,i['label'],intent_sources[iid]&members)
        for kind,collection in [('Pattern',patterns),('Habit',habits)]:
            for key,evidence in sorted(collection.items()):
                if evidence&members:add_type(tid,kind,key,key.replace('-',' ').replace('_',' ').capitalize(),evidence&members)
        covered=set().union(*(n['_sources'] for n in types.values() if n['topic']==tid)) if types else set()
        if members-covered:add_type(tid,'Unassigned','sources','Unassigned sources',members-covered)
    groups=domain_groups([{'id':t['id'],'label':t['label'],'vector':t['_vector']} for t in topics.values()])
    domains={}
    for g in groups:
        members=set().union(*(topics[t]['_sources'] for t in g['topics']))
        domains[g['id']]=node(g['id'],g['label'],'Domain',members,topics=g['topics'],next_level='subdomains',_vector=centroid([topics[t]['_vector'] for t in g['topics']]))
    edges=db.execute('MATCH(a)-[r:RETRIED_AS|REVISITED_AS]->(b) RETURN a.id AS source,b.id AS target,type(r) AS label,r.intent_verified AS verified')
    for edge in edges:
        if not edge.pop('verified'):edge['label']+=' (heuristic)'
    model=Ontology(topics,domains,types,entities,edges)
    for n in topics.values():n['trail']=model.trail(n['id'])
    for n in types.values():n['trail']=model.trail(n['topic'],n['id'])
    for n in entities.values():
        owner=next((t for t in sorted(types.values(),key=lambda n:n['id']) if n['id'] in t['entities']),None)
        n['trail']=model.trail(owner['topic'],owner['id']) if owner else model.trail()
        n['evidence_ids']=sorted(n['_sources'])
    for kind in sorted(types.values(),key=lambda n:n['id']):
        for index,n in enumerate(model.entity_items(kind['id'])):
            entities[n['id']].setdefault('location',{'level':'entities','id':kind['id'],'offset':index//LIMIT*LIMIT})
    return model

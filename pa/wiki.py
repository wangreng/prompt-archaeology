"""Deterministic, append-preserving self-wiki. No model, credentials or network."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
import unicodedata
from datetime import date, timezone as dt_timezone
from .calendar import local_datetime, saved_timezone


def _id(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]


# Wording proxies, deliberately conservative when cues disagree or are negated.
_PROPOSED=re.compile(r"\b(?:maybe|could try|should we)\b|\u60f3\u8bd5|\u8981\u4e0d|\u8003\u8651",re.I)
_DECIDED=re.compile(r"\b(?:decided|going with|switched to)\b|\u7528\u4e86|\u5b9a\u4e86|\u5df2\u7ecf",re.I)
_NEGATED=re.compile(r"\b(?:not|never|haven't|hasn't|didn't|don't|isn't|undecided)\b|\u6ca1|\u672a|(?<!\u8981)\u4e0d",re.I)


def classify_commitment(text):
    text=(text or '').translate(str.maketrans({c:"'" for c in '’‘ʼ'}))
    proposed=bool(_PROPOSED.search(text or ''));decided=bool(_DECIDED.search(text or ''))
    if _NEGATED.search(text or '') or proposed==decided:return 'unknown'
    return 'proposed' if proposed else 'decided'


def stale_proposals(db):
    """Read compiled claims; the archive's latest valid date is the clock."""
    clock=db.execute('MATCH(p:WikiPage {slug:"profile"}) RETURN p.as_of AS date')
    latest=date.fromisoformat(clock[0]['date']) if clock and clock[0]['date'] else None
    rows=db.execute('MATCH(f:Fact) WHERE f.active=true AND f.commitment="proposed" AND NOT EXISTS { MATCH(f)-[:LANDED_AS]->(d:Fact) WHERE d.active=true } RETURN properties(f) AS fact ORDER BY f.period_start,f.id')
    proposals=[]
    for row in rows:
        f=row['fact'];age=(latest-date.fromisoformat(f['period_start'])).days if latest else 0
        if age<=30:continue
        f['age_days']=age
        f['evidence']=db.execute('MATCH(:Fact {id:$id})-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN e.cid AS id,e.title AS title,e.created_at AS date,$id AS fact ORDER BY e.cid',{'id':f['id']})
        proposals.append(f)
    return {'as_of':latest.isoformat() if latest else None,'proposals':proposals}


def statement_metric(turn_id,statement):
    normalized=' '.join(unicodedata.normalize('NFKC',statement).casefold().split())
    return 'commitment:'+_id([turn_id,normalized])


def fact_metric(fact):
    # Old intent-derived metrics still group with their stable statement revision.
    if fact.get('turn_id') and fact['metric'].startswith('commitment:'):
        return statement_metric(fact['turn_id'],fact['statement'])
    return fact['metric']


def compile_wiki(db):
    from .profile import load_profile
    profile=load_profile(db)
    timezone=saved_timezone(db)
    chats=db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.title AS title,c.created_at AS created_at,c.turns AS turns,c.corrections AS corrections,c.source AS source,c.platform AS platform,c.model AS model,c.patterns AS patterns ORDER BY id')
    snapshots={c['id']:{'conversation':dict(c),'turns':[]} for c in chats}
    for row in db.execute('MATCH(c:Conversation)-[:CONTAINS]->(t:Turn) WHERE coalesce(t.role,"user")="user" RETURN c.id AS cid,t.id AS id,t.text AS text,t.position AS position ORDER BY cid,position,id'):
        snapshots[row.pop('cid')]['turns'].append(row)
    versions={cid:(_id(payload),json.dumps(payload,sort_keys=True,ensure_ascii=False)) for cid,payload in snapshots.items()}
    valid=[]
    for c in chats:
        c['date']=local_datetime(c['created_at'],timezone)
        if c['date'] is None:continue
        c['source']=c['source'] or c['platform'] or 'unknown source'
        valid.append(c)
    pages={'profile':'Profile','habits':'Habits','topics':'Topics','tools-models':'Tools & models','projects':'Projects'}
    topics=defaultdict(set)
    for r in db.execute('MATCH(c:Conversation)-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(t:Topic) RETURN c.id AS cid,t.id AS tid,t.label AS label'):
        slug='topic-'+r['tid'];pages[slug]=r['label'];topics[r['cid']].add(slug)
    projects=defaultdict(set)
    for r in db.execute('MATCH(c:Conversation)-[:IN_PROJECT]->(p:Project) RETURN c.id AS cid,p.path AS path,p.id AS id'):
        projects[r['path'] or r['id']].add(r['cid'])
    tools=defaultdict(set)
    for r in db.execute('MATCH(c:Conversation)-[:HAS_TURN|CONTAINS]->(:Turn)-[:CALLED]->(t:Tool) RETURN DISTINCT c.id AS cid,t.name AS name,t.id AS id'):
        tools[r['name'] or r['id']].add(r['cid'])
    years=defaultdict(list)
    for c in valid:years[c['date'].year].append(c)
    periods=[]
    for year,group in sorted(years.items()):
        first=[c for c in group if c['date'].month<=6];second=[c for c in group if c['date'].month>6]
        if min(len(first),len(second))>=6:
            periods.extend([(f'{year}-01-01',f'{year}-06-30',first),(f'{year}-07-01',f'{year}-12-31',second)])
        else:periods.append((f'{year}-01-01',f'{year}-12-31',group))
    facts={}
    def add(page,metric,value,statement,group,start,end,source='all',minimum=1,**extra):
        evidence=sorted({c['id'] if isinstance(c,dict) else c for c in group})
        if len(evidence)<minimum:return
        props={'page':page,'metric':metric,'value':str(value),'statement':statement,'period_start':start,'period_end':end,'source':source,'evidence_count':len(evidence),'status':'current','timezone':timezone,'commitment':'unknown',**extra}
        identity={k:v for k,v in props.items() if k!='commitment' or v!='unknown'}
        fid=_id([identity,[(cid,versions[cid][0]) for cid in evidence]]);facts[fid]={**props,'id':fid,'evidence':evidence}
    def dominant(group,key):
        counts=Counter(key(c) for c in group);counts.pop(None,None)
        if not counts:return None,[]
        ranked=counts.most_common()
        if len(ranked)>1 and ranked[0][1]==ranked[1][1]:return None,[]
        value=ranked[0][0]
        return value,[c for c in group if key(c)==value]
    for start,end,group in periods:
        add('profile','conversation_count',len(group),f'{len(group)} dated conversations',group,start,end)
        scopes={'all':group}
        for source in sorted({c['source'] for c in group}):scopes['source: '+source]=[c for c in group if c['source']==source]
        for source,members in scopes.items():
            hour,support=dominant(members,lambda c:f"{c['date'].hour:02}:00")
            if hour:add('habits','peak_hour',hour,f'Peak hour: {hour} ({timezone})',support,start,end,source,3)
            style,support=dominant(members,lambda c:'one-shot' if c['turns']==1 else 'back-and-forth')
            if style:add('habits','chat_style',style,f'Most chats: {style}',support,start,end,source,3)
            friction,support=dominant(members,lambda c:'high friction' if (c['turns'] or 0)>=8 or (c['corrections'] or 0)>=3 else 'below friction threshold')
            if friction:add('habits','friction',friction,f'Most chats: {friction}',support,start,end,source,3)
            model,support=dominant(members,lambda c:c['model'] if c['model'] not in (None,'unknown','<synthetic>') else None)
            if model:add('tools-models','dominant_model',model,f'Most frequent recorded model: {model}',support,start,end,source)
            # Topic membership is a set: never count one conversation twice per topic.
            counts=Counter(t for c in members for t in topics[c['id']])
            ranked=counts.most_common()
            if ranked and (len(ranked)==1 or ranked[0][1]>ranked[1][1]):
                topic=ranked[0][0];support=[c for c in members if topic in topics[c['id']]]
                add('topics','dominant_topic',pages[topic],f'Most frequent topic: {pages[topic]}',support,start,end,source)
        for topic in sorted({t for c in group for t in topics[c['id']]}):
            support=[c for c in group if topic in topics[c['id']]]
            add(topic,'topic_share',f'{len(support)}/{len(group)}',f'{pages[topic]}: {len(support)} of {len(group)} chats',support,start,end)
        for pattern in sorted({p for c in group for p in c['patterns'] or []}):
            support=[c for c in group if pattern in (c['patterns'] or [])]
            add('habits','pattern:'+pattern,pattern,f'Recurring prompt pattern: {pattern}',support,start,end,minimum=3)
    if valid:
        start=min(c['date'] for c in valid).date().isoformat();end=max(c['date'] for c in valid).date().isoformat()
        for project,ids in sorted(projects.items()):add('projects','project:'+project,project,f'Recorded project: {project}',ids,start,end)
        for tool,ids in sorted(tools.items()):add('tools-models','tool:'+tool,tool,f'Recorded tool: {tool}',ids,start,end)
    # An exact existing intent is the subject; broad topic membership cannot land a proposal.
    subjects=defaultdict(dict)
    for r in db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN c.id AS cid,t.id AS id,t.label AS label'):
        subjects[r['cid']][r['id']]=r['label'] or r['id']
    for c in valid:
        if len(subjects[c['id']])!=1:continue
        subject,label=next(iter(subjects[c['id']].items()))
        for turn in snapshots[c['id']]['turns']:
            commitment=classify_commitment(turn['text'])
            if commitment=='unknown':continue
            day=c['date'].date().isoformat()
            add('profile',statement_metric(turn['id'],turn['text']),turn['text'],turn['text'],[c],day,day,
                commitment=commitment,subject=subject,subject_label=label,
                observed_at=c['date'].astimezone(dt_timezone.utc).isoformat(),turn_id=turn['id'],position=turn['position'] or 0,conversation_id=c['id'])
    old=db.execute('MATCH(f:Fact) RETURN properties(f) AS props')
    old_by_id={r['props']['id']:{**r['props'],'metric':fact_metric(r['props'])} for r in old}
    snapshots=db.execute('MATCH(p:WikiPage) RETURN p.active_facts AS ids')
    active={fid for row in snapshots for fid in row['ids'] or []}
    if not any(row['ids'] is not None for row in snapshots):active=set(old_by_id)
    # Reappearing content is a new revision, not a backwards edge to a retired ID.
    active_content={old_by_id[fid].get('content_id',fid):fid for fid in sorted(active) if fid in old_by_id}
    # Accept an unchanged legacy identity only when every property and saved
    # evidence version matches; do not rewrite its immutable metric/content ID.
    for content,fact in facts.items():
        if not fact.get('turn_id'):continue
        props={k:v for k,v in fact.items() if k not in ('id','evidence')}
        props['metric']='commitment:'+fact['subject']+':'+fact['turn_id']
        legacy=_id([props,[(cid,versions[cid][0]) for cid in fact['evidence']]])
        if legacy in active_content and legacy!=content:
            active_content[content]=active_content.pop(legacy)
    prior=db.execute('MATCH(p:WikiPage {slug:"profile"}) RETURN p.generation AS generation')
    generation=(prior[0]['generation'] or 0) if prior else 0
    if set(facts)!=set(active_content):generation+=1
    revised={}
    for content,fact in facts.items():
        fid=active_content.get(content,_id([content,generation]))
        created=old_by_id[fid].get('generation',0) if fid in old_by_id else generation
        revised[fid]={**fact,'id':fid,'content_id':content,'generation':created}
    facts=revised
    landed=set()
    for a in facts.values():
        if a['commitment']!='proposed':continue
        candidates=[b for b in facts.values() if b['commitment']=='decided' and b['subject']==a['subject'] and
            (b['observed_at']>a['observed_at'] or (b['conversation_id']==a['conversation_id'] and b['position']>a['position']))]
        if candidates:
            b=min(candidates,key=lambda f:(f['observed_at'],f['position'],f['id']))
            landed.add((a['id'],b['id']))
    supersedes=set();contradictions=set()
    def slot(f):return tuple(f[k] for k in ('page','metric','source','period_start','period_end'))
    # Only the latest revision in a slot precedes a new activation. This also
    # bridges a period with no emitted claim (a tie), without reusing retired IDs.
    latest={}
    for old_fact in old_by_id.values():
        key=slot(old_fact)
        if key not in latest or (old_fact.get('generation',0),old_fact['id'])>(latest[key].get('generation',0),latest[key]['id']):latest[key]=old_fact
    for new in facts.values():
        if new['id'] in old_by_id:continue
        predecessors=[f for fid,f in old_by_id.items() if fid in active and fid not in facts and all(f[k]==new[k] for k in ('page','metric','source')) and f['period_start']<=new['period_end'] and f['period_end']>=new['period_start']]
        if not predecessors:
            predecessors=[latest[slot(new)]] if slot(new) in latest else []
        if not predecessors:
            overlapping=[f for f in latest.values() if all(f[k]==new[k] for k in ('page','metric','source')) and f['period_start']<=new['period_end'] and f['period_end']>=new['period_start']]
            predecessors=overlapping
        for old_fact in predecessors:
            if old_fact.get('generation',0)<new['generation']:
                supersedes.add((old_fact['id'],new['id'],new['period_start']))
    chains=defaultdict(list)
    for f in facts.values():chains[(f['page'],f['metric'],f['source'])].append(f)
    for group in chains.values():
        group.sort(key=lambda f:(f['period_start'],f['id']))
        for a,b in zip(group,group[1:]):
            if a['value']!=b['value']:supersedes.add((a['id'],b['id'],b['period_start']))
    conflicts=defaultdict(list)
    for f in facts.values():
        if f['source']!='all':conflicts[(f['page'],f['metric'],f['period_start'],f['period_end'])].append(f)
    for group in conflicts.values():
        for i,a in enumerate(group):
            for b in group[i+1:]:
                if a['value']!=b['value']:
                    contradictions.add((min(a['id'],b['id']),max(a['id'],b['id'])))
    db.begin()
    try:
        db.execute('CREATE CONSTRAINT wiki_page_key IF NOT EXISTS FOR (p:WikiPage) REQUIRE p.slug IS UNIQUE')
        db.execute('CREATE CONSTRAINT fact_key IF NOT EXISTS FOR (f:Fact) REQUIRE f.id IS UNIQUE')
        db.execute('CREATE CONSTRAINT wiki_evidence_key IF NOT EXISTS FOR (e:WikiEvidence) REQUIRE e.id IS UNIQUE')
        db.execute('MATCH(p:WikiPage) SET p.active_facts=[]')
        for slug,title in pages.items():db.execute('MERGE(p:WikiPage {slug:$slug}) SET p.title=$title,p.active_facts=$ids',{'slug':slug,'title':title,'ids':sorted(f['id'] for f in facts.values() if f['page']==slug)})
        db.execute('MATCH(p:WikiPage {slug:"profile"}) SET p.payload=$payload,p.generation=$generation,p.as_of=$as_of',{'payload':json.dumps(profile,ensure_ascii=False) if profile else None,'generation':generation,'as_of':max((c['date'].date().isoformat() for c in valid),default=None)})
        for fid,f in facts.items():
            if fid not in old_by_id:
                props={k:v for k,v in f.items() if k!='evidence'}
                db.execute('CREATE(f:Fact) SET f += $props WITH f MATCH(p:WikiPage {slug:$page}) CREATE(p)-[:HAS_FACT]->(f) WITH f UNWIND $ids AS id MATCH(c:Conversation {id:id}) CREATE(f)-[:EVIDENCED_BY]->(c)',{'props':props,'page':f['page'],'ids':f['evidence']})
        # Snapshots retain the exact user turns and metadata supporting each fact.
        # Live Conversation nodes may be replaced by importers; version nodes are not.
        for cid,(vid,payload) in versions.items():
            saved=json.loads(payload)['conversation']
            db.execute('MERGE(e:WikiEvidence {id:$id}) ON CREATE SET e.cid=$cid,e.payload=$payload SET e.title=$title,e.created_at=$date',{'id':vid,'cid':cid,'payload':payload,'title':saved['title'],'date':saved['created_at']})
        for fid,f in facts.items():
            if fid in old_by_id and db.execute('MATCH(:Fact {id:$id})-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN e.id LIMIT 1',{'id':fid}):continue
            for cid in f['evidence']:
                db.execute('MATCH(f:Fact {id:$fid}),(e:WikiEvidence {id:$vid}) MERGE(f)-[:EVIDENCE_VERSION]->(e)',{'fid':fid,'vid':versions[cid][0]})
        db.execute('MATCH(f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence),(c:Conversation) WHERE c.id=e.cid MERGE(f)-[:EVIDENCED_BY]->(c)')
        db.execute('MATCH(a:Fact)-[r:LANDED_AS]->(b:Fact) WHERE a.id IN $ids AND b.id IN $ids DELETE r',{'ids':list(facts)})
        for a,b in sorted(landed):db.execute('MATCH(a:Fact {id:$a}),(b:Fact {id:$b}) MERGE(a)-[:LANDED_AS]->(b)',{'a':a,'b':b})
        for a,b,at in sorted(supersedes):db.execute('MATCH(a:Fact {id:$a}),(b:Fact {id:$b}) MERGE(a)-[r:SUPERSEDED_BY]->(b) SET r.at=$at',{'a':a,'b':b,'at':at})
        for a,b in sorted(contradictions):db.execute('MATCH(a:Fact {id:$a}),(b:Fact {id:$b}) MERGE(a)-[r:CONTRADICTS]->(b) SET r.reason="Same period, different observed source distributions; not a causal or personality claim."',{'a':a,'b':b})
        # Lifecycle fields may change; statements, values and evidence never do.
        db.execute('MATCH(f:Fact) SET f.active=f.id IN $ids,f.status=CASE WHEN f.id IN $ids THEN "current" ELSE "superseded" END',{'ids':list(facts)})
        db.execute('MATCH(f:Fact)-[:SUPERSEDED_BY]->() SET f.status="superseded"')
        db.execute('MATCH(a:Fact)-[:CONTRADICTS]->(b:Fact) SET a.status="conflict",b.status="conflict"')
        db.commit()
    except Exception:
        db.rollback();raise
    return wiki_stats(db)


def wiki_stats(db):
    return {key:db.execute(query)[0]['n'] for key,query in {
        'facts':'MATCH(f:Fact) RETURN count(f) AS n',
        'superseded':'MATCH(f:Fact) WHERE f.active=false OR EXISTS { MATCH(f)-[:SUPERSEDED_BY]->() } RETURN count(f) AS n',
        'conflicts':'MATCH(f:Fact) WHERE f.status="conflict" RETURN count(f) AS n'}.items()}


def compiled_profile(db):
    rows=db.execute('MATCH(p:WikiPage {slug:"profile"}) RETURN p.payload AS payload')
    return json.loads(rows[0]['payload']) if rows and rows[0]['payload'] else None


def fact_component(ids,links,kinds):
    neighbors=defaultdict(set)
    for edge in links:
        if edge['kind'] in kinds:
            neighbors[edge['a']].add(edge['b']);neighbors[edge['b']].add(edge['a'])
    found=set(ids);pending=list(ids)
    while pending:
        for peer in neighbors[pending.pop()]-found:
            found.add(peer);pending.append(peer)
    return found


def conflict_component(ids,links):
    return fact_component(ids,links,{'CONTRADICTS'})


def read_wiki(db,page='profile',query=''):
    pages=db.execute('MATCH(p:WikiPage) RETURN p.slug AS slug,p.title AS title ORDER BY slug')
    rows=db.execute('MATCH(p:WikiPage)-[:HAS_FACT]->(f:Fact) WHERE ($q="" AND p.slug=$page) OR $q<>"" RETURN properties(f) AS fact ORDER BY f.period_start DESC,f.metric,f.source,f.id',{'page':page,'q':query.strip()})
    facts=[r['fact'] for r in rows]
    mixed_timezones=len({f.get('timezone') for f in facts})>1
    if query.strip():
        from .wiki_view import prose
        titles={p['slug']:p['title'] for p in pages};needle=query.strip().casefold()
        facts=[f for f in facts if any(needle in text.casefold() for text in (f['statement'],prose(f),titles.get(f['page'],'')))]
        edges=db.execute('MATCH(a:Fact)-[r:CONTRADICTS|LANDED_AS]->(b:Fact) RETURN a.id AS a,b.id AS b,type(r) AS kind')
        peers=db.execute('MATCH(f:Fact) WHERE f.id IN $ids RETURN properties(f) AS fact',{'ids':sorted(fact_component([f['id'] for f in facts],edges,{'CONTRADICTS','LANDED_AS'}))})
        facts=list({f['id']:f for f in facts+[r['fact'] for r in peers]}.values())
        facts.sort(key=lambda f:(f['period_start'],f['metric'],f['source'],f['id']),reverse=True)
    ids=[f['id'] for f in facts]
    evidence=defaultdict(list)
    for r in db.execute('MATCH(f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) WHERE f.id IN $ids RETURN f.id AS fid,e.cid AS id,e.title AS title,e.created_at AS date ORDER BY e.cid',{'ids':ids}):
        evidence[r['fid']].append({'id':r['id'],'title':r['title'],'date':r['date'],'fact':r['fid']})
    # Older/authored facts can cite a live source without a saved version.
    # Exact retained versions always win for the same fact/source pair.
    versioned={(fid,c['id']) for fid,items in evidence.items() for c in items}
    for r in db.execute('MATCH(f:Fact)-[:EVIDENCED_BY]->(c) WHERE f.id IN $ids AND (c:Conversation OR c:Session) RETURN DISTINCT f.id AS fid,c.id AS id,c.title AS title,c.created_at AS date ORDER BY fid,id',{'ids':ids}):
        if (r['fid'],r['id']) not in versioned:
            evidence[r['fid']].append({'id':r['id'],'title':r['title'],'date':r['date'],'fact':None,'live':True})
    links=db.execute('MATCH(a:Fact)-[r:SUPERSEDED_BY|CONTRADICTS|LANDED_AS]->(b:Fact) WHERE a.id IN $ids OR b.id IN $ids RETURN a.id AS a,b.id AS b,type(r) AS kind,r.reason AS reason,r.at AS at,a.value AS old,b.value AS new,a.period_start AS earlier,b.period_start AS later',{'ids':ids})
    for f in facts:
        f['evidence']=evidence[f['id']]
        f['links']=[r for r in links if f['id'] in (r['a'],r['b'])]
        f['superseded']=f.get('active') is False or any(r['kind']=='SUPERSEDED_BY' and r['a']==f['id'] for r in f['links'])
    data={'pages':pages,'facts':facts,'links':links,'mixed_timezones':mixed_timezones}
    from .wiki_view import present_wiki
    data['stale_proposals']=stale_proposals(db)
    display=data if query.strip() else {**data,'facts':[f for f in facts if not f['metric'].startswith('commitment:')]}
    data['presentation']=present_wiki(display)
    data['commitments']=present_wiki({**data,'facts':[f for f in facts if f['metric'].startswith('commitment:')]}) if not query.strip() else []
    return data

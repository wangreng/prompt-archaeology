#!/usr/bin/env python3
"""Export retrospective, cumulative evidence slices; never historical database backups."""
import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pa.store import Store
from pa.ontology_view import build_ontology



def _export_provenance(db):
    nodes = {}
    edges = {}
    evidence = defaultdict(set)
    evidence_nodes = defaultdict(set)
    versioned = set()

    def add(identifier, label, stage, **props):
        nodes[identifier] = dict(id=identifier, label=label or identifier, stage=stage, **props)

    def edge(a, b, kind, derived=False, **props):
        if a in nodes and b in nodes:
            edges[a,b,kind] = dict(source=a, target=b, kind=kind, derived=derived, **props)

    for row in db.execute('MATCH(c) WHERE c:Conversation OR c:Session RETURN c.id AS id,coalesce(c.title,c.prompt,c.id) AS title,c.created_at AS date,c.source AS origin,c.platform AS platform,labels(c) AS labels'):
        add('source:'+row['id'],row['title'],0,source_id=row['id'],date=row['date'],
            kind='Session' if 'Session' in row['labels'] else 'Conversation',retained=False,origin=row['origin'] or row['platform'] or 'unknown source')
    facts = {r['p']['id']:r['p'] for r in db.execute('MATCH(f:Fact) RETURN properties(f) AS p')}
    for row in db.execute('MATCH(f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN f.id AS fact,e.id AS vid,e.cid AS cid,e.payload AS payload ORDER BY fact,cid,vid'):
        cid=row['cid']
        if not cid:
            continue
        saved=json.loads(row['payload'] or '{}').get('conversation',{})
        identifier='evidence:'+row['vid']
        add(identifier,saved.get('title') or cid,0,source_id=cid,date=saved.get('created_at'),
            kind='Conversation',retained=True,version_id=row['vid'],version_fact=row['fact'],origin=saved.get('source') or saved.get('platform') or 'unknown source')
        versioned.add((row['fact'],cid))
        evidence[row['fact']].add(cid)
        evidence_nodes[row['fact']].add(identifier)
    for row in db.execute('MATCH(f:Fact)-[:EVIDENCED_BY]->(c) RETURN f.id AS fact,c.id AS cid'):
        if (row['fact'],row['cid']) not in versioned and 'source:'+str(row['cid']) in nodes:
            evidence[row['fact']].add(row['cid'])
            evidence_nodes[row['fact']].add('source:'+row['cid'])
    relations=db.execute('MATCH(a:Fact)-[r:SUPERSEDED_BY|CONTRADICTS]->(b:Fact) RETURN a.id AS a,b.id AS b,type(r) AS kind')
    superseded={r['a'] for r in relations if r['kind']=='SUPERSEDED_BY'}
    for fid,f in sorted(facts.items()):
        sources=sorted(evidence[fid])
        label=f.get('statement') or fid
        status='superseded' if fid in superseded or f.get('active') is False else f.get('status','current')
        add('fact:'+fid,label,2,source_id=fid,kind='Fact',status=status,page=f.get('page'),evidence_ids=sources,evidence_node_ids=sorted(evidence_nodes[fid]),
            period_start=f.get('period_start'),period_end=f.get('period_end'),scope=f.get('source'),metric=f.get('metric'))
        add('observation:'+fid,'Observed: '+label,1,kind='Observation',derived=True,
            evidence_ids=sources,evidence_node_ids=sorted(evidence_nodes[fid]),fact_id=fid,description='Projection of the stored wiki compilation; no new claim extraction.')
        edge('observation:'+fid,'fact:'+fid,'COMPILED_AS',True)
        for identifier in sorted(evidence_nodes[fid]):
            edge(identifier,'observation:'+fid,'EVIDENCE_FOR',True)
    for r in relations:
        edge('fact:'+r['a'],'fact:'+r['b'],r['kind'])
    for r in db.execute('MATCH(b:BenchTask) RETURN b.id AS id,b.title AS title,b.status AS status'):
        add('bench:'+r['id'],r['title'],3,source_id=r['id'],kind='BenchTask',status=r['status'])
    bench_sources=defaultdict(set)
    for r in db.execute('MATCH(b:BenchTask)-[:DERIVED_FROM]->(s) RETURN b.id AS bid,s.id AS cid'):
        bench_sources[r['bid']].add(r['cid'])
        edge('source:'+str(r['cid']),'bench:'+r['bid'],'DERIVED_FROM',stored_direction='target → source')
    for bid,sources in sorted(bench_sources.items()):
        nodes['bench:'+bid]['evidence_ids']=sorted(sources)
        for fid,ids in sorted(evidence.items()):
            shared=sorted(ids & sources)
            if shared:
                edge('fact:'+fid,'bench:'+bid,'SHARED_SOURCE',True,evidence_ids=shared)
    return {'nodes':list(nodes.values()),'edges':list(edges.values())}


def month(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()[:7]
    except ValueError:
        return None


def export(store, output):
    output=Path(output).expanduser()
    with Store(store,read_only=True) as db:
        model=build_ontology(db)
        lineage=_export_provenance(db)
        raw_edges=db.execute('MATCH(a)-[r]->(b) RETURN coalesce(a.id,a.name) AS a,labels(a) AS al,coalesce(b.id,b.name) AS b,labels(b) AS bl,type(r) AS kind')
    nodes={}
    aliases=defaultdict(set)
    for collection in (model.domains,model.topics,model.types):
        for identifier,n in sorted(collection.items()):
            kind='Domain' if collection is model.domains else 'Subdomain' if collection is model.topics else 'Type'
            item=dict(id=identifier,label=n['label'],kind=kind,description=n['kind'])
            if kind=='Subdomain':item['parent']=model.topic_domain[identifier]
            if kind=='Type':item['parent']=n['topic']
            nodes[identifier]=item
            aliases[n['kind'],n.get('source_id',identifier)].add(identifier)
    source_owners={}
    fact_owners={}
    for n in model.entities.values():
        owner=next((t['id'] for t in sorted(model.types.values(),key=lambda t:t['id']) if n['id'] in t['entities']),None)
        if owner:
            (fact_owners if n['kind']=='Fact' else source_owners)[n['source_id']]=owner
    # Provenance without ontology evidence gets a genuine four-level fallback tree.
    fallback=[dict(id='provenance-domain',label='Retained provenance',kind='Domain'),
              dict(id='provenance-topic',label='Wiki & bench',kind='Subdomain',parent='provenance-domain'),
              dict(id='provenance-type',label='Unassigned evidence',kind='Type',parent='provenance-topic')]
    nodes.update((n['id'],n) for n in fallback)
    available={}
    undated=[]
    for n in lineage['nodes']:
        if n['stage']==0:
            m=month(n.get('date'))
            if m:available[n['id']]=m
            else:undated.append(n['source_id'])
    dated=sorted(set(available.values()))
    months=[]
    if dated:
        year,number=map(int,dated[0].split('-'))
        while f'{year:04d}-{number:02d}'<=dated[-1]:
            months.append(f'{year:04d}-{number:02d}')
            year,number=(year+1,1) if number==12 else (year,number+1)
    expected={f'{i:02d}-{m}' for i,m in enumerate(months,1)}
    stale=[p.name for p in output.glob('*/graph.json') if p.parent.name not in expected]
    if stale:
        raise ValueError('Output contains stale snapshots; choose an empty output directory.')
    # A compiled statement appears only when ALL its supporting sources are available.
    for n in lineage['nodes']:
        if n['stage']!=0:
            ids=n.get('evidence_node_ids',['source:'+cid for cid in n.get('evidence_ids',[])])
            if ids and all(cid in available for cid in ids):
                available[n['id']]=max(available[cid] for cid in ids)
        item={k:v for k,v in n.items() if k not in ('stage','evidence_ids','status')}
        sid=n.get('source_id')
        owner=source_owners.get(sid) if n['stage']==0 else fact_owners.get(sid)
        if not owner:
            owner=next((source_owners[cid] for cid in n.get('evidence_ids',[]) if cid in source_owners),None)
        item['parent']=owner or 'provenance-type'
        nodes[n['id']]=item
        if n.get('version_id'):
            aliases['WikiEvidence',n['version_id']].add(n['id'])
        elif sid:
            aliases[n['kind'],sid].add(n['id'])
            if n['kind']=='Session':aliases['Conversation',sid].add(n['id'])
    # Period aggregates cite positive examples, not necessarily their denominator.
    # Delay them until the current archive's entire comparison population exists.
    aggregates={'conversation_count','peak_hour','chat_style','friction','dominant_model','dominant_topic','topic_share'}
    for n in lineage['nodes']:
        if n['stage']!=2 or n.get('metric') not in aggregates or n['id'] not in available:
            continue
        start,end=month(n.get('period_start')),month(n.get('period_end'))
        if not start or not end:continue
        scope=n.get('scope') or 'all'
        population=[s for s in lineage['nodes'] if s['stage']==0 and s['kind']=='Conversation'
            and s['id'] in available and start<=available[s['id']]<=end
            and (scope=='all' or scope=='source: '+str(s.get('origin')))]
        if population:
            boundary=max(available[s['id']] for s in population)
            available[n['id']]=max(available[n['id']],boundary)
            available['observation:'+n['source_id']]=available[n['id']]
    edges={}
    def add(a,b,kind,**extra):
        if a and b and a!=b:edges[a,b,kind]=dict(source=a,target=b,kind=kind,**extra)
    for e in raw_edges:
        left=set().union(*(aliases[label,e['a']] for label in e['al']))
        right=set().union(*(aliases[label,e['b']] for label in e['bl']))
        for a in left:
            for b in right:
                if e['kind']=='IN_TOPIC' and a in model.types and b!=model.types[a]['topic']:continue
                # A repeated pattern/habit has a topic-scoped type in each topic.
                # Connect a source only to the types that actually contain it.
                if a in model.types and nodes[b].get('kind') in ('Conversation','Session') and nodes[b]['source_id'] not in model.types[a]['_sources']:continue
                if b in model.types and nodes[a].get('kind') in ('Conversation','Session') and nodes[a]['source_id'] not in model.types[b]['_sources']:continue
                add(a,b,e['kind'])
    for e in lineage['edges']:
        if e['derived']:add(e['source'],e['target'],e['kind'],derived=True)
    output.mkdir(parents=True,exist_ok=True)
    profile=dict(rootLabel='Prompt Archaeology',nodePalette={
        'Domain':'#315e49','Subdomain':'#5b7d6b','Type':'#8ea698',
        'Conversation':'#6586a0','Session':'#557c91','Fact':'#a08758',
        'Observation':'#9a9b72','BenchTask':'#7c6996'},
        edgePalette={'SUPERSEDED_BY':'#a07839','CONTRADICTS':'#ac5349','DERIVED_FROM':'#315e49'})
    (output/'_profile.json').write_text(json.dumps(profile,indent=2)+'\n')
    for i,m in enumerate(months,1):
        included={identifier for identifier,start in available.items() if start<=m}
        dated_sources={n['source_id'] for n in lineage['nodes'] if n['stage']==0 and n['id'] in included}
        included.update(identifier for identifier,n in model.types.items() if n['_sources'] & dated_sources)
        for identifier in list(included):
            parent=nodes[identifier].get('parent')
            while parent:
                included.add(parent);parent=nodes[parent].get('parent')
        selected=[e for e in edges.values() if e['source'] in included and e['target'] in included]
        snapshot=dict(name='Prompt Archaeology · '+m,nodes=[nodes[k] for k in sorted(included)],edges=sorted(selected,key=lambda e:(e['source'],e['target'],e['kind'])))
        folder=output/f'{i:02d}-{m}';folder.mkdir(exist_ok=True)
        (folder/'graph.json').write_text(json.dumps(snapshot,indent=2,ensure_ascii=False)+'\n')
    summary=dict(months=months,undated_sources=sorted(undated),excluded_nodes=sorted(n['id'] for n in lineage['nodes'] if n['id'] not in available),
        semantics='Retrospective cumulative evidence slices. Current ontology grouping is fixed; compilation dates and generation ordering are not recoverable from conversation dates. Undated or incompletely dated evidence is excluded.')
    (output/'README.md').write_text('# Snapshot semantics\n\n'+summary['semantics']+'\n\n'+json.dumps(summary,indent=2)+'\n')
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store',type=Path,default=Path(__file__).resolve().parents[1]/'demo/store')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(export(args.store,args.output),indent=2))

"""Read-only provenance projection. Derived associations never masquerade as facts."""
from collections import defaultdict
import json

NOTES = [
    'Arrows follow evidence flow (source → consumer); stored DERIVED_FROM and EVIDENCED_BY point in the reverse direction.',
    'Observation nodes project a stored wiki compilation, not a new extraction or model inference.',
    'SHARED_SOURCE is a deterministic association: fact and bench task cite the same source ID. It does not imply the fact created the task.',
    'LANDED_AS follows a proposed statement to later decided wording and retains both sources.',
    'Conflicts are annotations, excluded from upstream/downstream traversal.',
]


def build_lineage(db):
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

    for row in db.execute('MATCH(c) WHERE c:Conversation OR c:Session RETURN c.id AS id,coalesce(c.title,c.prompt,c.id) AS title,c.created_at AS date,c.source AS origin,labels(c) AS labels'):
        add('source:'+row['id'],row['title'],0,source_id=row['id'],date=row['date'],
            kind='Session' if 'Session' in row['labels'] else 'Conversation',retained=False,origin=row['origin'])
    facts = {r['p']['id']:r['p'] for r in db.execute('MATCH(f:Fact) RETURN properties(f) AS p')}
    for row in db.execute('MATCH(f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) RETURN f.id AS fact,e.id AS vid,e.cid AS cid,e.payload AS payload ORDER BY fact,cid,vid'):
        cid=row['cid']
        if not cid:
            continue
        saved=json.loads(row['payload'] or '{}').get('conversation',{})
        identifier='evidence:'+row['vid']
        add(identifier,saved.get('title') or cid,0,source_id=cid,date=saved.get('created_at'),
            kind='Conversation',retained=True,version_id=row['vid'],version_fact=row['fact'],origin=saved.get('source'))
        versioned.add((row['fact'],cid))
        evidence[row['fact']].add(cid)
        evidence_nodes[row['fact']].add(identifier)
    for row in db.execute('MATCH(f:Fact)-[:EVIDENCED_BY]->(c) RETURN f.id AS fact,c.id AS cid'):
        if (row['fact'],row['cid']) not in versioned and 'source:'+str(row['cid']) in nodes:
            evidence[row['fact']].add(row['cid'])
            evidence_nodes[row['fact']].add('source:'+row['cid'])
    relations=db.execute('MATCH(a:Fact)-[r:SUPERSEDED_BY|CONTRADICTS|LANDED_AS]->(b:Fact) RETURN a.id AS a,b.id AS b,type(r) AS kind')
    superseded={r['a'] for r in relations if r['kind']=='SUPERSEDED_BY'}
    for fid,f in sorted(facts.items()):
        sources=sorted(evidence[fid])
        label=f.get('statement') or fid
        status='superseded' if fid in superseded or f.get('active') is False else f.get('status','current')
        add('fact:'+fid,label,2,source_id=fid,kind='Fact',status=status,commitment=f.get('commitment','unknown'),page=f.get('page'),evidence_ids=sources,evidence_node_ids=sorted(evidence_nodes[fid]),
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
    return {'nodes':list(nodes.values()),'edges':list(edges.values()),'notes':NOTES}

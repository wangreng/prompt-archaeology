"""Local schema and reproducible lexical graph materialization; no provider access."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import os

from .store import Store

KEYS = {label: 'id' for label in ('Conversation', 'Session', 'Turn', 'Revision', 'TaskIntent', 'Topic', 'Pattern', 'Model', 'ModelEra', 'Profile', 'Project', 'Tool', 'LocalAgentFile', 'BenchTask')}
KEYS['Habit'] = 'name'


def ensure_schema(db):
    constraints = db.execute('SHOW CONSTRAINTS')
    existing = {(tuple(c['labelsOrTypes'] or []), tuple(c['properties'] or [])) for c in constraints if c['type'] in ('UNIQUENESS','NODE_PROPERTY_UNIQUENESS','NODE_UNIQUENESS','NODE_KEY')}
    pending = [(label, key) for label, key in KEYS.items() if ((label,), (key,)) not in existing]
    # Validate all keys before dropping any index; never deduplicate user data silently.
    for label, key in pending:
        duplicates = db.execute(f'MATCH(n:{label}) WHERE n.{key} IS NOT NULL WITH n.{key} AS value,count(n) AS n WHERE n>1 RETURN n LIMIT 1')
        if duplicates:
            raise ValueError(f'Duplicate {label}.{key} values; resolve them before schema migration')
    indexes = db.execute('SHOW INDEXES')
    db.begin()
    try:
        for label, key in pending:
            for index in indexes:
                if index['type']=='RANGE' and index['labelsOrTypes']==[label] and index['properties']==[key] and not index['owningConstraint']:
                    name = index['name'].replace('`', '``')
                    db.execute(f'DROP INDEX `{name}`')
            db.execute(f'CREATE CONSTRAINT {label.lower()}_key IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE')
        db.vector_index(384)
        db.execute('CREATE FULLTEXT INDEX turn_text IF NOT EXISTS FOR (t:Turn) ON EACH [t.text]')
        db.execute('CREATE FULLTEXT INDEX user_turn_text IF NOT EXISTS FOR (t:SearchTurn) ON EACH [t.text]')
        db.execute("CREATE VECTOR INDEX user_turn_embeddings IF NOT EXISTS FOR (t:SearchTurn) ON (t.embedding) OPTIONS {indexConfig: {`vector.dimensions`:384, `vector.similarity_function`:'cosine'}}")
        db.commit()
    except Exception:
        db.rollback()
        raise


def materialize_lexical(db):
    """Caller owns the transaction. NEXT stays within one conversation."""
    db.execute('MATCH(t:SearchTurn) REMOVE t:SearchTurn')
    db.execute('MATCH(:Conversation)-[:CONTAINS]->(t:Turn) WHERE coalesce(t.role,"user")="user" SET t:SearchTurn')
    rows = db.execute('MATCH(c:Conversation)-[:CONTAINS|HAS_TURN]->(t:Turn) RETURN DISTINCT c.id AS cid,t.id AS tid,coalesce(t.byte_offset,t.position) AS position ORDER BY cid,position,tid')
    groups = defaultdict(list)
    for row in rows:
        if row['position'] is not None:
            groups[row['cid']].append(row['tid'])
    db.execute('MATCH()-[r:NEXT]->() DELETE r')
    pairs = [{'a': a, 'b': b} for turns in groups.values() for a, b in zip(turns, turns[1:])]
    if pairs:
        db.execute('UNWIND $pairs AS pair MATCH(a:Turn {id:pair.a}),(b:Turn {id:pair.b}) MERGE(a)-[:NEXT]->(b)', {'pairs': pairs})
    ids = [r['id'] for r in db.execute('MATCH(c:Conversation) RETURN c.id AS id ORDER BY id')]
    parent = {cid: cid for cid in ids}
    def find(cid):
        while parent[cid] != cid:
            parent[cid] = parent[parent[cid]]
            cid = parent[cid]
        return cid
    for edge in db.execute('MATCH(a:Conversation)-[:CONTAINS]->(:Turn)-[:SIMILAR_TO]->(:Turn)<-[:CONTAINS]-(b:Conversation) RETURN DISTINCT a.id AS a,b.id AS b'):
        a, b = find(edge['a']), find(edge['b'])
        parent[max(a, b)] = min(a, b)
    communities = {cid: 'community-' + sha256(find(cid).encode()).hexdigest()[:12] for cid in ids}
    if communities:
        db.execute('UNWIND $rows AS row MATCH(c:Conversation {id:row.id}) SET c.community_id=row.community', {'rows': [{'id': cid, 'community': community} for cid, community in communities.items()]})
    task_members = defaultdict(Counter)
    for row in db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN DISTINCT c.id AS cid,t.id AS tid'):
        task_members[row['tid']][communities[row['cid']]] += 1
    db.execute('MATCH(t:TaskIntent) SET t.community_id=null')
    for tid, counts in task_members.items():
        community = min(counts, key=lambda c: (-counts[c], c))
        db.execute('MATCH(t:TaskIntent {id:$id}) SET t.community_id=$community', {'id': tid, 'community': community})
    return {'next_edges': len(pairs), 'communities': len(set(communities.values()))}


def backfill_user_embeddings(db, embedder=None, session=None):
    """Batch missing local-session user vectors, preserving existing vectors."""
    rows = db.execute('MATCH(s:Session)-[:CONTAINS]->(t:Turn) WHERE ($session IS NULL OR s.id=$session) AND coalesce(t.role,"user")="user" AND t.embedding IS NULL RETURN DISTINCT t.id AS id,t.text AS text ORDER BY id', {'session': session})
    if not rows:
        return 0
    if embedder is None:
        from .search import local_embedder
        embedder = local_embedder()
    for offset in range(0, len(rows), 64):
        batch = rows[offset:offset+64]
        vectors = embedder.embed([row['text'][:8000] for row in batch])
        updates = [{'id': row['id'], 'vector': [float(v) for v in vector]} for row, vector in zip(batch, vectors, strict=True)]
        db.execute('UNWIND $rows AS row MATCH(t:Turn {id:row.id}) SET t.embedding=row.vector', {'rows': updates})
    return len(rows)


def migrate(store, ontology=None):
    """Idempotent local upgrade; preview loading is explicit and opt-in."""
    from .profile import build_profile, load_profile
    with Store(store) as db:
        ensure_schema(db)
        old = load_profile(db)
        backfill_user_embeddings(db)
        from .ingest import rebuild_similarity
        rebuild_similarity(db)
        profile = build_profile(db, old['timezone'] if old else 'UTC')
        if ontology:
            if 'ontology' not in os.getenv('RELATE_PREVIEW', '').split(','):
                raise ValueError('Loading an ontology requires RELATE_PREVIEW=ontology')
            db.execute('CALL db.ontology.set($document)', {'document': Path(ontology).read_text()})
        return {'conversations': profile['total'], 'habits': len(profile['habits']), 'topics': len(profile['topics']), 'ontology_loaded': bool(ontology)}

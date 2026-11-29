"""Read-only hybrid recall: local embeddings, native SEARCH and Cypher RRF."""
from functools import lru_cache
import re
from importlib.resources import files
from .ingest import EMBED_MODEL
from .local_agents import redact


@lru_cache(maxsize=1)
def local_embedder():
    from fastembed import TextEmbedding
    return TextEmbedding(EMBED_MODEL, threads=2)


def search(db, text, limit=10, embedder=None):
    text = redact(text.strip())
    if not text:
        return []
    if len(text) > 500 or not 1 <= limit <= 50:
        raise ValueError('Search accepts up to 500 characters and 1–50 results')
    vector = [float(v) for v in next(iter((embedder or local_embedder()).embed([text])))]
    query = files('pa').joinpath('queries', 'hybrid_search.cypher').read_text()
    # Keep identifier underscores; let the index analyzer tokenize Unicode runs.
    # Only reserved Boolean words need quoting (multi-token phrases are unsupported).
    keywords = ' OR '.join(f'"{word}"' if word.upper() in {'AND', 'OR', 'NOT'} else word
                             for word in re.findall(r'\w+', text))
    if not keywords:
        vector_channel, rest = query.split('  UNION ALL', 1)
        _, fusion = rest.split('}\n', 1)
        query = vector_channel + '}\n' + fusion
    rows = db.execute(query, {'text': keywords, 'vector': vector, 'candidates': max(30, limit * 3), 'limit': limit})
    for row in rows:
        row['tasks'] = [task for task in row['tasks'] if task['id'] is not None]
        row['neighbors'] = [neighbor for neighbor in row['neighbors'] if neighbor['id'] is not None]
    return rows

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


def _format_keywords(terms, max_terms=100):
    cleaned = []
    seen = set()
    for term in terms:
        for word in re.findall(r'\w+', str(term or '')):
            key = word.casefold()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(f'"{word}"' if word.upper() in {'AND', 'OR', 'NOT'} else word)
    if len(cleaned) > max_terms:
        half = max_terms // 2
        cleaned = cleaned[:half] + cleaned[-(max_terms - half):]
    return ' OR '.join(cleaned)


def _embedding_windows(text, window=500, step=450):
    if len(text) <= window:
        return [text]
    windows = []
    pos = 0
    while pos + window < len(text):
        windows.append(text[pos:pos + window])
        pos += step
    tail = text[-window:]
    if not windows or windows[-1] != tail:
        windows.append(tail)
    return windows


def _clean_rows(rows):
    for row in rows:
        row['tasks'] = [task for task in row['tasks'] if task['id'] is not None]
        row['neighbors'] = [neighbor for neighbor in row['neighbors'] if neighbor['id'] is not None]
    return rows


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
    keywords = _format_keywords(re.findall(r'\w+', text), max_terms=200)
    if not keywords:
        vector_channel, rest = query.split('  UNION ALL', 1)
        _, fusion = rest.split('}\n', 1)
        query = vector_channel + '}\n' + fusion
    rows = db.execute(query, {'text': keywords, 'vector': vector, 'candidates': max(30, limit * 3), 'limit': limit})
    return _clean_rows(rows)


def search_recall(db, text, limit=10, embedder=None, keyword_terms=None, max_chars=2000):
    """Long-prompt hybrid search for recall: full-prompt lexical terms + windowed embeddings + error status."""
    text = redact(text.strip())
    if not text:
        return {'rows': [], 'degraded': False, 'error': None}
    if len(text) > max_chars or not 1 <= limit <= 50:
        raise ValueError(f'Search accepts up to {max_chars} characters and 1–50 results')

    full_query = files('pa').joinpath('queries', 'hybrid_search.cypher').read_text()
    vector_channel, rest = full_query.split('  UNION ALL', 1)
    _, fusion = rest.split('}\n', 1)
    vector_query = vector_channel + '}\n' + fusion
    fulltext_query = 'CALL () {\n' + rest.lstrip('\n')

    terms = re.findall(r'\w+', text) if keyword_terms is None else list(keyword_terms)
    keywords = _format_keywords(terms)
    candidates = max(30, limit * 3)
    windows = _embedding_windows(text)

    degraded = False
    error = None
    vectors = []
    try:
        emb = embedder or local_embedder()
        vectors = [[float(v) for v in vec] for vec in emb.embed(windows)]
    except Exception as err:
        degraded = True
        error = f'{type(err).__name__}: {err}' if str(err) else type(err).__name__

    if not vectors:
        rows = []
        if keywords:
            try:
                rows = _clean_rows(db.execute(fulltext_query, {'text': keywords, 'candidates': candidates, 'limit': limit}))
            except Exception as ft_err:
                ft_msg = f'{type(ft_err).__name__}: {ft_err}' if str(ft_err) else type(ft_err).__name__
                error = f'{error}; fulltext failed: {ft_msg}' if error else ft_msg
        return {'rows': rows, 'degraded': True, 'error': redact(error) if error else 'Search unavailable'}

    try:
        first_query = full_query if keywords else vector_query
        first_rows = _clean_rows(db.execute(first_query, {'text': keywords, 'vector': vectors[0], 'candidates': candidates, 'limit': limit}))
        if len(vectors) == 1:
            return {'rows': first_rows, 'degraded': degraded, 'error': redact(error) if error else None}

        merged = {row['id']: dict(row) for row in first_rows}
        for vec in vectors[1:]:
            win_rows = _clean_rows(db.execute(vector_query, {'vector': vec, 'candidates': candidates, 'limit': limit}))
            for row in win_rows:
                cid = row['id']
                existing = merged.get(cid)
                if existing is None:
                    merged[cid] = dict(row)
                    continue
                old_vscore = existing.get('vector_score')
                new_vscore = row.get('vector_score')
                if new_vscore is not None and (old_vscore is None or new_vscore > old_vscore):
                    existing['vector_score'] = new_vscore
                    existing['vector_rank'] = row.get('vector_rank')
                    if existing.get('fulltext_rank') is None:
                        existing['turn_id'] = row['turn_id']
                        existing['excerpt'] = row['excerpt']
                elif row.get('vector_rank') is not None and (existing.get('vector_rank') is None or row['vector_rank'] < existing['vector_rank']):
                    existing['vector_rank'] = row['vector_rank']
                vr = existing.get('vector_rank')
                fr = existing.get('fulltext_rank')
                existing['score'] = (1.0 / (60 + vr) if vr is not None else 0.0) + (1.0 / (60 + fr) if fr is not None else 0.0)
        rows = sorted(merged.values(), key=lambda r: (-float(r.get('score') or 0.0), r['id']))[:limit]
        return {'rows': rows, 'degraded': degraded, 'error': redact(error) if error else None}
    except Exception as err:
        degraded = True
        error = f'{type(err).__name__}: {err}' if str(err) else type(err).__name__
        return {'rows': [], 'degraded': True, 'error': redact(error)}

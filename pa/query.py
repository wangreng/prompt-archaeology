from importlib.resources import files

NAMES = ('retries', 'revisits', 'corrections', 'profile', 'retry-chain')


def query_text(name):
    if name not in NAMES:
        raise ValueError('Unknown query')
    return files('pa').joinpath('queries',name+'.cypher').read_text()


def run_query(db, name, task=''):
    return db.execute(query_text(name), {'task':task})

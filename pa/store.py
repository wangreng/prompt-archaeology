from pathlib import Path
import relate


class Store:
    def __init__(self, path, read_only=False):
        self.path = Path(path).expanduser().resolve()
        if not read_only:
            self.path.mkdir(parents=True, exist_ok=True)
        self.conn = relate.connect(str(self.path), read_only=read_only)

    def execute(self, query, params=None):
        return self.conn.execute(query, params or {}).data()

    def begin(self):
        self.conn.autocommit = False

    def commit(self):
        self.conn.commit()
        self.conn.autocommit = True

    def rollback(self):
        self.conn.rollback()
        self.conn.autocommit = True

    def vector_index(self, dimensions):
        self.execute("CREATE VECTOR INDEX turn_embeddings IF NOT EXISTS FOR (t:Turn) ON (t.embedding) OPTIONS {indexConfig: {`vector.dimensions`:$dims, `vector.similarity_function`:'cosine'}}", {'dims': dimensions})

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.conn.close()

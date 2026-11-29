from pa.store import Store


def test_persisted_graph_and_vector_search(tmp_path):
    with Store(tmp_path / 'graph') as db:
        db.execute('CREATE (a:Turn {id:$id, embedding:$v})-[:SIMILAR_TO {score:1.0}]->(:Turn {id:"b", embedding:$v})', {'id':'a', 'v':[1.,0.,0.]})
        db.vector_index(3)
    with Store(tmp_path / 'graph') as db:
        assert db.execute('MATCH ()-[r:SIMILAR_TO]->() RETURN count(r) AS n')[0]['n'] == 1
        rows = db.execute("CALL db.index.vector.queryNodes('turn_embeddings',2,$v) YIELD node,score RETURN node.id AS id,score", {'v':[1.,0.,0.]})
        assert len(rows) == 2
        assert rows[0]['score'] == 1.0

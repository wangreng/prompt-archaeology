# Decisions

## M1: Python + embedded Relate 1.4.0

The installed CLI and PyPI `relate-db==1.4.0` both work. The top-level skill's
"pending PyPI publication" note is stale: the wheel installs and embeds the engine.
Use Python 3.11+, ijson streaming, FastEmbed local embeddings, Flask, and plain HTML.
No database server, hosted graph, frontend build, or API key is needed to view a demo.

The spike created nodes and a relationship, wrote a 3-dimensional vector index,
queried exact nearest neighbours (score 1.0), closed the store, reopened it, and
verified the relationship and index. This is covered by `tests/test_store.py`.
Relate vector search is an exact scan, not ANN; its cosine score is rebounded to
[0,1], with orthogonal vectors at 0.5. Connections are thread-affine; the local
web server uses request-local read-only connections and a single request thread.

## Milestone verification

M1 and M2 use a small synthetic spike store and status page; the final 70-conversation
fixture and comparison UI arrive in M4 and M3 respectively. Screenshots at these
early milestones verify the runnable skeleton, not completed product behavior.

## Privacy

Private exports and all derived data stay outside this checkout. Cache files live
inside the selected store directory. Only generated, English synthetic material
may enter demo/. The private report is written outside the repository.

# Relate 1.4.0 capability verification

Verified against both `relate --version` (v1.4.0) and the pinned Python distribution
`relate-db==1.4.0`. These are executable integration checks, not inferred support
from the Cypher 25 label. Run `uv run pytest tests/test_ontology.py tests/test_search.py -q`.

| Feature | Observed behavior | Application use |
| --- | --- | --- |
| `CREATE CONSTRAINT … REQUIRE n.id IS UNIQUE` | Rejects duplicate IDs. Existing plain RANGE indexes must be removed first. | Preflight duplicate detection, transactional index replacement; keys also include Habit.name. |
| `CREATE VECTOR INDEX` and vector `SEARCH` | Returns ordered cosine scores; identical vector = 1, orthogonal = 0.5. | Existing 384-dimensional local embeddings. Relate uses exact scans, not HNSW. |
| `CREATE FULLTEXT INDEX … ON EACH [t.text]` and full-text `SEARCH` | Returns keyword hits, including turns with no vector. | `turn_text` plus `user_turn_text` over the user-only `SearchTurn` label. |
| Scoped `CALL () { … UNION ALL … }`, ordering, collect/unwind | Both ranked lists can be combined into a native RRF query. | One statement returns ranked conversations, tasks and one-hop history neighbors. |
| Quantified relationship `-[:RETRIED_AS]->{1,12}` | Enumerates bounded multi-hop chains. | Retry-chain query, maximum twelve hops and 100 result rows. |
| `SHORTEST 1` | Chooses one shortest path per endpoint pair. Filtering after selection can hide a longer valid path behind an unverified shortcut. | Inline `{intent_verified:true}` prevents the shortcut from participating. |
| `RELATE_PREVIEW=ontology`, `db.ontology.set/get` | Native validation and persisted YAML round-trip work with OGS 1.1.0. | Demo stores `docs/ontology.yaml`; private migration can load it explicitly. |
| `db.schema.nodeTypeProperties()` | Returns inferred property/type information. | CLI/MCP inspection recipe. |

No fallback syntax was needed for SEARCH, QPP or SHORTEST on this wheel. The
ontology document is a query-steering schema; only stable primary-key uniqueness
is automatically enforced. `db.ontology.apply()` is intentionally not part of
migration because connector properties and partial sessions evolve independently
of the complete semantic blueprint.

Communities are deterministic weakly connected components calculated locally from
persisted `SIMILAR_TO` edges. They are not a native GDS/Louvain invocation. Isolated
conversations receive singleton communities. IDs are hashes of the smallest member
ID, so an unchanged graph is stable; component merges can change IDs.

Both hybrid indexes are scoped to the derived `SearchTurn` label (retained user
turns with Conversation ownership), so assistant replies and orphan turns cannot
consume candidate slots. Query text is submitted as a POST JSON body, avoiding
raw prompt text in HTTP access-log URLs. Keyword input retains safe Unicode/identifier runs and quotes only
reserved Boolean operators; punctuation-only input uses the vector channel. Local session
follow-ups receive batched embeddings during sync, and migration backfills missing
user vectors without replacing existing vectors or calling a provider. Search
links open the exact user turn, including conversations without assigned tasks.
Task graphs include all task conversations; only the all-communities view is
capped at 200 recent conversations.

Hybrid recall fuses candidate lists at the **turn** level, then keeps each
conversation's strongest turn. Equal RRF contributions use a constant of 60 and
one-based ranks. Candidate lists contain `max(30,3*limit)` turns each, at most 150.
Task/neighbor expansion uses optional matches so unclassified conversations remain
searchable. A graph neighbor is context, not another independently ranked hit.
All query text is passed as a parameter; result text is rendered as text, not HTML.

The committed demo is synthetic. Browser acceptance is
`PA_TEST_URL=http://127.0.0.1:8133 uv run python scripts/browser_m13.py` while the
demo server runs on that port; it checks search, scope switching, date filtering,
reset, community colors, keyboard inspection and mobile document bounds. It
writes `/tmp/m13-search.png`, `/tmp/m13-graph.png`, and `/tmp/m13-mobile.png`.

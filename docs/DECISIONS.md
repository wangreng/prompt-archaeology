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

Private exports and all derived data stay outside this checkout. Cache files live beside
the selected store directory. Only generated, English synthetic material
may enter demo/. The private report is written outside the repository.

## M2: evidence and import rules

The supplied exports omit model identifiers. Do not invent model versions from
calendar dates or assistant prose. Store `unknown`; attribution stays inconclusive.
Turns mean nonempty user messages, not all messages. Correction detection is a
conservative English-prefix heuristic and undercounts other languages and implicit
corrections. Patterns describe initial prompt structure, plus a correction-loop flag.
A changed correction-loop flag alone is not evidence of a changed prompting strategy.

DeepSeek extracts an English task category and first-prompt summary. Only the first
6,000 prompt characters and up to eight 400-character follow-ups are sent. Local
MiniLM embeds task labels and user prompts (input capped at 8,000 characters before
the model's token truncation). This English model has weaker multilingual recall.
Exact task labels merge; nearby task label vectors merge at rebounded cosine >= .94.
Relate vector retrieval writes up to three SIMILAR_TO edges per initial prompt.
EVOLVED_FROM links adjacent conversations in chronological order, newer to older.

Model attribution requires known different models, prompt cosine >= .92, fewer
user turns and no increase in corrections. User attribution requires the same known
model, changed initial structure and fewer corrections. Other cases are inconclusive.
These rules describe signals, never causal proof or measured output quality.

Extraction caches live in `<store>.pa-cache/`, outside the Relate directory: the
engine refuses a nonempty uninitialized store. A content/config hash caches results;
conversation fingerprints skip unchanged records. Import uses bounded batches and
one JSON conversation in memory per stream step, not a whole export. Reimports
replace changed conversations transactionally and rebuild chronological edges.
The Python wheel requires DB-API transactions (`autocommit=False`, `commit()`),
although the installed top-level skill shows a nonworking `execute('BEGIN')` example.

An initial synthetic run fragmented common task families because extraction labels
included details such as SQL dialects and React component types. Transparent aliases
now normalize nine common families before vector clustering; all other categories
keep their extracted labels. Existing labels are consolidated on rerun. This groups
similar kinds of work, not necessarily identical tasks; the UI exposes the actual
prompts and retains conservative attribution thresholds.

## M3: local comparison page

One restrained page uses a task index, earliest/latest prompt columns, a dated
conversation timeline, the rule explanation, and three expandable query panels.
System sans/mono typography, warm neutral surfaces, thin dividers, and one forest
accent keep the emphasis on evidence. Narrow screens stack the comparison columns.

The comparison classifies endpoints directly; the attribution query counts adjacent
EVOLVED_FROM pairs across all tasks. Both are labeled to avoid confusing the two.
Only named queries are exposed over HTTP. Jinja escapes source text; query tables
use textContent. The local server sends no-store and a restrictive content policy.

## M4: review fixes and reproducibility

First occurrence wins for duplicate IDs within a run, including unchanged records;
this prevents overlapping export revisions from alternating on rerun. Put the
preferred export first. Provider/model changes require a fresh store to reclassify
unchanged conversations; the extraction cache itself keys on provider configuration.
Cache directories are owner-only, existing cache entries are restricted on open,
and unique private temporary files publish JSON atomically across worker threads.
The server accepts only localhost/loopback Host values to prevent DNS rebinding.

The supplied synthetic generator needed names/contact placeholders removed. Two
SQL records are explicit controlled repeats, documented in demo/README_GEN.md.
The final persisted store was built fresh from the sanitized fixture, not a graph
containing deleted unsanitized records. No extraction cache is committed.

Privacy verification scans decoded graph properties instead of interpreting random
compressed bytes as Unicode. Raw substring inspection of the lockfile flagged only
the framework's package archive names; credential matching requires a token boundary.
Screenshots are captured solely from the verified synthetic graph.

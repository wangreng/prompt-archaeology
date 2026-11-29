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

The supplied exports omit model identifiers. Preserve `unknown`, but derive a
separate, explicitly inferred release era from creation date. Public release sources
and boundaries are in MODEL_ERAS.md. An era is availability context, never proof of
the model selected; inferred verdicts are labeled accordingly.

Turns mean nonempty user messages. DeepSeek labels every follow-up as correction,
refinement, or new-question, including Chinese. It analyzes the initial request in
a separate call so later refinements cannot rewrite the initial task or patterns.
Labels are schema-checked for exact coverage and cached privately. Small batches
subdivide on malformed label arrays; no missing labels silently default.

Verified grouping requires both an LLM match of operation/target/deliverable and
rebounded cosine >= .88 on English intent embeddings. Complete-link groups require
this for every member pair; top-eight candidate retrieval limits recall rather than
weakening matching. Only verified groups produce EVOLVED_FROM. Raw/offline task
aliases remain useful for navigation but cannot create verified comparisons.
SIMILAR_TO is rebuilt from a Conversation-only vector index, preserving incoming
links after updates and preventing follow-ups from consuming candidate slots.

Attribution uses initial-summary similarity >= .92, fewer turns and no increase in
corrections for a model-change signal. Same-model prompting signals require changed
initial structure and fewer corrections. Unknown models use inferred eras when
available, with an explicit verdict suffix. These are hypotheses, not causal proof.

Extraction caches live in `<store>.pa-cache/`, outside the Relate directory: the
engine refuses a nonempty uninitialized store. A content/config hash caches results;
conversation fingerprints skip unchanged records. Import uses bounded batches and
one JSON conversation in memory per stream step, not a whole export. Reimports
replace changed conversations transactionally and rebuild chronological edges.
The Python wheel requires DB-API transactions (`autocommit=False`, `commit()`),
although the installed top-level skill shows a nonworking `execute('BEGIN')` example.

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
preferred export first. Provider/model changes invalidate verified analysis fingerprints; cached requests
are also keyed by provider configuration.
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

## M5: coherent histories and visible relationships

Keep the production .88 pairwise threshold and complete-link clustering. Instead of
merging different deliverables by topic, repeat each concrete synthetic task eight
times. Use disclosed synthetic-author annotations for this controlled fixture;
production imports continue to use LLM judgments. The demo builder uses the same
embedding and graph pipeline and cannot overwrite an existing directory.

Persist the chosen threshold in an AnalysisSettings node. An omitted threshold
means reuse that setting (or migrate the highest verified legacy task threshold,
otherwise .88 for a new store), including automatic ingestion
rebuilds. Read-only evolution/attribution queries explicitly require verified edges
and tasks, so legacy missing flags cannot inflate results.

A fresh chat within 24 hours of last activity after at least eight turns or three
corrections is a restart regardless of the new chat length. Last message timestamps
are preferred, followed by export updated_at and then creation time for older stores.
Overlapping conversations cannot imply improvement. The latest adjacent restart
overrides long-range endpoint improvement, without requiring model metadata. Identical requests
within 24 hours never imply model/prompt improvement even below that threshold.

Rank endpoint contrasts by meaningful verdict and changed corrections/turns; keep
singletons accessible under collapsed Unmatched. The selected-task SVG uses a
parameterized UNION query over real graph nodes and relationships. Pattern links and
similarity links cannot cross the selected task boundary. Positions show ordered
history, not proportional elapsed time; labels expose dates, counts and models.

## M6: explicit credentials and public documentation

Remove automatic credential discovery. Online analysis accepts only a nonblank
`PA_LLM_API_KEY`, or a readable file explicitly selected with `PA_LLM_KEY_FILE`.
The environment key takes precedence. Missing credentials fail before reading
exports, initializing the store, or loading embeddings, with an offline suggestion.
Offline mode never inspects credential files. Provider URL/model remain configurable.

M6 makes no LLM calls and does not access any previously configured credential file.
Tests block provider HTTP and use synthetic values. README screenshots come from
the existing public demo; model-era inference is disclosed beside the four verdicts.

## M7: retry-first history

Forward RETRIED_AS (≤24h) and REVISITED_AS (>24h) replace EVOLVED_FROM.
Both connect adjacent members of existing tightly verified intent groups.
The gap uses last activity, with an explicit creation-time fallback for older stores;
overlaps are excluded. Retry membership does not imply lower friction or success.
Missing model IDs use inferred ModelEra nodes. Atomic refresh reuses persisted
extraction output and makes no provider requests. Primary and secondary UI panels
show actual stored adjacent pairs, with shared timeline/graph selection.

## M11: descriptive local profile

Profile snapshots use configurable IANA local time (default Asia/Shanghai), persisted
intent embeddings and existing follow-up labels. Deterministic spherical k-means
creates up to ten broad Topics; representative original intent text supplies labels.
Missing vectors remain unclustered. Topics never relax verified history matching.
Conversation ABOUT Topic coexists with ABOUT TaskIntent. Profile HAS_HABIT Habit
stores four measures with evidence counts; the profile query traverses these nodes.
Snapshots are invalidated by import, enrichment or history refresh, including
partial imports. Rebuild explicitly with pa profile after writes.

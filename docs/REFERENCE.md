# Operations, connectors and interpretation

See [preview semantics](PREVIEW.md) before importing.

## Your own Claude export

Export your Claude data and keep `conversations.json` **outside this checkout**.
Do not place real data, private stores, extraction caches, or keys under `demo/`.
Stop a server using the same store before importing. For online ingestion,
**bring your own OpenAI-compatible key**.

```sh
# The demo launcher installed this CLI into .venv.
export PA_LLM_BASE_URL=https://api.your-provider.example/v1
export PA_LLM_MODEL="your-model-name"
export PA_LLM_API_KEY="your-provider-key"
# Replace the placeholders with your provider settings.

.venv/bin/pa ingest "$HOME/exports/conversations.json" \
  --store "$HOME/pa-private/store" --limit 300

# Continue through all supplied files; unchanged records and extractions are reused.
.venv/bin/pa ingest "$HOME/exports/conversations.json" \
  "$HOME/exports/another-conversations.json" --store "$HOME/pa-private/store"

.venv/bin/pa serve --store "$HOME/pa-private/store"
```

Credentials come only from `PA_LLM_API_KEY` or an explicit `PA_LLM_KEY_FILE` you
set to a file you choose. The environment key takes precedence; blank values do
not count as a key. There is **no default key-file path** or automatic credential
discovery. Missing credentials fail immediately with a suggestion to use
`--offline`; offline mode never reads credential files.

`PA_LLM_BASE_URL` and `PA_LLM_MODEL` select any OpenAI-compatible Chat Completions
provider supporting JSON mode. If omitted, the endpoint/model defaults remain
DeepSeek / deepseek-chat; they supply no credentials. Keys are read only at runtime
and never stored in the graph or extraction cache.

**What leaves your machine during ingestion:** baseline extraction sends the title,
up to 6,000 initial-prompt characters and eight 400-character follow-ups. The verified
analysis separately sends up to 8,000 initial-prompt characters and each follow-up
(up to 1,200 characters), in small batches. Candidate matching sends extracted
intents and short prompt excerpts. Your configured provider receives this text.
Serving and querying never call a provider. `--offline` uses coarse title labels;
it does not create verified history chains. Embeddings run locally with
FastEmbed's `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions); weights
download on first ingestion. Verified matching embeds English task intents to
improve matching across languages.

Online ingestion verifies records selected by its input files, limit, and date filter.
The selected similarity threshold is stored in the graph and reused on subsequent
imports; `pa enrich --threshold 0.95` explicitly changes it. Previously analyzed records can participate in intent matching; untouched offline
records are not sent. Explicitly upgrade an entire existing store with:

```sh
.venv/bin/pa enrich --store "$HOME/pa-private/store" --workers 32
```

Options: `--limit N`, `--since 2025-01-01` (inclusive UTC creation date), and
`--workers 1..32` (default 12). A limit applies across all input files, before
unchanged-record skipping. Progress prints counts, never conversation text.
For overlapping exports, the first occurrence of each conversation ID wins within
a run; put the preferred/newer export first. Streaming uses `ijson` and bounded
extraction batches. Cache files live in
`<store>.pa-cache/`; retain them for cheap reruns. Cache directories are owner-only,
and entries are published atomically with owner-only permissions. Provider/model changes trigger verified reanalysis;
unchanged analysis uses private cached results. Failed requests stop the run with
completed conversations preserved; rerun to resume and rebuild verified groups.

Claude exports often omit model metadata. The original model remains **unknown**.
We additionally infer a **release era** from creation date using public Claude
release dates. This is availability context, not identification of the model used.
Attribution based on it is explicitly suffixed **(inferred era)**. See
[release sources and boundaries](MODEL_ERAS.md).

## The graph

```mermaid
flowchart LR
    C[Earlier Conversation] -->|CONTAINS| U[Turn: is_correction]
    C -->|ABOUT| T[Verified TaskIntent]
    C -->|USES_PATTERN| P[Pattern]
    C -->|USED_MODEL, when known| M[Model]
    C -->|DURING_ERA, when model unknown| E[ModelEra: inferred]
    U -->|SIMILAR_TO| U2[Turn]
    C -->|RETRIED_AS: within 24h| C2[Later Conversation]
    C -->|REVISITED_AS: after 24h| C3[Later Conversation]
```

Every pair in a verified intent group must pass intent matching and similarity
≥0.88; complete-link grouping prevents unrelated tasks joining through a neighbour.
Online ingestion uses LLM labels for multilingual correction/refinement/new-question
turns. M7 reuses existing extracted labels without provider calls.

Both history relationships connect adjacent conversations in the same verified
intent group and carry `gap_minutes`, `prompt_similarity`, `turns_delta` and
`corrections_delta`. Deltas are later minus earlier. Retries include no-improvement
controls, regardless of whether the earlier chat meets the “broke” proxy.
Revisits additionally carry `inferred_era_from/to` and `eras_inferred=true`.
Model-era improvement is a hypothesis based on similar requests, changing era,
fewer turns and no increase in corrections; it cannot identify the actual model.

The gap uses earlier last activity when available. Older extracted stores use an
explicitly labeled **creation-time fallback**; overlapping chats receive no history
edge. Exactly 24 hours counts as a retry. Similarity uses initial task summaries;
intent matching uses specific intents. Embedding recall and extracted labels can
miss or misclassify matches. Similarity alone never creates a history edge.

`SIMILAR_TO` retains up to three initial-prompt neighbours above 0.80. Relate
cosine scores are rebounded to [0,1], with orthogonal vectors at 0.5. Vector search
is exact top-k. Pattern and turn data remain available for inspection.

### Upgrade an existing extracted store without a provider

Stop its server first, back up the store, then run:

```sh
.venv/bin/pa refresh --store "$HOME/pa-private/store"
```

This atomic migration reuses persisted extraction output: it replaces legacy
EVOLVED_FROM edges, marks correction turns, and adds inferred ModelEra context
where model IDs are absent. It needs no key, raw export, embedding download or
provider request. It preserves verified intent membership and its similarity
constraints. Repeated refreshes produce the same relationships.

## Queries

```sh
.venv/bin/pa query retries --store demo/store
.venv/bin/pa query revisits --store demo/store
.venv/bin/pa query corrections --store demo/store
.venv/bin/pa query profile --store demo/store
```

1. [retries](../queries/retries.cypher): verified intent → earlier chat → retry →
   same intent, restricted to “broke” proxies, with effort deltas.
2. [revisits](../queries/revisits.cypher): the same intent loop across inferred eras,
   with optional ModelEra nodes and model-era context.
3. [corrections](../queries/corrections.cypher): correction Turn ← earlier chat →
   retry → shared intent; aggregates phrases and subsequent effort deltas.

The [profile query](../queries/profile.cypher) traverses Profile → HAS_HABIT → Habit
and returns values with their evidence counts. It always covers the whole archive.

The three history queries accept `--task` with an ID or exact label; omit it for all tasks. Missing
verification flags exclude an edge. Only named queries are exposed by the
loopback-bound local server, never arbitrary user Cypher.

## Development and reproducibility

```sh
uv sync --extra dev
uv run pytest -q
uv run python scripts/privacy_check.py
python3 demo/gen.py
```

`demo/gen.py` is deterministic. See [`demo/README_GEN.md`](../demo/README_GEN.md) for
provenance and authored scenario labels. Rebuild the exact synthetic scenarios:

```sh
python3 demo/gen.py
.venv/bin/python demo/build_store.py --store /tmp/new-demo-store
```

The output directory must not exist. The builder uses the same local embeddings,
complete-link similarity checks, graph writes and history rules as production,
with disclosed synthetic-author intent/turn annotations instead of a provider.
It refuses inputs that differ from the authored requests. Real imports continue to
use LLM matching; coarse offline labels do not become verified comparisons. The
source JSON is byte-reproducible; Relate storage part names need not be.

Tests exercise real Relate persistence, vector retrieval, ingestion transactions,
rerun deduplication and updates, chronological edges, missing-model behavior,
attribution boundaries, the three queries, HTML escaping, and HTTP routes.
GitHub Actions runs tests, the privacy scan, and demo CLI/HTTP smoke checks.
Headless Chrome desktop/mobile verification is recorded in
[`docs/VERIFICATION.md`](VERIFICATION.md).

## Relate capabilities and AI tools

Built for the Relate by Neo4j hackathon. Uses embedded, persisted Relate 1.4.0;
parameterized Cypher; graph traversal and aggregation; explicit transactions;
property indexes; vector properties, a vector index, and exact nearest-neighbour
retrieval. No Neo4j server or cloud service is required.

**AI tools:** See [AI tools and provenance](AI_TOOLS.md) for the build,
coordination, and review tools. Codex CLI implemented and verified the application.
Antigravity/Gemini supplied the synthetic generator and fixture; its privacy and
signal checks were repaired before publication. DeepSeek extracted task categories
and summaries and labeled multilingual turns during private ingestion.
The final demo uses disclosed synthetic-author labels so it can be rebuilt without
a provider key. FastEmbed / MiniLM generated local embeddings.

**Reused-code disclosure:** started 2026-11-29 with no pre-existing application
code. The synthetic generator was created in parallel for this project. Third-party
runtime libraries are declared in `pyproject.toml`; no external application was
copied. [MIT license](../LICENSE).


Profile charts use the observed month range and mark the current month partial.
Short topic labels use local phrase TF-IDF across intent clusters; hover for the
full representative intent. Friction ranks the share of chats with at least
8 user turns or 3 corrections, with sample counts. Source mix and recorded model
IDs include local-agent sessions. Run pa profile --store DIR to refresh older
snapshots; this needs no LLM or key. Broad topic groups never verify retry links.

## Connectors

### Local agents
`pa sync local-agents --store ~/.local/share/prompt-archaeology/store` imports
local Claude Code (`~/.claude/projects/**/*.jsonl`), Codex CLI
(`~/.codex/sessions/**/rollout-*.jsonl`), and Antigravity CLI
(`~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript*.jsonl`)
logs. Add `--watch` for continuous updates. If the optional `watchdog` package is
installed it uses filesystem events (inotify on Linux); otherwise it polls every
two seconds. Polling also discovers newly created source directories.

No LLM calls or credentials are used. FastEmbed embeds the first user prompt
locally; its model may download on first use. Each source file becomes a session (Antigravity full/compact siblings share one
identity, preferring the full transcript and preserving it if only the compact
sibling remains). Sessions with user prompts become
`Session:Conversation`, linked to `Project`, `Turn`, `Tool`, and actual `Model`
IDs where available. `HAS_TURN` includes assistant/tool-call turns; `CONTAINS`
contains user turns for compatibility with existing conversation metrics and
profiles. Injected Codex context and Antigravity metadata wrappers are excluded
from user prompts. Sync rebuilds the cached profile, preserving its timezone.
Projects are linked only when explicitly logged; artifact URLs are not project
evidence. Tool arguments, tool output, reasoning, and system text are not stored.
Correction labels are an explicit lexical heuristic. Task intents are reused
only from an unambiguous existing exact-prompt graph assignment, never generated
or promoted to a verified relationship. Assistant-only appends preserve existing
semantic analysis; changed user turns invalidate it until explicitly reanalyzed.

Cross-source nearest-prior prompt matches at normalized cosine similarity ≥0.97
produce heuristic `RETRIED_AS` (within 24 hours of previous activity) or
`REVISITED_AS` edges. These carry `intent_verified=false` and remain separate from
verified-intent query results; `pa refresh` preserves/rebuilds them. Matching does
not establish that two tasks are identical or that a model improved.

A private `<store>.local-agents.json` checkpoint beside the store records each
file's hashed identity, byte offset, mtime, stat signature, and consumed-prefix
SHA-256. Unchanged files are skipped without reading their contents. Only new
complete lines are parsed. The prefix hash detects replacement/truncation;
changed files replace their own session. Graph writes commit before atomic
checkpoint writes, with replay-safe IDs, a transactionally stored graph checkpoint, and a process
lock. The digest covers the exact bytes consumed, so concurrent rewrites are
reconciled on the next scan. Source deletion does
not delete imported history. Malformed complete lines are counted and skipped;
incomplete trailing lines wait for the next sync.

API-key/token/password patterns are redacted before graph writes and embeddings.
Pattern-based redaction cannot recognize every possible secret: keep the store
private and inspect it before sharing. This parser is original project code;
no external parser code was adapted. Tests use synthetic fixtures only.

### Chat Archive

Set PA_CHAT_ARCHIVE_TOKEN explicitly, then stop any server using the destination
store and run:

    .venv/bin/pa sync chat-archive --store "$HOME/pa-private/archive-store"

The stateless HTTPS MCP client pages conversation metadata and messages, then uses
local offline ingestion. No LLM key or provider call is involved. Local FastEmbed
weights may download on the first import. Coarse offline groups are not verified
history comparisons; use your own provider for optional later enrichment.

An owner-only checkpoint beside the store records completed revisions. It advances
only after the complete import succeeds; interrupted imports can be retried.
Because the archive filters creation time, each sync reconciles old metadata as
well as the new watermark range, fetching bodies only for changed revisions.
The server has no ID cursor: a full page sharing one timestamp cannot be paged
safely, so sync stops without advancing its checkpoint rather than losing rows.
The archive currently contains only five demo conversations. Its message schema
does not preserve model IDs, so the connector leaves them unknown.

### Browser extension

Load the extension/ directory unpacked at chrome://extensions with Developer mode
enabled. Create a local pairing token for the receiving store:

    .venv/bin/pa pair --store "$HOME/pa-private/browser-store"
    .venv/bin/pa serve --store "$HOME/pa-private/browser-store" --port 8000

Paste the printed token into the extension popup's pairing field. It is a local
installation secret, separate from platform credentials. It lives in an
owner-only file beside the store and in extension-local storage; remove the
pair-token file and pair again to rotate it.

Open a signed-in chat on claude.ai, chatgpt.com or gemini.google.com. DOM mutations
and URL changes trigger a debounced capture after streaming stops. The extension
fetches same-origin internal APIs in that tab and sends normalized messages to the
paired loopback receiver. “Sync open chats now” retries supported open tabs.
Popup rows show last sync, imported revision count and actionable errors.

Platform cookies/session tokens remain transient in the signed-in tab and are
never sent to the local app or stored by the extension. The receiver requires
the pairing token, a loopback peer and a valid extension origin; it rejects
ordinary website origins. It imports offline, deduplicates platform + ID +
updated_at, rejects stale revisions and advances state only after success.
ChatGPT uses the active branch and preserves model_slug; unknown non-Claude
models do not receive Claude release eras.

Internal APIs are unofficial and may change. Parser fixtures and an unpacked
headless Chromium flow are tested; authenticated live platform sessions are not.
Gemini requires source timestamps and a complete RPC response. It fails visibly
instead of silently substituting potentially truncated DOM history; use the file
fallback for historical backfill. Only textual messages are captured; attachment
binaries, hidden reasoning and tool outputs are excluded. Initial local embedding
weights may download. No LLM provider is used by capture or local ingestion.

### File fallbacks

Import historical exports locally, without a provider key or LLM call:

    .venv/bin/pa import chatgpt conversations.json --store "$HOME/pa-private/file-store"
    .venv/bin/pa import chatgpt export.zip --store "$HOME/pa-private/file-store"
    .venv/bin/pa import gemini takeout.zip --store "$HOME/pa-private/file-store"

Gemini also accepts MyActivity JSON, a conversations wrapper, or an extracted
Takeout directory. Claude exports continue to use pa ingest FILE --store DIR
--offline. Local FastEmbed weights may download on the first import.

ChatGPT follows only the active message branch and retains its model_slug.
Ambiguous branches and missing source timestamps stop the import. Text is
preserved; attachment binaries, system/tool messages and hidden reasoning are
excluded. Conversation IDs are namespaced by platform.

JSON is streamed one conversation at a time; Gemini activity is grouped and
sorted in a temporary on-disk database across all matching archive parts. ZIPs
are read without extraction. Private temporary files are removed after success
or failure. The entire export is normalized before graph ingestion starts;
malformed exports therefore cannot partially import. A later graph failure may
leave completed conversations; rerunning uses stable IDs to update them.

Takeout often contains prompts without answers or thread IDs. Counts report
missing responses and duplicate activity records. Explicit thread IDs group
records chronologically; records without IDs stay separate with stable hashes.
Metadata is never treated as an answer. Unknown Gemini models remain unknown,
without inferred Claude eras. Existing graph imports retain only user turns,
consistent with the Claude pipeline. Synthetic fixtures cover both formats;
real ChatGPT and Gemini exports have not been validated on this machine.

## Credits

The Chat Archive connector is an independently written client of the owner's
[Chat Archive MCP protocol](https://github.com/wangreng/chat-archive).
See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for reference and reuse details.


Browser API and parsing adaptations credit MIT projects
[claude-chat-exporter](https://github.com/agarwalvishal/claude-chat-exporter),
[chatgpt-exporter](https://github.com/pionxzh/chatgpt-exporter), and
[AI-Exporter](https://github.com/sisodiabhumca/AI-Exporter). Their copyright
notices, full licenses and source revisions are in THIRD_PARTY_NOTICES.md.

Offline parsing adaptations credit [convoviz](https://github.com/mohamed-chs/convoviz)
and [gemini-chat-exporter](https://github.com/davidmalko87/gemini-chat-exporter).
Full MIT licenses and source revisions are in THIRD_PARTY_NOTICES.md.

## Design: taxonomy → ontology → knowledge graph

The **taxonomy** classifies resolved `TaskIntent` nodes under broad `Topic` nodes.
The **ontology** defines labels, property types, relationship endpoints and stable
keys in [Ontology Graph Spec 1.1.0 YAML](ontology.yaml). The **knowledge graph**
is the actual conversation history and its evidence. This follows Neo4j's
lexical/domain graph vocabulary: raw turns retain provenance; concepts and
behaviors link back to those observations.

```mermaid
flowchart LR
  subgraph Lexical[Lexical graph: provenance and text]
    C[Conversation / Session] -->|CONTAINS| T[Turn]
    T -->|NEXT| T2[Next turn]
    T -.->|SIMILAR_TO| OT[Turn in another conversation]
    C -->|RETRIED_AS / REVISITED_AS| C2[Later conversation]
  end
  subgraph Taxonomy[Taxonomy: controlled hierarchy]
    TI[TaskIntent] -->|IN_TOPIC| TOP[Topic]
  end
  subgraph Domain[Domain graph: descriptive profile]
    P[Profile] -->|FOCUSES_ON: share, correction_rate| TOP
    P -->|HAS_HABIT| H[Habit: at least 3 conversations]
    H -->|EVIDENCED_BY| C
    C -->|USES_PATTERN| PAT[Pattern]
    C -->|USED_MODEL / DURING_ERA| M[Model / inferred ModelEra]
  end
  C -->|ABOUT| TI
```

`Conversation → ABOUT → TaskIntent → IN_TOPIC → Topic` is the taxonomy bridge;
there are no parallel `Conversation → ABOUT → Topic` shortcuts. Conversations
without cached intent assignments remain unclustered. `NEXT` orders user turns
for exports and the full recorded turn sequence for agent sessions. Community
IDs come from deterministic weakly connected components of `SIMILAR_TO`, ignoring
edge direction. A component is a similarity neighborhood, **not** a verified
shared task or a Louvain/modularity claim. Task intents receive their members'
most frequent community, with deterministic ties.

A materialized `Habit` requires **three distinct corroborating conversations**.
One-shot and retry habits cite the conversations exhibiting that behavior;
follow-up mix cites conversations with follow-ups; prompt-length statistics cite
the whole sample. `evidence_count` is never a count of turns. Raw profile statistics
remain visible at smaller sample sizes, but recurring pattern highlights and
ranked breakdown insights require three conversations that actually exhibit
a breakdown, retaining all topic chats in the rate denominator. `FOCUSES_ON` stores
shares and correction rates; `EVIDENCED_BY` makes each habit's support inspectable.

Upgrade an existing store locally (stop its writer/server first):

```sh
uv run pa migrate --store /path/to/store
RELATE_PREVIEW=ontology uv run pa migrate --store /path/to/store --ontology docs/ontology.yaml
uv run pa query search "checkout API errors" --store demo/store
uv run pa query retry-chain --store demo/store
```

Migration is idempotent. It checks for duplicate primary keys before replacing
plain ID indexes with uniqueness constraints, and refuses to silently merge
conflicting data. Import and sync paths maintain the lexical graph and rebuild
profiles. `pa refresh` remains the relationship-only operation; run `pa profile`
after it to republish the profile and taxonomy.

Hybrid recall executes [one Cypher statement](../pa/queries/hybrid_search.cypher):
local 384-dimensional query embedding → native vector and full-text `SEARCH` over
retained user turns →
reciprocal-rank fusion (`1/(60+rank)` per channel) → strongest matching turn per
conversation → one-hop task and retry/revisit context. It reads persisted indexes
without writing the store. Search may download the local FastEmbed model once;
there are no LLM requests or keys. Ranking is exact within each candidate list,
not a claim of sub-100ms latency or approximate-nearest-neighbor indexing.

The graph offers date-range sliders, community colors, and keyboard-accessible
edge inspection with exact gap, turn delta, correction delta and similarity.
“All communities” shows up to 200 recent conversations; sliders filter that
loaded set in either scope. Heuristic local-session links are identified separately from verified
intent matches. The bounded retry-chain query uses native quantified paths and
`SHORTEST 1`, with verification filtered **inside** the path expansion.

### Inspect with Relate CLI or MCP

```sh
.venv/bin/pa mcp --store ./demo/store
relate info --database ./demo/store --json
relate query 'CALL db.schema.nodeTypeProperties()' --database ./demo/store --read-only
relate serve --mcp stdio --database ./demo/store --read-only
```

`pa mcp --store DIR` runs a local read-only stdio JSON-RPC MCP server alongside Relate's
built-in MCP binary (which only hosts `read_cypher` and `get_schema`). `pa mcp` exposes:

- `recall_topic(prompt, max_topics=2, max_conversations=6, max_tokens=2200, format="markdown"|"json")` —
  locates matching topic(s) using local hybrid recall with a calibrated confidence threshold
  and returns a token-bounded **Topic Brief** (match status + top 1–2 topics, current state &
  decisions separated from superseded/landed ones, first-class corrections & constraints, a
  2–4 bullet chronological evolution arc, and neighbor/conversation/Cypher drill-down handles)
  — or explicitly returns `no relevant history found`. Instructs clients to call it only for
  ongoing projects, preferences, or past decisions, not generic standalone questions.
- MCP prompt `continue(topic, question?)` (`prompts/list`, `prompts/get`) — deterministic
  user-invoked prompt that recalls and embeds the same Topic Brief directly into the prompt
  message when the client does not auto-call `recall_topic`.
- `get_conversation(conversation_id, max_turns=30)` — read-only turn drilldown.
- `read_cypher(statement, parameters)` and `get_schema()` — read-only Relate inspection.

`relate serve --mcp stdio --database ./demo/store --read-only` remains available for raw
Relate-native schema and read-only Cypher without loading local embeddings. Read the loaded
schema before composing queries:

```sh
RELATE_PREVIEW=ontology relate query 'CALL db.ontology.get()' --database ./demo/store --read-only
relate query 'MATCH(h:Habit)-[:EVIDENCED_BY]->(c:Conversation) RETURN h.name,count(c) AS evidence' --database ./demo/store --read-only
```

[Engine verification](M13-CAPABILITIES.md) records which features were tested
on the pinned `relate-db==1.4.0`. Ontology preview set/get works and the demo stores
the YAML; it is not merely a proposed spec. Runtime enforcement uses explicit
uniqueness constraints. We do **not** automatically apply the entire preview
schema as a restrictive graph type to evolving connector records.

## References

- [Nowledge Mem](https://mem.nowledge.co/) inspired preview-first sync as a design
  principle, the “3 is a pattern” evidence gate, and timeline exploration. Preview with `--dry-run`; omit the flag to apply imports.
- [Chat Memo](https://chatmemo.ai/en/) inspired a local, searchable archive across
  AI services and visible provenance. These are product inspirations, not copied
  parser or interface code.
- [Neo4j taxonomy, ontology and knowledge graph framing](https://neo4j.com/blog/knowledge-graph/taxonomy-vs-ontology-vs-knowledge-graph/)
  and [Ontology Graph Spec 1.1.0](https://neo4j.com/docs/ontology-graph-spec/)
  inform the schema terminology and YAML format.
- [Relate hybrid search](https://relatedb.ai/docs/guides/cypher/full-text-and-hybrid-search/)
  and [ontology preview](https://relatedb.ai/docs/guides/cypher/ontology/) document
  the native primitives verified here.

Our focus is a **human-facing self-profile**, with zero-LLM operation for
connectors, recall, migration and profile calculation, and **Relate embedded** in
one local process. Optional provider-backed enrichment remains explicit; the
legacy Claude `ingest` command needs `--offline` for keyless extraction. We do not
claim to implement an agent-memory service or automated memory distillation.


### Export revisions and legacy stores

ChatGPT and Claude sibling prompt versions are retained as off-branch `Revision`
nodes with `REVISED_TO` links. Regenerated assistant siblings are counted on the
user turn. Claude exports without `current_leaf_message_uuid` use the last
exported message's parent path for fresh imports; omitted roots are boundaries.
Revision nodes have no Turn/SearchTurn label and do not enter default analytics.

Older Claude stores flattened every exported user message. Matching their legacy
fingerprint preserves that retained view, its Turn IDs, enrichment, and history;
revision evidence is added separately and `legacy_flattened` records the policy.
Existing flattened Turns are not silently reclassified or removed. Re-imports do
not implicitly migrate/rebuild profiles or history. Fingerprints recognize old
online/offline projections without platform or activity fields. Offline content
changes retain verified intent provenance and analyzed labels on unchanged text,
marking the conversation `analysis_stale` until explicit enrichment runs again.

### Deterministic correction proxy (offline)

Offline imports and local-agent logs share `pa.corrections.is_correction`.
Only noninitial user turns count. The historical English starter rule is
unchanged. Chinese starters cover bu dui (not right), bu shi (no/not that),
cuo le (wrong), hai shi bu xing/cuo (still failing/wrong), mei yong (no use),
explicit redo requests, bie zhe yang / bu yao zhe yang (not like that), and
suan le (give up). You (again), yi ran and reng ran (still) require a failure
predicate; bare negation or an ordinary instruction is insufficient. Strong
markers ni li jie cuo le (you misunderstood) and zen me hai shi + failure
(why still failing) can occur mid-sentence. Wo shuo de shi (I meant) must
start the turn or follow an opening clause of at most 24 characters and a
delimiter; longer reported speech is not evidence. Bu shi requires a delimiter
to avoid ordinary negated descriptions and the idiom bu shi wo shuo. See the
Unicode literals and examples in `pa/corrections.py` and `tests/test_corrections.py`.
ASCII and full-width Chinese punctuation delimit starters. A bu shi ... ma?
question is excluded; redo verbs require a repeat phrase or delimiter, so
ordinary sorting and requests for another example do not count.

This remains a friction **proxy**, not a judgment of answer quality. Quoted
complaints, rhetorical frustration and explicit redo requests can be false
positives; polite implicit corrections and unlisted dialects can be missed.
The first user turn never counts. Online enrichment already uses multilingual
semantic labels and may disagree with this deterministic approximation.

`pa relabel --store /path/to/local-copy` adds the new Chinese signals without keys, models,
source re-import, or enrichment. It only adds correction flags, retains prior
follow-up kinds and label sources, updates derived conversation counts and
existing retry/revisit effort and model-signal properties, and adds correction-loop membership.
It never deletes nodes, edges or enrichment. Existing positive correction flags
and conversation counts are retained. A prior refinement/new-question count can
fall when that turn becomes a correction; correction deltas and friction signals
can change in either direction. This is an explicit migration: unchanged imports
remain no-ops. Run `pa compile` separately to refresh the stored profile/wiki;
relabel marks an existing Profile `correction_labels_stale=true` and preserves it.

Friction audit: `corrections.cypher` consumes turn flags; the strict
`retries.cypher` query consumes `broke_before`. Ingest pair classification,
verified edge construction, profile topic shares and wiki friction habits use
at least 8 user turns **or** at least 3 corrections. These numerical gates are
language-independent. Local similarity-only edges remain unverified and cannot
enter the strict-retry query. Benchmark difficulty, score and hidden requirements also consume these counts and flags.
Profile follow-ups fall back to a correction flag when no semantic kind exists.
Retained analysis and refresh reuse stored labels;
use relabel explicitly when updating an existing analyzed store.

### Privacy scan: concrete signatures

`uv run python scripts/privacy_check.py` checks git source text and decoded
`demo/store` node/relationship properties. Ordinary Chinese text is allowed.
The generic rules flag email addresses, Chinese mobile and international phone
numbers, recognizable API-key/token prefixes, long hex/base64-shaped values
assigned to secret/key/token words, 18-character Chinese identity-number shapes,
and user-specific URL paths (`/users/`, `/u/`, `/home/`, `/profile/`, `/@`, `/~`).
URL paths are percent-decoded. JSON exports are decoded too, so escaped strings
do not bypass the check. Numbers with 13–19 digits, a common card-network leading
digit (3–6, or Mastercard’s 2221–2720 range), and a valid Luhn checksum are card **proxies**; decimal fractions and
repeated-digit placeholders do not count. Checksums and shapes do not prove a
number is an actual account. Generic rules can miss unusual secrets or report
synthetic examples; this is a review gate, not a guarantee of anonymization.

Real names, handles, employers and addresses belong in a **local-only denylist**:
one literal term per line, case-insensitive, with blank lines and `#` comments
ignored. ASCII identifiers use word boundaries; Chinese names can match inside a
sentence. Set `PA_PRIVACY_DENYLIST` to its path or pass `--denylist PATH`.
A configured but unreadable file fails closed. No private terms ship in the repo;
CI runs only the generic rules. Denylist matches have no public-reference bypass.

To check a local rewritten export and graph together:

```sh
PA_PRIVACY_DENYLIST="$HOME/pa-private/denylist.txt" \
  uv run python scripts/privacy_check.py \
  --source "$HOME/pa-persona/demo/export/conversations.json" \
  --store "$HOME/pa-persona/demo/store"
```

`--source` and `--store` are repeatable; source paths can be files or directories.
Directory traversal skips Git metadata and Python environment/cache directories.
With default git sources, the checked-in demo graph is still decoded when an
additional `--store` is supplied.
The scanner reports paths, never matched values. Keep private input, denylist and
review output outside the repository, and inspect the staged file list before
committing. Do not put real identifiers in tests: build synthetic examples from
fragments so the source scan remains useful on its own fixtures.

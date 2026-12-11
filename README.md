# Prompt Archaeology

**Dig up your chat history. Put it to work.**
*What you decided. What you ruled out.*

Every new AI chat starts from zero. You re-explain decisions you already made
and options you already rejected, across Claude, ChatGPT, Codex and Gemini.
Prompt Archaeology turns your exported chat archive into a local Relate graph,
then lets you **recall a topic**: one prompt in, a short **Topic Brief** out,
with the current decision, what was superseded, the corrections you made, and
the source turns. The same brief goes to any MCP agent through `pa mcp`.

Runs locally in a Relate directory store. Recall, browsing and MCP need
**zero API keys** and make no LLM requests.

## Recall a topic

1. **Prompt → Topic Brief.** Type what you are about to ask. Hybrid search
   (Relate vector + full-text indexes) finds the matching topic, then graph
   links assemble a bounded brief (~1.5–2.5k tokens): match status, current
   decisions vs superseded ones, past corrections and constraints, a short
   evolution arc, and IDs to drill down. Weak matches return **no relevant
   history found** instead of a guess.
2. **Same brief over MCP.** `pa mcp` is a read-only stdio server next to
   Relate's own MCP. It adds `recall_topic`, `get_conversation`, `read_cypher`
   and `get_schema`, and tells clients to call recall at the start of a new
   topic.
3. **`/continue` prompt.** Auto tool-calling varies by client, so the
   `continue` MCP prompt (`topic`, optional `question`) injects the brief
   deterministically.

The web UI's **Recall a topic** box renders exactly what MCP returns.

**Limits.** New chats are not captured automatically: re-import or re-sync to
include them. Retrieval is heuristic, and local embeddings (MiniLM) are
English-centric, so Chinese queries lean on keyword overlap. Topic quality
depends on how well your archive clusters.

## How it's built

- **Relate (embedded, directory mode):** one local process, no Neo4j server.
  Uses Cypher, uniqueness constraints, `CREATE VECTOR INDEX` + vector `SEARCH`,
  `CREATE FULLTEXT INDEX` + full-text `SEARCH`, and `relate serve --mcp stdio
  --read-only` for raw graph access. The demo store is committed in the repo.
- **Graph:** Conversation → Turn, TaskIntent → Topic, `RETRIED_AS` /
  `REVISITED_AS` between chats, `REVISED_TO` edit chains, Facts with
  `SUPERSEDED_BY` / `LANDED_AS`, Profile → Habit → evidence.
- **Imports:** Claude/ChatGPT/Gemini exports, Claude Code/Codex/Antigravity
  local logs, a local browser extension, and the Chat Archive MCP.
- **AI tools:** Codex CLI and Antigravity CLI (Gemini 4 Neon) wrote and verified
  the code; Devin Review reviewed PRs; Quest coordinated. Optional real-data
  enrichment uses your own OpenAI-compatible LLM key; embeddings run locally
  with FastEmbed. See [AI tools and provenance](docs/AI_TOOLS.md).

Older views still ship below as setup and evidence: fresh retry (19 → 1 turn),
Why-graph lineage, the self-wiki, and the stats-wrapper comparison.

## First useful action

```sh
./demo.sh
```

Open **http://127.0.0.1:8000** and try **Recall a topic** (for example
`Should we use AbortController for React data fetching?`). For the same brief
in your agent, register `uv run pa mcp --store ./demo/store` as a local stdio
MCP server in Claude Code, Claude Desktop, Codex or Cursor.

Then explore the setup views with the three **Start here** chips:

1. **Fresh retry · 19 → 1 turn** selects the earlier chat and its fresh retry.
2. **Why-graph** traces sources, facts, and decisions in Lineage.
3. **Self-wiki** opens the compiled profile and dated observations.

In the profile, **Investigate** opens that topic's conversations in the graph.
Select an arrow for its gap, turn delta, correction delta and similarity.
Date sliders narrow the loaded view; All communities offers compact drilldowns.

The self-wiki also lists **Proposed, never landed** ideas with dated source citations.

The demo has **72 synthetic conversations**, nine verified intent groups,
**4 retries** and **59 revisits**. Its authored 19-turn / 6-correction chat is
retried 25 minutes after last activity with 1 turn / 0 corrections.
Controls include retries whose back-and-forth went up.
These histories are illustrations, not measured model performance.

Viewing needs zero API keys, no database service and no model download.
First setup needs internet for packages. Python 3.12 via uv is preferred;
the venv fallback supports Python 3.11–3.14. Linux x86-64 is verified.
Hybrid search may download local FastEmbed weights once; it makes no LLM request.

## What the evidence means

“Broke” is a proxy: **at least 8 user turns or 3 corrections**.
Fewer turns means back-and-forth went down, not that answer quality improved.
A materialized habit needs **three distinct supporting conversations**.
Broad topic clusters and similarity communities do not establish shared intent.
Verified history groups require intent agreement **and** similarity ≥0.88,
with complete-link grouping so unrelated tasks cannot join through a neighbor.

Missing Claude model IDs stay unknown. Release eras are **inferred from dates**;
they cannot identify the model used or explain a change causally.
See [era sources](docs/MODEL_ERAS.md) and [interpretation boundaries](docs/REFERENCE.md).

## Stats wrappers vs Relate paths

![Synthetic conversation profile](docs/img/compare.png)

| Question | A stats wrapper shows | This Relate graph follows |
| --- | --- | --- |
| When do I chat? | Counts and activity charts | Profile → Habit → supporting conversations |
| What happens after a difficult chat? | Turns and correction totals | Earlier chat → RETRIED_AS → fresh chat, with deltas |
| Where did I ask this before? | Keyword matches | Words + meaning → matching turn → task and history links |

These are complementary views, not a benchmark of other products.

## Schema: taxonomy → ontology → knowledge graph

The taxonomy groups task intents under topics. The ontology defines node types,
properties and relationship endpoints. The knowledge graph is the actual evidence.
Lexical nodes retain text and provenance; domain nodes describe supported habits.

```mermaid
flowchart LR
  C[Conversation / Session] -->|CONTAINS| T[Turn]
  T -->|NEXT| T2[Next turn]
  R[Off-branch Revision] -->|REVISED_TO| T
  T -.->|SIMILAR_TO| OT[Other turn]
  C -->|ABOUT| I[TaskIntent]
  I -->|IN_TOPIC| TOP[Topic]
  C -->|RETRIED_AS / REVISITED_AS| C2[Later conversation]
  C -->|USES_PATTERN| PAT[Pattern]
  C -->|USED_MODEL| M[Recorded Model]
  C -->|DURING_ERA| E[Inferred ModelEra]
  P[Profile] -->|FOCUSES_ON| TOP
  P -->|HAS_HABIT| H[Habit]
  H -->|EVIDENCED_BY| C
```

[Ontology YAML](docs/ontology.yaml) · [engine verification](docs/M13-CAPABILITIES.md)
· [migration and graph semantics](docs/REFERENCE.md#design-taxonomy--ontology--knowledge-graph).

## How it uses Relate

- **Mode:** directory (`demo/store/`), with Relate 1.4.0 embedded in one local process; no Neo4j server.
- **Why this mode:** Chat history is private, so the graph lives in a local directory on the user's own machine: no server, no cloud, and it persists between imports. A directory store also lets us ship the demo graph in the repo and open it read-only for agents over MCP.
- **What the graph models:** Conversations and their turns; `RETRIED_AS` / `REVISITED_AS` edges between conversations carrying gap, turn delta and correction delta; task intents grouped under topics; habits evidenced by 3+ conversations; and a compiled self-wiki whose facts keep links to their source conversations.

**Relate features we use:**

- **Embedded directory store:** the demo graph is committed at `demo/store/` and opened in-process.
- **Hybrid recall:** [one Cypher statement](pa/queries/hybrid_search.cypher) runs vector `SEARCH` and full-text `SEARCH` and fuses them by reciprocal-rank fusion.
- **Property edges:** retries and revisits are `RETRIED_AS` / `REVISITED_AS` edges with `gap_minutes`, `turns_delta` and `corrections_delta`.
- **Provenance:** wiki facts link to supporting conversations via `EVIDENCED_BY`; contradicting facts get `CONTRADICTS` and status `conflict` instead of being deleted.
- **Read-only MCP:** `pa mcp` opens the store read-only, next to `relate serve --mcp stdio --read-only`.

## Where the data lives

- **Demo:** `demo/store/` in this repo (synthetic, 72 conversations).
- **Your own archive:** `~/.local/share/prompt-archaeology/store` is the default for `pa sync`; imports take any `--store DIR`. Keep real stores outside this checkout.

## Four core Cypher paths

These short queries run against `demo/store`. The named CLI queries additionally
apply presentation filters and return full context.

**1. Fresh retries and observed effort.**

```cypher
MATCH (a:Conversation)-[r:RETRIED_AS]->(b:Conversation)
WHERE r.intent_verified=true AND r.schema_version=3
RETURN a.id, b.id, r.gap_minutes, r.turns_delta, r.corrections_delta
ORDER BY r.turns_delta
```

**2. Later revisits across inferred eras.**

```cypher
MATCH (a:Conversation)-[r:REVISITED_AS]->(b:Conversation)
WHERE r.intent_verified=true AND r.schema_version=3
RETURN a.id, b.id, a.model_era, b.model_era, r.turns_delta
ORDER BY a.created_at
```

**3. Corrections before a retry.**

```cypher
MATCH (t:Turn)<-[:CONTAINS]-(a:Conversation)-[r:RETRIED_AS]->(b:Conversation)
WHERE t.is_correction=true AND r.intent_verified=true AND r.schema_version=3
RETURN a.id, t.text, b.id, r.corrections_delta
```

**4. Habits with inspectable evidence.**

```cypher
MATCH (p:Profile)-[:HAS_HABIT]->(h:Habit)-[:EVIDENCED_BY]->(c:Conversation)
RETURN h.name, count(DISTINCT c) AS supporting_chats
ORDER BY supporting_chats DESC
```

```sh
.venv/bin/pa query retries --store demo/store
.venv/bin/pa query revisits --store demo/store
.venv/bin/pa query corrections --store demo/store
.venv/bin/pa query profile --store demo/store
.venv/bin/pa query search "checkout API errors" --store demo/store
.venv/bin/pa query recall "Our checkout API is throwing 502 errors" --store demo/store
```

[Hybrid recall](pa/queries/hybrid_search.cypher) uses native full-text and vector
SEARCH in one Cypher statement, reciprocal-rank fusion, then one-hop graph context.
It returns the strongest matching user turn per conversation. Scores are rankings,
not confidence. [Retry chains](pa/queries/retry-chain.cypher) use bounded paths.

## Connectors: preview, then import

| Source | Local entry point | Preview |
| --- | --- | --- |
| Claude Code, Codex CLI, Antigravity CLI | `pa sync local-agents --store DIR` | Add `--dry-run` |
| Chat Archive MCP | `pa sync chat-archive --store DIR` | Add `--dry-run`; metadata only |
| Signed-in Claude, ChatGPT, Gemini tabs | [Paired browser extension](extension/) | Receiver `POST /api/ingest?dry_run=1` |
| ChatGPT JSON/ZIP, Gemini Takeout | `pa import chatgpt export.zip --store DIR` (or `gemini`) | Add `--dry-run` |
| Claude export | `pa ingest conversations.json --store DIR --offline` | Add `--dry-run` |

```sh
.venv/bin/pa sync local-agents --store /path/to/store --dry-run
.venv/bin/pa sync chat-archive --store /path/to/store --dry-run
.venv/bin/pa import gemini takeout.zip --store /path/to/store --dry-run
```

Preview prints **found / new / updated / skipped**, writes nothing, and uses no LLM.
Local-agent counts are source files; other previews count conversations.
Archive access needs its explicit archive token, not an LLM key.
Re-run without `--dry-run` to import; `--watch` is only for actual local-agent sync.
See [preview semantics](docs/PREVIEW.md) and [connector setup](docs/REFERENCE.md#connectors).

All connectors operate locally without LLM extraction. Actual imports may download
local embedding weights. Optional provider-backed enrichment is explicit;
legacy Claude ingestion needs `--offline` for keyless extraction.
Keep real exports, stores and caches outside this checkout. Stop the store's server
before importing. [Operations](docs/REFERENCE.md) covers parameters, privacy,
checkpoint recovery, export limits and migrations.

## Let your agent recall topics or inspect the graph

Two local read-only stdio MCP servers can connect to any store:

1. **Topic recall + graph drilldown (`pa mcp`)** — recommended when you want an agent to inject prior topic context at the start of a new conversation or on a clear topic shift about ongoing projects, preferences, or past decisions. Relate's built-in MCP binary only exposes generic `read_cypher` / `get_schema`, so `pa mcp` sits alongside it and adds `recall_topic`, a deterministic `continue` MCP prompt, and `get_conversation` (plus read-only `read_cypher` and `get_schema`):

```sh
.venv/bin/pa mcp --store ./demo/store
```

`recall_topic` returns a token-bounded **Topic Brief** (~1.5–2.5k tokens max): match status and top 1–2 topics, current state & latest decisions clearly separated from superseded/landed ones, first-class past corrections & constraints so the agent doesn't repeat rejected paths, a 2–4 bullet chronological evolution arc, and graph/prompt IDs for drill-down via `get_conversation` or Relate's Cypher MCP. If nothing clears the confidence threshold, it explicitly returns **no relevant history found** rather than injecting a weak match, and its tool description tells clients not to call it for generic standalone questions. When you want deterministic injection without relying on auto-tool-calling, invoke the `continue` MCP prompt (`topic`, optional `question`). The homepage **Recall a topic** box renders the exact same Topic Brief.

2. **Raw Relate MCP (`relate serve --mcp stdio`)** — direct Relate-native schema and read-only Cypher without Python or embeddings:

```text
Connect a local MCP server using this exact command:
relate serve --mcp stdio --database ./demo/store --read-only
Inspect the loaded schema first. Use read-only Cypher to find a verified retry
where user turns went down. Show the earlier and later IDs, gap, turn delta and
correction delta. Follow the shared task and any habit evidence back to their
conversations. Explain what changed without claiming answer quality or causation.
Distinguish recorded model IDs from inferred release eras. Do not modify the store.
```

Both servers use stdio JSON-RPC (newline-delimited), not an HTTP URL, and open the store read-only. Configure either in your client's local MCP server settings. [CLI/MCP details](docs/REFERENCE.md#inspect-with-relate-cli-or-mcp).

## Development and provenance

```sh
uv sync --extra dev
uv run pytest -q
node tests/extension_parsers.cjs
uv run python scripts/privacy_check.py
```

[AI tools and provenance](docs/AI_TOOLS.md) · [verification](docs/VERIFICATION.md)
· [synthetic generator](demo/README_GEN.md) · [MIT license](LICENSE).
The demo uses disclosed authored labels; real verified enrichment is optional.
No entire external application was copied; parsing adaptations are credited below.

## Your compiled self-wiki

Run `.venv/bin/pa compile --store DIR`, then open **Your wiki**. Migration and
profile rebuilds compile it too. Pages cover Profile, Habits, Topics, Tools & models,
and Projects. Each fact expands to its supporting conversations; habit facts need
at least three. Changes keep older facts, and source disagreements stay conflicts.
Wiki search reads only saved Fact/WikiPage nodes; archive hybrid recall stays available.
[Compilation rules and limits](docs/WIKI.md) explain periods, provenance and refreshes.

```cypher
MATCH (:WikiPage {slug:"habits"})-[:HAS_FACT]->(f:Fact)-[:EVIDENCED_BY]->(c:Conversation)
RETURN f.statement, f.status, collect(c.id) AS sources
```

```cypher
MATCH (a:Fact)-[r:SUPERSEDED_BY|CONTRADICTS]->(b:Fact)
RETURN a.statement, type(r), b.statement, r.at, r.reason
```

## Credits and references

[Nowledge Mem](https://mem.nowledge.co/) inspired preview-first sync and the
three-conversation evidence gate. [Chat Memo](https://chatmemo.ai/en/) inspired a
local searchable archive with visible provenance; neither product's UI was copied.
[Chat Archive](https://github.com/wangreng/chat-archive) supplies the MCP protocol.

Parser references: [claude-chat-exporter](https://github.com/agarwalvishal/claude-chat-exporter),
[chatgpt-exporter](https://github.com/pionxzh/chatgpt-exporter),
[AI-Exporter](https://github.com/sisodiabhumca/AI-Exporter),
[convoviz](https://github.com/mohamed-chs/convoviz), and
[gemini-chat-exporter](https://github.com/davidmalko87/gemini-chat-exporter).
[Third-party notices](THIRD_PARTY_NOTICES.md) retain licenses and source revisions.

[Neo4j taxonomy / ontology / knowledge graph framing](https://neo4j.com/blog/knowledge-graph/taxonomy-vs-ontology-vs-knowledge-graph/)
and [Ontology Graph Spec](https://neo4j.com/docs/ontology-graph-spec/) inform the schema.

[Anthropic knowledge-wiki quickstart](https://github.com/anthropics/claude-quickstarts/tree/main/managed-agents/knowledge-wiki)
inspired compile-once/read-only retrieval, fact provenance, retained conflicts and
supersession. This implementation is deterministic Relate code; no agent service
or source code from that example is used.

### Personal bench

So you can finally answer: did the model get better, or did you?

`pa bench mine --store STORE --dry-run` ranks local agent sessions using retry,
correction, repository, commit, test and scope evidence. Omit `--dry-run` to store
`BenchTask` nodes. Then `pa bench export --all --store STORE --out ~/pa-private/bench`
(or pass a task id) creates private exports. No LLM or API key is used.

Exports include current [Harbor task format](https://docs.harborframework.com/tasks/overview)
(schema 1.4) and legacy [Terminal-Bench](https://github.com/laude-institute/terminal-bench)
files. Only the base commit snapshot enters the image; tests and the final-diff
oracle stay outside it. Run `python3 TASK/validate.py` to check that the empty
solution fails and the oracle passes locally. Inspect exported code before running
it. Docker dependency completeness still needs a container run on a Docker host.

Candidates without a local repository and bounded before/after commits export as
**review bundles**, not fabricated runnable tasks. Recovery is a ranking signal,
not a claim of success. The initial ask is cleaned and secret-redacted; correction
context stays in `tests/hidden_requirements.json`. Exact changed-file assertions
are a starting verifier: review them for alternative valid solutions and convert
prose requirements into behavioral tests. Matched successful plain pytest/npm test
commands are replayed; other shell commands are deliberately not executed.
Snapshots containing detected credentials, symlinks, binaries or oversized files
are refused. Keep exports private: redaction is not anonymization.

In the M16 private-store audit, all 226 exported candidates were **review-only**:
the real trajectories mostly lacked a recorded starting checkpoint commit and a
matched final checkpoint. A retry or a passing test alone cannot reconstruct the
starting repository. The synthetic demo below illustrates what complete evidence
looks like; it does not imply the private archive already contains runnable tasks.

For future sessions, use this checkpoint habit (or an equivalent local Git hook):
review and commit the intended starting files before the agent edits them, then
ask the agent to execute `git rev-parse HEAD` as a standalone tool command. After
the fix and tests pass, commit only the intended changed files and record
`git rev-parse HEAD` again. Keep both commits reachable in the local repository.
Record the test command and result in the same trajectory. Do not merely paste
hashes into prose: the miner accepts matched Git tool calls/results. If the work
cannot be committed, a recorded base plus `git diff --binary HEAD` after the fix
can preserve the final patch; stash-only state is not currently mined.

The committed demo store has three authored local-agent candidates: a failed
checkout investigation (review-only), its bounded gateway-retry recovery, and a
quoted-CSV importer repair (both runnable exports). Cards show every candidate,
source sessions, baseline model label, status reason and export command. The
model label is synthetic; these fixtures are not measured model results.
Their tiny repositories and behavioral tests live in `demo/bench/`. Stable
`synthetic:` references rebuild the Git checkpoints in temporary directories on
mining/export, so no machine-specific repository path is required. Run from a
source checkout; these demo fixtures are not bundled into an installed wheel.

Rebuild just these demo sessions with
`uv run python demo/build_bench.py --store demo/store`, or export the committed
ones with `pa bench export --all --store demo/store --out /tmp/pa-demo-bench`.
Run each runnable bundle's `validate.py`: the broken base fails and the recorded
repair passes, including checkout retry-budget and CSV quoting tests.

```cypher
MATCH (b:BenchTask)-[:DERIVED_FROM]->(s:Session),
      (b)-[:IN_PROJECT]->(p:Project)
RETURN b.title, b.status, b.base_commit, s.id, p.path
ORDER BY b.title
```

The fully synthetic task in `examples/bench/bench-02cfcc272cdc7c91` runs in CI
without Docker. Rebuild with `uv run python examples/bench/build.py --out DIR`.
Inspired by James Zhu's [benchmark-building guide](https://x.com/JamesZhu1102/status/2126350662892138733):
find a valuable failure in your own trajectory, restore its starting context,
and validate both the verifier and a reference solution.

### Ontology map

Open **Ontology map** in Start here to browse Domains → Sub-domains → Types →
Entities. Domains group existing Topic centroids deterministically; labels come
from representative topics. TaskIntent, Pattern and Habit nodes lead to distinct
Conversation/Session sources and related wiki Facts. No model or key is used.
Missing embeddings stay explicitly unclustered.

The read-only `/api/ontology?level=domains&dataset=store` endpoint accepts
`subdomains`, `types`, `entities`, `search` and `graph`, with `id`, `q` and
`offset` as appropriate. Dataset names are limited to the configured `store`
and bundled `demo`; callers cannot supply filesystem paths. Badges count
distinct sources per node, so overlapping branches must not be added together.
Results paginate at 24 nodes. Search matches names and type labels.

Click a leaf for its source conversation, graph connections and a self-wiki
page when available. Curves represent shared evidence, existing relationships,
or labeled centroid similarity; they are not causal claims. The default dark
panel was selected after comparing both palettes; `?theme=light` retains the
light comparison. Keyboard navigation and reduced-motion preferences are supported.

Export retrospective monthly evidence snapshots to glassbrain JSON with `uv run python scripts/export_glassbrain.py --store demo/store --output /tmp/pa-snapshots` (current grouping, not historical database backups).
Use a new or empty output directory. The exporter records owned files in
`.pa-glassbrain-export.json`; it refuses unrelated non-empty directories, including
`--output .`. `--force` only replaces modified or stale exporter-owned files in a
marked directory; it never overwrites unrelated files. Snapshot months use the saved
store timezone and creation dates, while aggregate membership uses each fact’s
saved timezone. Retained evidence versions remain distinct from revised live chats.

<!-- persona-stats:start -->
## Second dataset: persona (real structure)

The default homepage remains the synthetic demo. Choose **Persona · real structure** in the dataset switcher, or run `./demo.sh` and open **http://127.0.0.1:8000/?dataset=persona**.

The persona store contains **277 conversations**, **228 intent groups** (27 verified), **0 strict retries**, **3 revisits**, and **27 revision chains** across 24 conversations (37 revision nodes). Its wiki has **23 active proposals**, **21 stale**, aged **177–536 days** as of **2026-11-10** (the latest stored conversation date).

Under the strict non-overlapping retry rule, overlapping sessions (including the 9 → 3 turn wristband/handwashing pair) remain grouped under a shared verified task intent without a `RETRIED_AS` edge.

Content was rewritten into a fictional engineer with two daughters; timestamps, turn counts, branches and edits/regenerations retain real chat structure. Identifying conversations were dropped. See [derivation and privacy checks](docs/PERSONA_DEMO.md). These figures are generated from the built store by `uv run python scripts/persona_stats.py --write`; CI checks them against the store.
<!-- persona-stats:end -->

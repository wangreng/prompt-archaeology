# Prompt Archaeology

**When a recurring task gets easier, did the model improve—or did your prompts?**

Load a Claude export into a local [Relate](https://relatedb.ai) graph. Connect the
same kind of work across time, inspect its earliest and latest prompts, and see
simple, explainable signals about what changed.

Everything is stored locally. Viewing the included synthetic demo needs **zero API
keys**, no database service, and no embedding-model download.

## Run the demo

Clone this repository, enter its directory, then run:

```sh
./demo.sh
```

Open **http://127.0.0.1:8000**. Requires Python 3.11+ and an internet connection for
first-time package installation. The script uses `uv` if installed, otherwise
Python's `venv` and `pip`. Subsequent launches reuse the environment. Linux x86-64
is verified; other systems depend on the availability of a Relate 1.4.0 wheel.

The committed `demo/store/` is a real persisted Relate database built from **72
English synthetic conversations**, dated 2024–2026. Nine recurring task families
span several synthetic Claude model labels. These are illustrative fixtures, not
benchmarks or claims about actual model capabilities or release dates.

Select a task in the left index. The page compares earliest and latest prompts,
models, user-turn counts, detected corrections, patterns, and a verdict. The three
expandable Cypher queries run against that same local graph. Their attribution
split counts **adjacent pairs**, whereas the comparison shows **endpoints**; these
are deliberately different views of the history.

## Your own Claude export

Export your Claude data and keep `conversations.json` **outside this checkout**.
Do not place real data, private stores, extraction caches, or keys under `demo/`.
Stop a server using the same store before importing.

```sh
# The demo launcher installed this CLI into .venv.
export PA_LLM_BASE_URL=https://api.deepseek.com
export PA_LLM_MODEL=deepseek-chat
export PA_LLM_KEY_FILE="$HOME/secrets/deepseek.key"
# Put only your provider key in that private file; restrict it to your user.
chmod 600 "$PA_LLM_KEY_FILE"

.venv/bin/pa ingest "$HOME/exports/conversations.json" \
  --store "$HOME/pa-private/store" --limit 300

# Continue through all supplied files; unchanged records and extractions are reused.
.venv/bin/pa ingest "$HOME/exports/conversations.json" \
  "$HOME/exports/another-conversations.json" --store "$HOME/pa-private/store"

.venv/bin/pa serve --store "$HOME/pa-private/store"
```

`PA_LLM_API_KEY` is also accepted and takes precedence over the key file. Change
`PA_LLM_BASE_URL` and `PA_LLM_MODEL` for another OpenAI-compatible Chat Completions
provider supporting JSON mode. The default is **DeepSeek / deepseek-chat**; the
fallback key-file location is `~/secrets/deepseek.key`. Keys are read at runtime,
never stored in the graph or extraction cache.

**What leaves your machine during ingestion:** the conversation title, the first
6,000 characters of the initial prompt, and up to eight follow-ups of 400
characters each go to your selected extraction provider. No provider is called
when serving or querying. `--offline` disables provider calls and uses normalized
titles as coarse task labels; its summaries are excerpts, with lower-quality
clustering. Embeddings run locally with FastEmbed's
`sentence-transformers/all-MiniLM-L6-v2` (384 dimensions); its weights download
on the first ingestion, with no key required.

Options: `--limit N`, `--since 2025-01-01` (inclusive UTC creation date), and
`--workers 1..32` (default 12). A limit applies across all input files, before
unchanged-record skipping. Progress prints counts, never conversation text.
For overlapping exports, the first occurrence of each conversation ID wins within
a run; put the preferred/newer export first. Streaming uses `ijson` and bounded
extraction batches. Cache files live in
`<store>.pa-cache/`; retain them for cheap reruns. Cache directories are owner-only,
and entries are published atomically with owner-only permissions. If you change the
extraction provider/model and want existing records reclassified, use a fresh store;
unchanged conversations retain their original classifications. Failed extractions stop the run
without committing a partial conversation. Completed conversations remain; rerun
the command to resume and rebuild evolution edges.

Claude exports often omit model metadata. Those conversations retain **unknown**,
and model-versus-user attribution is **inconclusive**. We never infer a model from
a date or assistant-written text. Synthetic fixtures explicitly include model
fields to exercise both attribution paths.

## The graph

```mermaid
flowchart LR
    C[Conversation] -->|CONTAINS| U[Turn: user prompt + embedding]
    C -->|USED_MODEL| M[Model]
    C -->|ABOUT| T[TaskIntent]
    C -->|USES_PATTERN| P[Pattern]
    U -->|SIMILAR_TO: score| U2[Turn]
    C -->|EVOLVED_FROM: newer to older| C2[Earlier conversation]
```

- **Conversation:** ID, title, UTC creation date, model, user turns, user characters,
  initial prompt, summary, patterns, correction count, embedding, source fingerprint.
- **Turn:** each nonempty user prompt, length, position, embedding, `is_correction`.
- **TaskIntent:** a reusable extracted task category. Common aliases normalize into
  transparent families; otherwise exact labels or vector cosine ≥ 0.94 cluster.
- **Pattern:** one-liner, constraints-list, few-shot, role/persona, correction-loop,
  pasted-context. These are visible heuristics, not an LLM's hidden rubric.
- **EVOLVED_FROM:** adjacent conversations in the same task, ordered by timestamp
  and ID; carries days apart, model change, turn delta, correction delta, prompt
  similarity and verdict. Deltas are newer minus older.

Relate cosine scores are rebounded to [0, 1]: orthogonal vectors score 0.5.
The vector index uses exact top-k search, not approximate ANN. `SIMILAR_TO` stores
up to three initial-prompt neighbours above 0.80 from an eight-result search.

## How the verdict works

| Signal | Rule |
| --- | --- |
| Model got better | Both models known and different, prompt similarity ≥ 0.92, fewer user turns, no increase in corrections |
| You got better | Same known model, changed initial prompt structure, fewer corrections |
| Inconclusive | Everything else, including unknown models and single-conversation tasks |

These are **signals, not causal findings**. Task difficulty, user preferences,
completion quality, and model settings are uncontrolled. Fewer turns do not prove
better answers. Correction detection uses conservative English prefixes; it misses
implicit and multilingual corrections. MiniLM also has weaker multilingual recall.
Long prompts are truncated for embedding, and broad task families can mix different
problems. Inspect the actual prompts before drawing conclusions.

## Three queries

The files under [`queries/`](queries/) are also shipped in the Python package.

```sh
.venv/bin/pa query evolution --store demo/store --task 'debug sql queries'
.venv/bin/pa query attribution --store demo/store
.venv/bin/pa query patterns --store demo/store
```

1. [`evolution.cypher`](queries/evolution.cypher): chronological task chains,
   model changes, effort deltas, and verdicts. `--task` accepts an ID or exact label;
   omit it for all tasks.
2. [`attribution.cypher`](queries/attribution.cypher): counts of model, prompting,
   and inconclusive signals across adjacent pairs.
3. [`patterns.cypher`](queries/patterns.cypher): prompt-pattern counts by month.

Only these named queries are exposed by the local page; it does not execute
arbitrary user-supplied Cypher. The server binds to loopback.

## Development and reproducibility

```sh
uv sync --extra dev
uv run pytest -q
uv run python scripts/privacy_check.py
python3 demo/gen.py
```

`demo/gen.py` is deterministic. See [`demo/README_GEN.md`](demo/README_GEN.md) for
provenance and the explicitly documented synthetic calibration repeats. Rebuilding
a graph uses `pa ingest demo/conversations.json --store /tmp/pa-demo --offline`
for coarse title extraction, or omit `--offline` with a configured key for the
same provider extraction mode used to build the committed store. Provider outputs
can change; the committed graph is the exact runnable demo, while source JSON is
byte-reproducible. Relate storage part names are not promised byte-deterministic.

Tests exercise real Relate persistence, vector retrieval, ingestion transactions,
rerun deduplication and updates, chronological edges, missing-model behavior,
attribution boundaries, the three queries, HTML escaping, and HTTP routes.
GitHub Actions runs tests, the privacy scan, and demo CLI/HTTP smoke checks.
Headed Chrome desktop/mobile verification is recorded in
[`docs/VERIFICATION.md`](docs/VERIFICATION.md).

## Relate capabilities and AI tools

Built for the Relate by Neo4j hackathon. Uses embedded, persisted Relate 1.4.0;
parameterized Cypher; graph traversal and aggregation; explicit transactions;
property indexes; vector properties, a vector index, and exact nearest-neighbour
retrieval. No Neo4j server or cloud service is required.

**AI tools:** Codex CLI implemented and verified the application.
Antigravity/Gemini supplied the synthetic generator and fixture; its privacy and
signal checks were repaired before publication. DeepSeek extracted task categories
and summaries during local ingestion. FastEmbed / MiniLM generated local embeddings.

**Reused-code disclosure:** started 2026-11-29 with no pre-existing application
code. The synthetic generator was created in parallel for this project. Third-party
runtime libraries are declared in `pyproject.toml`; no external application was
copied. [MIT license](LICENSE).

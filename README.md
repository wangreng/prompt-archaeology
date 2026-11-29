# Prompt Archaeology

**When a recurring task gets easier, did the model improve—or did your prompts?**

Load a Claude export into a local [Relate](https://relatedb.ai) graph. Connect the
same kind of work across time, inspect its earliest and latest prompts, and see
simple, explainable signals about what changed.

Everything is stored locally. Viewing the included synthetic demo needs **zero API
keys**, no database service, and no embedding-model download.

![Before-and-after comparison of a recurring synthetic task](docs/img/compare.png)

![Relate graph connecting conversations and prompt patterns](docs/img/graph.png)

## What it finds

- **Model got better:** similar requests across different models or inferred eras,
  with fewer turns and no increase in corrections.
- **You got better:** changed prompt text and structure within the same model or
  inferred era, with fewer corrections.
- **Restarted chat:** the same intent re-asked within 24 hours after a long or
  correction-heavy chat. This takes precedence over apparent improvement.
- **Inconclusive:** the evidence does not distinguish model changes from prompting
  changes, or neither improvement signal applies.

These are signals, not causal findings or quality scores. The Claude exports used
here contain no model IDs: real-data model labels are **release eras inferred from
conversation dates**, not recovered model identities. The demo uses explicitly
synthetic model labels and authored histories.

## Run the demo

Clone this repository, enter its directory, then run:

```sh
./demo.sh
```

Open **http://127.0.0.1:8000**. Uses Python 3.12 with `uv` (pinned in `.python-version`), or Python 3.11–3.14
with the `venv` fallback. Requires an internet connection for
first-time package installation. The script uses `uv` if installed, otherwise
Python's `venv` and `pip`. Subsequent launches reuse the environment. Linux x86-64
is verified; other systems depend on the availability of a Relate 1.4.0 wheel.

The committed `demo/store/` is a real persisted Relate database built from **72
English synthetic conversations**, dated 2024–2026. Nine recurring tasks form nine verified chains of eight conversations (63 adjacent comparisons).
The fixtures span several synthetic Claude model labels. These are illustrative fixtures, not
benchmarks or claims about actual model capabilities or release dates.

The default opens a strong changed history. Single-conversation tasks live under a
collapsed Unmatched section. Select a task in the left index. The page compares earliest and latest prompts,
models, user-turn counts, detected corrections, patterns, and a verdict. The three
expandable Cypher queries run against that same local graph. Their attribution
split counts **adjacent pairs**, whereas the comparison shows **endpoints**; these
are deliberately different views of the history. The nine endpoint stories comprise
three model signals, three prompting signals, two inconclusive histories, and one
restarted chat. Labels and conversations are explicitly authored synthetic examples,
not measured model performance.

**Explore relationships** opens a lightweight SVG graph for the selected task:
Conversation nodes, backward `EVOLVED_FROM` arrows, dashed `SIMILAR_TO` connections,
and Pattern nodes linked by `USES_PATTERN`. Select a conversation for its date,
model and turn count. The inspectable [graph query](pa/queries/graph.cypher) reads
these relationships from Relate; nothing is inferred from the visible timeline.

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
it does not create verified evolution chains. Embeddings run locally with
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
[release sources and boundaries](docs/MODEL_ERAS.md).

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
- **TaskIntent:** a specific action, target, and deliverable. Every pair in a
  verified cluster must pass both LLM intent matching and intent similarity ≥ 0.88.
  Complete-link grouping prevents unrelated tasks joining through a shared neighbour.
- **Pattern:** one-liner, constraints-list, few-shot, role/persona, correction-loop,
  pasted-context. Verified initial patterns come from initial-prompt analysis only.
- **EVOLVED_FROM:** adjacent conversations in the same verified task, ordered by timestamp
  and ID; carries days apart, model change, turn delta, correction delta, prompt
  similarity and verdict. Deltas are newer minus older.

Relate cosine scores are rebounded to [0, 1]: orthogonal vectors score 0.5.
The vector index uses exact top-k search, not approximate ANN. `SIMILAR_TO` stores
up to three initial-prompt neighbours above 0.80 from a four-result Conversation-only search, excluding self.

## How the verdict works

| Signal | Rule |
| --- | --- |
| Restarted chat | Same verified intent re-asked within 24 hours of last activity after ≥8 user turns or ≥3 corrections |
| Model got better | Known models (or inferred eras) different, prompt similarity ≥ 0.92, fewer user turns, no increase in corrections |
| You got better | Same known model (or inferred era), changed prompt text and structure, fewer corrections |
| Inconclusive | Everything else, including unverified tasks and single-conversation tasks |

Restart detection takes precedence over improvement attribution, even when model
metadata is missing. Identical prompts within 24 hours cannot count as model or
prompting improvement. A restart signals a fresh conversation, not proven success or abandonment.
Message activity timestamps are used when present; older stores fall back to creation
time until reimported. Overlapping conversations cannot signal improvement. The latest
adjacent restart overrides any apparent earliest-to-latest improvement. All evolution and attribution queries exclude unverified
edges and tasks; missing verification flags count as false. Older stored verdicts are excluded until
you run `pa refresh --store DIR` with the server stopped. This local-only command
rebuilds verified edges with current rules, without a key or provider calls.

These are **signals, not causal findings**. Task difficulty, user preferences,
completion quality, and model settings are uncontrolled. Fewer turns do not prove
better answers. Verified follow-ups are individually labeled by the LLM as correction, refinement,
or new-question, including Chinese prompts. Initial-task analysis is isolated from
follow-ups. Labels and translated summaries can still be wrong. Similarity is
computed on initial summaries for attribution and on specific intents for clustering.
Truncation and embedding recall can miss matches. Release eras cannot establish which
model was selected. Inspect actual prompts before drawing conclusions.

## Three queries

The files under [`queries/`](queries/) are also shipped in the Python package.

```sh
.venv/bin/pa query evolution --store demo/store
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
provenance and authored scenario labels. Rebuild the exact synthetic scenarios:

```sh
python3 demo/gen.py
.venv/bin/python demo/build_store.py --store /tmp/new-demo-store
```

The output directory must not exist. The builder uses the same local embeddings,
complete-link similarity checks, graph writes and attribution logic as production,
with disclosed synthetic-author intent/turn annotations instead of a provider.
It refuses inputs that differ from the authored requests. Real imports continue to
use LLM matching; coarse offline labels do not become verified comparisons. The
source JSON is byte-reproducible; Relate storage part names need not be.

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

**AI tools:** See [AI tools and provenance](docs/AI_TOOLS.md) for the build,
coordination, and review tools. Codex CLI implemented and verified the application.
Antigravity/Gemini supplied the synthetic generator and fixture; its privacy and
signal checks were repaired before publication. DeepSeek extracted task categories
and summaries and labeled multilingual turns during private ingestion.
The final demo uses disclosed synthetic-author labels so it can be rebuilt without
a provider key. FastEmbed / MiniLM generated local embeddings.

**Reused-code disclosure:** started 2026-11-29 with no pre-existing application
code. The synthetic generator was created in parallel for this project. Third-party
runtime libraries are declared in `pyproject.toml`; no external application was
copied. [MIT license](LICENSE).

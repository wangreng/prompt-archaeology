# Synthetic fixture provenance

Antigravity/Gemini supplied the original generator and export builder in parallel
for this project. M5 retains that builder, nine original concrete task inputs, and
all 72 stable conversation IDs. Unused variations were removed so each family now
repeats the same operation, input and deliverable; grouping is not relaxed to hide
unrelated tasks. Personal names and contact addresses were replaced with role labels.
No real conversation material is used.

Run `python3 demo/gen.py`. Its UUIDv5 IDs, dates and text are deterministic.
Run `.venv/bin/python demo/build_store.py --store /tmp/new-demo-store` to build a
fresh Relate graph without a provider key. Local embedding weights are needed for
building (downloaded on first build); viewing the committed store needs no weights.
The builder refuses to overwrite any existing output directory.

## Authored stories

Each of nine chains has eight conversations:

- SQL totals, quoted CSV parsing, and multiplication worksheets repeat the same
  prompt across synthetic model labels while follow-up effort falls.
- React fetching, feature specifications, and vendor follow-ups hold the model
  fixed while known constraints and examples are added to the initial prompt.
- Paper summaries and travel planning remain iterative: no improvement is claimed.
- Checkout API diagnosis includes short-gap retries and longer revisits, with
  explicit no-improvement controls.

These are controlled examples of the rules, not evaluations or historical model
performance. Synthetic author annotations describe intent, structure and follow-up
labels in `DEMO_ANALYSIS`. The builder validates each initial request and label count,
requires the same concrete base request for a match, and still applies production
pairwise similarity and complete-link clustering. It does not bypass similarity
thresholds or force graph membership by broad family name. The graph labels its
source as `authored synthetic fixture`; no provider verification is claimed.

M7 retains all 72 IDs and nine groups, and overrides the eight checkout API chats
with four retry pairs. The strongest is 19 turns/6 corrections → 25 minutes after
last activity → 1 turn/0 corrections. Controls include 8/3 → 7/4 and 4/2 → 6/3;
neither is labeled a reduction in back-and-forth. The final pair is 10/3 → 2/0.
All eight omit model IDs to exercise inferred ModelEra nodes. Other fixture model
labels remain synthetic. The graph has 4 retries, 59 revisits and no legacy edges.
The default shows an actual adjacent retry, with a cross-era revisit below it.
Answer quality is not scored.

M15 compiles a self-wiki in the demo builder. Authored source labels separate
`synthetic-quick-chat` (one user turn) from `synthetic-threaded-chat` (more turns)
to illustrate source disagreement in 2026. These are constructed contexts, not
real platform observations. Existing dates, prompts and 72 IDs remain unchanged.
Recorded model and habit changes provide supersession examples. No new generator
or provider is used.

M16b adds three Session nodes (separate from the 72 Conversation histories):
checkout attempt A, its recovery B, and a quoted-CSV importer fix. The recovery
BenchTask has DERIVED_FROM links to both checkout sessions; each task retains a
synthetic baseline model label. Two runnable candidates have portable authored
base/final source trees in bench/, and one lacks a final checkpoint and remains
review-only. The extra Session retry is not part of the four Conversation retry
comparisons above. Rebuild these with build_bench.py; build_store.py includes them.

Commitment examples replace four existing refinement turns: SQL and CSV proposals
remain open, while a React AbortController proposal gains later decided wording.
Initial requests, IDs, turn counts, corrections, retries and revisits stay unchanged.

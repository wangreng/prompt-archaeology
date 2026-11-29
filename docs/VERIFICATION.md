# Verification record

Verified on 2026-11-29, Linux x86-64, Python 3.12.3, Relate 1.4.0, system Google
Chrome in headed mode. Final local suite: **38 tests passed**. Source and decoded
demo-graph privacy scan passed. Wheel build includes all queries, templates and
static assets. Desktop and mobile browser flows pass without JavaScript errors or
non-local requests.

## Milestones

| Milestone | Evidence |
| --- | --- |
| M1 | Persisted nodes/edges/vector index reopened; exact vector query passed. One pytest test; demo CLI, HTTP curl, headed Chrome status-page capture inspected. PR #1 squash merged. |
| M2 | 300-conversation trial, then full private import completed. 2,369 nonempty conversations and 19,581 user prompts; 42 empty conversations excluded. Reimport: 0 processed, 2,369 skipped. Five private examples saved outside the repository. Ten tests, demo CLI, HTTP curl, headed Chrome capture inspected. PR #2 squash merged. |
| M3 | Three real Cypher queries exposed in CLI and page. Thirteen tests; task selection, filtering, every query control, desktop/mobile screenshots, and no horizontal page overflow verified in headed Chrome. PR #3 squash merged. |
| M4 | Deterministic 72-conversation fixture and freshly built Relate store: 60 verified tasks, 12 evolution pairs. Thirty-eight tests, privacy scan, wheel resources, demo CLI and HTTP, and headed browser flow pass. Clean-clone and CI checks pass as recorded below. |

No private conversation text, summaries, names, exports, graph files, or keys are
included in this report. Private reports remain outside the repository. Missing
model IDs remain unknown, with separately inferred release-era attribution.

## Runnable demo

The three query interfaces agree: **11 inconclusive** and **1 model signal** across
12 adjacent pairs. The model signal is a documented synthetic calibration repeat.
The strict intent rules retain 60 clusters from nine authored families; no prompting
signals are manufactured to fill the split. Endpoint comparison is classified
separately from adjacent pairs.

Commands exercised:

```sh
uv run pytest -q
uv run python scripts/privacy_check.py
uv run pa status --store demo/store
uv run pa query evolution --store demo/store
uv run pa query attribution --store demo/store
uv run pa query patterns --store demo/store
env -u PA_LLM_API_KEY PA_LLM_KEY_FILE=/nonexistent HF_HUB_OFFLINE=1 ./demo.sh
uv run python scripts/browser_flow.py m4
curl -fsS http://127.0.0.1:8000/api/query/attribution
uv build
```

The browser test changes tasks, filters the index, runs all three queries, checks
results and errors, and measures document width at 1360px and 390px. The task list,
timeline, and long prompts intentionally scroll within their own containers.

[Desktop screenshot](screenshots/desktop.png) · [Mobile screenshot](screenshots/mobile.png)

## Final review

A separate read-only review identified four important issues; each was reproduced
by a failing test, fixed, and verified green:

- Overlapping export revisions could oscillate across reruns. The first occurrence
  now wins consistently; README explains input ordering.
- Extraction cache files inherited broad permissions. New/existing cache directories
  are restricted to 0700, files to 0600; the existing private cache was remediated.
- Identical concurrent requests shared a temporary path. Both offline and online
  cache writes now publish atomically from unique private temporary files.
- Arbitrary Host headers were accepted. Only localhost and loopback addresses are
  trusted; invalid hosts return 400.

The provider/model reclassification concern is now addressed by verified analysis
fingerprints. All five Devin PR #2 findings were retrieved through review comments
and accepted: duplicate revision oscillation, incoming similarity links lost on
update, follow-ups crowding neighbour retrieval, report permissions during writes,
and cache permissions. Regression tests cover each; disposition is posted on PR #2.
The synthetic generator's original no-names claim needed repairs, recorded in its
provenance document.

V2 tests additionally cover release boundaries, inferred verdict labels, exact
multilingual follow-up coverage, complete-link clustering, isolated initial-task
analysis, rejecting unchanged report examples, scoped disclosure, identical-prompt pattern-label disagreement, and invalidating stale
verification after interrupted reanalysis.

Raw byte scans of compressed graph files produced meaningless Unicode matches, so
privacy verification scans decoded node/relationship properties. Lockfile substring
hits were only framework package archive names, not credentials. The graph was
rebuilt from sanitized source so no deleted unsanitized fixture data survives in
its parts. The included screenshots show only that synthetic graph.

## Clean checkout and CI

A fresh remote clone ran `./demo.sh --port 8001` with the API key unset, an
invalid key-file path, and `HF_HUB_OFFLINE=1`. Package installation, page rendering,
CLI/HTTP queries, and headed desktop/mobile browser flows passed. No model weights
or provider calls were needed. GitHub Actions passed the V2 implementation commit;
final PR checks must pass again before squash merge.

The committed Relate lock sentinels and WAL header are required to reopen a fresh
read-only store; a regression test reconstructs only git-tracked store files.

The final packaging review identified unavailable Python 3.15 embedding wheels.
The project now declares Python <3.15, pins the uv bootstrap to 3.12, and gives a
clear fallback message for unsupported interpreters.

## Limits

No causal quality claim is made. LLM classification and English intent embeddings have
known accuracy/recall limits. Offline extraction cannot create verified evolution edges.
Only Linux x86-64 was exercised; the fallback installer and other OS/CPU combinations
are not independently verified. No real-data screenshots were captured or published.

## M5 verification

M1–M4 results above record those milestones. M5 replaces the demo with nine coherent
chains of eight conversations. Current suite: **49 tests passed**. Privacy scan of
source and decoded graph properties passed. Endpoint stories: three model signals,
three prompting signals, two inconclusive and one restart. Adjacent totals: 21 model,
seven prompting, 28 inconclusive and seven restarts; intermediate flat structure is not
promoted to an improvement.

Regression checks cover read-only legacy edges without flags, explicit .95 threshold
reuse on unchanged and incremental online imports, restart precedence and 24-hour
boundaries, selected-task graph isolation, strongest default selection and collapsed
singletons. Headless system Chrome at 1440x1000 exercises all nine chains, all four
verdicts, graph node selection and Cypher inspection, three query controls, filtering,
and mobile overflow. Captures: `/tmp/m5-default.png` and `/tmp/m5-graph.png`.

The graph and labels are synthetic; no private data was accessed or changed for M5.
Synthetic annotations are explicitly disclosed in the page and fixture provenance.

Final review regressions also cover last-activity restart timing, overlap rejection,
latest-adjacent restart precedence, legacy threshold migration, cross-task query
exclusion and stale verdict refresh without a provider key. The additional real
Relate browser fixture verifies readable 25-node graphs at mobile width and search
that reveals singleton matches. Final suite: 49 tests passed.

Fresh remote clone verification uses `./demo.sh --port 8002`, with the API key unset,
a nonexistent key-file path and embedding downloads disabled. The launcher installs
successfully and serves the complete demo without provider access. Headless flows
and screenshots are recaptured from that checkout after final implementation changes.

## M6 verification

54 tests pass with provider HTTP blocked and ambient credential variables cleared.
The credential regressions cover no implicit file lookup, explicit-file selection,
environment-key precedence, offline no-read behavior, and missing-key CLI failure
before input or store creation. No LLM requests were made for this milestone, and
no revoked credential file was read.

A fresh remote clone launched with `./demo.sh --port 8006`, both credential variables
unset, and embedding downloads disabled. CLI/HTTP checks and the full headless
browser flow passed. Missing-key ingestion exits 2 with an offline suggestion and
creates no store. The privacy scan passes. Both README screenshots in `docs/img/`
are 1440x1000 captures of the synthetic demo and were visually inspected.

## M7 verification

52 tests pass with provider HTTP blocked and ambient credentials cleared.
Relationship regression checks cover forward direction, exact 24-hour boundaries,
last-activity gaps, overlap exclusion, deltas, atomic/idempotent migration,
correction flags, ModelEra context, and verified intent isolation in all queries.

The synthetic store contains 72 conversations in nine groups, four retries and
59 revisits, with zero legacy edges. Headless Chrome at 1440×1000 checks the
19/6 → 1/0 retry, non-improving control, cross-time comparison, graph/timeline
selection, all three query tables, filtering, mobile overflow and browser errors.
Screenshots: /tmp/m7-top.png, /tmp/m7-graph.png and /tmp/m7-full.png.
The two README screenshots show only synthetic data and were visually inspected.

Private migration used existing extracted graph properties, with a backup outside
the checkout. It made no provider requests and read no credentials. Aggregate
counts and five examples were printed to stdout only. The private loopback server
responds HTTP 200 on port 8007. Missing last-activity timestamps use the labeled
creation-time fallback; these gaps do not establish when the earlier chat ended.

A fresh remote clone of milestone/m7 launched ./demo.sh on port 8008 with both
credential variables unset and HF_HUB_OFFLINE=1. The full M7 headless browser flow
passed against that checkout; all three screenshots were recaptured and inspected.
The source/decoded-graph privacy scan and wheel/source distribution build pass.

## M8 verification

Copy and timeline-label update only; graph/schema/query behavior and layout remain
unchanged. 52 tests and the source/decoded-graph privacy scan pass. Headless Chrome
on the synthetic demo verifies duplicate-date HH:MM labels, unique-date labels,
retry controls, cross-time comparison, linked selection, all three queries,
filtering and mobile overflow. No JavaScript errors or non-local browser requests.

The 1440×1000 captures /tmp/m8-top.png and /tmp/m8-graph.png were visually inspected
and copied to docs/img/compare.png and docs/img/graph.png. README now leads with the
queryable-history pitch, strongest finding, other graph capabilities and then run
instructions. Private statistics are aggregate only. No provider calls, credential
access or private store changes were made.

### M8 timeline fix

The timeline now retains YYYY-MM-DD on every point and adds HH:MM on a second
line for each point adjacent to another on the same date. The browser regression
failed against M8's time-only labels, then passed after the template fix, including
the unique-date case and visibility of the 2024–2026 span. All 52 tests and privacy
scan pass. Retaken /tmp/m8-top.png (1440×1000) was inspected and copied to docs/img.

## M9 verification

The page and README use “Know your chats, know yourself” with the queryable-history
subline and habits framing. Existing graph, layout, data and queries are unchanged;
the existing intro text element now sits under the H1. Reduced back-and-forth is
not presented as answer quality or causation, and eras remain inferred.
52 tests, privacy scan and the full headless browser flow pass, including timeline
dates/times, controls, linked selection and queries. /tmp/m9-top.png was captured at
1440×1000, visually inspected and copied to docs/img/compare.png.
No provider calls or credential access were used.

## M11 verification

56 tests pass. Profile tests exercise local-time weekday rollover, UTC rebuilds,
denominators, zero/empty data, missing vectors, deterministic clustering, graph
membership preservation, idempotence and snapshot invalidation. Privacy scan passes.

The synthetic profile has 72 chats and nine topics. Headless Chrome checks the
168 heatmap cells, 36 monthly bins, four habit measures, profile query and existing
retry/revisit interactions at desktop and mobile widths. /tmp/m11-demo-top.png
was captured at 1440×1000, inspected and copied to docs/img/compare.png.

The private store was backed up outside the checkout, profiled locally in
Asia/Shanghai and served on loopback port 8007. Aggregate key numbers were printed
to stdout. /tmp/m11-private-profile.png contains only its profile and is mode 0600;
it is outside the repository and is excluded from all public media.
No provider calls or credentials were used. Local review checked that Topic
membership cannot affect verified history relationships or task selection.

## C2 verification

Mocked MCP tests cover inclusive paged deduplication, old-conversation revisions,
failure checkpoint safety, saturated timestamp pages, token requirements and
redirect/error-body suppression. The authorized live read-only test found five
demo rows: first sync processed five; second sync fetched zero. No LLM key or
provider was used. Live-test state and data remain outside the repository.

## C3 verification

88 Python tests pass, plus Node parser tests for all three synthetic platform
fixtures, active-branch selection, model_slug, Gemini frames and missing times.
The unpacked MV3 extension passed headless Chromium with a routed synthetic
ChatGPT page and the real loopback Flask receiver: session auth remained in-tab,
one revision imported, replay deduplicated and popup status updated.
Receiver tests cover token authentication, remote-peer/origin denial, stale
updates, invalid payloads and retry after failed ingestion. A regression prevents
unknown non-Claude captures receiving Claude release-era labels.
Privacy scan and diff checks pass. No authenticated live platform sessions were
used; unofficial APIs remain a compatibility risk. Gemini deliberately fails
instead of silently falling back to truncated visible DOM history.

## C4 verification

95 Python tests pass, including seven file-import tests: streaming reads before
end-of-file, active ChatGPT branch/model ID, ambiguous branch and missing-time
rejection, Gemini chronological grouping/deduplication, explicit HTML responses,
missing responses, stable no-thread IDs, wrapper forms, multi-part ZIPs without
extraction, offline graph ingestion and private temporary-file cleanup.
Malformed normalization never reaches ingestion. Node extension parser checks,
privacy scan and diff checks pass. No LLM calls or paid keys were used.
Only synthetic exports were available; real ChatGPT/Gemini exports are untested.

## M12 profile verification

100 Python tests pass, including observed monthly bounds, partial-month styling,
empty/future-date handling, deterministic short phrase labels, friction ranking,
local-agent source/model aggregation and old-snapshot refresh. The synthetic
browser acceptance covers profile, graph/timeline selections, retry controls,
queries and responsive layouts. Private profile was backed up and recomputed
locally; screenshots remain outside the checkout. No LLM calls or keys.

M12 label follow-up excludes generic task scaffolding (for example,
"determine whether") before phrase ranking; a repeated database-indexing
fixture verifies that the topic wins. Video v2 final recording is held for M13.

## M14 — preview and first useful actions

- README reduced to 213 lines; four embedded Cypher examples executed against the
  synthetic demo (4 / 59 / 14 / 4 rows). Relative documentation links checked.
- Preview tests cover local-agent new files, incomplete tails and rewritten files;
  metadata-only archive revisions; Gemini unchanged imports; ChatGPT ZIP/error
  handling; Claude CLI duplicate/update handling; and authenticated browser preview.
  Snapshots assert unchanged file bytes and modification times, including checkpoints;
  missing destinations remain absent. No provider or live archive credentials used.
- `scripts/browser_m14.py` verifies all three starter actions, both profile topic
  actions and exact rendered graph membership, desktop/mobile overflow and console
  errors. Existing M13b browser acceptance also passes.
- Inspected `/tmp/m14-top.png`, `/tmp/m14-search.png`, `/tmp/m14-investigate.png`,
  and `/tmp/m14-mobile.png`. Desktop is 1440×1000; mobile is 390×844. Controls remain
  understated; topic scope is named explicitly rather than conflating topics with
  verified tasks or similarity communities.
- Full suite: 130 Python tests; extension parser checks and privacy scan pass.
  Preview reports source files for agent logs and conversations for other sources.
  Browser preview is a receiver endpoint; normal extension capture still imports.
- Legacy M12 direct conversation/topic links remain readable by Investigate;
  a regression test verifies membership and unchanged store bytes/timestamps.

## M15 — compiled self-wiki

- 169 Python tests pass; extension parser checks and public-tree/demo privacy scan
  pass. New tests prove distinct evidence counts, the three-conversation habit gate,
  ties and half-year thresholds, same-period source conflicts, supersession,
  append-preserved statements, deterministic reruns, and read-only HTTP behavior.
- `/wiki` and `/api/wiki` query compiled Fact/WikiPage nodes. Homepage profile reads
  the WikiPage snapshot even when the upstream Profile payload is unavailable.
  Existing archive hybrid recall remains separate and unchanged.
- Chrome acceptance in `scripts/browser_m15.py` follows page navigation, searches
  facts, expands provenance into a real conversation, inspects conflicting sources
  side by side, and checks dated/struck supersession and mobile overflow. Screenshots
  inspected: `/tmp/m15-{profile,conflict,evidence,history,search,mobile}.png`.
- A clean local clone installed with `uv sync --frozen`; its own `./demo.sh --port
  8138` served the compiled wiki and both lifecycle examples. `pa compile` reran
  without changing aggregate counts. The demo builder also completed independently
  using authored annotations and cached local embeddings, with no provider calls.
- Fact totals depend on prior compilation history: a rebuilt demo also retains
  observations compiled during earlier ingestion stages. The committed fixture
  contains the final source annotations and a complete provenance graph.
- The authorized private store was backed up outside the checkout and compiled;
  only aggregate facts/superseded/conflicts were printed to stdout. No private
  facts, excerpts or screenshots were copied into the repository.
- Reference read: Anthropic's knowledge-wiki README. Original deterministic compiler
  code adopts its provenance, conflict-retention and read-only retrieval pattern;
  no Managed Agents or provider credentials are used.
- Reverted source records create a new observation revision rather than a
  supersession cycle. Wiki searches retain disagreeing peers even when only one
  statement matches. Both behaviors were reproduced with failing tests, then fixed.
- Import→compile→edited import retains all three evidence links and opens the
  original saved prompt. Period splits link old annual observations to both halves;
  new ties retire old dominance claims. Regression tests were RED→GREEN.
- Search expansion follows actual CONTRADICTS components, so separate historical
  disputes sharing a metric/period are not grouped together. Regression test passes.
- Repeated tie/majority changes keep linear same-period revision chains. Current
  facts cite edited prompts while old facts retain originals. Relationship refresh
  clears stale compiled profile navigation. All three regressions are tested.
- Review performance flags addressed: CLI/demo avoid a redundant final compile, and citation lists
  read summary fields rather than loading full saved transcripts.

- Integrated M16 from main; combined 169-test suite, parser/privacy checks and
  M15/M14/M13b browser acceptance pass with both wiki and benchmark UI present.

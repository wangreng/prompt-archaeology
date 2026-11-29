# Verification record

Verified on 2026-11-29, Linux x86-64, Python 3.12.3, Relate 1.4.0, system Google
Chrome in headed mode. Final local suite: **21 tests passed**. Source and decoded
demo-graph privacy scan passed. Wheel build includes all queries, templates and
static assets. Desktop and mobile browser flows pass without JavaScript errors or
non-local requests.

## Milestones

| Milestone | Evidence |
| --- | --- |
| M1 | Persisted nodes/edges/vector index reopened; exact vector query passed. One pytest test; demo CLI, HTTP curl, headed Chrome status-page capture inspected. PR #1 squash merged. |
| M2 | 300-conversation trial, then full private import completed. 2,369 nonempty conversations and 19,581 user prompts; 42 empty conversations excluded. Reimport: 0 processed, 2,369 skipped. Five private examples saved outside the repository. Ten tests, demo CLI, HTTP curl, headed Chrome capture inspected. PR #2 squash merged. |
| M3 | Three real Cypher queries exposed in CLI and page. Thirteen tests; task selection, filtering, every query control, desktop/mobile screenshots, and no horizontal page overflow verified in headed Chrome. PR #3 squash merged. |
| M4 | Deterministic 72-conversation fixture and freshly built Relate store: nine tasks, 63 evolution pairs. Twenty-one tests, privacy scan, wheel resources, demo CLI and HTTP, and headed browser flow pass. Clean-clone/CI results are finalized below before merge. |

No private conversation text, summaries, names, exports, graph files, or keys are
included in this report. Private exports had no model metadata: their 222 evolution
pairs are inconclusive, not evidence for model improvements. The private report
remains outside the repository.

## Runnable demo

The three query interfaces agree: **56 inconclusive**, **6 prompting signals**, and
**1 model signal** across adjacent pairs. The model signal is a documented synthetic
calibration repeat. Endpoint comparison is separately classified from the earliest
and latest prompt; it is not the adjacent-pair split.

Commands exercised:

```sh
uv run pytest -q
uv run python scripts/privacy_check.py
uv run pa status --store demo/store
uv run pa query evolution --store demo/store --task 'debug sql queries'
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

The review also noted provider/model changes do not reclassify unchanged records.
This is documented: use a fresh store for that operation. Source fingerprints stay
stable for cheap reruns. The synthetic generator's original no-names claim needed
repairs, recorded in its own provenance document.

Raw byte scans of compressed graph files produced meaningless Unicode matches, so
privacy verification scans decoded node/relationship properties. Lockfile substring
hits were only framework package archive names, not credentials. The graph was
rebuilt from sanitized source so no deleted unsanitized fixture data survives in
its parts. The included screenshots show only that synthetic graph.

## Clean checkout and CI

Final clean-clone run and remote CI are pending at this intermediate commit; this
section will be updated with their actual results before milestone completion.

## Limits

No causal quality claim is made. Correction detection and English embeddings have
known language/recall limits. Offline extraction is coarser than provider extraction.
Only Linux x86-64 was exercised; the fallback installer and other OS/CPU combinations
are not independently verified. No real-data screenshots were captured or published.

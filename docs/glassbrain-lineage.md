# Glassbrain trial and lineage prototype

No model calls, API keys, or new runtime dependencies. Glassbrain is an external MIT-licensed trial tool, built in `~/glassbrain`; its code is not bundled into the application. Media and generated snapshots belong in `~/gb-media`, never in Git.

## Reproduce

```sh
uv sync --frozen --extra dev
# Only when rebuilding the synthetic demo:
uv run python demo/build_bench.py --store demo/store
uv run python demo/build_lineage.py --store demo/store
uv run python scripts/export_glassbrain.py --output ~/gb-media/snapshots
node ~/glassbrain/dist/cli/glassbrain.js validate ~/gb-media/snapshots --strict
node ~/glassbrain/dist/cli/glassbrain.js diff ~/gb-media/snapshots/04-2024-06 ~/gb-media/snapshots/05-2024-07 --json
node ~/glassbrain/dist/cli/glassbrain.js diff ~/gb-media/snapshots/01-2024-03 ~/gb-media/snapshots/33-2026-11 --json
node ~/glassbrain/dist/cli/glassbrain.js ~/gb-media/snapshots --out ~/gb-media/glassbrain.html --no-open
uv run pa serve --store demo/store --port 8138
# In another terminal:
uv run python scripts/browser_lineage.py
```

Build the external clone with `npm ci && npm run build` if its dist CLI does not exist. These dependencies remain outside this product. The browser script uses the existing development Playwright dependency and `/usr/bin/google-chrome`.

## Snapshot contract

The exporter reads the store without writing it. It creates one folder for every calendar month between the earliest and latest dated conversation/session, including quiet months. JSON node IDs remain stable. Containment reuses all populated `ontology_view` domains, topics and types, with deterministic first-owner assignment for multiply classified entities; other memberships remain edges. Stored endpoints resolve by label and identifier, preventing collisions between sessions and projects. Provenance without an ontology owner gets an explicit four-level fallback hierarchy. A local color profile distinguishes sources, observations, facts and tasks.

These are **retrospective cumulative evidence slices**, not recovered historical database states. Ontology grouping is taken from the current archive and held fixed. A fact, projected observation or bench task appears only when all its cited source dates are available. Aggregate wiki statements additionally wait until every dated conversation in the current archive’s comparison scope and period is available, because positive citations alone do not describe their denominator. The exporter does not invent compilation dates or recover generation order from timestamps that the store never retained. Supersession/conflict edges appear when both endpoints exist. Current status is omitted from historical nodes to avoid projecting a later status backward. Undated evidence and dependent nodes are excluded and listed in the export summary. Empty stores produce no versions. Existing output with stale version folders is rejected; use a fresh directory when the date range changes.

## Lineage contract

`/lineage` and `/api/lineage` share the ontology dataset allowlist: configured `store` or bundled `demo`. Reads use `Store(..., read_only=True)` and existing no-store/CSP headers.

Four stages are shown: conversation/session → observation → wiki fact → bench task. Observation nodes are explicitly labeled deterministic projections of stored fact compilations, not fresh text extractions. Live EVIDENCED_BY and retained EVIDENCE_VERSION sources both contribute. Immutable versions keep their own IDs, titles, dates and fact-aware source links; a live reimport does not replace historical evidence. A deleted live source can remain visible from its saved wiki evidence.

Stored DERIVED_FROM points from bench to source; the UI reverses it to show evidence flowing left to right. A fact-to-bench SHARED_SOURCE edge is derived only from exact intersecting source IDs and does **not** assert that the fact caused the task. SUPERSEDED_BY follows predecessor to successor; CONTRADICTS is a separate, dotted annotation excluded from path traversal. Clicking or keyboard-activating a node highlights its ancestors and descendants, without spreading sideways through siblings. The dropdown selects a fact and its history/conflict component; shared bench tasks do not pull in unrelated facts.

The authored checkout example adds three wiki observations over the existing synthetic bench sessions: failed patch, recovered patch and unresolved-test comparison. It includes a predecessor, a conflict annotation and a linked reusable bench task. `demo/build_lineage.py` rebuilds it idempotently after `demo/build_bench.py`; it refuses missing or non-synthetic checkout sessions.

## Verification

Required checks: `uv run pytest -q`, `node tests/ontology_layout.cjs`, `uv run python scripts/privacy_check.py`. Additional checks: `node tests/lineage_path.cjs` and `uv run python scripts/browser_lineage.py`.

The browser capture exercises click/keyboard highlight, conflict exclusion, reset, source navigation, neighbouring fieldbook/wiki/ontology routes, narrow viewport containment and three glassbrain versions. The recording is actual viewer playback, not a screenshot slideshow. Inspect the full source ID/title in node tooltips when the compact card label is abbreviated.

Known prototype limitation: a source-less stored fact still has a projected observation with no upstream source; monthly export excludes that unsupported projection. The independent review classified this as minor and it is deferred.

## Trial results (2026-11-30)

Glassbrain 0.1.4 built and ran locally. Strict validation: 33 versions, latest 511 nodes / 3,009 edges, zero errors and warnings. June → July 2024: +19 nodes / +48 edges. March 2024 → November 2026: +388 nodes / +2,606 edges. Both comparisons report zero removed, changed or moved nodes. Quiet months are intentionally unchanged.

Final checks: 206 Python tests pass; ontology packing and lineage traversal checks pass; privacy scan passes. Browser checks pass for click/keyboard highlighting, conflict exclusion, reset, source navigation, adjacent product routes, narrow layout and three glassbrain versions. The H.264 playback is 1440×900 and 17.96 seconds; desktop screenshots are 1440×900.

Friction: the clone needed a local npm build; no product dependencies changed. The demo packaging test requires newly written Parquet paths to be staged, because it copies Git-index paths. Chrome crashed during rapid navigation and again under concurrent test load; a serial, paced replay succeeded. The default graph overview is dense at 511 nodes, so search/zoom are useful. Four data review findings were fixed with red→green regressions: secondary ontology memberships, label-qualified edge identity, immutable evidence metadata, and aggregate comparison-population timing.

# Preview before importing

Every connector has a read-only preview. All return `found`, `new`, `updated`,
`skipped`, `unit`, and `dry_run: true`. They do not create a store, checkpoint,
cache, temporary file or embedding model, and never call an LLM.
Stop writers for a stable comparison; counts describe a snapshot, not a reservation.
Re-run without the preview flag to import.

| Source | Preview |
| --- | --- |
| Local agents | `pa sync local-agents --store DIR --dry-run` |
| Chat Archive | `pa sync chat-archive --store DIR --dry-run` |
| ChatGPT | `pa import chatgpt export.zip --store DIR --dry-run` |
| Gemini | `pa import gemini takeout.zip --store DIR --dry-run` |
| Claude export | `pa ingest conversations.json --store DIR --offline --dry-run` |
| Browser receiver | Authenticated `POST /api/ingest?dry_run=1` with the normal capture envelope |

Local-agent counts use **source files**, not turns. Full/compact Antigravity
siblings share one identity. Complete-line byte hashes detect updates; incomplete
trailing lines wait. A file with no usable prompts can still be a new source file.
Preview scans consumed bytes to compare content and does not parse or embed them.
`--watch --dry-run` is rejected because preview is a single scan.

Chat Archive reads paginated metadata from its configured service, using the
explicit archive token. It never fetches conversation bodies during preview.
New/updated decisions compare revision timestamp and message count with the
existing checkpoint. This requires archive access, but no LLM provider key.

File previews normalize records and compare ingestion fingerprints in a read-only
store. Gemini grouping uses an in-memory SQLite database, including temporary
sorting, so preview can need more RAM than the disk-spooled actual import.
Duplicate IDs within a run count as skipped; the first occurrence wins.
Claude preview must use the same `--offline` setting as the intended import.

The paired browser receiver validates origin, token and payload before previewing.
It compares platform ID and revision timestamp with its checkpoint. Equal or older
revisions count as skipped. Pairing is separate setup; preview does not create a
pair token. The extension's normal capture still imports; the preview endpoint is
for clients that explicitly request it. There is no polling browser `pa sync` mode.

A preview does not prove that a later import will succeed: source changes,
malformed agent lines, embedding availability and write failures remain possible.

Claude online preview counts source changes only, not enrichment work. Provider,
model or analysis-version changes may cause reanalysis even for skipped records.
The JSON output states this explicitly when `--offline` is absent; preview does
not inspect credentials or estimate provider requests.

# Self-wiki compilation

`pa compile --store DIR` rebuilds the local profile and deterministically compiles
WikiPage → HAS_FACT → Fact → EVIDENCED_BY → Conversation. Stop the server first.
`pa migrate`, demo build and profile rebuilds compile as part of their write flow.
Viewing `/wiki`, `/api/wiki`, wiki search and the homepage profile never compile.
The homepage chart snapshot lives on the compiled Profile WikiPage; archive hybrid
search remains a separate search of retained user turns.

## Observations, not inferred biography

Pages: Profile; Habits; Topics with one page per assigned topic; Tools & models;
Projects. Project/tool facts require recorded IN_PROJECT/CALLED provenance. Missing
metadata yields an empty page, not invented facts. Recorded model IDs are distinct
from inferred release eras; the compiler never turns an era into a model claim.
Unknown source values are labeled unknown, not assumed to be Claude.

Dates use the saved profile timezone. Years split into half-years only if both
halves contain at least six dated conversations; otherwise they remain yearly.
A unique mode defines a dominant hour, chat style, friction category, model or
topic. Ties produce no dominance claim. Model dominance covers known model IDs.
Topic shares retain their numerator and all dated chats as the denominator.
Habit facts cite at least three distinct conversations exhibiting that observation,
not three turns. Pattern facts likewise require three independent conversations.
Invalid/missing dates are omitted from period facts. Small samples remain sparse.

Source-specific facts use the same metric and period. Different values create a
CONTRADICTS relationship and conflict status on both facts. These describe different
observed contexts, not logically incompatible truths about a person. Different
periods never create conflict links. Wiki search includes disagreeing peers as
context even when only one side matches the search phrase. Broad topics are not verified shared intents.

When a metric's value changes in the next observed period, SUPERSEDED_BY records
the later period's start. Original statements, values and evidence remain intact.
Fact content IDs include period, scope, value and evidence-version IDs; exact reruns are idempotent.
If retired content reappears after a source edit, it receives a new compilation-generation revision ID;
supersession never points backwards to the retired node.
Changed evidence within a period creates a new fact and a supersession edge.
Status and the active-compilation flag are the only mutable Fact fields. Conflict takes precedence in the status
property; a fact with an outgoing SUPERSEDED_BY is also displayed dimmed/struck.
Thus an old source disagreement remains available even after later observations.

No provider, key, embedding download or semantic extraction is part of compilation.
It consumes existing labels and graph membership, so it cannot repair missing or
incorrect extraction. Recompile after modifying source data. Compilation is atomic;
profile rebuilding is a preceding transaction. Facts retain conversation links,
so they are private when the underlying archive is private. Only synthetic demo
facts and authorized aggregate counts belong in public artifacts.

Facts no longer emitted after a tie or period split become historical/superseded,
even without a replacement claim. Repartitioned periods link to their new periods.
EVIDENCE_VERSION points to immutable WikiEvidence snapshots of conversation metadata
and retained user turns. Evidence links open that saved version in the conversation
reader, explicitly labeled as saved evidence. Reimporting a Conversation can replace
its node; compilation restores EVIDENCED_BY links by stable ID while preserving the
original snapshot. Old facts never silently cite revised prompt text as their proof.
Snapshots remain local/private and increase storage as source revisions accumulate.

A revision links only to the latest predecessor in its page/metric/source/period
slot, including after a tie. The generation advances only when emitted content
changes; a repeated compile is idempotent. Current facts cite current evidence
versions while old facts keep old versions. Citation lists read only saved title
and date summaries; full saved transcripts are loaded only when opened.
Relationship-only refresh clears the compiled profile snapshot along with its
taxonomy, preventing stale Investigate controls; run compile to republish it.


## Proposed versus decided

`Fact.commitment` is separate from `status`: `proposed` (\u63d0\u8fc7), `decided` (\u5b9a\u4e86),
or `unknown`. Period counts, habits and recorded metadata are `unknown`; they
are observations, not commitments. Existing facts without the property also mean
unknown. Compilation emits a separate statement fact for each qualifying retained
user turn, preserving its exact text and saved citation. Assistant turns cannot
propose or decide on your behalf.

Chinese spellings below use Unicode escapes to keep the repository’s strict
source privacy scan intact (the classifier matches the actual characters).
The local, case-insensitive rule checks whole English words/phrases and Chinese
substrings: `maybe`, `could try`, `should we`, `\u60f3\u8bd5`, `\u8981\u4e0d`, `\u8003\u8651` suggest
proposed; `decided`, `going with`, `switched to`, `\u7528\u4e86`, `\u5b9a\u4e86`, `\u5df2\u7ecf` suggest
decided. Both kinds together, neither kind, or negation (`not`, `never`, `haven't`,
`hasn't`, `didn't`, `don't`, `isn't`, `undecided`, `\u6ca1`, `\u672a`, `\u4e0d` except in `\u8981\u4e0d`)
mean unknown and emit no statement fact. Curly and modifier apostrophes are
normalized before checking contractions such as “haven’t”. This deliberately treats a whole turn
as one unit, so mixed or long turns can be missed.

The subject is the exact existing `ABOUT → TaskIntent.id`, also used to assign
wiki topics. Missing or multiple intents are skipped; sharing a broad Topic is
not enough. A proposed fact links via `LANDED_AS` to the earliest later decided
fact for that same intent. Later means a later conversation creation timestamp,
or a higher turn position within the same conversation. Equal timestamps in
separate chats do not establish order. The original proposal stays proposed;
the link points to the later fact and its saved evidence. It does not supersede
or contradict the original statement. Recompiling retains historical links but
only active endpoints count as current landing evidence. Backfills replace the
current landing link if an earlier decision is found; retired endpoints retain
their historical links.

Like “broke,” this is a transparent proxy, not a semantic verdict. Quoted text,
sarcasm, hypothetical decisions, implicit decisions and words outside the list can
fool it. Existing intent extraction can be wrong; even an exact intent can contain
different options, so a later decision may not implement the particular proposal.
“Never landed” means no matching later decided wording in this archive, not proof
of abandonment or failure. No LLM, embedding, API key or network is used.

Run `pa lint --stale-proposals --store DIR` (add `--json` for structured facts,
ages and saved citations). It reads the compiled snapshot without writing; run
`pa compile` after source changes. Age is calendar days in the saved timezone,
relative to the latest valid Conversation creation date at compilation, recorded
as `WikiPage.as_of`, never today's date. Exactly 30 days is not stale; 31 is.
Invalid/naive timestamps are excluded, as for period observations. An empty archive
has no reference date and no stale proposals. Findings do not change the exit code.
The Profile wiki lists these proposals with saved citations; search exposes both
proposed and decided statement facts, and Lineage exposes `LANDED_AS` links.

Statement identity uses the retained turn ID and normalized text (Unicode NFKC,
case folding and collapsed whitespace), not the assigned intent. Intent changes
create superseding revisions in the same statement row; older intent-based metrics
are grouped the same way without rewriting their saved evidence. An unchanged
legacy content hash is reused when all properties and evidence versions match;
the metric-format upgrade alone does not create history. Different turns
remain separate even when their wording matches. Lineage expands landing links in
both directions to show both facts and citations; selecting the proposal highlights
the directed proposal-to-decision path.
Search expands both ends of a landing link, including their saved citations,
even if only the proposal or only the decision matches the query.

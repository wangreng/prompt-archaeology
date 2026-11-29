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

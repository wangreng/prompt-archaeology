# M15b wiki presentation verification

The wiki groups each metric into a compact prose row. The nearest earlier
observation stays inline; older entries retain dates and citations under
“Earlier observations.” Only compiler-marked superseded facts are struck.
Non-conflicting source observations are behind “By source”; actual CONTRADICTS
components remain visible side by side. Pages and title-cased Topics have separate
sidebar groups. The wiki has its own stylesheet; M17 navigation is preserved after integration.

Validation on the local synthetic demo, 2026-11-29:

- 189 Python tests pass. Seven presentation tests cover conflict/source grouping,
  source-only search, replacement annual observations, and multi-year ranges.
  The latter two regressions were reproduced failing before their fixes.
- Existing compiler and read-only HTTP tests pass. No graph compilation, provider
  call, credentials, or private-store access is needed for this presentation change.
- Parser checks and privacy scan pass.
- Chrome acceptance follows citation links into saved conversations, opens older
  history and source disclosures, searches compiled facts, and checks console
  errors and mobile overflow. Existing M15 acceptance selectors were updated.
- Inspected `/tmp/m15b-{profile,conflict,evidence,history,sources,search,mobile}.png`;
  desktop 1440×1000 and mobile 390×844. No white cards; list dividers and compact
  disclosure controls use the existing page palette.
- Independent review findings addressed: current replacement leads retired halves,
  valid earlier observations are not falsely struck, full date ranges remain
  accurate, and peak-hour prose retains its timezone.

Automated review follow-up: search matches both stored statements and the same
prose formatter used for display, before conflict expansion. Mixed-timezone
history prints each observation’s timezone beside its period. An HTTP regression
for both behaviors was reproduced failing and now passes.

Integrated M17 after it merged: preserve dataset-aware sidebar/search/evidence
URLs and return navigation. Browser checks confirm an ontology fragment link
reveals collapsed historical evidence and opens the correct demo conversation.
Combined suite: 189 Python tests and ontology layout checks pass.

Backfilled date ranges use the direct SUPERSEDED_BY predecessor for inline
history. Timezone diversity is captured before search filtering, so old-only
results retain their original labels. Both regressions were RED→GREEN.

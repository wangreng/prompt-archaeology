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
- Checkout API diagnosis repeats within 21 hours after correction-heavy chats;
  the short last conversation is classified as a restart, never improvement.

These are controlled examples of the rules, not evaluations or historical model
performance. Synthetic author annotations describe intent, structure and follow-up
labels in `DEMO_ANALYSIS`. The builder validates each initial request and label count,
requires the same concrete base request for a match, and still applies production
pairwise similarity and complete-link clustering. It does not bypass similarity
thresholds or force graph membership by broad family name. The graph labels its
source as `authored synthetic fixture`; no provider verification is claimed.

Endpoint verdicts: three model signals, three prompting signals, two inconclusive,
one restart. Adjacent-pair totals differ: 21 model, nine prompting, 32 inconclusive,
and one restart. A flat intermediate structure stays inconclusive even when effort
falls. The default page picks a strong endpoint contrast instead of an unchanged
intermediate pair. Answer quality is not scored.

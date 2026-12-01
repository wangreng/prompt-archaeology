# Persona demo: real structure, fictional content

Run `./demo.sh` and choose **Persona · real structure**, or open
`http://127.0.0.1:8000/?dataset=persona`. The synthetic dataset remains the default.
No keys, provider calls or embedding downloads are needed to browse either built store.

## Derivation

The local source archive had 2411 conversations. Whole-conversation filtering
left 1039 eligible; 350 were selected across dates, languages,
branches, corrections and recurring tasks. 689 eligible conversations
were not sampled. After judgment and validation, 277 remain.

Content was rewritten with an agy subscription into a fictional backend/full-stack
engineer with two daughters. Conversation/message timestamps, message counts,
roles, parent trees, active leaves, edits and regenerations were retained; identifiers
were deterministically hashed. Attachments, tool results, source citations and account
metadata were omitted. Content-block timestamps were retained in sanitized text blocks.
Identifying conversations were dropped rather than partially salvaged.

The new privacy review excluded 30 additional whole conversations from the prior 307-conversation export because they referenced real people. This includes a title/opening and full-text screens followed by a fresh random full-conversation review.

The local generator and its private exclusion rules are deliberately not included.
Neither original chats nor the denylist belong in git. The tables below contain
category totals only (first matching category, not overlapping counts).

| Initial exclusion category | Conversations |
| --- | ---: |
| apartment_sale | 4 |
| contact_or_address | 42 |
| credential_or_account | 6 |
| employer | 476 |
| empty | 43 |
| family_medical | 219 |
| finance | 223 |
| real_identity | 253 |
| school | 106 |

| Further judgment/validation exclusion | Conversations |
| --- | ---: |
| credential_or_account | 3 |
| employer | 5 |
| family_medical | 15 |
| finance | 2 |
| identifying_other | 1 |
| out_of_persona | 3 |
| real_identity | 4 |
| review_real_person_reference | 34 |
| rewrite_contract_exhausted | 1 |
| school | 3 |
| upstream_identity_pattern | 2 |

## Wristband comparison

Both chats were already represented in the selected export. They were replaced
in place by a coordinated rewrite, with both sides in each agy response, rather
than added as duplicate conversations. Shared opening prompts remain identical.
Validation retries retained corrective meaning in wording recognized by the
current detector and preserved the neutral commitment classification. Structure,
English/Chinese prefix checks and proposal/decision cues passed the local pipeline.
The current detector reads 9 user turns / 3 corrections versus 3 / 0.
Both final conversations passed deterministic leak checks and an independent agy
privacy review; their same-task judgment was refreshed against the rewritten prompts.

Normal edge rebuilding excludes overlapping sessions. The cached judgment therefore
explicitly marks this pair as an overlap comparison. The replay adds an annotated
RETRIED_AS edge only after checking shared verified intent, actual overlap, creation
order, a gap within one day, and whole-session friction. The overlap edge carries
`whole_session_friction`, not `broke_before`: some corrective turns came after the
second chat opened. The strict-retry query explicitly includes this annotated
overlap comparison. It retains actual timestamps and
uses the creation-time gap, labeled “creation times; sessions overlap.” It does not
claim a chat ended before the other began. This is the sole strict-retry result.

**A fresh chat with fewer turns; the sessions overlap, so this doesn't show the
restart fixed it.** No success acknowledgment was invented. The assistant's
speculative sensor explanations are preserved as chat content, not verified facts.

## Rebuild and validate

The built store was created by normal offline ingest using the local embedding model,
then replaying cached agy same-task judgments and compiling the wiki. Rebuilding
requires that embedding model to be available locally; browsing does not.

```sh
uv run pa ingest demo/persona/conversations.json --offline --workers 1 --store demo/persona/store
uv run python scripts/replay_persona_pairs.py
uv run pa compile --store demo/persona/store
uv run python scripts/persona_stats.py --write
uv run python scripts/privacy_check.py
PA_PRIVACY_DENYLIST=~/pa-private/denylist.txt uv run python scripts/privacy_check.py --source demo/persona --store demo/persona/store --store demo/store
```

The default generic scan decodes both bundled stores. Private validation also checks
the complete export, both decoded stores, and the whole PR diff against the local
denylist and original conversation identifiers without printing matching values.
A fresh random sample of 40 final conversations receives an independent agy privacy
review, in addition to the separate two-chat wristband review. Review inputs and
reports stay outside git. Automated privacy scans are heuristic checks, not proof
that re-identification is impossible; real timestamps and structure remain visible.

README figures and `demo/persona/stats.json` are derived from the built store;
`uv run python scripts/persona_stats.py` verifies they have not drifted.
Stale ages use the latest stored conversation date, not the viewer's current date.

The full-source private-denylist run also reports pre-existing public project references in `README.md`, `THIRD_PARTY_NOTICES.md`, `docs/REFERENCE.md`, and `pa/connectors/chat_archive.py`. These existing references are retained by explicit owner approval and reported separately; no scanner suppression was added. New diff content, persona data, and both decoded stores must have zero matches.

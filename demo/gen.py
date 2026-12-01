#!/usr/bin/env python3
"""Deterministic synthetic Claude conversations.json generator for Prompt Archaeology.

Generates nine controlled, recurring task histories of eight conversations each.
Uses the original supplied export builder, task inputs and stable identifiers.
M5 author labels illustrate three model signals, three prompting signals, two
inconclusive histories and one restart. They are not model performance measurements.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAMESPACE = uuid.UUID("c7f2a8b1-4e6d-4b2c-9a1f-8d3e5f7a2c90")
ACCOUNT_UUID = str(uuid.uuid5(NAMESPACE, "demo-account-primary"))
ROOT_PARENT_UUID = "00000000-0000-4000-8000-000000000000"


def det_uuid(key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, key))


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_conversation(spec: dict) -> dict:
    """Turn a compact conversation spec into a Claude-export-format conversation dict."""
    cid = spec["id"]
    conv_uuid = det_uuid(f"conv:{cid}")
    model = spec["model"]
    start_dt = datetime.fromisoformat(spec["date"].replace("Z", "+00:00"))

    # Assemble alternating human/assistant turns from (initial_prompt, initial_reply, corrections)
    turns: list[tuple[str, str]] = [
        ("human", spec["prompt"]),
        ("assistant", spec["first_reply"]),
    ]
    for user_fix, asst_fix in spec.get("corrections", []):
        turns.append(("human", user_fix))
        turns.append(("assistant", asst_fix))

    messages = []
    cur_dt = start_dt
    parent_uuid = ROOT_PARENT_UUID

    for idx, (sender, text) in enumerate(turns):
        if idx > 0:
            # Deterministic realistic spacing: assistant replies in 8-22s, human reads/types in 35-95s
            delta_s = (11 + (idx * 7 + len(cid)) % 14) if sender == "assistant" else (42 + (idx * 19 + len(text)) % 58)
            cur_dt = cur_dt + timedelta(seconds=delta_s)

        msg_uuid = det_uuid(f"msg:{cid}:{idx}")
        ts = iso_z(cur_dt)
        msg = {
            "uuid": msg_uuid,
            "text": text,
            "content": [
                {
                    "start_timestamp": ts,
                    "stop_timestamp": ts,
                    "type": "text",
                    "text": text,
                }
            ],
            "sender": sender,
            "created_at": ts,
            "updated_at": ts,
            "attachments": [],
            "files": [],
            "parent_message_uuid": parent_uuid,
        }
        if sender == "assistant":
            msg["model"] = model
        messages.append(msg)
        parent_uuid = msg_uuid

    return {
        "uuid": conv_uuid,
        "name": spec["title"],
        "summary": "",
        "model": model,
        "created_at": iso_z(start_dt),
        "updated_at": messages[-1]["updated_at"],
        "account": {"uuid": ACCOUNT_UUID},
        "chat_messages": messages,
    }


# ---------------------------------------------------------------------------
# 1. SQL DEBUGGING (8 convs) — Planted signal: MODEL GOT BETTER
#    User keeps the same terse one-liner + short SQL snippet style throughout.
#    Models upgrade from claude-3-opus -> claude-sonnet-5; corrections drop 4 -> 0.
# ---------------------------------------------------------------------------
# Original task inputs and stable IDs retained from the supplied generator.

SQL_DEBUGGING = [{'id': 'sql-01',
  'title': 'Debug Postgres query returning duplicate order revenue',
  'date': '2024-03-14T14:22:10Z',
  'model': 'claude-3-opus',
  'prompt': 'Why is this Postgres query doubling my order totals?\n'
            '\n'
            'SELECT o.customer_id, SUM(o.amount_cents) AS rev\n'
            'FROM orders o\n'
            'JOIN order_items oi ON oi.order_id = o.id\n'
            'JOIN shipments s ON s.order_id = o.id\n'
            "WHERE o.created_at >= '2024-01-01'\n"
            'GROUP BY o.customer_id;',
  'first_reply': 'The query doubles totals because joining both `order_items` and `shipments` creates a '
                 'fan-out. Use `SELECT DISTINCT` inside `SUM(DISTINCT o.amount_cents)`:\n'
                 '\n'
                 '```sql\n'
                 'SELECT o.customer_id, SUM(DISTINCT o.amount_cents) AS rev\n'
                 'FROM orders o\n'
                 'JOIN order_items oi ON oi.order_id = o.id\n'
                 'JOIN shipments s ON s.order_id = o.id\n'
                 'GROUP BY o.customer_id;\n'
                 '```',
  'corrections': [("No, that's wrong — if a customer places two different orders for $50.00 each, "
                   'SUM(DISTINCT) drops one of them.',
                   'Good catch. You should pre-aggregate shipments instead and remove `order_items` if '
                   "you don't need it, or use a subquery:\n"
                   '```sql\n'
                   'SELECT customer_id, SUM(amount_cents) FROM orders WHERE id IN (SELECT order_id FROM '
                   'shipments) GROUP BY customer_id;\n'
                   '```'),
                  ('Wait, you dropped the date filter and also I still need to filter to orders that '
                   "have at least one item in category 'hardware'.",
                   "Right, let's put back `created_at` and join `order_items` with a category filter:\n"
                   '```sql\n'
                   'SELECT o.customer_id, SUM(o.amount_cents) FROM orders o\n'
                   "JOIN order_items oi ON oi.order_id = o.id AND oi.category = 'hardware'\n"
                   "WHERE o.created_at >= '2024-01-01' GROUP BY o.customer_id;\n"
                   '```'),
                  ('Still broken — an order with 3 hardware items still triples `o.amount_cents`! Use '
                   'EXISTS, not a raw JOIN.',
                   'Fair point. Using `EXISTS` prevents any row multiplication:\n'
                   '```sql\n'
                   'SELECT o.customer_id, SUM(o.amount_cents) AS rev\n'
                   'FROM orders o\n'
                   "WHERE o.created_at >= '2024-01-01'\n"
                   '  AND EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = o.id AND oi.category '
                   "= 'hardware')\n"
                   '  AND EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.id)\n'
                   'GROUP BY o.customer_id;\n'
                   '```'),
                  ("Hold on, check refunded orders too — shouldn't we exclude `status = 'refunded'` or "
                   'NULL status safely?',
                   "Yes, in SQL `status != 'refunded'` excludes NULLs. Use `IS DISTINCT FROM`:\n"
                   '```sql\n'
                   'SELECT o.customer_id, SUM(o.amount_cents) AS rev\n'
                   'FROM orders o\n'
                   "WHERE o.created_at >= '2024-01-01'\n"
                   "  AND o.status IS DISTINCT FROM 'refunded'\n"
                   '  AND EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = o.id AND oi.category '
                   "= 'hardware')\n"
                   '  AND EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.id)\n'
                   'GROUP BY o.customer_id;\n'
                   '```')]},
 {'id': 'sql-02'},
 {'id': 'sql-03'},
 {'id': 'sql-04'},
 {'id': 'sql-05'},
 {'id': 'sql-06'},
 {'id': 'sql-07'},
 {'id': 'sql-08'}]

REGEX_CONSTRUCTION = [{'id': 'rgx-01',
  'title': 'Regex to split CSV line with quoted commas',
  'date': '2024-03-29T10:15:00Z',
  'model': 'claude-3-opus',
  'prompt': 'Write a Python regex to split a CSV line by commas, ignoring commas inside double quotes.',
  'first_reply': 'Use `re.split(r\',(?=(?:[^"]*"[^"]*")*[^"]*$)\', line)`.',
  'corrections': [('No, that\'s wrong — it blows up on escaped double quotes like `"Acme ""Pro"", '
                   'Inc"`.',
                   'Try matching fields instead of splitting: `re.findall(r\'"(?:""|[^"])*"|[^,]+\', '
                   'line)`.'),
                  ('Wait, `[^,]+` completely drops empty fields like `a,,c`!',
                   'Change `+` to `*`: `re.findall(r\'"(?:""|[^"])*"|[^,]*\', line)`.'),
                  ('Still not right — `re.findall` with `*` emits extra empty strings after every match '
                   'in Python!',
                   'Anchor each token to start-of-string or a preceding comma with a capturing group:\n'
                   '`[m.group(1) for m in re.finditer(r\'(?:^|,)("(?:""|[^"])*"|[^,]*)\', line)]`.'),
                  ('Hold on, that leaves the surrounding quotes intact and doesn\'t unescape `""`. Just '
                   'show the cleanup too.',
                   'Right — strip outer quotes and unescape `""` (or honestly use Python\'s '
                   '`csv.reader` if you can):\n'
                   '```python\n'
                   'pat = re.compile(r\'(?:^|,)(?:"((?:[^"]|"")*)"|([^,"]*))\')\n'
                   'fields = [q.replace(\'""\', \'"\') if q is not None else u for q, u in '
                   'pat.findall(line)]\n'
                   '```')]},
 {'id': 'rgx-02'},
 {'id': 'rgx-03'},
 {'id': 'rgx-04'},
 {'id': 'rgx-05'},
 {'id': 'rgx-06'},
 {'id': 'rgx-07'},
 {'id': 'rgx-08'}]

REACT_REFACTOR = [{'id': 'rct-01',
  'title': 'Refactor React debounced search bar component',
  'date': '2024-04-11T15:12:00Z',
  'model': 'claude-3-opus',
  'prompt': 'Clean up this React search input, it fires duplicate requests and feels messy:\n'
            '```tsx\n'
            'function Search({ onResults }) {\n'
            "  const [q, setQ] = useState('');\n"
            '  useEffect(() => {\n'
            "    setTimeout(() => fetch('/api/search?q=' + q).then(r => r.json()).then(onResults), "
            '300);\n'
            '  }, [q]);\n'
            '  return <input value={q} onChange={e => setQ(e.target.value)} />;\n'
            '}\n'
            '```',
  'first_reply': 'Clear the timeout in the effect cleanup:\n'
                 '```tsx\n'
                 'useEffect(() => {\n'
                 "  const id = setTimeout(() => fetch('/api/search?q=' + q).then(r => "
                 'r.json()).then(onResults), 300);\n'
                 '  return () => clearTimeout(id);\n'
                 '}, [q]);\n'
                 '```',
  'corrections': [('No, that still has a race condition when an earlier slow response arrives after a '
                   'newer fast one, and it fires on empty initial render too.',
                   'Add an `AbortController` and skip empty `q.trim()`:\n'
                   '```tsx\n'
                   'const ctrl = new AbortController();\n'
                   '// abort in cleanup\n'
                   '```'),
                  ('Wait, if `onResults` is an inline callback from the parent and I add it to the '
                   'dependency array, it re-fetches on every parent render. And `fetch` rejects with '
                   '`AbortError` which logs an unhandled rejection.',
                   'Store `onResults` in a ref (or require stable callback), encode `q` with '
                   "`encodeURIComponent`, and ignore `err.name === 'AbortError'` in `.catch()`."),
                  ('Still missing TypeScript props — please give me the full typed component ready to '
                   'paste.',
                   '```tsx\n'
                   'interface SearchProps<T> { onResults: (rows: T[]) => void; }\n'
                   'export function Search<T>({ onResults }: SearchProps<T>) {\n'
                   "  const [q, setQ] = useState('');\n"
                   '  const cbRef = useRef(onResults);\n'
                   '  cbRef.current = onResults;\n'
                   '  useEffect(() => {\n'
                   '    const trimmed = q.trim();\n'
                   '    if (!trimmed) return;\n'
                   '    const ctrl = new AbortController();\n'
                   '    const id = setTimeout(async () => {\n'
                   '      try {\n'
                   '        const res = await fetch(`/api/search?q=${encodeURIComponent(trimmed)}`, { '
                   'signal: ctrl.signal });\n'
                   '        if (res.ok) cbRef.current(await res.json());\n'
                   "      } catch (e) { if ((e as Error).name !== 'AbortError') console.error(e); }\n"
                   '    }, 300);\n'
                   '    return () => { clearTimeout(id); ctrl.abort(); };\n'
                   '  }, [q]);\n'
                   '  return <input value={q} onChange={e => setQ(e.target.value)} />;\n'
                   '}\n'
                   '```')]},
 {'id': 'rct-02'},
 {'id': 'rct-03'},
 {'id': 'rct-04'},
 {'id': 'rct-05'},
 {'id': 'rct-06'},
 {'id': 'rct-07'},
 {'id': 'rct-08'}]

PRODUCT_SPEC = [{'id': 'prd-01',
  'title': 'Product spec for notification preferences page',
  'date': '2024-07-02T09:15:00Z',
  'model': 'claude-3.5-sonnet',
  'prompt': 'Write a product spec for a notification preferences page.',
  'first_reply': '# Notification Preferences PRD\n'
                 '\n'
                 '## Vision\n'
                 'Empower users to control their notification experience across email, SMS, push, and '
                 'Slack.\n'
                 '\n'
                 '## Features\n'
                 '- Granular per-channel toggles\n'
                 '- AI-powered smart digest\n'
                 '- Quiet hours with timezone detection\n'
                 '- Admin override policies\n'
                 '\n'
                 '## Metrics\n'
                 '- Increase user engagement by 25%\n'
                 '- Improve NPS by 15 points',
  'corrections': [("No, that's way too bloated and generic. We only have email and in-app notifications "
                   '— no SMS, no push, no AI digest.',
                   'Got it — removed SMS, push, and AI digest. Focused the spec on email and in-app '
                   'toggles plus a daily digest toggle.'),
                  ("Still not right — you invented fake metrics like '+25% engagement'. Our goal is "
                   'reducing email unsubscribes and support tickets about noisy alerts.',
                   'Updated Success Metrics to track email unsubscribe rate and alert-noise support '
                   'ticket volume.'),
                  ('Wait, you forgot Non-Goals and billing/security alerts that users CANNOT turn off.',
                   'Added a Non-Goals section (no custom schedules, no Slack) and marked billing '
                   'receipts and security alerts as mandatory non-toggleable.'),
                  ('Cut the fluff in half — engineering needs a 1-page spec with a concrete matrix of '
                   'event types x channels, not marketing prose.',
                   'Condensed to a single page with a clean Event x Channel matrix, default states, '
                   'mandatory overrides, Non-Goals, and measurable support-ticket criteria.')]},
 {'id': 'prd-02'},
 {'id': 'prd-03'},
 {'id': 'prd-04'},
 {'id': 'prd-05'},
 {'id': 'prd-06'},
 {'id': 'prd-07'},
 {'id': 'prd-08'}]

EMAIL_VENDOR = [{'id': 'eml-01',
  'title': 'Email to analytics vendor pushing back on renewal hike',
  'date': '2024-07-18T11:05:00Z',
  'model': 'claude-3.5-sonnet',
  'prompt': 'Write an email to our analytics vendor pushing back on their 28% renewal price increase.',
  'first_reply': 'Subject: Concerns Regarding Upcoming Renewal Pricing\n'
                 '\n'
                 'Dear Account Manager,\n'
                 '\n'
                 'I hope this email finds you well! Thank you so much for our wonderful partnership '
                 'over the past year. We were quite surprised and disappointed to see a 28% price '
                 "increase on our upcoming renewal quote. In today's challenging macroeconomic climate, "
                 'we are carefully evaluating all software spend and exploring competitive alternatives '
                 'in the market. Could we hop on a call next week to discuss how we can work together '
                 'on a more mutually beneficial pricing structure?\n'
                 '\n'
                 'Warm regards,\n'
                 '[Your Name]',
  'corrections': [("No, that sounds super canned ('I hope this email finds you well', 'challenging "
                   "macroeconomic climate'). Make it direct and human, under 120 words.",
                   'Subject: Renewal quote — 28% increase\n'
                   '\n'
                   'Hi the account team,\n'
                   '\n'
                   "Thanks for sending the renewal quote. We can't approve a 28% jump — our usage is "
                   'flat year-over-year and our budget only covers a flat renewal or max 5% uplift. Can '
                   "we lock flat pricing on a 12-month term? If not, we'll need to evaluate "
                   'alternatives before August 15.\n'
                   '\n'
                   'Best,\n'
                   'Vendor contact'),
                  ("Wait, don't threaten to leave in the very first email — we genuinely like the tool, "
                   'we just want flat pricing or a 2-year lock at +5%.',
                   'Removed the threat and framed it as two concrete options: flat renewal on a 1-year '
                   'term, or +5% locked for 2 years.'),
                  ("Also add our auto-renewal opt-out date (Aug 31) so it's on the record that we're "
                   'reviewing before auto-renew kicks in.',
                   'Subject: Renewal quote for Acme Analytics\n'
                   '\n'
                   'Hi the account team,\n'
                   '\n'
                   "Thanks for sending the renewal quote. We're happy with the product, but a 28% "
                   "increase isn't workable given our flat usage this year.\n"
                   '\n'
                   'Two options we can sign this week:\n'
                   '- Flat renewal at $24k for 12 months\n'
                   '- $25.2k (+5%) locked for 24 months\n'
                   '\n'
                   'Since our auto-renewal notice window closes August 31, please treat this as formal '
                   "notice that we're holding auto-renewal while we finalize terms. Let me know what "
                   'you can get approved.\n'
                   '\n'
                   'Thanks,\n'
                   'Vendor contact')]},
 {'id': 'eml-02'},
 {'id': 'eml-03'},
 {'id': 'eml-04'},
 {'id': 'eml-05'},
 {'id': 'eml-06'},
 {'id': 'eml-07'},
 {'id': 'eml-08'}]

SUMMARIZE_PAPER = [{'id': 'pap-01',
  'title': 'Summarize paper on speculative decoding',
  'date': '2024-03-19T18:20:00Z',
  'model': 'claude-3-opus',
  'prompt': 'Summarize the speculative decoding paper (the authors) for me.',
  'first_reply': 'Speculative decoding is an exciting technique that speeds up large language model '
                 'inference without changing output quality. It uses a smaller draft model to guess '
                 'several tokens ahead and then lets the larger target model verify them in parallel. '
                 'This achieves significant speedups across many benchmarks.',
  'corrections': [("No, that's way too high-level — I already know the elevator pitch. Explain the "
                   'exact acceptance-rejection math that guarantees identical output distribution.',
                   'Added the rejection-sampling rule: accept draft token `x` with probability `min(1, '
                   'p(x)/q(x))`; on rejection, resample from `norm(max(0, p(x) - q(x)))`, which '
                   'mathematically preserves `p(x)`.'),
                  ('Wait, what were the actual benchmark numbers and draft/target model pairs they '
                   'tested?',
                   'On T5-XXL (11B) with T5-small/base drafts across WMT EnDe and CNN/DM, they reported '
                   '~2x–3.4x wall-clock speedup depending on temperature and task.'),
                  ('Still missing limitations — when does speculative decoding NOT help or even slow '
                   'things down?',
                   'It degrades when batch sizes are large (compute-bound instead of '
                   'memory-bandwidth-bound), when draft acceptance rate `alpha` is low, or when draft '
                   "model latency isn't negligible relative to target verification.")]},
 {'id': 'pap-02'},
 {'id': 'pap-03'},
 {'id': 'pap-04'},
 {'id': 'pap-05'},
 {'id': 'pap-06'},
 {'id': 'pap-07'},
 {'id': 'pap-08'}]

API_TRIAGE = [{'id': 'log-01',
  'title': 'Triage intermittent 502 errors in checkout API',
  'date': '2024-04-05T13:15:00Z',
  'model': 'claude-3-opus',
  'prompt': "Our checkout API is throwing random 502 errors in production. What's causing it?",
  'first_reply': '502 Bad Gateway usually means your upstream server crashed, timed out, or has a '
                 'misconfigured nginx proxy_pass. Check your server CPU, memory, and nginx error logs.',
  'corrections': [("No, the upstream app isn't crashing — CPU is at 15% and the app logs don't even "
                   'show the failing requests.',
                   'If requests never reach the app logs, it could be an idle keep-alive timeout '
                   'mismatch between your load balancer (ALB) and Node/Express.'),
                  ("Wait, we're on AWS ALB -> Node 20. Which side needs the higher keep-alive timeout?",
                   "Node's `keepAliveTimeout` (default 5s) must be *lower* than ALB's idle timeout "
                   "(default 60s) — wait, actually Node's needs to be higher so ALB closes first."),
                  ('Hold on, you just contradicted yourself in one sentence! Also what about '
                   '`headersTimeout` in Node?',
                   "Sorry for the slip: set Node `server.keepAliveTimeout = 65000` (higher than ALB's "
                   '60s) AND `server.headersTimeout = 66000` (higher than `keepAliveTimeout`).'),
                  ('And how do I confirm from ALB access logs that this specific race is the cause?',
                   'Look for `target_status_code = -` with `elb_status_code = 502` and '
                   "`target_processing_time` near `0.001s` — that's the classic stale keep-alive reset "
                   'signature.')]},
 {'id': 'log-02'},
 {'id': 'log-03'},
 {'id': 'log-04'},
 {'id': 'log-05'},
 {'id': 'log-06'},
 {'id': 'log-07'},
 {'id': 'log-08'}]

TRIP_PLANNING = [{'id': 'trp-01',
  'title': 'Plan 4-day Kyoto family itinerary',
  'date': '2024-05-03T20:10:00Z',
  'model': 'claude-3-opus',
  'prompt': 'Plan a 4-day Kyoto itinerary for two adults and a 5-year-old in late October.',
  'first_reply': 'Day 1: Fushimi Inari full summit hike + Kiyomizu-dera + Gion evening.\n'
                 'Day 2: Arashiyama Bamboo Grove + Monkey Park + Tenryu-ji.\n'
                 'Day 3: Kinkaku-ji + Ryoan-ji + Nishiki Market.\n'
                 'Day 4: Nara day trip.',
  'corrections': [("No, that's way too packed for a 5-year-old — we definitely aren't doing the full "
                   'Fushimi Inari summit AND Kiyomizu-dera in one day.',
                   'Trimmed Day 1 to just the lower torii gates at Fushimi Inari (45 min) + afternoon '
                   'break + quiet walk along the Kamo River.'),
                  ("Actually we'll have a compact stroller too, and the Monkey Park is a steep "
                   '20-minute uphill climb. Swap that for something flatter in Arashiyama.',
                   'Replaced Monkey Park with the Sagano Scenic Railway and riverside boat ride, both '
                   'stroller-friendly and easy for a 5-year-old.')]},
 {'id': 'trp-02'},
 {'id': 'trp-03'},
 {'id': 'trp-04'},
 {'id': 'trp-05'},
 {'id': 'trp-06'},
 {'id': 'trp-07'},
 {'id': 'trp-08'}]

KIDS_MATH = [{'id': 'mth-01',
  'title': '3rd grade multiplication word problems worksheet',
  'date': '2024-04-24T19:15:00Z',
  'model': 'claude-3-opus',
  'prompt': 'Create a printable worksheet with 8 3rd-grade multiplication word problems and an answer '
            'key.',
  'first_reply': '1. the account team has 4 boxes with 6 apples each. How many apples?\n'
                 '2. A train has 7 cars with 12 passengers each...\n'
                 '[... 8 problems with answers printed directly below each question ...]',
  'corrections': [("No, don't print the answers right under each question — my kid will peek! Put the "
                   'answer key at the very bottom separated by a page break.',
                   'Moved all 8 answers into a separate `Answer Key` section at the bottom.'),
                  ('Also 7 × 12 and 9 × 14 are too hard — stick strictly to single-digit times tables '
                   '(2 through 9) and include a soccer or baking theme.',
                   'Rewrote all 8 problems to use factors 2–9 with soccer gear and bakery scenarios.')]},
 {'id': 'mth-02'},
 {'id': 'mth-03'},
 {'id': 'mth-04'},
 {'id': 'mth-05'},
 {'id': 'mth-06'},
 {'id': 'mth-07'},
 {'id': 'mth-08'}]

# M5 reuses the supplied export builder and authored task material, but each
# family now repeats ONE concrete task. Labels below are synthetic author truth,
# not provider measurements; the demo builder discloses that provenance.
FAMILIES = [
    ('sql', 'Fix SQL join totals', SQL_DEBUGGING, 'model'),
    ('regex', 'Parse quoted CSV fields', REGEX_CONSTRUCTION, 'model'),
    ('react', 'Refactor a React data fetch', REACT_REFACTOR, 'prompt'),
    ('spec', 'Write a feature specification', PRODUCT_SPEC, 'prompt'),
    ('email', 'Draft a vendor follow-up', EMAIL_VENDOR, 'prompt'),
    ('paper', 'Summarize a research paper', SUMMARIZE_PAPER, 'inconclusive'),
    ('api', 'Diagnose checkout API errors', API_TRIAGE, 'restart'),
    ('trip', 'Plan a city itinerary', TRIP_PLANNING, 'inconclusive'),
    ('math', 'Create a math worksheet', KIDS_MATH, 'model'),
]
DATES=['2024-03-20','2024-07-22','2024-11-18','2025-03-14','2025-06-20','2025-10-20','2026-03-20','2026-11-22']
MODELS=['claude-3-sonnet','claude-3.5-sonnet','claude-3.5-sonnet-20241022','claude-3.7-sonnet','claude-sonnet-4','claude-sonnet-4.5','claude-sonnet-4.6','claude-opus-4.6']
# These turns add preferences/context without alleging a mistake.
REFINEMENTS={'sql':{3},'regex':{3},'react':{2},'spec':{3},'email':{2},'paper':{1},'api':{1,3},'trip':{1},'math':{1}}
WORKED_EXAMPLES={
    'react':('Keep public props unchanged.','Check: the component still accepts onResults; only request scheduling changes.'),
    'spec':('Security alerts cannot be disabled.','Matrix row: security alert | email: required | in-app: required | toggle: locked.'),
    'email':('Offer a two-year lock at a five percent increase.','We can sign a two-year renewal at five percent above the current annual price.'),
}
ALL_SPECS=[]
DEMO_ANALYSIS={}
for family,title,original,signal in FAMILIES:
    base=original[0]
    # Each correction concerns the same input and deliverable; no later unrelated
    # task is pulled into the chain. Retain original examples and correction text.
    fixes=list(base['corrections'])
    requirements=[text for text,_ in fixes]
    requirements += [
        'The result still omits a requested constraint. Check the original request and include it.',
        'The example does not agree with the explanation. Correct that inconsistency.',
        'The revision still changes the scope. Keep the original input and requested deliverable.',
        'The final result contains an unchecked assumption. State it and verify the affected part.',
        'The answer still misses an edge case. Include a concrete check before concluding.',
    ]
    requirements=requirements[:7]
    for i in range(8):
        prompt=base['prompt']
        patterns=['one-liner'] if '\n' not in prompt else ['pasted-context']
        if signal=='prompt' and i:
            prompt += '\n\nRequirements:\n'+'\n'.join('- '+text for text in requirements[:min(i,7)])
            patterns=['constraints-list']
            if i>=3:
                prompt='Act as a careful reviewer of this deliverable.\n'+prompt
                patterns.append('role/persona')
            if i>=5:
                example_input,example_output=WORKED_EXAMPLES[family]
                prompt+='\n\nExample input: '+example_input+'\nExample output: '+example_output
                patterns.append('few-shot')
        count=(7-i if signal in ('model','prompt') else 2 if signal=='inconclusive' else 7 if i<7 else 0)
        date=DATES[i]+'T09:00:00Z'
        model=MODELS[i] if signal=='model' else 'claude-3-sonnet'
        if signal=='restart':
            date=f'2026-11-22T{i*3:02d}:00:00Z'
            model='claude-sonnet-4.6'
        followups=[(text,'Revised the same deliverable to address this correction; the original task remains unchanged.') for text in requirements[:count]]
        spec={'id':original[i]['id'],'title':title,'date':date,'model':model,'prompt':prompt,
              'first_reply':base['first_reply'] if count else base['corrections'][-1][1], 'corrections':followups}
        ALL_SPECS.append(spec)
        DEMO_ANALYSIS[det_uuid('conv:'+spec['id'])]={'intent':title.lower(),'summary':base['prompt'],
            'patterns':patterns,'labels':['refinement' if j in REFINEMENTS[family] else 'correction' for j in range(count)],'family':family,'base_prompt':base['prompt']}

# Retry-first scenario, including two controls with no reduction in friction.
retry_specs=[s for s in ALL_SPECS if s['id'].startswith('log-')]
retry_counts=[(19,6),(1,0),(8,3),(7,4),(4,2),(6,3),(10,3),(2,0)]
retry_dates=['2024-03-20T09:00:00Z',None,'2025-02-25T09:00:00Z',None,'2025-10-20T09:00:00Z',None,'2026-11-22T09:00:00Z',None]
retry_corrections=[
    'That contradicts the earlier explanation. Please correct the timeout ordering.',
    'No, the application is not crashing. The requests never reach its logs.',
    'The proposed timeout values still contradict the stated rule.',
    'That fix omits the headers timeout. Correct the configuration.',
    'The diagnosis still confuses upstream and downstream connections.',
    'The answer repeats the same contradiction. Please check the reasoning again.',
]
for i,spec in enumerate(retry_specs):
    turns,corrections=retry_counts[i]
    if retry_dates[i]: spec['date']=retry_dates[i]
    else:
        previous_end=build_conversation(retry_specs[i-1])['updated_at']
        spec['date']=iso_z(datetime.fromisoformat(previous_end.replace('Z','+00:00'))+timedelta(minutes=25 if i==1 else 30))
    spec['model']='unknown'  # Explicit synthetic missing-ID case exercises ModelEra.
    prompts=retry_corrections[:corrections]+[f'Expand the same diagnostic checklist with more detail on check {j+1}.' for j in range(turns-1-corrections)]
    spec['corrections']=[(text,'Revised the diagnostic checklist for the same checkout API.') for text in prompts]
    spec['first_reply']='Check the load balancer and upstream connection timeouts; this synthetic answer is intentionally incomplete.' if turns>1 else 'Check the upstream keep-alive timeout and verify the diagnosis against the load balancer logs.'
    a=DEMO_ANALYSIS[det_uuid('conv:'+spec['id'])]
    a['labels']=['correction']*corrections+['refinement']*(turns-1-corrections)


# Commitment examples replace existing refinement turns; counts and initial tasks stay fixed.
for family,entries in {
    'sql':[(0,'Maybe we could try pre-aggregating order items for these SQL totals.')],
    'regex':[(0,'Should we use a CSV parser for these quoted fields?')],
    'react':[(0,'Maybe we could try AbortController for this React data fetch.'),
             (1,'We decided on AbortController for this React data fetch.')],
}.items():
    members=[s for s in ALL_SPECS if DEMO_ANALYSIS[det_uuid('conv:'+s['id'])]['family']==family]
    for index,text in entries:
        turn=min(REFINEMENTS[family])
        _,reply=members[index]['corrections'][turn]
        members[index]['corrections'][turn]=(text,reply)


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    out_path = out_dir / "conversations.json"

    conversations = [build_conversation(spec) for spec in ALL_SPECS]
    # Sort chronologically by created_at (matching typical export ordering)
    conversations.sort(key=lambda c: (c["created_at"], c["uuid"]))

    out_path.write_text(json.dumps(conversations, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(conversations)} conversations to {out_path}")


if __name__ == "__main__":
    main()

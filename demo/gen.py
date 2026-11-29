#!/usr/bin/env python3
"""Deterministic synthetic Claude conversations.json generator for Prompt Archaeology.

Generates 72 English conversations spanning 2024-03 through 2026-11 across 9 recurring
task categories and 6 Claude model eras, with deliberately planted evolution patterns:
  - Model got better (same terse prompt style, newer model -> fewer corrections)
  - You got better (same model era, user adopts constraints/context/few-shot -> fewer corrections)
  - Compound (both user prompting and model upgrades contribute)
  - No improvement / noise (inherently iterative tasks stay flat across models)

Schema matches Claude's official export (`conversations.json`), verified against real
export keys (`uuid`, `name`, `summary`, `created_at`, `updated_at`, `account`,
`chat_messages[{uuid, sender, text, content, created_at, updated_at, attachments,
files, parent_message_uuid}]`). Because real Claude exports omit the `model` field,
this generator attaches `model` to each conversation object (and matching assistant
messages) while keeping `created_at` aligned with each model's release era.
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
SQL_DEBUGGING = [
    {
        "id": "sql-01",
        "title": "Debug Postgres query returning duplicate order revenue",
        "date": "2024-03-14T14:22:10Z",
        "model": "claude-3-opus",
        "prompt": (
            "Why is this Postgres query doubling my order totals?\n\n"
            "SELECT o.customer_id, SUM(o.amount_cents) AS rev\n"
            "FROM orders o\n"
            "JOIN order_items oi ON oi.order_id = o.id\n"
            "JOIN shipments s ON s.order_id = o.id\n"
            "WHERE o.created_at >= '2024-01-01'\n"
            "GROUP BY o.customer_id;"
        ),
        "first_reply": (
            "The query doubles totals because joining both `order_items` and `shipments` creates a fan-out. "
            "Use `SELECT DISTINCT` inside `SUM(DISTINCT o.amount_cents)`:\n\n"
            "```sql\nSELECT o.customer_id, SUM(DISTINCT o.amount_cents) AS rev\n"
            "FROM orders o\nJOIN order_items oi ON oi.order_id = o.id\n"
            "JOIN shipments s ON s.order_id = o.id\nGROUP BY o.customer_id;\n```"
        ),
        "corrections": [
            (
                "No, that's wrong — if a customer places two different orders for $50.00 each, SUM(DISTINCT) drops one of them.",
                "Good catch. You should pre-aggregate shipments instead and remove `order_items` if you don't need it, or use a subquery:\n"
                "```sql\nSELECT customer_id, SUM(amount_cents) FROM orders WHERE id IN (SELECT order_id FROM shipments) GROUP BY customer_id;\n```",
            ),
            (
                "Wait, you dropped the date filter and also I still need to filter to orders that have at least one item in category 'hardware'.",
                "Right, let's put back `created_at` and join `order_items` with a category filter:\n"
                "```sql\nSELECT o.customer_id, SUM(o.amount_cents) FROM orders o\n"
                "JOIN order_items oi ON oi.order_id = o.id AND oi.category = 'hardware'\n"
                "WHERE o.created_at >= '2024-01-01' GROUP BY o.customer_id;\n```",
            ),
            (
                "Still broken — an order with 3 hardware items still triples `o.amount_cents`! Use EXISTS, not a raw JOIN.",
                "Fair point. Using `EXISTS` prevents any row multiplication:\n"
                "```sql\nSELECT o.customer_id, SUM(o.amount_cents) AS rev\nFROM orders o\n"
                "WHERE o.created_at >= '2024-01-01'\n"
                "  AND EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = o.id AND oi.category = 'hardware')\n"
                "  AND EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.id)\n"
                "GROUP BY o.customer_id;\n```",
            ),
            (
                "Hold on, check refunded orders too — shouldn't we exclude `status = 'refunded'` or NULL status safely?",
                "Yes, in SQL `status != 'refunded'` excludes NULLs. Use `IS DISTINCT FROM`:\n"
                "```sql\nSELECT o.customer_id, SUM(o.amount_cents) AS rev\nFROM orders o\n"
                "WHERE o.created_at >= '2024-01-01'\n"
                "  AND o.status IS DISTINCT FROM 'refunded'\n"
                "  AND EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = o.id AND oi.category = 'hardware')\n"
                "  AND EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.id)\n"
                "GROUP BY o.customer_id;\n```",
            ),
        ],
    },
    {
        "id": "sql-02",
        "title": "Fix Postgres window query for 7-day rolling active users",
        "date": "2024-05-22T09:40:00Z",
        "model": "claude-3-opus",
        "prompt": (
            "Why does this Postgres rolling 7-day active user count give wrong numbers?\n\n"
            "SELECT day, COUNT(DISTINCT user_id) OVER (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)\n"
            "FROM daily_events;"
        ),
        "first_reply": (
            "In Postgres, wrap the window in `RANGE BETWEEN INTERVAL '6 days' PRECEDING AND CURRENT ROW`:\n"
            "```sql\nSELECT day, COUNT(DISTINCT user_id) OVER (\n"
            "  ORDER BY day RANGE BETWEEN INTERVAL '6 days' PRECEDING AND CURRENT ROW\n"
            ") FROM daily_events;\n```"
        ),
        "corrections": [
            (
                "No, Postgres throws `ERROR: DISTINCT is not implemented for window functions`. Did you even check Postgres syntax?",
                "My mistake — Postgres doesn't support `COUNT(DISTINCT ...)` inside window functions. You can self-join `daily_events` on `e2.day BETWEEN e1.day - 6 AND e1.day` and group by `e1.day`.",
            ),
            (
                "Wait, if a day has zero events, a self-join on `daily_events` skips that date completely from the chart.",
                "True. Generate a continuous calendar with `generate_series`, then LEFT JOIN:\n"
                "```sql\nWITH days AS (SELECT generate_series(MIN(day), MAX(day), '1 day')::date AS d FROM daily_events)\n"
                "SELECT d.d, COUNT(DISTINCT e.user_id) AS wau\nFROM days d\n"
                "LEFT JOIN daily_events e ON e.day BETWEEN d.d - 6 AND d.d\nGROUP BY d.d;\n```",
            ),
            (
                "That's still slightly off — `BETWEEN d - 6 AND d` is fine for dates, but my `daily_events` table has multiple rows per user per day so the join explodes. Deduplicate first.",
                "Good catch. Deduplicating `(day, user_id)` in a CTE makes the range join much smaller and exact:\n"
                "```sql\nWITH active AS (SELECT DISTINCT day::date AS d, user_id FROM daily_events),\n"
                "days AS (SELECT generate_series(MIN(d), MAX(d), '1 day')::date AS d FROM active)\n"
                "SELECT days.d, COUNT(DISTINCT a.user_id) AS wau\n"
                "FROM days LEFT JOIN active a ON a.d BETWEEN days.d - 6 AND days.d\n"
                "GROUP BY days.d ORDER BY days.d;\n```",
            ),
        ],
    },
    {
        "id": "sql-03",
        "title": "Debug SQL LEFT JOIN dropping zero-count cohorts",
        "date": "2024-08-19T16:05:12Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Why are cohorts with 0 conversions disappearing from this Postgres query?\n\n"
            "SELECT u.signup_week, COUNT(p.id) AS paid\n"
            "FROM users u LEFT JOIN payments p ON p.user_id = u.id\n"
            "WHERE p.status = 'succeeded' AND u.signup_week >= '2024-06-01'\n"
            "GROUP BY u.signup_week;"
        ),
        "first_reply": (
            "Putting `p.status = 'succeeded'` in the `WHERE` clause turns your `LEFT JOIN` into an `INNER JOIN`. "
            "Move `p.status = 'succeeded'` into the `ON` clause:\n"
            "```sql\nSELECT u.signup_week, COUNT(p.id) AS paid\n"
            "FROM users u LEFT JOIN payments p ON p.user_id = u.id AND p.status = 'succeeded'\n"
            "WHERE u.signup_week >= '2024-06-01'\nGROUP BY u.signup_week;\n```"
        ),
        "corrections": [
            (
                "Wait, that's counting total payment rows instead of unique converted users — a user who renewed 3 times gets counted 3 times.",
                "Right, change `COUNT(p.id)` to `COUNT(DISTINCT p.user_id)` so each converted user is counted once.",
            ),
            (
                "Also I need conversion rate in the same row, and integer division is returning 0.",
                "Cast to numeric and guard against zero with `NULLIF`:\n"
                "```sql\nSELECT u.signup_week,\n"
                "  COUNT(DISTINCT u.id) AS users,\n"
                "  COUNT(DISTINCT p.user_id) AS paid,\n"
                "  ROUND(100.0 * COUNT(DISTINCT p.user_id) / NULLIF(COUNT(DISTINCT u.id), 0), 2) AS conv_pct\n"
                "FROM users u\nLEFT JOIN payments p ON p.user_id = u.id AND p.status = 'succeeded'\n"
                "WHERE u.signup_week >= '2024-06-01'\nGROUP BY u.signup_week ORDER BY u.signup_week;\n```",
            ),
        ],
    },
    {
        "id": "sql-04",
        "title": "Fix slow Postgres JSONB filter query",
        "date": "2024-12-03T11:18:40Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Why is this Postgres query doing a sequential scan on 12M rows even though I have a GIN index on `payload`?\n\n"
            "SELECT id FROM events WHERE payload->>'plan' = 'enterprise' AND created_at > now() - interval '7 days';"
        ),
        "first_reply": (
            "The `->>` operator doesn't use a standard GIN index on `payload`. Rewrite the filter using the containment operator `@>`:\n"
            "```sql\nSELECT id FROM events\nWHERE payload @> '{\"plan\": \"enterprise\"}'::jsonb\n"
            "  AND created_at > now() - interval '7 days';\n```"
        ),
        "corrections": [
            (
                "No, it's still slow because 40% of rows match `plan = enterprise` so the GIN bitmap scan reads way too many old rows.",
                "Because `created_at` is much more selective here, add a composite B-tree expression index `(created_at DESC)` or `((payload->>'plan'), created_at DESC)` so Postgres scans only the last 7 days.",
            ),
            (
                "Wait, if I create `((payload->>'plan'), created_at)` I shouldn't rewrite the query to `@>`, right? Clarify which query matches the index.",
                "Correct — keep `payload->>'plan' = 'enterprise'` with the B-tree expression index:\n"
                "```sql\nCREATE INDEX CONCURRENTLY idx_events_plan_created\n"
                "  ON events ((payload->>'plan'), created_at DESC);\n```\n"
                "Then your original query uses an index-only/index scan directly on the 7-day slice.",
            ),
        ],
    },
    {
        "id": "sql-05",
        "title": "Debug Postgres UPSERT failing on partial unique index",
        "date": "2025-03-27T15:09:30Z",
        "model": "claude-3.7-sonnet",
        "prompt": (
            "Why does `ON CONFLICT (org_id, email) DO UPDATE` fail with `no unique or exclusion constraint matching`? "
            "I definitely created `CREATE UNIQUE INDEX uniq_active_member ON members(org_id, email) WHERE deleted_at IS NULL`."
        ),
        "first_reply": (
            "For a partial unique index, Postgres requires you to repeat the exact index predicate in the `ON CONFLICT` target:\n"
            "```sql\nINSERT INTO members (org_id, email, role)\nVALUES ($1, $2, $3)\n"
            "ON CONFLICT (org_id, email) WHERE deleted_at IS NULL\n"
            "DO UPDATE SET role = EXCLUDED.role, updated_at = now();\n```"
        ),
        "corrections": [
            (
                "Almost — what if someone passes uppercase email like `CONTACT_ADDRESS` when the index uses `lower(email)`?",
                "Then the conflict target must match the index expression verbatim (`ON CONFLICT (org_id, lower(email)) WHERE deleted_at IS NULL`), and normalize `lower($2)` on insert.",
            ),
        ],
    },
    {
        "id": "sql-06",
        "title": "Fix Postgres lateral join for latest subscription per workspace",
        "date": "2025-08-11T10:33:05Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "This query to fetch each workspace's latest active subscription is returning two rows when timestamps tie. How do I fix it cleanly in Postgres?\n\n"
            "SELECT w.id, s.plan, s.started_at FROM workspaces w\n"
            "JOIN subscriptions s ON s.workspace_id = w.id\n"
            "WHERE s.started_at = (SELECT MAX(started_at) FROM subscriptions WHERE workspace_id = w.id);"
        ),
        "first_reply": (
            "Use `LEFT JOIN LATERAL` with a deterministic tie-breaker (`started_at DESC, id DESC`) and `LIMIT 1`. "
            "Using `LEFT JOIN` also preserves workspaces without a subscription:\n\n"
            "```sql\nSELECT w.id, s.plan, s.started_at\nFROM workspaces w\n"
            "LEFT JOIN LATERAL (\n"
            "  SELECT plan, started_at\n"
            "  FROM subscriptions\n"
            "  WHERE workspace_id = w.id AND status = 'active'\n"
            "  ORDER BY started_at DESC, id DESC\n"
            "  LIMIT 1\n"
            ") s ON true;\n```\n\n"
            "Back this with `CREATE INDEX idx_subs_ws_active ON subscriptions (workspace_id, started_at DESC, id DESC) WHERE status = 'active';` for a fast index probe per workspace."
        ),
        "corrections": [],
    },
    {
        "id": "sql-07",
        "title": "Debug Postgres gap-and-island sessionization query",
        "date": "2026-02-09T13:47:20Z",
        "model": "claude-opus-4.5",
        "prompt": (
            "Why is my sessionization query merging two sessions that are 45 minutes apart? Threshold should be 30 min.\n\n"
            "SELECT user_id, ts, SUM(CASE WHEN ts - LAG(ts) OVER (PARTITION BY user_id ORDER BY ts) > interval '30 min' THEN 1 ELSE 0 END) OVER (ORDER BY ts) AS sid FROM clicks;"
        ),
        "first_reply": (
            "Two bugs here:\n"
            "1. You can't nest `LAG()` inside `SUM() OVER (...)` in Postgres — it must be computed in a prior CTE/subquery.\n"
            "2. Your outer `SUM(...) OVER (ORDER BY ts)` is missing `PARTITION BY user_id` (and the first row per user has `LAG(ts) IS NULL`, which should start session 1).\n\n"
            "Fixed version with deterministic tie-breaking on `id`:\n"
            "```sql\nWITH flagged AS (\n"
            "  SELECT user_id, id, ts,\n"
            "    CASE\n"
            "      WHEN LAG(ts) OVER (PARTITION BY user_id ORDER BY ts, id) IS NULL THEN 1\n"
            "      WHEN ts - LAG(ts) OVER (PARTITION BY user_id ORDER BY ts, id) > interval '30 minutes' THEN 1\n"
            "      ELSE 0\n"
            "    END AS is_new\n"
            "  FROM clicks\n"
            ")\n"
            "SELECT user_id, id, ts,\n"
            "  SUM(is_new) OVER (PARTITION BY user_id ORDER BY ts, id ROWS UNBOUNDED PRECEDING) AS session_num\n"
            "FROM flagged;\n```"
        ),
        "corrections": [],
    },
    {
        "id": "sql-08",
        "title": "Fix Postgres recursive CTE infinite loop on org hierarchy",
        "date": "2026-10-18T17:12:55Z",
        "model": "claude-sonnet-5",
        "prompt": (
            "My recursive CTE walking `teams(id, parent_team_id)` hangs forever on bad imported data. How do I stop cycles and compute depth in Postgres?"
        ),
        "first_reply": (
            "Use Postgres 14+'s native `CYCLE` clause (or track a visited `path` array). `CYCLE` is cleaner and short-circuits loops automatically:\n\n"
            "```sql\nWITH RECURSIVE tree AS (\n"
            "  SELECT id, parent_team_id, 0 AS depth, ARRAY[id] AS path\n"
            "  FROM teams\n"
            "  WHERE parent_team_id IS NULL\n"
            "  UNION ALL\n"
            "  SELECT t.id, t.parent_team_id, tree.depth + 1, tree.path || t.id\n"
            "  FROM teams t\n"
            "  JOIN tree ON t.parent_team_id = tree.id\n"
            "  WHERE tree.depth < 50\n"
            ") CYCLE id SET is_cycle USING cycle_path\n"
            "SELECT id, parent_team_id, depth, is_cycle, path\n"
            "FROM tree\n"
            "WHERE NOT is_cycle;\n```\n\n"
            "Keeping the `WHERE tree.depth < 50` guardrail protects against pathological chains, and dropping `WHERE NOT is_cycle` lets you audit the exact offending cycle edges."
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 2. REGEX CONSTRUCTION (8 convs) — Planted signal: MODEL GOT BETTER
#    User consistently sends a terse one-liner with no upfront test cases.
#    Models upgrade claude-3-opus -> claude-sonnet-5; corrections drop 4 -> 0.
# ---------------------------------------------------------------------------
REGEX_CONSTRUCTION = [
    {
        "id": "rgx-01",
        "title": "Regex to split CSV line with quoted commas",
        "date": "2024-03-29T10:15:00Z",
        "model": "claude-3-opus",
        "prompt": "Write a Python regex to split a CSV line by commas, ignoring commas inside double quotes.",
        "first_reply": 'Use `re.split(r\',(?=(?:[^"]*"[^"]*")*[^"]*$)\', line)`.',
        "corrections": [
            (
                "No, that's wrong — it blows up on escaped double quotes like `\"Acme \"\"Pro\"\", Inc\"`.",
                'Try matching fields instead of splitting: `re.findall(r\'"(?:""|[^"])*"|[^,]+\', line)`.',
            ),
            (
                "Wait, `[^,]+` completely drops empty fields like `a,,c`!",
                'Change `+` to `*`: `re.findall(r\'"(?:""|[^"])*"|[^,]*\', line)`.',
            ),
            (
                "Still not right — `re.findall` with `*` emits extra empty strings after every match in Python!",
                'Anchor each token to start-of-string or a preceding comma with a capturing group:\n`[m.group(1) for m in re.finditer(r\'(?:^|,)("(?:""|[^"])*"|[^,]*)\', line)]`.',
            ),
            (
                "Hold on, that leaves the surrounding quotes intact and doesn't unescape `\"\"`. Just show the cleanup too.",
                "Right — strip outer quotes and unescape `\"\"` (or honestly use Python's `csv.reader` if you can):\n"
                "```python\npat = re.compile(r'(?:^|,)(?:\"((?:[^\"]|\"\")*)\"|([^,\"]*))')\n"
                "fields = [q.replace('\"\"', '\"') if q is not None else u for q, u in pat.findall(line)]\n```",
            ),
        ],
    },
    {
        "id": "rgx-02",
        "title": "Write regex for semantic version tags",
        "date": "2024-06-05T14:50:11Z",
        "model": "claude-3-opus",
        "prompt": "Give me a regex to validate SemVer strings with optional leading v and prerelease/build tags.",
        "first_reply": r"Use `^v?\d+\.\d+\.\d+(-[a-zA-Z0-9.]+)?(\+[a-zA-Z0-9.]+)?$`.",
        "corrections": [
            (
                "No, that accepts invalid leading zeros like `v01.2.3` and hyphens inside prerelease identifiers like `1.0.0-rc-1` fail? Wait, hyphens fail too!",
                r"Good catch. Disallow leading zeros on numeric parts and allow hyphens in prerelease: `^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$`.",
            ),
            (
                "Wait, per SemVer 2.0, numeric prerelease identifiers like `1.0.0-01` are also invalid (no leading zeros).",
                r"Updated prerelease token to distinguish numeric vs alphanumeric: `(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)`.",
            ),
            (
                "And in Python, `$` matches before a trailing newline! I need strict full-string validation.",
                r"Use `\Z` instead of `$` (or `re.fullmatch`): `r'\Av?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*)?(?:\+[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*)?\Z'`.",
            ),
        ],
    },
    {
        "id": "rgx-03",
        "title": "Regex to extract Markdown links without image syntax",
        "date": "2024-09-12T08:30:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Write a JavaScript regex to extract Markdown `[text](url)` links while ignoring `![alt](img.png)` images.",
        "first_reply": r"Use `/(?<!!)\[([^\]]+)\]\(([^)]+)\)/g`.",
        "corrections": [
            (
                "No, that breaks on Wikipedia URLs with parentheses like `https://en.wikipedia.org/wiki/Graph_(discrete_mathematics)`.",
                r"Allow one level of balanced parentheses in the URL: `/(?<!!)\[([^\]]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)/g`.",
            ),
            (
                "Wait, what if a link has an optional title like `[docs](https://example.com \"API docs\")`? Your regex stops early.",
                r'Capture the URL before optional whitespace+title: `/(?<!!)\[([^\]]+)\]\(((?:[^()\s]|\([^()\s]*\))+)(?:\s+"[^"]*")?\)/g`.',
            ),
        ],
    },
    {
        "id": "rgx-04",
        "title": "Regex to redact bearer tokens and API keys in logs",
        "date": "2025-01-16T19:04:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Give me a regex to mask `Authorization: Bearer ...` and `api_key=...` secrets in HTTP logs.",
        "first_reply": r"Use `/(Bearer\s+|api_key=)[^\s&]+/gi` and replace with `$1[REDACTED]`.",
        "corrections": [
            (
                "No, in JSON logs like `{\"api_key\": \"tok_abc123\"}` your regex misses the colon/quotes and eats the closing brace too!",
                r'Handle both query-string and JSON forms without eating quotes or braces: `/((?:Bearer\s+)|(?:["\']?api_key["\']?\s*[:=]\s*["\']?))([A-Za-z0-9._~+/-]+=*)/gi`.',
            ),
            (
                "Wait, `api_key` can also be camelCase `apiKey` or `x-api-key` header.",
                r'Generalize the key name: `/((?:Bearer\s+)|(?:["\']?(?:x-)?api[_-]?key["\']?\s*[:=]\s*["\']?))([A-Za-z0-9._~+/-]+=*)/gi`, replacing with `$1[REDACTED]`.',
            ),
        ],
    },
    {
        "id": "rgx-05",
        "title": "Regex to parse key-value logfmt lines",
        "date": "2025-04-08T12:10:45Z",
        "model": "claude-3.7-sonnet",
        "prompt": "Write a Python regex to parse logfmt lines like `level=error msg=\"timeout waiting for db\" retries=3` into key-value pairs.",
        "first_reply": (
            "```python\n"
            "pat = re.compile(r'([A-Za-z_][\\w.-]*)=(?:\"((?:\\\\.|[^\"\\\\])*)\"|(\\S*))')\n"
            "pairs = {k: (q if q != '' or u == '' else u) for k, q, u in pat.findall(line)}\n"
            "```"
        ),
        "corrections": [
            (
                "Wait, if a quoted value is `msg=\"\"` vs unquoted `msg=` both work, but your unescape doesn't convert `\\\"` inside `q` back to `\"`.",
                "Good catch — check `m.group(2) is not None` via `finditer` and unescape `\\.`:\n"
                "```python\n"
                "pat = re.compile(r'([A-Za-z_][\\w.-]*)=(?:\"((?:\\\\.|[^\"\\\\])*)\"|([^\\s\"]*))')\n"
                "pairs = {m.group(1): (re.sub(r'\\\\(.)', r'\\1', m.group(2)) if m.group(2) is not None else m.group(3)) for m in pat.finditer(line)}\n"
                "```",
            ),
        ],
    },
    {
        "id": "rgx-06",
        "title": "Regex to match ISO-8601 timestamps with optional fractional seconds",
        "date": "2025-09-22T15:44:00Z",
        "model": "claude-sonnet-4",
        "prompt": "Write a strict regex for ISO-8601 UTC/offset timestamps with optional milliseconds or microseconds.",
        "first_reply": (
            "Here is a strict RFC 3339 / ISO-8601 timestamp pattern (calendar-safe ranges for month/day/time, optional 1-9 fractional digits, required `Z` or `±HH:MM` offset, `\\Z` anchor for Python `fullmatch`):\n\n"
            "```regex\n"
            "\\A\\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\\d|3[01])[T ](?:[01]\\d|2[0-3]):[0-5]\\d:[0-5]\\d(?:\\.\\d{1,9})?(?:Z|[+-](?:[01]\\d|2[0-3]):[0-5]\\d)\\Z\n"
            "```\n\n"
            "Note: regex won't reject Feb 30; pair it with `datetime.fromisoformat()` if exact calendar validation matters."
        ),
        "corrections": [],
    },
    {
        "id": "rgx-07",
        "title": "Regex to extract SQL table names from SELECT queries",
        "date": "2026-03-15T11:28:10Z",
        "model": "claude-opus-4.5",
        "prompt": "Write a regex to extract table names after FROM and JOIN in SQL queries, ignoring subqueries and quoted identifiers.",
        "first_reply": (
            "Strip comments/string literals first so `FROM` inside a comment or string doesn't false-match, then match `FROM`/`JOIN` followed by a non-parenthesized identifier (handling optional `schema.table` and double-quoted/backtick identifiers):\n\n"
            "```python\n"
            "STRIP_RE = re.compile(r\"--[^\\n]*|/\\*.*?\\*/|'(?:''|[^'])*'\", re.DOTALL)\n"
            "TABLE_RE = re.compile(\n"
            "    r\"\\b(?:FROM|JOIN)\\s+(?!\\()((?:\\\"[^\\\"]+\\\"|`[^`]+`|[A-Za-z_][\\w$]*)(?:\\.(?:\\\"[^\\\"]+\\\"|`[^`]+`|[A-Za-z_][\\w$]*))?)\",\n"
            "    re.IGNORECASE,\n"
            ")\n"
            "tables = [m.group(1) for m in TABLE_RE.finditer(STRIP_RE.sub(' ', sql))]\n"
            "```\n\n"
            "The `(?!\\()` negative lookahead cleanly skips `FROM (SELECT ...)`. If you also use CTEs and want base tables only, subtract names declared in `WITH <cte> AS`."
        ),
        "corrections": [],
    },
    {
        "id": "rgx-08",
        "title": "Regex to validate Cron 5-field expressions without catastrophic backtracking",
        "date": "2026-11-04T09:51:00Z",
        "model": "claude-sonnet-5",
        "prompt": "Write a safe, linear-time regex to validate standard 5-field cron schedules including ranges, lists, and step values.",
        "first_reply": (
            "To guarantee linear time (no nested quantifiers), compose each field from a strict atom + comma-separated list pattern:\n\n"
            "```python\n"
            "def field(atom: str, step: str) -> str:\n"
            "    item = rf'(?:\\*|{atom}(?:-{atom})?)(?:/{step})?'\n"
            "    return rf'{item}(?:,{item})*'\n\n"
            "MINUTE = field(r'(?:[0-5]?\\d)', r'(?:[1-9]|[1-5]\\d)')\n"
            "HOUR   = field(r'(?:[01]?\\d|2[0-3])', r'(?:[1-9]|1\\d|2[0-3])')\n"
            "DOM    = field(r'(?:[1-9]|[12]\\d|3[01])', r'(?:[1-9]|[12]\\d|3[01])')\n"
            "MONTH  = field(r'(?:[1-9]|1[0-2]|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)', r'(?:[1-9]|1[0-2])')\n"
            "DOW    = field(r'(?:[0-7]|SUN|MON|TUE|WED|THU|FRI|SAT)', r'(?:[1-7])')\n"
            "CRON_RE = re.compile(rf'\\A{MINUTE}\\s+{HOUR}\\s+{DOM}\\s+{MONTH}\\s+{DOW}\\Z', re.IGNORECASE)\n"
            "```\n\n"
            "Every branch is bounded and separated by explicit literals (`,`, `-`, `/`, whitespace), so it runs in O(n) with zero ReDoS risk."
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 3. REFACTOR REACT COMPONENT (8 convs) — Planted signal: MODEL GOT BETTER
#    User consistently sends a short ask + brief component snippet.
#    Models upgrade claude-3-opus -> claude-sonnet-5; corrections drop 3 -> 0.
# ---------------------------------------------------------------------------
REACT_REFACTOR = [
    {
        "id": "rct-01",
        "title": "Refactor React debounced search bar component",
        "date": "2024-04-11T15:12:00Z",
        "model": "claude-3-opus",
        "prompt": (
            "Clean up this React search input, it fires duplicate requests and feels messy:\n"
            "```tsx\nfunction Search({ onResults }) {\n"
            "  const [q, setQ] = useState('');\n"
            "  useEffect(() => {\n"
            "    setTimeout(() => fetch('/api/search?q=' + q).then(r => r.json()).then(onResults), 300);\n"
            "  }, [q]);\n"
            "  return <input value={q} onChange={e => setQ(e.target.value)} />;\n}\n```"
        ),
        "first_reply": (
            "Clear the timeout in the effect cleanup:\n"
            "```tsx\nuseEffect(() => {\n"
            "  const id = setTimeout(() => fetch('/api/search?q=' + q).then(r => r.json()).then(onResults), 300);\n"
            "  return () => clearTimeout(id);\n"
            "}, [q]);\n```"
        ),
        "corrections": [
            (
                "No, that still has a race condition when an earlier slow response arrives after a newer fast one, and it fires on empty initial render too.",
                "Add an `AbortController` and skip empty `q.trim()`:\n```tsx\nconst ctrl = new AbortController();\n// abort in cleanup\n```",
            ),
            (
                "Wait, if `onResults` is an inline callback from the parent and I add it to the dependency array, it re-fetches on every parent render. And `fetch` rejects with `AbortError` which logs an unhandled rejection.",
                "Store `onResults` in a ref (or require stable callback), encode `q` with `encodeURIComponent`, and ignore `err.name === 'AbortError'` in `.catch()`.",
            ),
            (
                "Still missing TypeScript props — please give me the full typed component ready to paste.",
                "```tsx\ninterface SearchProps<T> { onResults: (rows: T[]) => void; }\n"
                "export function Search<T>({ onResults }: SearchProps<T>) {\n"
                "  const [q, setQ] = useState('');\n"
                "  const cbRef = useRef(onResults);\n  cbRef.current = onResults;\n"
                "  useEffect(() => {\n"
                "    const trimmed = q.trim();\n    if (!trimmed) return;\n"
                "    const ctrl = new AbortController();\n"
                "    const id = setTimeout(async () => {\n"
                "      try {\n"
                "        const res = await fetch(`/api/search?q=${encodeURIComponent(trimmed)}`, { signal: ctrl.signal });\n"
                "        if (res.ok) cbRef.current(await res.json());\n"
                "      } catch (e) { if ((e as Error).name !== 'AbortError') console.error(e); }\n"
                "    }, 300);\n"
                "    return () => { clearTimeout(id); ctrl.abort(); };\n"
                "  }, [q]);\n"
                "  return <input value={q} onChange={e => setQ(e.target.value)} />;\n}\n```",
            ),
        ],
    },
    {
        "id": "rct-02",
        "title": "Refactor React modal with keyboard escape and focus trap",
        "date": "2024-07-09T11:20:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Refactor this Modal component so it cleans up listeners properly and doesn't re-bind keydown on every render:\n"
            "```tsx\nexport function Modal({ open, onClose, children }) {\n"
            "  if (!open) return null;\n"
            "  window.addEventListener('keydown', e => { if (e.key === 'Escape') onClose(); });\n"
            "  return <div className='modal'>{children}</div>;\n}\n```"
        ),
        "first_reply": (
            "Move the listener into `useEffect`:\n"
            "```tsx\nuseEffect(() => {\n  if (!open) return;\n  const fn = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };\n  window.addEventListener('keydown', fn);\n  return () => window.removeEventListener('keydown', fn);\n}, [open, onClose]);\n```"
        ),
        "corrections": [
            (
                "Wait, if `open` is false you can't put `useEffect` after `if (!open) return null;` — you didn't show the hook order fix, and it still re-binds whenever `onClose` changes.",
                "Right: put `useEffect` unconditionally above the early return and store `onClose` in a ref so the listener only binds when `open` flips.",
            ),
            (
                "Also clicking the backdrop doesn't close it, and body still scrolls behind the modal.",
                "Lock `document.body.style.overflow = 'hidden'` inside the effect (restoring the previous value on cleanup) and add `onClick={e => { if (e.target === e.currentTarget) onCloseRef.current(); }}` on the backdrop.",
            ),
            (
                "One more thing: add `role=\"dialog\"` and `aria-modal=\"true\"` and return focus to the previously focused element on close.",
                "Captured `document.activeElement as HTMLElement | null` before opening and called `prev?.focus()` in the cleanup, with `role=\"dialog\"` and `aria-modal=\"true\"` on the panel.",
            ),
        ],
    },
    {
        "id": "rct-03",
        "title": "Refactor React table filter and sort state",
        "date": "2024-11-04T16:40:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "This React table component keeps `filteredRows` in `useState` synced via `useEffect` and flickers on every filter change. Clean it up:\n"
            "```tsx\nconst [filtered, setFiltered] = useState(rows);\n"
            "useEffect(() => { setFiltered(rows.filter(r => r.name.includes(q)).sort((a,b) => a[col] > b[col] ? 1 : -1)); }, [rows, q, col]);\n```"
        ),
        "first_reply": (
            "Replace `useState` + `useEffect` with `useMemo`:\n"
            "```tsx\nconst filtered = useMemo(() => rows.filter(r => r.name.includes(q)).sort((a, b) => (a[col] > b[col] ? 1 : -1)), [rows, q, col]);\n```"
        ),
        "corrections": [
            (
                "No, `.sort()` mutates when equal and also `a[col] > b[col] ? 1 : -1` isn't a valid comparator when values are equal (returns -1 instead of 0), plus search should be case-insensitive.",
                "Good catch — use `localeCompare` for strings, numeric subtraction for numbers, return `0` on ties, and lowercase both sides for filtering.",
            ),
            (
                "Wait, add ascending/descending toggle cleanly too.",
                "Added `dir: 'asc' | 'desc'`, multiplied comparator by `dir === 'asc' ? 1 : -1`, and kept the derived array purely inside `useMemo` with zero extra state.",
            ),
        ],
    },
    {
        "id": "rct-04",
        "title": "Refactor React polling hook for job status",
        "date": "2025-03-05T10:02:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": (
            "Extract a clean `useJobStatus(jobId)` hook from this React component — `setInterval` overlaps when the backend is slow:\n"
            "```tsx\nuseEffect(() => {\n"
            "  const id = setInterval(() => fetch('/api/jobs/' + jobId).then(r => r.json()).then(d => setStatus(d.status)), 2000);\n"
            "  return () => clearInterval(id);\n}, [jobId]);\n```"
        ),
        "first_reply": (
            "Use recursive `setTimeout` inside `useEffect` so the next poll only schedules after the previous fetch finishes, stopping when status is `done` or `failed`:\n"
            "```tsx\nexport function useJobStatus(jobId: string | null, intervalMs = 2000) {\n"
            "  const [status, setStatus] = useState<string | null>(null);\n"
            "  useEffect(() => {\n    if (!jobId) return;\n    let cancelled = false;\n    let timer: ReturnType<typeof setTimeout>;\n"
            "    const poll = async () => {\n      const res = await fetch(`/api/jobs/${jobId}`);\n      const data = await res.json();\n"
            "      if (cancelled) return;\n      setStatus(data.status);\n"
            "      if (!['done', 'failed'].includes(data.status)) timer = setTimeout(poll, intervalMs);\n    };\n"
            "    poll();\n    return () => { cancelled = true; clearTimeout(timer); };\n"
            "  }, [jobId, intervalMs]);\n  return status;\n}\n```"
        ),
        "corrections": [
            (
                "Wait, if `fetch` throws on a transient 502 network blip, polling silently dies forever instead of backing off.",
                "Wrap `fetch` in `try/catch`, expose `{ status, error }`, and schedule the retry with capped exponential backoff (`Math.min(intervalMs * 2 ** failures, 30000)`).",
            ),
            (
                "Also abort the in-flight request when `jobId` changes so we don't leak sockets.",
                "Added an `AbortController` per effect run, passed `signal` to `fetch`, and called `ctrl.abort()` in cleanup alongside `clearTimeout`.",
            ),
        ],
    },
    {
        "id": "rct-05",
        "title": "Refactor React multi-step form with unsaved changes warning",
        "date": "2025-06-19T14:15:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "Clean up this 3-step React wizard form — too many `useState` calls and stepping back resets fields:\n"
            "```tsx\nconst [step, setStep] = useState(0);\nconst [name, setName] = useState('');\nconst [plan, setPlan] = useState('pro');\nconst [seats, setSeats] = useState(5);\n// ... 10 more useState hooks\n```"
        ),
        "first_reply": (
            "Consolidate the form fields into a single typed `useReducer` (with `SET_FIELD`, `NEXT_STEP`, `PREV_STEP`, `RESET` actions), track `isDirty` by comparing against initial state, and attach a `beforeunload` handler only while `isDirty` is true. Step components stay pure presentational children receiving `{ state, dispatch }`."
        ),
        "corrections": [
            (
                "One tweak: keep per-step validation errors in the reducer too so clicking Next doesn't advance with invalid fields.",
                "Added a pure `validateStep(step, data)` map called inside `NEXT_STEP` so invalid transitions populate `errors` and hold the current step, clearing field errors on `SET_FIELD`.",
            ),
        ],
    },
    {
        "id": "rct-06",
        "title": "Refactor React virtualized log viewer component",
        "date": "2025-10-28T16:55:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "This React log viewer freezes at 20k lines and auto-scroll fights the user when scrolling up. Refactor it:\n"
            "```tsx\nuseEffect(() => { bottomRef.current?.scrollIntoView(); }, [lines]);\n"
            "return <div className='logs'>{lines.map((l, i) => <div key={i}>{l}</div>)}<div ref={bottomRef} /></div>;\n```"
        ),
        "first_reply": (
            "Two root causes: rendering 20k DOM nodes and unconditionally calling `scrollIntoView` on every append.\n\n"
            "1. **Fixed-height windowing**: compute `startIndex = Math.max(0, Math.floor(scrollTop / ROW_H) - OVERSCAN)` and `endIndex`, rendering only ~60 visible `<div>` rows positioned inside a `totalHeight = lines.length * ROW_H` spacer.\n"
            "2. **Sticky auto-scroll**: track `const isPinnedRef = useRef(true)` updated on `onScroll` (`scrollHeight - scrollTop - clientHeight < 24`). Only auto-scroll on new lines when `isPinnedRef.current` is true, and show a subtle 'Jump to latest' chip when unpinned.\n"
            "3. **Batch appends**: buffer incoming WebSocket frames with `requestAnimationFrame` so bursts trigger at most 1 state commit per frame."
        ),
        "corrections": [],
    },
    {
        "id": "rct-07",
        "title": "Refactor React context causing whole-tree re-renders",
        "date": "2026-04-02T11:08:00Z",
        "model": "claude-opus-4.5",
        "prompt": (
            "Our `WorkspaceContext` re-renders the whole dashboard on every sidebar toggle. Refactor it without Redux:\n"
            "```tsx\n<WorkspaceContext.Provider value={{ user, theme, sidebarOpen, notifications, toggleSidebar }}>\n"
            "  {children}\n</WorkspaceContext.Provider>\n```"
        ),
        "first_reply": (
            "Split by update frequency and separate state from stable dispatch:\n\n"
            "1. **`AuthContext`** (rarely changes): memoize `{ user }`.\n"
            "2. **`UiStateContext` + `UiActionsContext`**: keep `{ theme, sidebarOpen }` in one context and stable `useCallback` / `useReducer` `dispatch` in a second context so components that only trigger `toggleSidebar` never re-render when `sidebarOpen` flips.\n"
            "3. **`NotificationsStore`** (high frequency): back with a tiny external pub/sub + `useSyncExternalStore` so only the badge and drawer subscribe to notification count/items.\n\n"
            "Includes full TypeScript provider composition and custom hooks that throw cleanly if used outside the provider."
        ),
        "corrections": [],
    },
    {
        "id": "rct-08",
        "title": "Refactor React drag-and-drop kanban column for accessibility",
        "date": "2026-11-12T15:30:00Z",
        "model": "claude-sonnet-5",
        "prompt": (
            "Refactor this React kanban card list so reordering works via keyboard too and doesn't mutate state in place:\n"
            "```tsx\nfunction onDrop(from: number, to: number) {\n"
            "  const [moved] = items.splice(from, 1);\n  items.splice(to, 0, moved);\n  setItems(items);\n}\n```"
        ),
        "first_reply": (
            "Here is an immutable `moveItem(list, from, to)` helper paired with both HTML5 drag handlers and keyboard controls (`Space` to grab/drop, `ArrowUp`/`ArrowDown` to move, `Escape` to cancel), plus an `aria-live=\"polite\"` status region announcing moves for screen readers.\n\n"
            "- No in-place `splice` on state; returns a new array copy.\n"
            "- Preserves focus on the moved card via a `Map<string, HTMLElement>` ref lookup after commit.\n"
            "- Cleanly resets drag indicator state on `onDragEnd` and `Escape` so ghost borders never stick."
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 4. WRITING PRODUCT SPEC (8 convs) — Planted signal: YOU GOT BETTER
#    Same-model upgrades: user moves from vague one-liner -> constraints-list +
#    role/persona + pasted-context WITHIN claude-3.5-sonnet (4->3->1->0) and
#    again WITHIN claude-sonnet-4 (2->0->0).
# ---------------------------------------------------------------------------
PRODUCT_SPEC = [
    {
        "id": "prd-01",
        "title": "Product spec for notification preferences page",
        "date": "2024-07-02T09:15:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Write a product spec for a notification preferences page.",
        "first_reply": (
            "# Notification Preferences PRD\n\n"
            "## Vision\nEmpower users to control their notification experience across email, SMS, push, and Slack.\n\n"
            "## Features\n- Granular per-channel toggles\n- AI-powered smart digest\n- Quiet hours with timezone detection\n- Admin override policies\n\n"
            "## Metrics\n- Increase user engagement by 25%\n- Improve NPS by 15 points"
        ),
        "corrections": [
            (
                "No, that's way too bloated and generic. We only have email and in-app notifications — no SMS, no push, no AI digest.",
                "Got it — removed SMS, push, and AI digest. Focused the spec on email and in-app toggles plus a daily digest toggle.",
            ),
            (
                "Still not right — you invented fake metrics like '+25% engagement'. Our goal is reducing email unsubscribes and support tickets about noisy alerts.",
                "Updated Success Metrics to track email unsubscribe rate and alert-noise support ticket volume.",
            ),
            (
                "Wait, you forgot Non-Goals and billing/security alerts that users CANNOT turn off.",
                "Added a Non-Goals section (no custom schedules, no Slack) and marked billing receipts and security alerts as mandatory non-toggleable.",
            ),
            (
                "Cut the fluff in half — engineering needs a 1-page spec with a concrete matrix of event types x channels, not marketing prose.",
                "Condensed to a single page with a clean Event x Channel matrix, default states, mandatory overrides, Non-Goals, and measurable support-ticket criteria.",
            ),
        ],
    },
    {
        "id": "prd-02",
        "title": "Product spec for CSV bulk user import",
        "date": "2024-08-26T14:05:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Write a PRD for CSV bulk user import for workspace admins. Keep it practical — we're a B2B SaaS app with ~200-seat orgs."
        ),
        "first_reply": (
            "# PRD: CSV Bulk User Import\n\n"
            "## Overview\nAllow workspace admins to upload a CSV to invite multiple users at once.\n\n"
            "## Flow\n1. Admin uploads CSV\n2. System validates and imports all users\n3. Invite emails are sent.\n\n"
            "## Future Ideas\n- SCIM sync\n- Google Workspace directory integration"
        ),
        "corrections": [
            (
                "No, this skips the hardest part: what happens on partial failures (3 invalid emails out of 150 rows) and duplicate existing users?",
                "Added validation preview before commit: highlight invalid rows inline, skip already-active members with a warning, and let admins download an error CSV.",
            ),
            (
                "Wait, what about file size limits, seat-cap enforcement on our billing plan, and rate limiting invite emails?",
                "Added hard limits: max 1,000 rows / 2 MB per file, pre-check against available paid seats before sending any invites, and queue invite emails asynchronously.",
            ),
            (
                "Drop the 'Future Ideas' fluff and turn it into an explicit Non-Goals list plus acceptance criteria engineering can test.",
                "Replaced Future Ideas with explicit Non-Goals (no SCIM, no updating existing roles via CSV) and 8 testable acceptance criteria.",
            ),
        ],
    },
    {
        "id": "prd-03",
        "title": "Product spec for webhook retry settings",
        "date": "2024-10-17T11:30:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Draft a 1-page engineering-ready PRD for self-serve Webhook Retry & Failure Logs.\n\n"
            "Context:\n"
            "- B2B developer API; ~400 orgs use webhooks today.\n"
            "- Currently failed deliveries retry 3 times silently and drop; support gets ~18 tickets/month asking why events vanished.\n\n"
            "Constraints:\n"
            "1. Keep under 500 words, crisp bullet style, no marketing fluff.\n"
            "2. Include exact sections: Problem, Goals (measurable), Non-Goals, User Flow, Edge Cases (timeouts, 4xx vs 5xx, auto-disable), Open Questions.\n"
            "3. Non-goals must explicitly exclude custom retry schedules and payload transformations.\n"
            "4. Do not invent percentage targets; phrase metrics as baselines to measure."
        ),
        "first_reply": (
            "# PRD: Webhook Retry Visibility & Manual Replay\n\n"
            "## Problem\nFailed webhook deliveries currently retry 3x silently then drop, generating ~18 support tickets/month.\n\n"
            "## Goals\n- Reduce webhook-debugging support tickets from the 18/mo baseline.\n- Enable developers to inspect HTTP status/latency and manually replay failed events.\n\n"
            "## Non-Goals\n- Custom per-endpoint retry schedules\n- Payload transformation or filtering\n\n"
            "## User Flow\n1. Endpoint detail page shows last 7 days of delivery attempts (status, latency, response snippet).\n"
            "2. Failed deliveries auto-retry with fixed exponential backoff (1m, 5m, 30m, 2h, 12h).\n"
            "3. Developer can click 'Replay' on any failed event.\n\n"
            "## Edge Cases\n- Retry on 5xx, 429, and 10s timeouts; do not retry 4xx except 408/429.\n- Auto-pause endpoint after 50 consecutive failures and email org admin.\n\n"
            "## Open Questions\n- Should replayed events keep the original event ID for idempotency? (Recommended: yes.)"
        ),
        "corrections": [
            (
                "Almost perfect — one constraint I forgot to state: truncate stored response bodies to 4 KB so rogue endpoints don't blow up our DB.",
                "Added under Edge Cases: truncate stored response bodies to 4 KB (UTF-8 safe) and strip auth headers before persisting delivery logs.",
            ),
        ],
    },
    {
        "id": "prd-04",
        "title": "Product spec for audit log export",
        "date": "2025-01-08T15:20:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Act as a pragmatic senior PM writing for a 3-person backend team. Draft a 1-page PRD for Enterprise Audit Log Export.\n\n"
            "Context:\n"
            "- Enterprise prospects ask for SOC2 evidence of login, role changes, and API key creation.\n"
            "- We already write audit events to Postgres (`audit_events`, ~90 days retention).\n\n"
            "Constraints:\n"
            "1. Max 450 words. No buzzwords, no invented ROI numbers.\n"
            "2. Exact sections: Problem, Scope (v1), Non-Goals, Export Format & Limits, Security/Permissions, Acceptance Criteria.\n"
            "3. Scope v1: async CSV/JSONL export filtered by date range (max 90 days) and actor/action, emailed as a signed download link expiring in 24h.\n"
            "4. Non-Goals: real-time SIEM streaming (Splunk/Datadog), custom retention policies.\n"
            "5. Explicitly cover RBAC (Owner/Security Admin only), CSV formula-injection escaping, and concurrent export rate limit (1 active job/org)."
        ),
        "first_reply": (
            "# PRD: Enterprise Audit Log Export (v1)\n\n"
            "## Problem\nEnterprise security reviews require downloadable evidence of auth, RBAC, and API key events. Today admins cannot self-serve exports from `audit_events`.\n\n"
            "## Scope (v1)\n- Filter `audit_events` by date range (up to 90 days), actor email, and action type.\n"
            "- Trigger async export job in CSV or JSONL.\n"
            "- Email requester a pre-signed object-storage URL valid for 24 hours.\n\n"
            "## Non-Goals\n- Real-time SIEM streaming (Splunk, Datadog, S3 push).\n- Custom retention beyond the existing 90-day window.\n\n"
            "## Export Format & Limits\n- Columns: `timestamp_utc, actor_id, actor_email, action, target_type, target_id, ip_address, metadata_json`.\n"
            "- Max 250k rows per job; max 1 active export job per org at a time (HTTP 429 on overlap).\n"
            "- Escape leading `=`, `+`, `-`, `@` cells in CSV output to prevent formula injection.\n\n"
            "## Security & Permissions\n- Restricted to `Owner` and `Security Admin` roles; log the export request itself as an audit event.\n"
            "- Delete generated file automatically after 24 hours.\n\n"
            "## Acceptance Criteria\n- Unauthorized role receives 403.\n- Export spanning >90 days rejected with clear validation message.\n- CSV opens cleanly without formula execution; signed link returns 403 after 24h."
        ),
        "corrections": [],
    },
    {
        "id": "prd-05",
        "title": "Product spec for read-only share links",
        "date": "2025-06-09T10:12:00Z",
        "model": "claude-sonnet-4",
        "prompt": "Write a product spec for read-only public share links for our analytics dashboards.",
        "first_reply": (
            "# PRD: Read-Only Dashboard Share Links\n\n"
            "## Summary\nAllow users to generate public URLs to share dashboards with external stakeholders.\n\n"
            "## Requirements\n- One-click 'Share' button generating an unguessable token URL\n- Optional password protection and expiration date\n- Viewer can interact with date filters and export PDFs\n- Org setting to disable public links globally"
        ),
        "corrections": [
            (
                "No, interactive filters on a public link are a security and cost nightmare (arbitrary SQL queries from unauthenticated users). Keep it strictly snapshot-only with fixed filters.",
                "Good call — changed public links to render the saved filter state only, with no interactive re-querying or PDF export in v1.",
            ),
            (
                "Also cut password protection for v1 and add an explicit Non-Goals section + revocation behavior.",
                "Dropped password protection to Non-Goals, specified instant link revocation (HTTP 404 immediately, cache-control: no-store), and tightened to a 1-page engineering spec.",
            ),
        ],
    },
    {
        "id": "prd-06",
        "title": "Product spec for self-serve seat upgrades",
        "date": "2025-08-03T16:45:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "Act as a pragmatic PM writing a 1-page PRD for Self-Serve Seat Upgrades.\n\n"
            "Context:\n"
            "- Currently orgs hit their seat cap and must email sales to add seats, causing 2-day onboarding delays.\n"
            "- Billing runs on Stripe Subscriptions with annual and monthly plans.\n\n"
            "Constraints:\n"
            "1. Under 450 words, crisp bullet format.\n"
            "2. Sections: Problem, User Flow, Billing/Proration Rules, Non-Goals, Edge Cases, Acceptance Criteria.\n"
            "3. Only `Billing Admin` and `Owner` can purchase seats; regular admins see a 'Request seats' banner.\n"
            "4. Non-Goals: mid-cycle seat downgrades/refunds, plan tier switches, invoice-paid enterprise accounts (show 'Contact account rep').\n"
            "5. Cover failed card payment handling (do not grant seats until Stripe invoice succeeds)."
        ),
        "first_reply": (
            "# PRD: Self-Serve Seat Upgrades\n\n"
            "## Problem\nOrgs hitting their seat limit must email sales to expand, delaying new hire onboarding by ~2 business days.\n\n"
            "## User Flow\n1. When inviting a user beyond the seat cap, `Owner` / `Billing Admin` sees an inline modal showing added seats and prorated charge.\n"
            "2. Confirming charges the default Stripe payment method immediately and unlocks the new seats.\n"
            "3. Non-billing admins see a 'Seat limit reached — notify billing admin' banner.\n\n"
            "## Billing & Proration Rules\n- Stripe `proration_behavior: 'always_invoice'` on both monthly and annual card subscriptions.\n"
            "- New seat count persists at next renewal automatically.\n\n"
            "## Non-Goals\n- Mid-cycle seat reductions or prorated refunds.\n- Plan tier upgrades/downgrades.\n- Net-30 invoice-billed enterprise accounts (redirect to 'Contact account rep').\n\n"
            "## Edge Cases\n- Payment fails / requires 3DS: keep seat count unchanged, show Stripe error + link to update card.\n- Duplicate clicks: enforce idempotency key per `(org_id, target_seats, billing_period)`.\n\n"
            "## Acceptance Criteria\n- Card-billed Owner adds 5 seats and invites immediately after Stripe `invoice.paid`.\n- Failed payment leaves seat cap untouched.\n- Enterprise invoice org never sees self-serve checkout."
        ),
        "corrections": [],
    },
    {
        "id": "prd-07",
        "title": "Product spec for SSO domain enforcement",
        "date": "2025-10-14T13:10:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "Act as a senior B2B PM writing for backend + auth engineers. Write a 1-page PRD for SAML SSO Domain Enforcement.\n\n"
            "Context:\n"
            "- We support optional SAML SSO today, but enterprise IT teams require blocking password login for verified email domains.\n\n"
            "Constraints:\n"
            "1. Under 450 words. No marketing prose.\n"
            "2. Sections: Problem, Verification & Enforcement Flow, Lockout Safeguards, Non-Goals, Acceptance Criteria.\n"
            "3. Domain ownership verified via DNS TXT record before enforcement can be toggled on.\n"
            "4. Lockout safeguard: always keep 1 designated Owner able to log in via emergency recovery link / bypass if IdP cert expires.\n"
            "5. Non-Goals: SCIM provisioning, OIDC, multi-org shared domains."
        ),
        "first_reply": (
            "# PRD: SAML SSO Domain Enforcement\n\n"
            "## Problem\nEnterprise admins need to ensure employees on corporate domains cannot bypass SAML SSO using password or magic-link login.\n\n"
            "## Verification & Enforcement Flow\n1. Owner adds a domain (e.g., `acme.com`) and publishes a generated DNS TXT token.\n"
            "2. Background verifier confirms TXT record and marks domain verified.\n"
            "3. Once a test SAML login succeeds, Owner can enable 'Require SSO for verified domains'.\n"
            "4. Password and magic-link logins for matching emails redirect to the org's SAML IdP; existing password sessions are revoked on enable.\n\n"
            "## Lockout Safeguards\n- Require one verified SAML login by the Owner within the last 15 minutes before enabling enforcement.\n"
            "- Designate one break-glass Owner email with a time-limited, audit-logged recovery login bypass in case the IdP certificate expires.\n\n"
            "## Non-Goals\n- SCIM user provisioning/deprovisioning.\n- OIDC SSO.\n- Claiming domains shared across multiple organizations (reject duplicate claims).\n\n"
            "## Acceptance Criteria\n- Unverified domain cannot enable enforcement.\n- Password login for enforced domain redirects to SAML.\n- Break-glass Owner bypass works and writes a high-severity audit log entry."
        ),
        "corrections": [],
    },
    {
        "id": "prd-08",
        "title": "Product spec for API token expiry warnings",
        "date": "2026-09-21T10:25:00Z",
        "model": "claude-sonnet-5",
        "prompt": (
            "Act as a senior developer-platform PM. Write a 1-page PRD for Expiring Personal & Service API Tokens.\n\n"
            "Context:\n"
            "- Today API tokens never expire; enterprise security audits flag this and accidental rotation breaks CI pipelines.\n\n"
            "Constraints:\n"
            "1. Max 450 words, engineering-ready bullets.\n"
            "2. Sections: Problem, Defaults & Rollout, Warning Schedule, Non-Goals, Edge Cases, Acceptance Criteria.\n"
            "3. Existing legacy tokens stay valid (grandfathered) with an optional org policy to require expiry on new tokens (30/90/365 days).\n"
            "4. Send email + webhook warning at 14 days and 3 days before expiry; support zero-downtime overlapping token creation.\n"
            "5. Non-Goals: OAuth2 client credentials, automatic secret sync to GitHub Actions."
        ),
        "first_reply": (
            "# PRD: Expiring API Tokens & Renewal Warnings\n\n"
            "## Problem\nNon-expiring API tokens fail enterprise security audits, while abrupt expiry breaks customer CI jobs.\n\n"
            "## Defaults & Rollout\n- New tokens default to 90-day expiry (selectable: 30, 90, 365 days, or None unless org policy disallows None).\n"
            "- Existing tokens are grandfathered with no expiry and labeled `Legacy` in the UI.\n"
            "- Org admins can enforce a max TTL for newly created tokens.\n\n"
            "## Warning Schedule\n- Emit email to token creator (and org security email for service tokens) plus `token.expiring` webhook at T-14d and T-3d.\n"
            "- Users can mint a replacement token before the old one expires so both overlap during rollout.\n\n"
            "## Non-Goals\n- OAuth2 client-credentials flow.\n- Automated secret rotation into GitHub Actions / Vault.\n\n"
            "## Edge Cases\n- Creator deactivated before expiry: route service-token warnings to Org Owners.\n"
            "- Deduplicate warning sends with a `last_warned_stage` column so retries never double-email.\n"
            "- Expired token returns HTTP 401 with `error_code: token_expired` (distinct from invalid token).\n\n"
            "## Acceptance Criteria\n- Org max-TTL policy blocks creating longer tokens.\n- Warnings fire once each at T-14d and T-3d.\n- Expired tokens immediately return 401 `token_expired`."
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 5. EMAIL TO VENDOR (8 convs) — Planted signal: YOU GOT BETTER
#    Same-model upgrades: user moves from vague one-liner -> constraints-list +
#    few-shot tone example + role/persona WITHIN claude-3.5-sonnet and claude-sonnet-4.
# ---------------------------------------------------------------------------
EMAIL_VENDOR = [
    {
        "id": "eml-01",
        "title": "Email to analytics vendor pushing back on renewal hike",
        "date": "2024-07-18T11:05:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Write an email to our analytics vendor pushing back on their 28% renewal price increase.",
        "first_reply": (
            "Subject: Concerns Regarding Upcoming Renewal Pricing\n\n"
            "Dear Account Manager,\n\n"
            "I hope this email finds you well! Thank you so much for our wonderful partnership over the past year. "
            "We were quite surprised and disappointed to see a 28% price increase on our upcoming renewal quote. "
            "In today's challenging macroeconomic climate, we are carefully evaluating all software spend and exploring competitive alternatives in the market. "
            "Could we hop on a call next week to discuss how we can work together on a more mutually beneficial pricing structure?\n\n"
            "Warm regards,\n[Your Name]"
        ),
        "corrections": [
            (
                "No, that sounds super canned ('I hope this email finds you well', 'challenging macroeconomic climate'). Make it direct and human, under 120 words.",
                "Subject: Renewal quote — 28% increase\n\nHi the account team,\n\nThanks for sending the renewal quote. We can't approve a 28% jump — our usage is flat year-over-year and our budget only covers a flat renewal or max 5% uplift. Can we lock flat pricing on a 12-month term? If not, we'll need to evaluate alternatives before August 15.\n\nBest,\nAlex",
            ),
            (
                "Wait, don't threaten to leave in the very first email — we genuinely like the tool, we just want flat pricing or a 2-year lock at +5%.",
                "Removed the threat and framed it as two concrete options: flat renewal on a 1-year term, or +5% locked for 2 years.",
            ),
            (
                "Also add our auto-renewal opt-out date (Aug 31) so it's on the record that we're reviewing before auto-renew kicks in.",
                "Subject: Renewal quote for Acme Analytics\n\nHi the account team,\n\nThanks for sending the renewal quote. We're happy with the product, but a 28% increase isn't workable given our flat usage this year.\n\nTwo options we can sign this week:\n- Flat renewal at $24k for 12 months\n- $25.2k (+5%) locked for 24 months\n\nSince our auto-renewal notice window closes August 31, please treat this as formal notice that we're holding auto-renewal while we finalize terms. Let me know what you can get approved.\n\nThanks,\nAlex",
            ),
        ],
    },
    {
        "id": "eml-02",
        "title": "Email to cloud vendor requesting SLA outage credit",
        "date": "2024-09-29T16:15:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Draft a short email to our cloud database vendor requesting an SLA credit.\n"
            "Constraints:\n"
            "- Under 130 words, calm and factual, no 'hope this finds you well'.\n"
            "- Reference incident #INC-4821 on Sep 24 (78 minutes of write downtime in us-east-1).\n"
            "- Our contract promises 99.95% monthly uptime (~21 min allowance), so 78 min qualifies for the 10% monthly credit tier.\n"
            "- Ask them to confirm credit on the October invoice."
        ),
        "first_reply": (
            "Subject: SLA credit request — Incident #INC-4821 (Sep 24)\n\n"
            "Hi the account team,\n\n"
            "Following up on incident #INC-4821 on September 24, our primary cluster in us-east-1 experienced 78 minutes of write unavailability.\n\n"
            "Under our 99.95% monthly uptime SLA (21.6-minute threshold), this puts September availability at 99.82%, which qualifies for the 10% monthly service credit tier.\n\n"
            "Could you confirm that the 10% credit will be applied to our October invoice? Happy to share our client-side error timestamps if your billing team needs them.\n\n"
            "Thanks,\nAlex"
        ),
        "corrections": [
            (
                "Looks great except our account ID (`acct_northstar_09`) needs to be in the email so billing doesn't bounce it back asking.",
                "Added `Account ID: acct_northstar_09` right below the incident reference so billing can process it in one pass.",
            ),
        ],
    },
    {
        "id": "eml-03",
        "title": "Email to security vendor about delayed SOC2 report",
        "date": "2024-12-19T10:40:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Draft a vendor email following up on an overdue SOC2 Type II bridge letter.\n\n"
            "Constraints:\n"
            "- Max 110 words, direct, polite, zero filler phrases.\n"
            "- Include: Account ID `ns-4410`, enterprise customer audit deadline is Jan 6, we need either the updated SOC2 report or a signed bridge letter by Dec 27.\n"
            "- End with a single clear yes/no ask.\n\n"
            "Tone example (match this voice):\n"
            "\"Hi the account team — Following up on incident #INC-4821 on Sep 24... Could you confirm that the 10% credit will be applied to our October invoice?\""
        ),
        "first_reply": (
            "Subject: SOC2 Type II / bridge letter needed by Dec 27 (Account ns-4410)\n\n"
            "Hi the account team,\n\n"
            "Checking in on the updated SOC2 Type II report for Account `ns-4410`. The report in your trust portal expired November 30, and we have an enterprise customer security review due January 6.\n\n"
            "Can your team send either the renewed SOC2 Type II report or a signed bridge letter by Friday, December 27?\n\n"
            "Thanks,\nAlex"
        ),
        "corrections": [],
    },
    {
        "id": "eml-04",
        "title": "Email to recruiting agency clarifying fee terms",
        "date": "2025-06-25T15:10:00Z",
        "model": "claude-sonnet-4",
        "prompt": "Write an email to a recruiting vendor saying we won't pay a fee for a candidate who already applied directly on our website last month.",
        "first_reply": (
            "Subject: Candidate Ownership — Direct Application\n\n"
            "Hi the account team,\n\n"
            "Thank you for submitting this candidate for our backend role. Upon reviewing our applicant tracking system, we noticed they applied directly through our careers page last month. "
            "Per standard industry practice, we consider direct applicants outside agency representation and therefore cannot accept the submission under a fee agreement. "
            "Please let us know if you have any questions!"
        ),
        "corrections": [
            (
                "No, cite our actual MSA clause (Section 4.2: 6-month prior-applicant exclusion) and keep it under 90 words — no 'standard industry practice' hand-waving.",
                "Updated to reference MSA Section 4.2 (6-month prior-applicant exclusion), note the ATS timestamp (May 14), and cut to 85 words.",
            ),
            (
                "Also keep the door open warmly for other roles — we still want them sending strong senior frontend profiles.",
                "Added a crisp closing line: 'Still actively looking for senior frontend candidates on this req — send anyone strong our way.'",
            ),
        ],
    },
    {
        "id": "eml-05",
        "title": "Email to design contractor about scope creep change order",
        "date": "2025-08-18T09:50:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "Draft an email to our freelance design studio clarifying what's in the current SOW vs a separate change order.\n\n"
            "Constraints:\n"
            "- Max 120 words, collaborative and firm, zero corporate clichés.\n"
            "- Facts: SOW #3 ($14k fixed) covers 6 onboarding screens + component library; the 3 marketing landing pages added in yesterday's call are out of scope.\n"
            "- Ask: keep SOW #3 on track for Sep 5 delivery, and send a separate fixed-fee estimate for the 3 landing pages.\n\n"
            "Tone example:\n"
            "\"Hi the account team — Checking in on the updated SOC2 report... Can your team send either the renewed report or a signed bridge letter by Dec 27?\""
        ),
        "first_reply": (
            "Subject: SOW #3 scope + separate estimate for landing pages\n\n"
            "Hi the account team,\n\n"
            "Great call yesterday — really like where the onboarding flow is heading.\n\n"
            "Quick scope check so we keep September 5 on track: SOW #3 ($14k) covers the 6 onboarding screens and component library. "
            "The 3 marketing landing pages we discussed are new scope, so let's keep them out of SOW #3 to avoid delaying engineering handoff.\n\n"
            "Could you send a separate fixed-fee estimate and timeline for the 3 landing pages by Thursday?\n\n"
            "Thanks,\nAlex"
        ),
        "corrections": [],
    },
    {
        "id": "eml-06",
        "title": "Email to API vendor negotiating volume tier discount",
        "date": "2025-10-29T14:22:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "Draft an email to our transactional email vendor asking to move to an annual committed-volume tier.\n\n"
            "Context:\n"
            "- Current spend: ~$3,400/mo pay-as-you-go for 4.2M emails/mo.\n"
            "- Projected next 12 months: 6M emails/mo.\n"
            "- Target: 20% discount in exchange for a 12-month upfront commit.\n\n"
            "Constraints:\n"
            "- Under 115 words, bullet the numbers cleanly, no fluff.\n"
            "- End by asking for an order form this week.\n\n"
            "Tone example:\n"
            "\"Hi the account team — Quick scope check so we keep September 5 on track... Could you send a separate fixed-fee estimate by Thursday?\""
        ),
        "first_reply": (
            "Subject: Annual volume tier quote — 6M emails/mo\n\n"
            "Hi the account team,\n\n"
            "Our volume has grown steadily and we'd like to move off pay-as-you-go onto a 12-month committed tier:\n"
            "- Current: 4.2M emails/mo (~$3,400/mo)\n"
            "- Next 12 months: committing to 6M emails/mo\n"
            "- Target: 20% off list with annual upfront billing\n\n"
            "If we can hit that pricing (with overages at the discounted unit rate), we're ready to sign before month-end. Can you send over a draft order form by Friday?\n\n"
            "Thanks,\nAlex"
        ),
        "corrections": [],
    },
    {
        "id": "eml-07",
        "title": "Email to legal counsel requesting fast DPA redline turnaround",
        "date": "2026-01-22T11:35:00Z",
        "model": "claude-opus-4.5",
        "prompt": (
            "Draft a crisp email to our outside privacy counsel asking for a 48-hour DPA redline review.\n\n"
            "Constraints:\n"
            "- Under 100 words, direct, no filler.\n"
            "- Facts: $48k annual deal, customer sent 2 narrow redlines (sub-processor notice window 30d vs 15d; liability cap 2x fees). Deal closes Jan 30.\n"
            "- Ask: confirm by today 5pm ET if they can turn comments around by Jan 24 noon.\n\n"
            "Tone example:\n"
            "\"Hi the account team — Our volume has grown steadily... Can you send over a draft order form by Friday?\""
        ),
        "first_reply": (
            "Subject: 48h DPA redline review — $48k deal closing Jan 30\n\n"
            "Hi the account team,\n\n"
            "Attached is a customer DPA with only two narrow redlines:\n"
            "- Sub-processor notice window: 30 days (vs. our standard 15 days)\n"
            "- Data-breach liability cap: 2x annual fees\n\n"
            "This is a $48k annual deal closing January 30. Can you confirm by 5pm ET today whether your team can send markup by Friday, January 24 at noon?\n\n"
            "Thanks,\nAlex"
        ),
        "corrections": [],
    },
    {
        "id": "eml-08",
        "title": "Email to monitoring vendor canceling unused add-on seats",
        "date": "2026-07-14T10:05:00Z",
        "model": "claude-sonnet-5",
        "prompt": (
            "Draft a notice email to our observability vendor removing the Synthetic Monitoring add-on before renewal.\n\n"
            "Constraints:\n"
            "- Under 100 words, factual, friendly, zero fluff.\n"
            "- Facts: Account `obs-882`, renewal date Aug 15 (30-day notice window closes July 16). Keep core APM + Logs unchanged; drop Synthetic Monitoring ($900/mo).\n"
            "- Ask: send updated renewal quote and confirm written receipt of non-renewal for the add-on.\n\n"
            "Tone example:\n"
            "\"Hi the account team — Attached is a customer DPA with only two narrow redlines... Can you confirm by 5pm ET today?\""
        ),
        "first_reply": (
            "Subject: Renewal adjustment — drop Synthetic Monitoring add-on (Account obs-882)\n\n"
            "Hi the account team,\n\n"
            "Ahead of our July 16 notice window for the August 15 renewal (Account `obs-882`), please treat this as written notice to remove the Synthetic Monitoring add-on ($900/mo). "
            "We are keeping our core APM and Logs plan unchanged.\n\n"
            "Could you reply to confirm receipt and send the updated renewal quote?\n\n"
            "Thanks,\nAlex"
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 6. SUMMARIZE PAPER (8 convs) — Planted signal: YOU GOT BETTER
#    Across 3 model eras (claude-3-opus, claude-3.7-sonnet, claude-opus-4.5),
#    each era shows a clear same-model drop when user switches from vague
#    "Summarize this paper" to constraints-list + pasted abstract + reviewer role.
# ---------------------------------------------------------------------------
SUMMARIZE_PAPER = [
    {
        "id": "pap-01",
        "title": "Summarize paper on speculative decoding",
        "date": "2024-03-19T18:20:00Z",
        "model": "claude-3-opus",
        "prompt": "Summarize the speculative decoding paper (the authors) for me.",
        "first_reply": (
            "Speculative decoding is an exciting technique that speeds up large language model inference without changing output quality. "
            "It uses a smaller draft model to guess several tokens ahead and then lets the larger target model verify them in parallel. "
            "This achieves significant speedups across many benchmarks."
        ),
        "corrections": [
            (
                "No, that's way too high-level — I already know the elevator pitch. Explain the exact acceptance-rejection math that guarantees identical output distribution.",
                "Added the rejection-sampling rule: accept draft token `x` with probability `min(1, p(x)/q(x))`; on rejection, resample from `norm(max(0, p(x) - q(x)))`, which mathematically preserves `p(x)`.",
            ),
            (
                "Wait, what were the actual benchmark numbers and draft/target model pairs they tested?",
                "On T5-XXL (11B) with T5-small/base drafts across WMT EnDe and CNN/DM, they reported ~2x–3.4x wall-clock speedup depending on temperature and task.",
            ),
            (
                "Still missing limitations — when does speculative decoding NOT help or even slow things down?",
                "It degrades when batch sizes are large (compute-bound instead of memory-bandwidth-bound), when draft acceptance rate `alpha` is low, or when draft model latency isn't negligible relative to target verification.",
            ),
        ],
    },
    {
        "id": "pap-02",
        "title": "Summarize paper on FlashAttention-2",
        "date": "2024-05-14T20:10:00Z",
        "model": "claude-3-opus",
        "prompt": (
            "Summarize FlashAttention-2 (Dao, 2023) for an engineer who already understands FlashAttention-1.\n\n"
            "Constraints:\n"
            "1. Under 280 words, bullet format, zero intro hype.\n"
            "2. Exact sections: Core Delta vs v1, Reported Numbers (hardware + % peak FLOPs), Two Key Limitations.\n"
            "3. Focus on work partitioning across thread blocks and warps rather than re-explaining tiling."
        ),
        "first_reply": (
            "**Core Delta vs FlashAttention-1**\n"
            "- Reduces non-matmul FLOPs (rescaling online softmax less frequently, storing only logsumexp `L` instead of both `m` and `l`).\n"
            "- Parallelizes across the sequence-length dimension in addition to batch/heads, boosting GPU occupancy on long sequences with small batch sizes.\n"
            "- Switches warp partitioning from Split-K to Split-Q, avoiding shared-memory synchronization and reduction between warps.\n\n"
            "**Reported Numbers**\n"
            "- ~2x faster than FlashAttention-1 on A100 GPUs.\n"
            "- Reaches ~50–73% of theoretical max FLOPs/s in forward pass and ~63% in backward pass (up from ~25–40% in v1).\n\n"
            "**Two Key Limitations**\n"
            "- Optimized around Ampere (A100) memory hierarchy; doesn't exploit Hopper (H100) TMA / WGMMA async instructions.\n"
            "- Still assumes standard causal/full masks; arbitrary sparse or ragged block patterns require separate kernels."
        ),
        "corrections": [
            (
                "Small correction: give one concrete takeaway on whether I should switch my inference stack to it when batch size is 1 and context is 32k.",
                "Yes — the sequence-length parallelization in v2 specifically fixes low SM occupancy at batch=1 long-context prefill (though single-token decode still needs Flash-Decoding).",
            ),
        ],
    },
    {
        "id": "pap-03",
        "title": "Summarize paper on GraphRAG by Microsoft",
        "date": "2025-02-26T17:40:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": "Summarize the Microsoft GraphRAG paper ('From Local to Global').",
        "first_reply": (
            "Microsoft's GraphRAG paper proposes building a knowledge graph from text corpora using LLMs, clustering entities into hierarchical communities with Leiden, and generating community summaries to answer global sensemaking questions better than baseline vector RAG."
        ),
        "corrections": [
            (
                "Too brief — how did they actually evaluate 'global sensemaking' when there's no ground-truth QA dataset? What metrics did they use?",
                "They generated synthetic global questions over podcast transcripts and news corpora and used an LLM-as-a-judge pairwise comparison across four criteria: comprehensiveness, diversity, empowerment, and directness.",
            ),
            (
                "Wait, what's the indexing token cost? That's the elephant in the room for anyone thinking of using it.",
                "Indexing is expensive: entity/relationship extraction + multiple gleaning passes + hierarchical community summaries requires tens of thousands of LLM calls per million tokens, far higher upfront cost than dense embeddings.",
            ),
            (
                "And did vector RAG beat GraphRAG on any metric? Give me the honest tradeoff, not a PR summary.",
                "Yes — baseline vector RAG often scored higher on *directness* (concise, focused answers) and is vastly cheaper for localized factoid lookups; GraphRAG wins mainly on corpus-wide synthesis questions.",
            ),
        ],
    },
    {
        "id": "pap-04",
        "title": "Summarize paper on HyDE retrieval",
        "date": "2025-04-02T19:05:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": (
            "Summarize the HyDE paper (the authors, Precise Zero-Shot Dense Retrieval without Relevance Labels).\n\n"
            "Constraints:\n"
            "1. Under 250 words.\n"
            "2. Sections: Mechanism (3 bullets), Benchmark Results (specific datasets vs Contriever/BM25), Failure Modes.\n"
            "3. Skip introductory fluff about why search matters."
        ),
        "first_reply": (
            "**Mechanism**\n"
            "- Given a query, prompt an instruction-following LLM to hallucinate a plausible hypothetical answer document.\n"
            "- Encode that hypothetical document (or average embeddings of N samples) with an unsupervised dense encoder like Contriever.\n"
            "- Search the real corpus in document-to-document embedding space, letting the dense encoder filter out hallucinated specifics.\n\n"
            "**Benchmark Results**\n"
            "- Outperforms unsupervised Contriever substantially across TREC DL19/20 and low-resource BEIR tasks (Scifact, ArguAna, DBPedia, FiQA) and beats BM25 on several semantic tasks.\n"
            "- Approaches supervised fine-tuned retrievers (ANCE/DPR) without any labeled query-doc pairs.\n\n"
            "**Failure Modes**\n"
            "- Adds full LLM generation latency (hundreds of ms to seconds) before retrieval even starts.\n"
            "- Fails on niche/private domain jargon the LLM cannot plausibly hallucinate."
        ),
        "corrections": [
            (
                "One quick check: did averaging multiple hypothetical docs actually matter or is 1 enough in practice?",
                "In their ablations, averaging 8 samples improved nDCG slightly over 1 sample by smoothing variance, though 1–2 samples already capture most of the gain at much lower cost.",
            ),
        ],
    },
    {
        "id": "pap-05",
        "title": "Summarize paper on ColBERTv2 late interaction",
        "date": "2025-05-06T21:15:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": (
            "Act as a skeptical search-systems engineer. Summarize ColBERTv2 (the authors) using the exact structure below.\n\n"
            "Context: Evaluating whether late-interaction retrieval is worth the storage overhead vs single-vector embeddings + BM25 for a 500k-doc local index.\n\n"
            "Constraints:\n"
            "1. Max 260 words, no hype.\n"
            "2. Exact sections: Core Compression Trick, Empirical Gains (cite BEIR / LoTTE numbers), Operational Caveats, Build-or-Skip Verdict for my 500k-doc case.\n"
            "3. Match this conciseness: bullet points, 1-2 lines each, concrete numbers over adjectives."
        ),
        "first_reply": (
            "**Core Compression Trick**\n"
            "- Replaces raw 128-dim FP16 per-token vectors with centroid ID + 1-bit or 2-bit quantized residuals.\n"
            "- Cuts index footprint 6–10x vs ColBERTv1 while keeping MaxSim token-level matching.\n"
            "- Pairs with denoised cross-encoder distillation (in-batch + hard negatives).\n\n"
            "**Empirical Gains**\n"
            "- Beats single-vector dense baselines (DPR/ANCE) across out-of-domain BEIR and LoTTE benchmarks, especially on entity-heavy and long-tail queries.\n"
            "- Matches or beats BM25+cross-encoder rerankers at lower query latency once indexed.\n\n"
            "**Operational Caveats**\n"
            "- Even compressed, storage is still ~3–5x larger than a single-vector HNSW index.\n"
            "- Incremental inserts/updates are awkward because centroids are trained upfront via k-means.\n\n"
            "**Build-or-Skip Verdict (500k docs, local)**\n"
            "- **Skip for v1.** At 500k docs, BM25 + a small local single-vector embedder + optional cross-encoder rerank on top-30 gives ~95% of the quality with trivial incremental updates."
        ),
        "corrections": [],
    },
    {
        "id": "pap-06",
        "title": "Summarize paper on MemGPT / Letta OS-style memory",
        "date": "2025-12-11T16:30:00Z",
        "model": "claude-opus-4.5",
        "prompt": "Summarize the MemGPT paper.",
        "first_reply": (
            "MemGPT treats LLM context windows like operating-system virtual memory, paging information between an in-context working buffer and external recall/archival storage via tool calls so agents can handle unbounded conversations and large documents."
        ),
        "corrections": [
            (
                "Way too short — give me the exact memory tiers, the evaluation tasks they ran, and why this breaks in production with weaker models.",
                "Expanded with the 3 tiers (core working context, FIFO recall storage, vector archival storage), the multi-session chat & nested KV document-QA benchmarks, and the reliability caveat: smaller models frequently misuse paging tools or forget to write back.",
            ),
            (
                "Also compare it directly in 2 bullets to just storing structured facts in a graph DB queried before generation.",
                "Added contrast: MemGPT relies on the LLM deciding *when* to page (higher autonomy, more tool-call latency/drift), whereas deterministic graph pre-retrieval guarantees consistent relational context with zero extra agent loops.",
            ),
        ],
    },
    {
        "id": "pap-07",
        "title": "Summarize paper on HippoRAG neurobiologically inspired retrieval",
        "date": "2026-02-24T19:45:00Z",
        "model": "claude-opus-4.5",
        "prompt": (
            "Act as a skeptical IR researcher reviewing HippoRAG (the authors) for an engineering team building a local graph+vector search tool.\n\n"
            "Constraints:\n"
            "1. Max 260 words, dense bullets, zero hype.\n"
            "2. Exact sections: Pipeline (indexing vs query), Key Benchmark Numbers (MuSiQue / 2WikiMultiHopQA vs IRCoT & dense RAG), Two Practical Limitations, Takeaway for a local embedded graph DB.\n"
            "3. Specifically note whether Personalized PageRank (PPR) adds real multi-hop value over 2-hop Cypher."
        ),
        "first_reply": (
            "**Pipeline**\n"
            "- *Offline indexing*: LLM extracts OpenIE triples `(s, p, o)` into a schemaless KG; dense encoder links synonym nodes above a cosine threshold.\n"
            "- *Online query*: extract query entities, match to KG seed nodes via embeddings, run Personalized PageRank (PPR) over the KG to rank passages in one shot.\n\n"
            "**Key Benchmark Numbers**\n"
            "- Beats single-step dense RAG by up to +20% R@5 on multi-hop benchmarks (MuSiQue, 2WikiMultiHopQA).\n"
            "- Matches iterative multi-step IRCoT accuracy at ~10–30x lower online token cost and ~6–13x lower latency.\n\n"
            "**Two Practical Limitations**\n"
            "- Quality depends heavily on OpenIE triple extraction; noisy or over-generic entities leak PPR mass across unrelated passages.\n"
            "- Offline indexing still requires an LLM pass per chunk, making rapid re-indexing costly.\n\n"
            "**Takeaway for a Local Embedded Graph DB**\n"
            "- PPR shines on schemaless text graphs with messy bridges; when your domain already has typed edges (`ABOUT`, `EVOLVED_FROM`), explicit 1–3 hop Cypher + vector seeds is more predictable and easier to explain to users."
        ),
        "corrections": [],
    },
    {
        "id": "pap-08",
        "title": "Summarize paper on LLM-as-a-Judge position and verbosity bias",
        "date": "2026-10-08T18:10:00Z",
        "model": "claude-sonnet-5",
        "prompt": (
            "Act as an applied evals engineer. Summarize the main findings on LLM-as-a-Judge biases (the authors MT-Bench + follow-up bias audits).\n\n"
            "Constraints:\n"
            "1. Max 250 words, concise bullets.\n"
            "2. Sections: Top 3 Documented Biases (with quantitative magnitude), Mitigations That Actually Work, What to Do in a Small Personal Eval (<200 samples).\n"
            "3. No generic advice like 'use better prompts'."
        ),
        "first_reply": (
            "**Top 3 Documented Biases**\n"
            "- *Position bias*: pairwise judges favor the first (or second, model-dependent) response ~10–40% more often on near-ties.\n"
            "- *Verbosity bias*: longer, well-formatted answers gain ~10–15% higher win rates even when factually equivalent or slightly worse.\n"
            "- *Self-preference*: models rate outputs from their own family ~5–12% higher than human annotators do.\n\n"
            "**Mitigations That Actually Work**\n"
            "- Swap A/B order on every pairwise comparison; score inconsistent pairs as ties.\n"
            "- Prefer binary or 3-point rubric checks on atomic criteria (e.g., 'did it cite metric X?') over 1–10 holistic scores.\n"
            "- Calibrate against a human-labeled golden slice (30–50 items) and report Cohen's kappa.\n\n"
            "**Small Personal Eval (<200 samples)**\n"
            "- Skip pairwise LLM judges completely where deterministic checks work (turn count, regex, schema validity).\n"
            "- Where judgment is needed, grade 30 rows by hand first, turn disagreements into binary rubric checks, and run order-swapped checks with a different model family."
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 7. API ERROR & LOG TRIAGE (8 convs) — Planted signal: COMPOUND (BOTH)
#    First, user stops giving vague symptoms and starts pasting full logs +
#    constraints on claude-3.5-sonnet (3 -> 1 corrections: YOU GOT BETTER).
#    Later, with same structured log style, newer models (sonnet-4+) nail
#    hard multi-service traces in 0 corrections (MODEL GOT BETTER).
# ---------------------------------------------------------------------------
API_TRIAGE = [
    {
        "id": "log-01",
        "title": "Triage intermittent 502 errors in checkout API",
        "date": "2024-04-05T13:15:00Z",
        "model": "claude-3-opus",
        "prompt": "Our checkout API is throwing random 502 errors in production. What's causing it?",
        "first_reply": (
            "502 Bad Gateway usually means your upstream server crashed, timed out, or has a misconfigured nginx proxy_pass. "
            "Check your server CPU, memory, and nginx error logs."
        ),
        "corrections": [
            (
                "No, the upstream app isn't crashing — CPU is at 15% and the app logs don't even show the failing requests.",
                "If requests never reach the app logs, it could be an idle keep-alive timeout mismatch between your load balancer (ALB) and Node/Express.",
            ),
            (
                "Wait, we're on AWS ALB -> Node 20. Which side needs the higher keep-alive timeout?",
                "Node's `keepAliveTimeout` (default 5s) must be *lower* than ALB's idle timeout (default 60s) — wait, actually Node's needs to be higher so ALB closes first.",
            ),
            (
                "Hold on, you just contradicted yourself in one sentence! Also what about `headersTimeout` in Node?",
                "Sorry for the slip: set Node `server.keepAliveTimeout = 65000` (higher than ALB's 60s) AND `server.headersTimeout = 66000` (higher than `keepAliveTimeout`).",
            ),
            (
                "And how do I confirm from ALB access logs that this specific race is the cause?",
                "Look for `target_status_code = -` with `elb_status_code = 502` and `target_processing_time` near `0.001s` — that's the classic stale keep-alive reset signature.",
            ),
        ],
    },
    {
        "id": "log-02",
        "title": "Debug random 429 rate-limit errors in webhook worker",
        "date": "2024-08-08T10:25:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "My background sync worker keeps hitting 429 errors against a partner API even though we're below their 100 req/min limit. Why?",
        "first_reply": (
            "You're probably bursting too many requests at the start of each minute, or multiple workers are sharing one API key. Add exponential backoff and a rate limiter."
        ),
        "corrections": [
            (
                "No, we already have a single worker with an in-memory token bucket capped at 80/min, and it still gets 429s every hour on the hour.",
                "Check if the partner enforces a per-second burst limit (e.g., 5 req/sec) or a rolling window, and inspect their `Retry-After` and `X-RateLimit-*` headers.",
            ),
            (
                "The response headers say `X-RateLimit-Remaining: 94` and `X-RateLimit-Scope: tenant` — why would it 429 with 94 remaining?!",
                "That usually means a *secondary* limit (concurrent in-flight requests or write-endpoint quota) was tripped while the global bucket still had 94 left.",
            ),
            (
                "Wait, our cron triggers 12 parallel promises at `:00` each hour — give me a quick concurrency cap pattern in JS.",
                "Bound concurrency to 2–3 in-flight requests (e.g., `p-limit(3)`) and honor `Retry-After` with jitter before retrying.",
            ),
        ],
    },
    {
        "id": "log-03",
        "title": "Triage Postgres connection pool exhaustion logs",
        "date": "2024-11-21T16:12:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Triage this production incident from the log excerpt below.\n\n"
            "Context:\n"
            "- Node API (4 pods, `pg.Pool` max=20 each) -> RDS Postgres `db.t4g.medium` (`max_connections=100`).\n"
            "- Started right after deploying a CSV export endpoint.\n\n"
            "Logs:\n"
            "`09:14:02 ERROR pool timeout: waitingCount=34 totalCount=20 idleCount=0`\n"
            "`09:14:05 WARN pg_stat_activity: 42 connections in state 'idle in transaction' > 120s, query='SELECT * FROM invoices WHERE org_id=$1'`\n\n"
            "Constraints:\n"
            "1. Rank top 2 root causes backed strictly by the logs.\n"
            "2. Give one immediate mitigation command + one code fix."
        ),
        "first_reply": (
            "**Top 2 Root Causes**\n"
            "1. **Leaked transactions (`idle in transaction > 120s`)**: the new CSV export opens `BEGIN` / checks out a client from `pg.Pool` and fails to `COMMIT`/`ROLLBACK` or `client.release()` on an error or early stream close, starving all 20 pool slots.\n"
            "2. **Tight connection headroom**: 4 pods × 20 = 80 connections against `max_connections=100` leaves almost no margin during deploys (rolling surge hits 100+).\n\n"
            "**Immediate Mitigation**\n"
            "Set `ALTER DATABASE app SET idle_in_transaction_session_timeout = '30s';` and terminate stuck backends via `pg_terminate_backend`.\n\n"
            "**Code Fix**\n"
            "Don't hold a transaction open while streaming HTTP responses; wrap any `pool.connect()` in `try { ... } finally { client.release(); }` and kill the transaction on `res.on('close')`."
        ),
        "corrections": [
            (
                "One check: `ALTER DATABASE` only affects new connections — give the exact `pg_terminate_backend` query to clear the 42 currently stuck sessions safely.",
                "```sql\nSELECT pg_terminate_backend(pid)\nFROM pg_stat_activity\nWHERE state = 'idle in transaction'\n  AND now() - state_change > interval '60 seconds'\n  AND pid <> pg_backend_pid();\n```",
            ),
        ],
    },
    {
        "id": "log-04",
        "title": "Debug Redis OOM eviction errors in session store",
        "date": "2025-01-30T11:45:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": (
            "Triage this Redis error spike.\n\n"
            "Context:\n"
            "- Single Redis 7 instance (2 GB RAM) shared by user sessions (`sess:*`) and API response cache (`cache:*`).\n"
            "- Policy: `maxmemory-policy noeviction`.\n\n"
            "Logs:\n"
            "`OOM command not allowed when used memory > 'maxmemory'`\n"
            "`INFO memory: used_memory_human=2.00G, expired_keys=1204`\n"
            "`redis-cli --bigkeys: cache:report:* avg size 1.4MB, 940 keys, TTL=-1 (no expiry!)`\n\n"
            "Constraints:\n"
            "1. Root cause in 2 bullets.\n"
            "2. Safe step-by-step recovery without logging out active users."
        ),
        "first_reply": (
            "**Root Cause**\n"
            "- ~940 `cache:report:*` keys (~1.3 GB) were written with `TTL=-1` (missing `EX`), so memory filled to 2 GB.\n"
            "- Because `maxmemory-policy` is `noeviction`, Redis rejected all new writes including session logins.\n\n"
            "**Safe Recovery (without dropping `sess:*`)**\n"
            "1. Do **not** switch policy to `allkeys-lru` (that would evict active `sess:*` logins).\n"
            "2. Use `SCAN 0 MATCH cache:report:* COUNT 200` + `UNLINK` (non-blocking) to clear the leaked report cache keys.\n"
            "3. Fix the cache writer to always pass `EX 3600`, and split sessions and cache onto separate Redis instances long-term."
        ),
        "corrections": [
            (
                "Wait, if we keep one Redis for now, wouldn't `volatile-lru` protect `sess:*`? Or do `sess:*` keys have TTLs too?",
                "Good catch — `sess:*` keys DO have TTLs, so `volatile-lru` could still evict active sessions! Separating cache and sessions onto two instances (or two databases won't isolate maxmemory) is the only real guarantee.",
            ),
        ],
    },
    {
        "id": "log-05",
        "title": "Triage TLS handshake failures after certificate rotation",
        "date": "2025-04-21T08:50:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": (
            "Triage why Go and Python clients fail TLS after our cert renewal while Chrome works fine.\n\n"
            "Context:\n"
            "- Replaced cert on Nginx edge yesterday.\n"
            "- `openssl s_client -connect api.example.com:443` shows `Certificate chain: 0 s:CN=api.example.com i:CN=R10`, `Verify return code: 21 (unable to verify the first certificate)`.\n\n"
            "Constraints:\n"
            "1. Explain why Chrome passes while CLI/SDK clients fail.\n"
            "2. Exact fix + verification command."
        ),
        "first_reply": (
            "**Why Chrome works but Go/Python fail**\n"
            "- Nginx is serving only the leaf certificate (`cert.pem`) without the intermediate CA (`R10`), causing OpenSSL error 21.\n"
            "- Browsers use AIA chasing / cached intermediates to fill the gap automatically; Go/Python/curl validate strictly against the chain presented by the server.\n\n"
            "**Fix**\n"
            "Point `ssl_certificate` in Nginx to `fullchain.pem` (leaf first, intermediate second), then `nginx -t && nginx -s reload`.\n\n"
            "**Verify**\n"
            "`openssl s_client -connect api.example.com:443 -servername api.example.com </dev/null | grep -E 's:|i:|Verify return code'` — confirm 2 certs in chain and `Verify return code: 0 (ok)`."
        ),
        "corrections": [
            (
                "Wait, we also have an older IoT client on OpenSSL 1.1.1 — should we include the root CA in `fullchain.pem` too?",
                "No — omit the root CA (clients must trust roots locally; serving it wastes handshake bytes and doesn't help). Just leaf + intermediate is correct.",
            ),
        ],
    },
    {
        "id": "log-06",
        "title": "Debug distributed trace timeout across API gateway and billing worker",
        "date": "2025-09-04T15:20:00Z",
        "model": "claude-sonnet-4",
        "prompt": (
            "Triage this slow checkout trace.\n\n"
            "Context:\n"
            "- Gateway timeout: 15s. Checkout service calls Stripe (avg 600ms) then writes order + emits Kafka event.\n\n"
            "Trace spans (total 15,012ms -> 504):\n"
            "- `POST /checkout` 15012ms (status 504)\n"
            "  - `stripe.paymentIntents.create` 580ms (ok)\n"
            "  - `db.insert_order` 18ms (ok)\n"
            "  - `kafka.producer.send(acks=all)` 14410ms (timed out, 3 retries)\n"
            "- Duplicate charge reported by 2 customers who clicked retry.\n\n"
            "Constraints:\n"
            "1. Root cause of both the 504 and the double charge.\n"
            "2. Immediate fix + proper architectural fix."
        ),
        "first_reply": (
            "**Root Cause**\n"
            "1. **504 timeout**: Synchronous `kafka.producer.send(acks=all)` stalled for 14.4s (broker/ISR issue) inside the HTTP request path, pushing total latency past the 15s gateway cutoff *after* Stripe already captured funds and the order was committed.\n"
            "2. **Double charge**: The client saw 504 and retried `POST /checkout` without an idempotency key propagated to Stripe (`Idempotency-Key`), triggering a second `paymentIntents.create`.\n\n"
            "**Immediate Fix (today)**\n"
            "- Require a client-generated `Idempotency-Key` header on `POST /checkout`, persist it with a unique constraint on `orders`, and pass it straight to Stripe's `idempotencyKey` option.\n"
            "- Lower Kafka producer `delivery.timeout.ms` to 2s so a broker hiccup never burns the full HTTP budget.\n\n"
            "**Architectural Fix (this sprint)**\n"
            "- **Transactional Outbox**: write the order row and an `outbox_events` row in the same Postgres transaction, return 200 immediately, and publish to Kafka asynchronously from an outbox relay worker."
        ),
        "corrections": [],
    },
    {
        "id": "log-07",
        "title": "Triage memory leak in Python FastAPI PDF export worker",
        "date": "2026-03-28T14:05:00Z",
        "model": "claude-opus-4.5",
        "prompt": (
            "Triage this steady RSS climb in our FastAPI PDF worker (OOM-killed every ~6 hours at 2 GB).\n\n"
            "Logs & diagnostics:\n"
            "- `tracemalloc` top growth: `dict` objects in `report_renderer.py:42` (`@lru_cache(maxsize=None)` on `render_template(org_id, html_str)`)\n"
            "- Second signal: glibc RSS stays elevated even after `gc.collect()`, `malloc_trim(0)` drops RSS by 35%.\n\n"
            "Constraints:\n"
            "1. Diagnose both signals concisely.\n"
            "2. Concrete fixes + container safeguard."
        ),
        "first_reply": (
            "**Diagnosis**\n"
            "1. **Unbounded cache leak (primary)**: `@lru_cache(maxsize=None)` keyed on full `html_str` permanently pins every unique rendered HTML payload in memory forever — textbook leak.\n"
            "2. **glibc heap fragmentation (secondary)**: large transient PDF buffers cause glibc `malloc` arenas to retain freed pages instead of returning them to the OS until `malloc_trim(0)` runs.\n\n"
            "**Fixes**\n"
            "1. Change `@lru_cache` to cache only the parsed template by `(template_name, version)` with a small bound (`maxsize=64`), never the rendered per-request `html_str`.\n"
            "2. Set `MALLOC_ARENA_MAX=2` (or preload `jemalloc`) in the container env to curb arena bloat.\n"
            "3. Add `--max-requests 500 --max-requests-jitter 50` on Gunicorn/Uvicorn workers (or run PDF generation in a short-lived subprocess pool with `maxtasksperchild=50`) as a hard memory ceiling."
        ),
        "corrections": [],
    },
    {
        "id": "log-08",
        "title": "Debug intermittent DNS resolution spikes in Kubernetes",
        "date": "2026-11-19T12:15:00Z",
        "model": "claude-sonnet-5",
        "prompt": (
            "Triage intermittent 5-second latency spikes on outbound HTTPS calls from our EKS pods.\n\n"
            "Diagnostics:\n"
            "- Only happens on ~0.4% of requests; exact latency jump is `5002ms` or `10004ms`.\n"
            "- `/etc/resolv.conf` has `options ndots:5`.\n"
            "- `conntrack -S` on nodes shows non-zero `insert_failed` increments matching the spike timestamps.\n\n"
            "Constraints:\n"
            "1. Connect all 3 clues into one clear root cause.\n"
            "2. Ranked fixes (pod spec + cluster level) with zero downtime."
        ),
        "first_reply": (
            "**Root Cause**\n"
            "- `ndots:5` forces glibc to try 4 cluster search domains before resolving external FQDNs (multiplying UDP DNS packets by up to 5x, doubled again by parallel A+AAAA lookups).\n"
            "- Parallel UDP A/AAAA packets from the same source socket race inside Linux `conntrack` NAT table (`insert_failed`), dropping one DNS packet.\n"
            "- glibc's default DNS retransmit timeout is **5 seconds** — hence the signature `5002ms` (1 retry) and `10004ms` (2 retries) spikes.\n\n"
            "**Ranked Zero-Downtime Fixes**\n"
            "1. **Pod `dnsConfig` (fastest, per-deployment)**: set `ndots: 2` and `single-request-reopen` (or `use-vc` for TCP) to eliminate the A/AAAA source-port race and cut search-path lookups.\n"
            "2. **Trailing dot on hot external hosts** (e.g., `api.stripe.com.`) if you can't change `ndots` globally.\n"
            "3. **Cluster level**: deploy `NodeLocal DNSCache` (local TCP to CoreDNS, bypasses node conntrack for UDP DNS entirely)."
        ),
        "corrections": [],
    },
]

# ---------------------------------------------------------------------------
# 8. TRIP PLANNING (8 convs) — Planted signal: NO IMPROVEMENT / NOISE
#    Iterative preference discovery: user changes constraints mid-chat even on
#    claude-opus-4.5 and claude-sonnet-5. Corrections stay noisy (2-3) across eras.
# ---------------------------------------------------------------------------
TRIP_PLANNING = [
    {
        "id": "trp-01",
        "title": "Plan 4-day Kyoto family itinerary",
        "date": "2024-05-03T20:10:00Z",
        "model": "claude-3-opus",
        "prompt": "Plan a 4-day Kyoto itinerary for two adults and a 5-year-old in late October.",
        "first_reply": (
            "Day 1: Fushimi Inari full summit hike + Kiyomizu-dera + Gion evening.\n"
            "Day 2: Arashiyama Bamboo Grove + Monkey Park + Tenryu-ji.\n"
            "Day 3: Kinkaku-ji + Ryoan-ji + Nishiki Market.\n"
            "Day 4: Nara day trip."
        ),
        "corrections": [
            (
                "No, that's way too packed for a 5-year-old — we definitely aren't doing the full Fushimi Inari summit AND Kiyomizu-dera in one day.",
                "Trimmed Day 1 to just the lower torii gates at Fushimi Inari (45 min) + afternoon break + quiet walk along the Kamo River.",
            ),
            (
                "Actually we'll have a compact stroller too, and the Monkey Park is a steep 20-minute uphill climb. Swap that for something flatter in Arashiyama.",
                "Replaced Monkey Park with the Sagano Scenic Railway and riverside boat ride, both stroller-friendly and easy for a 5-year-old.",
            ),
        ],
    },
    {
        "id": "trp-02",
        "title": "Plan 3-day Oregon coast weekend trip",
        "date": "2024-09-05T19:30:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Plan a 3-day weekend road trip from Portland down the Oregon coast for a family of three.",
        "first_reply": (
            "Day 1: Drive to Astoria, visit Maritime Museum, stay in Cannon Beach.\n"
            "Day 2: Drive all the way to Bandon, stopping at Tillamook and Newport.\n"
            "Day 3: Drive back to Portland via I-5."
        ),
        "corrections": [
            (
                "No, driving Cannon Beach to Bandon in one day with a kid is nearly 5 hours without stops — way too much time in the car.",
                "Shortened the loop to Cannon Beach + Manzanita + Tillamook Creamery + Pacific City, keeping each driving leg under 90 minutes.",
            ),
            (
                "Wait, we want to stay in ONE hotel for both nights instead of packing up every morning.",
                "Based both nights in Manzanita/Cannon Beach with easy 25–45 minute day hops to Ecola State Park, Oswald West, and Tillamook.",
            ),
            (
                "Also give us 2 rainy-day backup activities in case the coast fogs in.",
                "Added the Tillamook Air Museum and Seaside Aquarium + coffee shop stops as rainy-weather backups.",
            ),
        ],
    },
    {
        "id": "trp-03",
        "title": "Plan 5-day Lisbon and Sintra family trip",
        "date": "2025-01-24T21:00:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Put together a relaxed 5-day Lisbon itinerary for April, including a day trip to Sintra.",
        "first_reply": (
            "Day 1: Alfama walking tour & Sao Jorge Castle.\n"
            "Day 2: Belem Tower, Jeronimos Monastery, Pastéis de Belém.\n"
            "Day 3: Sintra (Pena Palace, Quinta da Regaleira, Moorish Castle).\n"
            "Day 4: LX Factory + Oceanarium.\n"
            "Day 5: Cascais beach day."
        ),
        "corrections": [
            (
                "Wait, three palaces in Sintra in one day is exhausting — pick the best two and tell us the least stressful way to get up the hill.",
                "Trimmed Sintra to Quinta da Regaleira (morning) + Pena Palace gardens/exterior (or Monserrate) and recommended taking the train to Sintra + tuk-tuk/Bolt up early at 8:30am.",
            ),
            (
                "Hold on, we're arriving at 7am off an overnight flight on Day 1, so Alfama hills and a castle right away will wreck us.",
                "Moved the Oceanarium / flat Parque das Nacoes stroll to Day 1 afternoon for jet-lag recovery, and shifted Alfama to Day 4.",
            ),
        ],
    },
    {
        "id": "trp-04",
        "title": "Plan 4-day Vancouver and Whistler summer trip",
        "date": "2025-04-17T20:15:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": "Plan a 4-day summer trip splitting time between Vancouver and Whistler.",
        "first_reply": (
            "Day 1: Stanley Park + Granville Island.\n"
            "Day 2: Capilano Suspension Bridge + drive to Whistler.\n"
            "Day 3: Peak 2 Peak Gondola + Lost Lake.\n"
            "Day 4: Drive back to Vancouver for evening flight."
        ),
        "corrections": [
            (
                "No, my partner hates heights so Capilano Suspension Bridge and Peak 2 Peak Gondola are both hard nos!",
                "Swapped Capilano for Lynn Canyon / VanDusen Botanical Garden, and in Whistler focused on Valley Trail cycling, Lost Lake swimming, and Squamish Lil'wat Cultural Centre.",
            ),
            (
                "Wait, our flight leaves at 1:30pm on Day 4, so driving back from Whistler that morning feels risky with Sea-to-Sky traffic.",
                "Flipped the order: drive straight to Whistler on Day 1–2, then spend Day 3–4 in Vancouver near the SkyTrain so Day 4 airport transfer is stress-free.",
            ),
            (
                "Also recommend one good casual dinner spot near Granville Island that doesn't require reservations weeks ahead.",
                "Suggested grabbing seafood/tacos at Granville Island Public Market or walking over to Kitsilano for casual ramen/wood-fired pizza.",
            ),
        ],
    },
    {
        "id": "trp-05",
        "title": "Plan 3-day San Diego zoo and beach trip",
        "date": "2025-08-29T18:45:00Z",
        "model": "claude-sonnet-4",
        "prompt": "Plan a 3-day San Diego family trip focused on the Zoo, La Jolla, and good Mexican food.",
        "first_reply": (
            "Day 1: San Diego Zoo (full day) + Balboa Park museums.\n"
            "Day 2: La Jolla Cove snorkeling + Birch Aquarium + Torrey Pines hike.\n"
            "Day 3: Coronado Island + Old Town."
        ),
        "corrections": [
            (
                "No, the Zoo alone wipes everyone out — nobody is doing Balboa Park museums afterward. And our kid is too young for snorkeling at La Jolla Cove.",
                "Made Day 1 Zoo morning + pool/early taco dinner, and changed Day 2 to tide-pooling at La Jolla Shores + watching sea lions from the cliff walk + Birch Aquarium.",
            ),
            (
                "Actually skip Old Town on Day 3 — we'd rather stay near the coast and eat at a real taco shop instead of touristy Old Town.",
                "Replaced Old Town with Coronado Beach morning + The Taco Stand in La Jolla or Tacos El Gordo.",
            ),
        ],
    },
    {
        "id": "trp-06",
        "title": "Plan 5-day London museum and theater trip",
        "date": "2026-01-11T19:20:00Z",
        "model": "claude-opus-4.5",
        "prompt": "Plan a 5-day London itinerary for late March with museums, one West End show, and a day trip.",
        "first_reply": (
            "Day 1: British Museum + Covent Garden.\n"
            "Day 2: Natural History Museum + V&A + Hyde Park.\n"
            "Day 3: Tower of London + Borough Market + Tate Modern.\n"
            "Day 4: Bath day trip.\n"
            "Day 5: Hampton Court Palace."
        ),
        "corrections": [
            (
                "Wait, doing BOTH Bath and Hampton Court means two day trips in 5 days — drop Hampton Court and give us a slower neighborhood day instead.",
                "Replaced Day 5 with a slow morning in Hampstead Heath + Regent's Canal walk from Little Venice to Camden.",
            ),
            (
                "No, Borough Market is insanely crowded on Saturdays (which is our Day 3) and my spouse hates packed shoulder-to-shoulder crowds.",
                "Moved Borough Market to Thursday (Day 1) morning right at 10am opening, and swapped Saturday to Greenwich Park + Cutty Sark.",
            ),
            (
                "And we need the West End show to be a matinee, not an 8pm evening show.",
                "Slotted a Wednesday/Thursday 2:30pm matinee (Matilda or The Lion King) with a light early dinner in Soho afterward.",
            ),
        ],
    },
    {
        "id": "trp-07",
        "title": "Plan 4-day Banff national park itinerary",
        "date": "2026-06-15T20:40:00Z",
        "model": "claude-sonnet-5",
        "prompt": "Plan a 4-day Banff & Lake Louise itinerary in early September without hardcore backcountry hikes.",
        "first_reply": (
            "Day 1: Banff town + Sulphur Mountain Gondola + Bow Falls.\n"
            "Day 2: Moraine Lake sunrise + Lake Louise shoreline + Plain of Six Glaciers.\n"
            "Day 3: Icefields Parkway to Peyto Lake & Athabasca Glacier.\n"
            "Day 4: Johnston Canyon + Canmore."
        ),
        "corrections": [
            (
                "Wait, we definitely aren't waking up at 4am for a Moraine Lake sunrise shuttle, and Plain of Six Glaciers is 14km — too long for us.",
                "Swapped to a relaxed mid-morning Parks Canada shuttle slot for Moraine Lake + Lake Louise, and replaced the 14km hike with the shorter 3km Lake Agnes / Fairview lookout option.",
            ),
            (
                "Also we're vegetarian — swap out steakhouse suggestions and give us 2 good spots in Canmore/Banff.",
                "Recommended Nourish Bistro in Banff and Communitea Cafe in Canmore, plus packing picnic lunches for the Icefields Parkway stretch.",
            ),
        ],
    },
    {
        "id": "trp-08",
        "title": "Plan 3-day Chicago architecture and food weekend",
        "date": "2026-10-29T18:55:00Z",
        "model": "claude-sonnet-5",
        "prompt": "Plan a 3-day November weekend in Chicago with architecture, museums, and great food.",
        "first_reply": (
            "Day 1: Architecture River Cruise + Millennium Park + Art Institute.\n"
            "Day 2: Field Museum + Shedd Aquarium + Navy Pier.\n"
            "Day 3: Lincoln Park Zoo + Wicker Park brunch."
        ),
        "corrections": [
            (
                "No, November on an open-air river boat sounds freezing — is there an indoor architecture tour instead? And skip Navy Pier completely.",
                "Replaced the boat with the Chicago Architecture Center's indoor gallery + walking tour of Loop historic lobbies (Rookery, Monadnock, Cultural Center), and cut Navy Pier.",
            ),
            (
                "Wait, doing Field Museum AND Shedd Aquarium on the same day is museum overload. Pick one and pair with a neighborhood coffee/bookstore afternoon.",
                "Kept Field Museum for the morning, then shifted afternoon to Pilsen murals + coffee + bookstore browsing.",
            ),
            (
                "Actually we don't care about deep-dish pizza at all — swap dinner suggestions to tavern-style pizza and West Loop spots.",
                "Swapped deep dish for Vito & Nick's / Pat's tavern-style thin crust and added West Loop casual options along Randolph St.",
            ),
        ],
    },
]

# ---------------------------------------------------------------------------
# 9. KIDS MATH WORKSHEET (8 convs) — Planted signal: NO IMPROVEMENT / NOISE
#    Curriculum tweaks, arithmetic quirks, and printable formatting edits keep
#    corrections hovering around 2-3 across every single model era.
# ---------------------------------------------------------------------------
KIDS_MATH = [
    {
        "id": "mth-01",
        "title": "3rd grade multiplication word problems worksheet",
        "date": "2024-04-24T19:15:00Z",
        "model": "claude-3-opus",
        "prompt": "Create a printable worksheet with 8 3rd-grade multiplication word problems and an answer key.",
        "first_reply": (
            "1. the account team has 4 boxes with 6 apples each. How many apples?\n"
            "2. A train has 7 cars with 12 passengers each...\n"
            "[... 8 problems with answers printed directly below each question ...]"
        ),
        "corrections": [
            (
                "No, don't print the answers right under each question — my kid will peek! Put the answer key at the very bottom separated by a page break.",
                "Moved all 8 answers into a separate `Answer Key` section at the bottom.",
            ),
            (
                "Also 7 × 12 and 9 × 14 are too hard — stick strictly to single-digit times tables (2 through 9) and include a soccer or baking theme.",
                "Rewrote all 8 problems to use factors 2–9 with soccer gear and bakery scenarios.",
            ),
        ],
    },
    {
        "id": "mth-02",
        "title": "3rd grade telling time and elapsed time worksheet",
        "date": "2024-10-06T18:30:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Make a 10-question 3rd-grade elapsed time worksheet (no clock images needed, word problems only).",
        "first_reply": (
            "1. Soccer practice starts at 3:15 PM and lasts 45 minutes. When does it end?\n"
            "2. A movie starts at 6:40 PM and lasts 2 hours 35 minutes...\n"
            "[... 10 problems + answer key ...]"
        ),
        "corrections": [
            (
                "Wait, problem #4 says 'starts at 11:20 AM and lasts 1 hour 50 minutes' and your answer key says `12:10 PM` — that's wrong, it's `1:10 PM`!",
                "Good catch — fixed #4 in the answer key to `1:10 PM` and double-checked every remaining calculation.",
            ),
            (
                "Make the first 5 problems easy (within the same hour or exact 30-min jumps) and only the last 5 cross an hour boundary.",
                "Reordered and adjusted #1–#5 to stay within 15/30-minute increments and #6–#10 to cross hour boundaries.",
            ),
        ],
    },
    {
        "id": "mth-03",
        "title": "4th grade equivalent fractions worksheet",
        "date": "2025-02-10T19:05:00Z",
        "model": "claude-3.5-sonnet",
        "prompt": "Generate a 10-problem 4th-grade fractions worksheet covering equivalent fractions and adding like denominators.",
        "first_reply": (
            "Part A: Find an equivalent fraction (1/2 = ?/8, 2/3 = ?/9, ...)\n"
            "Part B: Add fractions (3/8 + 2/8, 5/6 + 4/6, ...)\n"
            "Answer key at bottom."
        ),
        "corrections": [
            (
                "No, `5/6 + 4/6 = 9/6` turns into a mixed number and they haven't learned simplifying improper fractions yet — keep all sums <= 1.",
                "Replaced every Part B sum so numerators stay at or below the denominator.",
            ),
            (
                "Add 2 short word problems at the end (pizza or ribbon cutting) so it isn't all bare drills.",
                "Added problems #9 and #10 as pizza-slice and craft-ribbon fraction word problems.",
            ),
            (
                "Leave blank `_______` lines and a Name/Date header at the top so I can hit print straight away.",
                "Added `Name: ____________  Date: ________` header and spacious blank lines under each problem.",
            ),
        ],
    },
    {
        "id": "mth-04",
        "title": "4th grade area and perimeter worksheet",
        "date": "2025-05-01T17:50:00Z",
        "model": "claude-3.7-sonnet",
        "prompt": "Write an 8-problem 4th-grade area and perimeter worksheet with ASCII rectangle diagrams and an answer key at the bottom.",
        "first_reply": (
            "Name: __________ Date: ______\n"
            "1. Find area and perimeter of a 7 cm × 4 cm rectangle...\n"
            "7. Find the missing side if area is 48 and width is 6...\n"
            "8. L-shaped garden..."
        ),
        "corrections": [
            (
                "Wait, the ASCII diagram for the L-shaped garden in #8 doesn't line up and is missing one side length so it's ambiguous.",
                "Redrew #8 with clear labeled dimensions on every outer edge and verified top+bottom and left+right totals match.",
            ),
            (
                "Use feet and inches instead of cm — her school uses US customary units.",
                "Converted all 8 problems and the answer key to feet and inches (including `sq ft` labels).",
            ),
        ],
    },
    {
        "id": "mth-05",
        "title": "4th grade multi-step money word problems worksheet",
        "date": "2025-09-14T18:40:00Z",
        "model": "claude-sonnet-4",
        "prompt": "Create an 8-problem 4th-grade money word-problem worksheet (making change and buying multiple items), answer key at bottom.",
        "first_reply": (
            "1. Maya buys 3 notebooks at $2.75 each and pays with a $10 bill. How much change?\n"
            "2. A comic book costs $4.50 and stickers cost $1.25...\n"
            "[... 8 problems + answer key ...]"
        ),
        "corrections": [
            (
                "Too many decimals right away — her teacher starts with whole-dollar prices first, then `.50` and `.25` only. Rewrite #1–#4 to whole dollars.",
                "Adjusted #1–#4 to clean whole-dollar amounts and kept #5–#8 to `.25`/`.50` increments.",
            ),
            (
                "Wait, problem #7 has a 10% sales tax — 4th graders don't do percentage sales tax yet! Swap that for a '$2 off coupon'.",
                "Replaced the 10% tax in #7 with a flat $2 coupon and updated the answer key.",
            ),
        ],
    },
    {
        "id": "mth-06",
        "title": "5th grade decimals rounding and addition worksheet",
        "date": "2026-02-14T19:10:00Z",
        "model": "claude-opus-4.5",
        "prompt": "Make a printable 10-question 5th-grade decimals worksheet: rounding to nearest tenth and adding/subtracting decimals, answer key at bottom.",
        "first_reply": (
            "Part 1: Round to nearest tenth (3.46, 7.82, 12.05, ...)\n"
            "Part 2: Add/subtract (4.5 + 2.38, 9.1 - 3.64, ...)\n"
            "Part 3: Two word problems."
        ),
        "corrections": [
            (
                "Hold on, `9.1 - 3.64` is great, but #6 is `2.4 - 5.15` which gives a negative number! Keep every subtraction result positive.",
                "Fixed #6 to `5.15 - 2.4 = 2.75` and audited every subtraction problem to ensure positive answers.",
            ),
            (
                "Add a one-line 'Remember: line up the decimal points and pad trailing zeros' hint box at the top of Part 2.",
                "Added the reminder box right above Part 2.",
            ),
            (
                "Swap the two word problems to running-race split times — she's into track right now.",
                "Rewrote #9 and #10 around 100m dash and relay lap split times.",
            ),
        ],
    },
    {
        "id": "mth-07",
        "title": "5th grade order of operations (PEMDAS) worksheet",
        "date": "2026-07-28T17:25:00Z",
        "model": "claude-sonnet-5",
        "prompt": "Create a 10-problem 5th-grade order of operations worksheet (parentheses, +, -, ×, ÷; no exponents yet), answer key at bottom.",
        "first_reply": (
            "1. (6 + 4) × 3\n"
            "2. 24 ÷ (8 - 2) + 5\n"
            "...\n"
            "9. 30 - 18 ÷ 4 + 2\n"
            "10. 5 × (12 - 3 × 2)"
        ),
        "corrections": [
            (
                "No, #9 has `18 ÷ 4 = 4.5` — keep every division step an exact whole number!",
                "Changed #9 to `30 - 20 ÷ 4 + 2 = 27` and verified every intermediate division yields an integer.",
            ),
            (
                "Make #8–#10 include a 'Spot the mistake' problem where a fictional kid solved it left-to-right wrongly.",
                "Turned #10 into a 'Spot the Mistake' challenge showing `4 + 3 × 5 = 35` and asking her to explain the error and fix it.",
            ),
        ],
    },
    {
        "id": "mth-08",
        "title": "5th grade volume of rectangular prisms worksheet",
        "date": "2026-11-22T18:50:00Z",
        "model": "claude-sonnet-5",
        "prompt": "Write an 8-problem 5th-grade volume of rectangular prisms worksheet with 2 composite-shape bonus problems and an answer key at bottom.",
        "first_reply": (
            "Name: __________ Date: ______\n"
            "1. Box 5 in × 3 in × 4 in...\n"
            "7. Two stacked planter boxes...\n"
            "8. Fish tank filled halfway..."
        ),
        "corrections": [
            (
                "Wait, problem #6 uses `12 × 15 × 14 = 2520` — a bit tedious for mental/scratch arithmetic. Keep dimensions under 10 for the first 6 problems.",
                "Scaled #1–#6 dimensions to 2–9 so the focus stays on the volume concept rather than multi-digit multiplication.",
            ),
            (
                "Also add a 'Show your formula: V = l × w × h' prompt line under #1–#3 so she writes out her steps.",
                "Added `Formula: ____________   Work: ____________   Answer: ______ cubic units` under #1–#3.",
            ),
        ],
    },
]

ALL_SPECS = (
    SQL_DEBUGGING
    + REGEX_CONSTRUCTION
    + REACT_REFACTOR
    + PRODUCT_SPEC
    + EMAIL_VENDOR
    + SUMMARIZE_PAPER
    + API_TRIAGE
    + TRIP_PLANNING
    + KIDS_MATH
)


# A controlled synthetic repeat makes one model-change comparison interpretable:
# identical SQL request, later model gives the earlier conversation's corrected answer.
SQL_DEBUGGING[1]['date'] = '2024-07-22T09:40:00Z'
SQL_DEBUGGING[1]['model'] = 'claude-3.5-sonnet'
for repeat in (SQL_DEBUGGING[1], SQL_DEBUGGING[-1]):
    repeat['prompt'] = SQL_DEBUGGING[0]['prompt']
    repeat['title'] = SQL_DEBUGGING[0]['title']
    repeat['first_reply'] = SQL_DEBUGGING[0]['corrections'][-1][1]
    repeat['corrections'] = []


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

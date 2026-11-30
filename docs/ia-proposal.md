# Information Architecture Proposal — Prompt Archaeology

This document reviews the live `demo/store` web application across all routes (`/`, `/wiki`, `/ontology`, `/lineage`, `/conversation/<id>`, and embedded home sections `#your-profile` and `#personal-bench`) and proposes a focused information-architecture restructure designed around a **2-minute Devpost judge walkthrough**:

> **Land** → understand *"Know your chats, know yourself"* → **see the why-graph** → **leave convinced**.

---

## Diagnosis of the Current IA

Walking the live site at 1440×900 reveals six concrete structural problems:

1. **Top navigation mixes real pages and mid-page hash anchors.**
   `Fieldbook` (`/`), `Wiki` (`/wiki`), `Ontology` (`/ontology`), and `Lineage` (`/lineage`) are real pages, while `Profile` (`/#your-profile`) and `Bench` (`/#personal-bench`) are scroll anchors inside `/`. Clicking `Profile` or `Bench` leaves `Fieldbook` underlined as `aria-current="page"`, drops the user mid-scroll next to an unrelated `Task index` sidebar, and breaks the mental model of top-level navigation.
2. **Home (`/`) is a 4,592 px vertical kitchen sink that breaks the sidebar contract.**
   Home stacks seven distinct tools: Hero + Start here, Archive Search, Wiki invitation banner, full Profile charts (~1,000 px), full Personal Bench (~600 px), Selected Task comparison (`01 / RETRIED_AS`, `02 / REVISITED_AS`), Relationship Graph, and Cypher Queries. Because Profile and Bench occupy the upper ~2,200 px, clicking any task in the left `Task index` sidebar reloads `/` with **zero visible change above the fold**. Worse, a judge landing on `/` first sees activity charts that resemble a generic stats wrapper rather than the Relate why-graph.
3. **Bench is trapped as a home section.**
   Personal Bench is a distinct downstream workflow (turning difficult local sessions into runnable benchmark tasks) with its own top-nav label, yet it shares `/` with the unrelated `Task index` sidebar instead of having its own page.
4. **Profile and Wiki overlap awkwardly — leaving `/wiki` nearly empty on arrival.**
   In the Relate graph, the Profile chart snapshot is already compiled onto `WikiPage {slug: "profile"}`. Rendering the charts on `/` while leaving `/wiki?page=profile` with a single compiled line (`H2 2026: 10 dated conversations [10]`) creates two competing places called "Profile": one chart-heavy on Home, and one sparse default landing page in Wiki. Meanwhile, the richest Wiki content (`Habits` conflicts/history and `Synthetic implementation observations`) sits one click deeper, and `Topics overview` (`page=topics`) is sorted at the bottom of the Topics list instead of the top.
5. **Ontology and Lineage sit side by side without distinguishing "structure" from "provenance".**
   Both are graph views with technical names. On `/ontology`, the eyebrow currently reads `FOLLOW THE EVIDENCE` (which sounds like Lineage). Meanwhile, `Lineage` (the 4-column why-graph) is completely absent from Home's `Start here` bar, and neither Ontology's Fact inspector nor Lineage's detail panel links directly across to the other views (Wiki fact / Bench / Lineage).
6. **Entry points and back-links lose context.**
   Home's `Start here` bar starts with `Ontology map` (pulling visitors off `/` before they see the 19→1 retry proof) and omits `Wiki`, `Lineage`, and `Bench`. Conversation pages (`/conversation/<cid>`) always display `← Search archive` even when opened from a Bench `DERIVED_FROM` link or a Wiki citation.

---

## Current Sitemap

```text
Top Nav: [Fieldbook] [Profile*] [Bench*] [Wiki] [Ontology] [Lineage]
         (* = hash anchors inside /, not standalone pages)

/                                  Fieldbook (4,592 px mega-page + Task index sidebar)
├── Hero + Start here              (Ontology map · Fresh retry · Later revisit · Hybrid search)
├── Archive search                 (POST /api/search)
├── Wiki invitation strip          (→ /wiki)
├── #your-profile                  (Full visual profile charts + Investigate ↗ → #relationship-graph)
├── #personal-bench                (3 Bench cards + export commands + Git checkpoint guide)
├── 01 / RETRIED_AS                (Selected task retry comparison — 2,200 px below top)
├── 02 / REVISITED_AS              (Selected task cross-era comparison)
├── #relationship-graph            (Task / topic / community Relate SVG graph)
└── Ask the graph                  (5 read-only Cypher queries)

/wiki                              Self-Wiki (defaults to ?page=profile — 1 text row)
├── Pages: Profile, Habits, Tools & models, Projects, Synthetic implementation observations
└── Topics: 9 topic pages, then Overview (at bottom)

/ontology                          Zoomable taxonomy map (Domains → Sub-domains → Types → Entities)
├── /ontology/graph                Entity-centered evidence graph
├── /ontology/wiki                 Dataset-scoped wiki view (?dataset=demo)
└── /ontology/conversation/<id>    Dataset-scoped conversation evidence reader

/lineage                           4-stage provenance graph (Source → Observation → Fact → Bench)
/conversation/<id>                 Retained prompt reader (always links "← Search archive")
```

---

## Proposed Sitemap

```text
Top Nav: [Fieldbook] [Wiki] [Ontology] [Lineage] [Bench]
         (5 real pages, ordered left-to-right from chats → self-knowledge → structure → provenance → action)

/                                  Fieldbook (focused task workspace + 2-minute launchpad; ~2,400 px)
├── Sidebar: Task index            (Controls the main content immediately visible beside it)
├── Hero + Start here              (1. Fresh retry · 2. Self-wiki & profile · 3. Why-graph (Lineage) · 4. Ontology map · 5. Personal bench)
├── Compact archive search         (Single-row hybrid search + one-click sample query)
├── 01 / RETRIED_AS                (Immediately visible at the fold; updates visibly on sidebar click)
├── 02 / REVISITED_AS              (Cross-era comparison for selected task)
├── #relationship-graph            (Supports ?topic=<id> deep links from Wiki Profile Investigate ↗)
└── Ask the graph                  (5 read-only Cypher queries)

/wiki                              Self-Wiki & Profile (unified personal knowledge base)
├── Sidebar: Pages (with fact counts), Topics (Overview first, then A–Z topics)
├── ?page=profile (default)        Visual Profile charts + compiled Profile facts + Investigate ↗ (→ /?topic=<id>#relationship-graph)
├── ?page=habits                   Compiled habits, supersession history, side-by-side conflicts + Trace this fact →
├── ?page=tools-models, projects, checkout-lineage, topics, topic-*
└── /profile                       302 redirect → /wiki?page=profile

/ontology                          Archive Structure (What is in my chats?)
├── Eyebrow: "Archive structure / Ontology" + sidebar cross-link to Lineage
├── 4-level zoomable map           (Domains → Sub-domains → Types → Entities)
├── Entity inspector               (Adds "Trace in lineage ↗" on Fact entities)
└── /ontology/graph, /ontology/wiki, /ontology/conversation/<id> (preserved)

/lineage                           Evidence Provenance / Why-Graph (Where does a fact come from?)
├── Eyebrow: "Evidence provenance / Why-graph" + cross-link to Ontology
├── 4-column interactive graph     (Source conversation → Observation → Wiki fact → Bench task)
└── Detail panel                   (Actionable deep links: Source conversation, Wiki fact, Personal bench)

/bench                             Personal Bench (dedicated full-width page)
├── Eyebrow: "From your own work / Personal bench" + candidate status summary
├── Candidate cards grid           (Status, difficulty, baseline model, DERIVED_FROM → conversation, Trace in lineage →, Export command)
└── Git checkpoint reproducibility guide

/conversation/<id>                 Retained prompt reader (context-aware back link: Fieldbook / Search / Wiki / Bench)
```

---

## Summary of Changes

| Area | Change | Reason |
| --- | --- | --- |
| **Top navigation** | Reduce from 6 mixed items (`Fieldbook`, `Profile`, `Bench`, `Wiki`, `Ontology`, `Lineage`) to 5 real pages in narrative order: **`Fieldbook` → `Wiki` → `Ontology` → `Lineage` → `Bench`**. | Eliminates fake hash links that broke `aria-current="page"`, removes Profile/Wiki duplication, and mirrors the product pipeline from raw chats to self-knowledge, structure, provenance, and benchmarks. |
| **Home (`/`)** | Move full Profile charts to `/wiki?page=profile` and Personal Bench to `/bench`; tighten Archive Search into a compact single-row bar; place **`01 / RETRIED_AS`** right below the hero/search. | Cuts `/` roughly in half (~4,592 px → ~2,500 px), brings the signature 19→1 retry proof above/at the fold, and restores a 1:1 contract with the left `Task index` sidebar so clicking any task immediately updates what is on screen. |
| **Start here** | Reorder and complete the guided strip on `/` as a clear 5-step path: **Fresh retry · 19 → 1 turn**, **Self-wiki & profile**, **Why-graph (Lineage)**, **Ontology map**, **Personal bench** (plus one-click sample search inside the search strip). | Previously omitted Wiki, Lineage (the why-graph), and Bench, and sent judges off Home before seeing the core retry finding. |
| **Bench (`/bench`)** | Promote Personal Bench from `/#personal-bench` to its own dedicated page `/bench` (no unrelated `Task index` sidebar), adding a summary count (`runnable` / `review-only`) and a `Trace in lineage →` link on candidates. Keep `/#personal-bench` redirecting smoothly in JS. | Bench is an independent workflow ("turn hard sessions into reproducible evals") that deserves dedicated space and a truthful active nav state. |
| **Profile + Wiki unification** | Render the visual Profile snapshot (`profile.html`) at the top of `/wiki?page=profile` directly above compiled profile facts; add `/profile` → `302 /wiki?page=profile`; handle `/#your-profile` smoothly; turn Profile's `Investigate ↗` actions into real `/?topic=<id>#relationship-graph` links. | Resolves the Profile-vs-Wiki overlap (the profile payload is already stored on `WikiPage {slug:"profile"}`), turns the sparse 1-line `/wiki` landing view into a rich overview, and makes topic-graph links bookmarkable. |
| **Wiki sidebar & details** | Move `Topics overview` (`page=topics`) to the top of the `Topics` group; show subtle fact counts beside each page; preserve acronym casing (`API`, `SQL`, `CSV`) instead of Jinja `|title` mangling; align `Trace this fact →` inline beside citations. | Prevents `Overview` from being buried at the bottom, signals empty pages (`Projects: 0`) vs rich pages (`Habits`) before clicking, and tightens scannability. |
| **Ontology vs Lineage** | Reframe `/ontology` eyebrow to `Archive structure / Ontology` and `/lineage` eyebrow to `Evidence provenance / Why-graph`; add mutual cross-links; add `Trace in lineage ↗` to Ontology's Fact inspector; add `Open in self-wiki →` and `Open personal bench →` links to Lineage's detail panel; fix `<select>` text clipping in `lineage.css`. | Clearly separates "what is in my archive" (Ontology) from "where a fact comes from" (Lineage) and closes the loop between Wiki, Ontology, Lineage, and Bench. |
| **Conversation reader** | Make the back-link context-aware (`← Personal bench`, `← Self-wiki`, `← Search archive`, or `← Fieldbook`) using optional `?from=` / existing `matched` / `snapshot` state. | Prevents disorienting `← Search archive` links when opening a `DERIVED_FROM` session from Bench or a saved citation from Wiki. |

---

## The 2-Minute Devpost Judge Path

| Time | Page | What the judge sees and does | Takeaway |
| --- | --- | --- | --- |
| **0:00–0:25** | **`/` (Fieldbook)** | Lands on *"Know your chats, know yourself — Your AI chat history, as a graph you can query."* Immediately sees the numbered **Start here** path, compact local hybrid search, and — right at the fold — **`01 / RETRIED_AS` (`diagnose checkout api errors`)**: a 19-turn / 6-correction chat retried 25 min later in 1 turn / 0 corrections (`-18 user turns`, `-6 corrections`). Clicks another task in the left sidebar or clicks `Try “checkout API errors”` in search. | *"This is not a chat-count wrapper — it models concrete recurring tasks and prompt friction in a local Relate graph."* |
| **0:25–0:50** | **`/` → `#relationship-graph` & Cypher** | Scrolls one screen to **Follow the retry. Then follow the revisit**: sees `RETRIED_AS`, `REVISITED_AS`, `SIMILAR_TO`, `USES_PATTERN`, and `DURING_ERA` edges, clicks an arrow to inspect deltas, and expands one read-only Cypher query. | *"Every number on screen is backed by inspectable Cypher over an embedded local graph."* |
| **0:50–1:20** | **`/wiki` (Self-Wiki & Profile)** | Clicks **Wiki** (or step 2 in Start here). Lands on **Profile**: visual activity heatmap, topic mix, break rates (`Investigate ↗` deep-links back to `/?topic=...#relationship-graph`), and compiled period facts. Clicks **Habits** (noticing the count badge) and sees **supersession history** (`Previously ...`) plus side-by-side **source conflicts** (`synthetic-threaded-chat` vs `synthetic-quick-chat`) with `[N]` citations. Clicks **`Trace this fact →`** (or opens **Synthetic implementation observations**). | *"It compiles a versioned, honest self-wiki that preserves disagreements and never invents claims."* |
| **1:20–1:45** | **`/lineage` (Why-Graph)** | Arrives on the 4-column **Evidence provenance / Why-graph**: `01 Source conversation` → `02 Extracted observation` → `03 Wiki fact` (including superseded & conflicting facts) → `04 Bench task`. Clicks nodes to trace upstream/downstream paths and uses the detail panel links to jump to the raw conversation or Wiki fact. Optionally glances at **`/ontology`** via the cross-link to see how the whole archive zooms from Domains → Topics → Types → Entities. | *"I can literally trace every claim from raw prompts through history/conflicts all the way to an actionable test."* |
| **1:45–2:00** | **`/bench` (Personal Bench)** | Clicks **Bench** (or `Open personal bench →` from Lineage). Sees 3 benchmark candidates mined from real difficult sessions (`2 runnable`, `1 review-only`), baseline model, `DERIVED_FROM` session links, and copyable `pa bench export` commands. | *"It closes the loop: know your chats, know yourself, and turn your hardest failures into your own evals — 100% locally."* |

---

## What We Deliberately Did NOT Change

- **Visual design system & restraint.** Kept the light paper fieldbook palette (`#f7f7f3` paper, `#ffffff` cards, `#315e49` botanical pine accent, `#86653d` warm semantic accent), system sans/mono typography, thin hairlines, and compact density.
- **Graph schema, data compilation, and privacy model.** Zero changes to Relate node/edge types, Cypher queries, `pa compile`, `pa bench`, `demo/store`, CSP/no-store headers, or local-only execution (no API keys, no model calls, no external assets).
- **Existing API & deep-link contracts.** All JSON endpoints (`/api/graph`, `/api/search`, `/api/query/<name>`, `/api/wiki`, `/api/ontology`, `/api/lineage`) and existing HTML routes (`/`, `/wiki`, `/ontology`, `/ontology/graph`, `/ontology/wiki`, `/ontology/conversation/<cid>`, `/lineage`, `/conversation/<cid>`) remain backward-compatible.
- **Ontology 4-level packing and Lineage 4-column layout.** The deterministic collision-free packing (`ontology_layout.js`) and barycenter column ordering (`lineage.js`) work well and are kept intact.
- **Honest scientific framing.** Kept all caveats ("Observed patterns, not causal conclusions", "3+ chats per habit", inferred model eras, conflict annotations as context rather than personality judgments).

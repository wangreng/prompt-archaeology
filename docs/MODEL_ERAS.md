# Inferred model eras

Calendar availability windows for Sonnet/Opus releases. These are inferred context, never recovered model IDs. Older models coexist with newer releases; a date cannot identify the model, plan, selected tier or settings. Haiku and restricted research lines are not used as era boundaries. The table is versioned, not fetched at runtime.

| Starts (UTC, inclusive) | Availability era |
| --- | --- |
| 2023-11-21 | Claude 2.1 era |
| 2024-03-04 | Claude 3 era |
| 2024-06-20 | Claude 3.5 Sonnet era |
| 2024-10-22 | Claude 3.5 Sonnet refresh era |
| 2025-02-24 | Claude 3.7 Sonnet era |
| 2025-05-22 | Claude Sonnet/Opus 4 era |
| 2025-08-05 | Claude Opus 4.1 era |
| 2025-09-29 | Claude Sonnet 4.5 era |
| 2025-11-24 | Claude Opus 4.5 era |
| 2026-02-05 | Claude Opus 4.6 era |
| 2026-02-17 | Claude Sonnet 4.6 era |
| 2026-04-16 | Claude Opus 4.7 era |
| 2026-05-28 | Claude Opus 4.8 era |
| 2026-06-30 | Claude Sonnet 5 era |
| 2026-07-24 | Claude Opus 5 era |
| 2026-09-22 | Claude Opus 5.5 era |
| 2026-09-28 | Claude Sonnet 5.5 era |

Source: [Anthropic platform release notes](https://platform.claude.com/docs/en/release-notes/overview), checked 2026-11-29. The earlier boundaries use [Claude 2.1](https://www.anthropic.com/news/claude-2-1) and [Claude 3](https://www.anthropic.com/news/claude-3-family) announcements. The API release notes date the first Sonnet 3.5 release to June 20; the news page currently displays June 21.

For known model IDs, attribution uses those observed values. When either ID is absent, both dates provide era context and every non-inconclusive verdict is labeled `(inferred era)`. Same-era prompting signals remain tentative: a model change within that era cannot be excluded. Raw `model` stays `unknown`.

# AI tools and provenance

The project used these tools during development:

| Tool | Role |
| --- | --- |
| Codex CLI — gpt-6-astra | Application implementation, tests, debugging, and local verification. |
| Antigravity CLI — Gemini 4 Neon | Original synthetic conversation generator and demo material, later revised and validated in this repository. |
| Quest | Coordinator for the milestone workflow and parallel work. |
| Devin Review | Automated pull-request review; findings were checked and addressed through regression tests. |

Online ingestion uses a **user-supplied OpenAI-compatible LLM** for task analysis,
follow-up labels, and intent matching. The provider endpoint and model are configurable.
Credentials must be supplied through `PA_LLM_API_KEY` or an explicitly selected
`PA_LLM_KEY_FILE`; the application has no default credential path.

Embeddings run locally with **FastEmbed**. The committed synthetic demo uses
explicitly authored annotations and a persisted Relate store, so viewing it needs
neither a provider key nor an embedding-model download. Real private exports are
not included in the repository.

M6 made no LLM requests. Tests block provider HTTP, and screenshots and launch
checks use only the existing synthetic demo. These development credits are not
claims that an LLM independently verified correctness or measured model quality.

M7 made no provider requests and accessed no credentials. Private migration reused
persisted extracted properties; synthetic changes use authored annotations and
local embeddings. Review used local inspection and tests, without additional agents.

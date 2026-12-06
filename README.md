# tin-local

A free, local SEO, AEO and GEO toolkit inspired by Tin. It uses plain files for state and can use agent CLIs you already have. It does not publish website changes.

## Based on Tin

Tin's organic audit checks, buyer prompt panel, AI visibility measurement, content efficacy, site architecture, mention research and weekly brief informed these workflows. Tin's hosted Temporal/E2B/database runtime and model routing were replaced with a local Python runner, JSON history, CSV inputs and optional agent CLI/API adapters. Adapted source paths are noted in module headers. Tin is Apache-2.0; see LICENSE and NOTICE.

## Quick start

Install Python 3.12+, uv and this package with `uv sync --extra test`. Run `uv run tin-local agents check`, `uv run tin-local site-health --site gslawfirm`, and `uv run tin-local prompt-panel --site gslawfirm`. Site facts live in `sites/*.toml`; editable prompt panels are ignored by git.

## Workflows

- `site-health`: sitemap pages, status, locale redirects, canonical, hreflang, metadata, H1, JSON-LD, noindex, images and duplicates; maximum 150 pages. Add `--psi` to sample up to ten URLs with PageSpeed Insights (`PSI_API_KEY` is optional).
- `prompt-panel`: deterministic service/locality prompts in configured languages; use `--regenerate` to replace the editable panel.
- `visibility`: samples a panel with a selected agent and web search; `--max-prompts` bounds cost.
- `search-console`: reads CSV exports placed in `data/<site>/gsc/`; API access is not implemented.
- `architecture`: internal-link graph from crawl evidence.
- `mentions`: agent web research plus optional NAP checks for URLs in `nap.citation_urls`; findings are never contacted automatically. Put private street and phone values in ignored `sites/<name>.local.toml`.
- `domain-move`: checks alias redirect and destination canonical behavior.
- `brief`: compiles the latest available findings.

Recommended cadence: weekly site-health and brief; monthly visibility and Search Console review.

## Agents and MCP

Use `tin-local agents check` to discover installed `claude`, `codex`, and `agy` CLIs and configured Anthropic, OpenAI and Gemini API keys. API provider models can be configured with `ANTHROPIC_MODEL`, `OPENAI_MODEL`, and `GEMINI_MODEL`. `.env.example` lists supported names. Register MCP over stdio:

```sh
claude mcp add tin-local -- uv --directory <path> run tin-local-mcp
codex mcp add tin-local -- uv --directory <path> run tin-local-mcp
```

## Privacy

Site configuration is public business information. Run history, reports, environment files and prompt panels are git-ignored. Agent prompts and crawled site content may be sent to whichever agent CLI you select. No outreach is sent. Search Console OAuth is not implemented.

# tin-local

A free, local SEO, AEO and GEO toolkit inspired by Tin. It uses plain files for state and can use agent CLIs you already have. It does not publish website changes.

## Based on Tin

Tin's organic audit checks, buyer prompt panel, AI visibility measurement, content efficacy, site architecture, mention research and weekly brief informed these workflows. Tin's hosted Temporal/E2B/database runtime and model routing were replaced with a local Python runner, JSON history, CSV inputs and optional agent CLI/API adapters. Adapted source paths are noted in module headers. Tin is Apache-2.0; see LICENSE and NOTICE.

## Quick start

Install Python 3.12+, uv and this package with `uv sync --extra test`. Run `uv run tin-local agents check`, `uv run tin-local site-health --site gslawfirm`, and `uv run tin-local prompt-panel --site gslawfirm`. Site facts live in `sites/*.toml`; editable prompt panels are ignored by git.

## Workflows

- `site-health`: sitemap pages, status, locale redirects, canonical, hreflang, metadata, H1, JSON-LD, noindex, images and duplicates; maximum 150 pages. Add `--psi` to sample up to ten URLs with PageSpeed Insights (`PSI_API_KEY` is optional); the scores and field/lab LCP, CLS and INP appear in a PageSpeed table in the report, which marks field data that Google could only give for the whole site.
- `prompt-panel`: up to 42 deterministic service/locality prompts, spread evenly across the configured languages; use `--regenerate` to replace the editable panel.
- `visibility`: samples a panel with a selected agent and web search; `--max-prompts` bounds cost.
- `search-console`: reads CSV exports placed in `data/<site>/gsc/` (CTR as a ratio or a percentage). Add `--fetch` to download fresh data before analysis.
- `google-visibility` reads separate property totals for Web and generative AI, AI pages and matching brand queries for Web. It runs with monthly or independently. The default window is 28 days ending three days ago. For a preliminary check through yesterday, use `uv run tin-local google-visibility --site gslawfirm --days 7 --recent`. This uses the same read-only account as Search Console. See [Google’s API announcement](https://developers.google.com/search/blog/2026/12/search-console-api-ai-platforms).
- `bing` saves Bing Webmaster snapshots and a summary report.
- `monthly` runs site health, Search Console, Google visibility, Bing, visibility and the brief in order.
- `architecture`: internal-link graph from crawl evidence.
- `mentions`: agent web research plus optional NAP checks for URLs in `nap.citation_urls`; findings are never contacted automatically. Put private street and phone values in ignored `sites/<name>.local.toml`.
- `domain-move`: checks alias redirect and destination canonical behavior.
- `brief`: compiles the latest findings from these workflows (site-health, visibility, search-console, architecture, mentions, domain-move) into a top-five list. `--github-issues owner/repo` previews issues for high-severity site-health findings; add `--yes` to create them. Issues get a `tin-local` label, created if missing, or none if labels cannot be created.

Prompt results report name matches separately from direct website links and links to aliases. A text match can refer to another business. Check the underlying answers in the private data directory. Keep the prompts and agent fixed for comparisons. The sample is specific to the selected agent. API citation extraction supports OpenAI and Anthropic annotations, while CLI and Gemini results rely on explicit URLs in the answer.

Recommended cadence: weekly site-health and brief; monthly visibility and Search Console review.

## Polite crawling and host firewalls

Requests to the audited site go through the system `curl` binary with tin-local's own User-Agent, because some hosts (for example Vercel with Bot Protection) challenge Python's TLS client while serving browsers and curl normally. Set `TIN_LOCAL_TRANSPORT=httpx` to use httpx directly.

Crawls are deliberately slow: 2 concurrent requests and a 0.75 s delay by default (`TIN_LOCAL_CONCURRENCY`, `TIN_LOCAL_DELAY`), each distinct `og:image` is checked once, and at most 10 per run. If the host firewall answers instead of the site (`x-vercel-mitigated`, `cf-mitigated` or HTTP 429), the crawl stops after 3 such responses and the report shows a single `audit_blocked` finding instead of false page errors. Repeated full crawls in a short window can get your IP temporarily challenged. Run site-health weekly, not in a loop, or add a firewall bypass rule for your own IP while auditing.

## Agents and MCP

Use `tin-local agents check` to discover installed `claude`, `codex`, and `agy` CLIs and configured Anthropic, OpenAI and Gemini API keys. API provider models can be configured with `ANTHROPIC_MODEL`, `OPENAI_MODEL`, and `GEMINI_MODEL`. `.env.example` lists supported names. Register MCP over stdio:

```sh
claude mcp add tin-local -- uv --directory <path> run tin-local-mcp
codex mcp add tin-local -- uv --directory <path> run tin-local-mcp
```

## Privacy

Site configuration is public business information. Run history, reports, environment files and prompt panels are git-ignored. Agent prompts and crawled site content may be sent to whichever agent CLI you select. No outreach is sent.

## Search Console and Bing setup

Keep credentials outside the checkout. Grant the Google service account access to the property and enable the Search Console API for its project. Set `TIN_GSC_SERVICE_ACCOUNT` to the absolute path of its JSON key. The client requests only the `webmasters.readonly` scope.

Set `TIN_BING_API_KEY_FILE` to the absolute path of a file containing the Bing Webmaster API key. You can also supply the key directly in `TIN_BING_API_KEY`. The file takes precedence.

By default, Search Console uses `sc-domain:<host>` and Bing uses the configured site URL with a trailing slash. To override either, add the corresponding top-level field before any TOML tables in `sites/<site>.toml` or its local override.

```toml
gsc_property = "sc-domain:example.org"
bing_site = "https://www.example.org/"
```

```sh
uv run tin-local search-console --site gslawfirm --fetch
uv run tin-local bing --site gslawfirm
uv run tin-local monthly --site gslawfirm --agent codex --max-prompts 42
```

Search Console fetches 28 days ending three days ago, up to 1,000 rows each for pages and queries. It writes dated CSVs and sitemap JSON to `data/<site>/gsc/`. Without `--fetch`, analysis works offline. Bing saves dated query, page, crawl and submission quota JSON plus summary history under `data/<site>/bing/` and writes `reports/<site>/BING.md`. Same-day fetches replace that day's snapshots.

Run `prompt-panel` once and sign in to your chosen agent before scheduling. Monthly uses the agent and prompt limit shown above by default. It records each outcome in `reports/<site>/MONTHLY.md` and exits successfully if any step succeeds. Check that report for failures, since the brief can still use earlier results.

### Optional Amazon Bedrock summary

Set `TIN_BEDROCK_API_KEY_FILE` to the absolute path of a private key file outside the checkout (mode 600), or supply the token in `AWS_BEARER_TOKEN_BEDROCK`. The file takes precedence. Without a key, monthly skips the summary. Override the default model with `TIN_BEDROCK_MODEL` (default `global.amazon.ergo-1.0`) and the region with `TIN_BEDROCK_REGION` (default `ap-south-1`). `TIN_BEDROCK_MAX_TOKENS` (default 8000) caps the response; reasoning models such as Ergo spend part of it on hidden reasoning before writing.

After the brief, monthly sends Amazon Bedrock the site identifier, grouped site-health findings with examples, Search Console and Bing summaries, visibility brand share and mention counts by service. It includes the previous stored result for each check when available. **Cost** depends on input and output tokens. The monthly schedule makes one Converse call per month (up to 2,000 output tokens). Each manual rerun with a key makes another call.

Use `--summary-language en` (English, default), `te` (Telugu) or `hi` (Hindi).

```sh
uv run tin-local monthly --site gslawfirm --summary-language te
```

Read `reports/<site>/MONTHLY_SUMMARY.md` for the summary and `data/<site>/monthly-summary/latest.json` for the saved text and token usage. A skipped or failed summary leaves any earlier summary in place. Check `MONTHLY.md` for the current run's status. Bedrock errors do not affect the monthly exit code.

### Monthly systemd user timer

Create a private `~/.config/tin-local/monthly.env` with mode 600. Use absolute paths and protect the key files the same way.

```ini
TIN_GSC_SERVICE_ACCOUNT=/home/alice/.config/tin-local/google.json
TIN_BING_API_KEY_FILE=/home/alice/.config/tin-local/bing.key
```

Save these units in `~/.config/systemd/user/`. Adjust the checkout, uv path, agent PATH and site to match your installation.

`tin-local.service`

```ini
[Unit]
Description=Run monthly site checks

[Service]
Type=oneshot
WorkingDirectory=%h/src/tin-local
EnvironmentFile=%h/.config/tin-local/monthly.env
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=%h/.local/bin/uv run tin-local monthly --site gslawfirm
UMask=0077
```

`tin-local.timer`

```ini
[Unit]
Description=Schedule monthly site checks

[Timer]
OnCalendar=monthly
Persistent=true

[Install]
WantedBy=timers.target
```

```sh
systemctl --user daemon-reload
systemctl --user enable --now tin-local.timer
```

## Keeping pace with tin-computer/tin

Run `python scripts/check_upstream.py` from this checkout. The script fetches public main into an ignored bare Git cache and writes `reports/UPSTREAM.md`. It never runs upstream code or changes the application. The comparison starts at the full commit ID in `upstream-main.txt`. To replay an earlier review, add `--since` with a full SHA. Check the complete commit range for renamed modules and changes outside the highlighted paths.

For each update, compare behavior and tests against the local equivalent. Preserve the local file layout, bounded requests, explicit provider choices and offline fixtures. Skip hosted infrastructure, publishing and unrelated UI. Keep Apache attribution for adaptations. Record the decision and advance the pin only after review and successful local checks. If a port needs a new paid provider, data migration or a change to the scheduler, leave it pending for the owner.

Run `uv sync --frozen --extra test`, `.venv/bin/ruff check` and `.venv/bin/pytest -q`. For performance changes compare the same offline workload before and after, including the findings. The site-health test checks that processing never reparses a page for each language link. Keep the crawl delay and concurrency limits in place. A partial visibility run saves usable answers and shows the failed count. Three consecutive provider errors stop further requests. The brief compares name shares only across matching agents, models and prompts.

### Review log

- 2026-12-22 · [3313c10 to 6427f2b](https://github.com/tin-computer/tin/compare/3313c104833e1a7e3a7d174da40fbae4abc38be1...6427f2b135b9087b6b462c4f342ad9403ae7d6d2). The six original source files stayed unchanged. Adapted the handling of missing answers and source evidence from [#734](https://github.com/tin-computer/tin/pull/734). Kept the editable multilingual panel and manual identity review. Hosted scheduling, provider judging, Neon panel writing (#740), PostHog snapshots and publication changes have no matching local runtime. The Google report uses the Search Console API directly.

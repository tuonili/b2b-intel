# b2b-intel — Daily Funded Startups, Gov Tenders & Chrome Web Store Signals (MCP + CLI)

[![CI](https://github.com/tuonili/b2b-intel/actions/workflows/ci.yml/badge.svg)](https://github.com/tuonili/b2b-intel/actions/workflows/ci.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
[![MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-tuonili-b2b-intel-d2e15a18/badge.svg)](https://www.tensorblock.co/mcp/servers/github-tuonili-b2b-intel-d2e15a18)
[![b2b-intel-mcp MCP server](https://glama.ai/mcp/servers/tuonili/b2b-intel/badges/score.svg)](https://glama.ai/mcp/servers/tuonili/b2b-intel)
[![M8ven Trust Index](https://m8ven.ai/badge/mcp/tuonili-b2b-intel-4px89y?v=dd6205353deaaceff888afcad90b8867)](https://m8ven.ai/mcp/tuonili-b2b-intel-4px89y?s=readme)

**Fresh B2B intelligence every morning, built only from official public records.** This repo ships
`b2b-intel-mcp`: a zero-dependency Python CLI and MCP server that gives you, Claude Desktop, Cursor,
Cline or Hermes instant access to today's free previews, the v6 data schema, a pack advisor and the live
pack catalog.

- 🌐 **Live storefront:** <https://tuonili.github.io/b2b-intel/>
- 🤖 **Machine-readable catalog:** [`llms.txt`](https://tuonili.github.io/b2b-intel/llms.txt) · [`manifest.json`](https://tuonili.github.io/b2b-intel/manifest.json)
- 🛰️ **Agent discovery:** [`.well-known/agent-card.json`](https://tuonili.github.io/b2b-intel/.well-known/agent-card.json) · [`.well-known/mcp.json`](https://tuonili.github.io/b2b-intel/.well-known/mcp.json)

## What's new in 0.3.0

- **Schema v6** alignment with the live storefront (`SCHEMA_VERSION = "v6"`): the five new Form D full-pack
  fields `is_operating_company`, `sec_website`, `sic_code`, `sic_description` and `state_of_inc`, plus the
  widened SAM.gov (50 notices per call) and Chrome Web Store (4 queries per run) coverage, are documented in
  `b2b-intel://schema`. Everything from v5 keeps working unchanged.
- **Operating-company filter:** `b2b-intel form-d --operating-only` and the `operating_only` argument of
  `b2b_intel_form_d_preview` drop pooled investment funds, SPVs and feeders (`is_pooled_fund_row()` follows the
  documented v6 `is_operating_company` rules; an explicit `is_operating_company` value always wins).
- **`b2b-intel schema`** CLI subcommand (`--format markdown|json`, offline, `--out` supported).
- **`form_d_operating_leads`** is rendered by `b2b-intel summary --format markdown` (`Operating companies: ...`)
  and in pack-advisor rationales (e.g. `11 operating, 1 tech, 1 v5 B2B ICP`).
- **SEC EDGAR enrichment docs:** `sec_website` / `sic_code` / `sic_description` / `state_of_inc` for the top 25
  operating leads. Enrich any `sec_website` with [web-intel-cli](https://github.com/tuonili/web-intel-cli):
  `uvx --from git+https://github.com/tuonili/web-intel-cli.git web-intel audit <domain> --discover`.
- **Pack advisor:** recommendations carry `unlocks` (v5 + v6); `v5_unlocks` and `pack_v5_unlocks()` remain as
  backward-compatible aliases. New Form D goal keywords: `operating`, `operating company`, `sic`, `sec website`.

## What's new in 0.2.0

- **Schema v5** alignment: `b2b_intel_summary` and `b2b-intel summary --format markdown` render the v5
  `classification` block (including `form_d_b2b_icp_leads`).
- **Pack advisor:** `b2b-intel recommend` CLI subcommand and the `b2b_intel_recommend_pack` MCP tool.
- **`b2b-intel://schema`** MCP resource documenting the v5 schemas (preview vs. full-pack fields).
- **`b2b_intel_brief`** MCP prompt: summary + previews + best-fit Base USDC pack in one brief.
- **`.well-known/` discovery** for agents and crawlers (A2A AgentCard + MCP discovery file, `.nojekyll`).

## What's inside the daily run

| Dataset | Source (public records) | What you get | Free preview |
| --- | --- | --- | --- |
| **SEC Form D funded startups** (`form_d_funded_leads`) | SEC EDGAR Form D filings | Newly funded US companies: industry, city/state, phone, offering vs. sold amounts, SEC filing URL, `is_tech`, `funding_tier`, 0–100 `lead_score`; v5 adds `sec_cik_url`, `primary_executive`, `executive_count`, `funding_completion_pct`, `is_b2b_icp`; v6 adds `is_operating_company` (pooled funds / SPVs / feeders flagged, operating companies first) and SEC EDGAR `sec_website`, `sic_code`, `sic_description`, `state_of_inc` for the top 25 operating leads | [`sample_form_d_preview.csv`](https://tuonili.github.io/b2b-intel/sample_form_d_preview.csv) |
| **UK / EU / US government tenders** (`gov_tenders_digest`) | UK Contracts Finder, UK Find a Tender, EU TED, US SAM.gov | Active tenders sorted by value: buyer, value, currency, deadline, `days_to_deadline`, `is_tech_tender`; v5 adds cross-portal deduplication (`dedupe_gov_tenders`) and a higher-precision `is_tech_tender`; v6 widens SAM.gov coverage (50 notices per call) | [`sample_gov_tenders_preview.csv`](https://tuonili.github.io/b2b-intel/sample_gov_tenders_preview.csv) |
| **Chrome Web Store signals** (`cws_market_signals`) | Public Chrome Web Store listings | AI & productivity extensions: users, rating, category, store URL, `growth_signal` (`high_velocity`, `emerging`, `underserved_niche`, `standard`); v5 adds a 0–100 `opportunity_score`; v6 widens coverage (4 search queries per run) | [`sample_cws_preview.csv`](https://tuonili.github.io/b2b-intel/sample_cws_preview.csv) |

Every record is scored deterministically (rule-based, no ML). `manifest.json` carries verified per-source
counts, `schema_version` (`v6`), a `classification` summary (incl. v6 `form_d_operating_leads`) and an error log — a count of 0 means the source
failed; records are never fabricated or backfilled. Previews are the top 10 rows and never include executive
names: `executives` and `primary_executive` ship in the full pack only (see `b2b-intel://schema`).

## Data packs & Pro Suite

Full packs (CSV + JSON + `executive_brief.md` + `manifest.json`) unlock instantly with keyless **Base USDC**
checkout via Shieldz. Browse everything on the [storefront](https://tuonili.github.io/b2b-intel/).

| Product | Price | Checkout |
| --- | --- | --- |
| Daily SEC Form D Funded Startups Feed | $19 USDC | [Unlock](https://shieldz.cash/unlock/liJ8YWy7ZFx3KKug9Qds) |
| US/EU/UK Government Procurement Radar | $29 USDC | [Unlock](https://shieldz.cash/unlock/pwczEO-_Od4r8aURf-hq) |
| Chrome Extension Market Signals | $9 USDC | [Unlock](https://shieldz.cash/unlock/CBBQeh4ipC4JJpios3XA) |
| All-in-One Daily Bundle (all 3 packs) | $39 USDC | [Unlock](https://shieldz.cash/unlock/iIHIjmQ3jNqiIsPXvt7u) |
| **Pro B2B Enrichment & Multi-Source Automation Suite** (self-hosted Python: full pipeline + 8 pure-Python scrapers with offline tests) | **$29 USDC** | [Unlock](https://shieldz.cash/unlock/rOb0ryXNbyiJ4EIk_SEX) |

> Daily pack links rotate. The table above shows the links at the time of writing; the CLI (`b2b-intel catalog`,
> `b2b-intel recommend`) and every MCP tool always read the **live** links from `llms.txt`, so you never get a
> stale checkout URL. The Python package never hardcodes checkout links.

## Install (zero clone)

Requires Python 3.9+. No third-party dependencies.

```bash
# Run the MCP server straight from GitHub with uv
uvx --from git+https://github.com/tuonili/b2b-intel.git b2b-intel mcp

# Or run it with pipx (no install)
pipx run --spec git+https://github.com/tuonili/b2b-intel.git b2b-intel mcp

# Or install the CLI globally
pipx install git+https://github.com/tuonili/b2b-intel.git
b2b-intel --version   # b2b-intel-mcp 0.3.0
```

### Claude Desktop

`claude_desktop_config.json` (macOS: `~/Library/Application Support/Claude/`, Windows: `%APPDATA%\Claude\`):

```json
{
  "mcpServers": {
    "b2b-intel": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tuonili/b2b-intel.git", "b2b-intel", "mcp"]
    }
  }
}
```

### Cursor / Cline / Hermes

`.cursor/mcp.json` (or your client's MCP settings):

```json
{
  "mcpServers": {
    "b2b-intel": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/tuonili/b2b-intel.git", "b2b-intel", "mcp"]
    }
  }
}
```

Already installed with pipx? Use `"command": "b2b-intel-mcp"` with no args — the bare `b2b-intel-mcp`
command starts the stdio server.

## MCP server

Zero-dependency JSON-RPC 2.0 over stdio (`protocolVersion` `2024-11-05`). Accepts newline-delimited JSON and
`Content-Length` framing; writes only JSON-RPC to stdout (diagnostics with `-v` go to stderr).

### Tools (6)

| Tool | Arguments (all optional) | Returns |
| --- | --- | --- |
| `b2b_intel_summary` | `base_url`, `timeout` | Manifest (run date, `schema_version`, counts, v6 classification incl. `form_d_operating_leads` and v5 `form_d_b2b_icp_leads`, source errors) + live checkout links |
| `b2b_intel_form_d_preview` | `min_score`, `tech_only`, `operating_only`, `funding_tier`, `state`, `query`, `limit`, `base_url`, `timeout` | Matching Form D rows + count + pack/bundle/Pro checkout URLs (`operating_only` drops pooled funds / SPVs / feeders) |
| `b2b_intel_tenders_preview` | `tech_only`, `source`, `min_value`, `max_days_to_deadline`, `query`, `limit`, `base_url`, `timeout` | Matching tender rows + checkout URLs |
| `b2b_intel_cws_preview` | `growth_signal`, `min_users`, `min_rating`, `query`, `limit`, `base_url`, `timeout` | Matching Chrome Web Store rows + checkout URLs |
| `b2b_intel_catalog` | `base_url`, `timeout` | Structured packs (`title`, `price_usd`, `checkout_url`, `description`, `pack_id`) + raw `llms.txt` |
| `b2b_intel_recommend_pack` | `goal`, `max_budget_usd`, `self_hosted`, `base_url`, `timeout` | Ranked packs (`title`, `price_usd`, live `checkout_url`, `rationale`, `unlocks` (alias `v5_unlocks`), today's `record_count`) + budget exclusions |

Invalid arguments, unknown tools and network failures come back as `isError: true` results; the server keeps running.

### Resources (3)

| URI | MIME type | Content |
| --- | --- | --- |
| `b2b-intel://manifest` | `application/json` | Today's `manifest.json` |
| `b2b-intel://llms` | `text/markdown` | Live `llms.txt` catalog |
| `b2b-intel://schema` | `text/markdown` | v6 schemas (v5 fields included) of `form_d_funded_leads`, `gov_tenders_digest`, `cws_market_signals`: every field, since-version, preview vs. full-pack availability (offline, no fetch) |

### Prompts (4)

| Prompt | Arguments | Use it to |
| --- | --- | --- |
| `daily_funded_prospects` | `min_score`, `state` | Rank today's funded operating companies (`operating_only=true`) as outbound prospects |
| `gov_it_rfp_triage` | `source` | Bid/no-bid triage of tech tenders by deadline and value |
| `chrome_niche_opportunity` | — | Find underserved Chrome extension niches |
| `b2b_intel_brief` | `focus` (`startups`, `tenders`, `extensions` or `all`; default `all`) | Daily brief: summary + matching previews + v5/v6 schema notes + web-intel-cli enrichment tip + the best-fit Base USDC pack |

Example asks in Claude/Cursor: *"Which tech startups raised money in California today?"*, *"Any UK IT tenders
closing within 30 days?"*, *"Show me underserved AI extension niches."*, *"I have $20 and sell to funded
startups — which pack should I buy?"*

## Pack advisor (`recommend`)

`recommend_packs()` (in `b2b_intel_mcp.client`) is deterministic and offline-testable. It matches goal keywords
to packs and ranks **only the live entries parsed from `llms.txt`**:

| Goal keywords (case-insensitive, whole words) | Pack |
| --- | --- |
| startup, form d, vc, venture, funded, funding, icp, leads, prospects, outbound, sec, edgar, operating, operating company, sic, sec website | Daily SEC Form D Funded Startups Feed |
| tender, rfp, rfq, procurement, gov, government, public sector, bid, contract, ted, sam.gov | US/EU/UK Government Procurement Radar |
| chrome, extension, cws, niche, browser, web store, plugin | Chrome Extension Market Signals |
| all, bundle, everything, all-in-one, complete — or a goal spanning 2+ datasets | All-in-One Daily Bundle |
| self-hosted, pipeline, automation, scraper, python, source, code (or `--self-hosted`) | Pro Suite (self-hosted) |

`--max-budget` drops packs priced above the budget (and packs without a parsed price). An empty or generic goal
ranks the Bundle, the Pro Suite, then the individual packs. Each recommendation carries a `rationale`,
`unlocks` (alias `v5_unlocks`: what the full pack adds beyond the 10-row preview, incl. v6 columns) and today's `manifest.json` `record_count`.

## CLI usage

```bash
b2b-intel summary --format markdown                 # today's counts, v6 classification + checkout links
b2b-intel form-d --tech-only --min-score 70         # funded tech startups (JSON)
b2b-intel form-d --state CA --tier seed --format csv --out ca_seed.csv
b2b-intel form-d --operating-only --min-score 60    # operating companies only (no pooled funds / SPVs)
b2b-intel tenders --tech-only --source uk --max-days 30 --format jsonl
b2b-intel tenders --min-value 1000000 --query framework
b2b-intel cws --signal underserved_niche --min-users 10000
b2b-intel catalog --format markdown                 # live packs & Pro Suite
b2b-intel recommend --goal "funded startups" --format markdown
b2b-intel recommend --goal "IT tenders and startups" --max-budget 40
b2b-intel recommend --self-hosted                   # Pro Suite first
b2b-intel schema                                    # offline v6 data schema (markdown)
b2b-intel schema --format json --out schema.json    # machine-readable schema
b2b-intel mcp -v                                    # stdio MCP server, logs to stderr
```

Shared options: `--base-url URL`, `--timeout SECONDS` (default 15), `--out PATH`, `-v/--verbose`.
`recommend` options: `--goal TEXT`, `--max-budget USD`, `--self-hosted`, `--format json|markdown`.
`form-d` options: `--min-score`, `--tech-only`, `--operating-only` (v6: drop pooled investment funds, SPVs and feeders), `--tier`, `--state`, `--query`, `--limit`, `--format json|jsonl|csv`.
`schema` options: `--format markdown|json` (default `markdown`; works offline).
Exit codes: `0` success, `1` runtime/IO/fetch error, `2` invalid arguments.

### Configuration & security

| Variable | Purpose |
| --- | --- |
| `B2B_INTEL_BASE_URL` | Override the storefront base URL (default `https://tuonili.github.io/b2b-intel/`) |
| `B2B_INTEL_ALLOW_PRIVATE_NETWORK=1` | Allow private/loopback base URLs (e.g. a local mirror); same as `--allow-private-network` |

By default only `http(s)` URLs on public hosts are fetched: loopback, RFC 1918/ULA, link-local (including cloud
metadata endpoints), CGNAT, multicast and reserved addresses, and `localhost` / `*.local` / `*.internal` names
are refused — before connecting, after DNS resolution and on every redirect. Requests use
`User-Agent: b2b-intel-mcp/0.3.0 (+https://github.com/tuonili/b2b-intel)`.

This package only reads the public GitHub Pages artifacts listed above; it contains no scraping pipeline code.

## Agent & crawler discovery (`.well-known/`)

The GitHub Pages site publishes discovery documents (`.nojekyll` makes Pages serve the dot-directory):

| File | Purpose |
| --- | --- |
| [`.well-known/agent-card.json`](https://tuonili.github.io/b2b-intel/.well-known/agent-card.json) | A2A AgentCard: name, storefront URL, capabilities, one skill per MCP tool, links to `llms.txt` / `manifest.json` and the `uvx` install command |
| [`.well-known/mcp.json`](https://tuonili.github.io/b2b-intel/.well-known/mcp.json) | MCP discovery: same identity/version as `server.json` (`0.3.0`), `stdio` transport via `uvx` and `pipx`, tool/resource/prompt names |

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v   # 100% offline tests
PYTHONPATH=src python3 -m pytest -v                       # same suite under pytest (optional)
PYTHONPATH=src python3 scripts/mcp_smoke.py               # offline MCP stdio smoke test (6 tools, 4 prompts, 3 resources)
python3 -m json.tool .well-known/agent-card.json >/dev/null && python3 -m json.tool .well-known/mcp.json >/dev/null
```

## Related

- [web-intel-cli](https://github.com/tuonili/web-intel-cli) — companion zero-dependency web intelligence CLI. Enrich a lead's v6 `sec_website`:
  `uvx --from git+https://github.com/tuonili/web-intel-cli.git web-intel audit <domain> --discover`.

## License

[MIT](LICENSE) © 2026 tuonili

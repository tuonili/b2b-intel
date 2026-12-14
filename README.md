# b2b-intel — Daily Funded Startups, Gov Tenders & Chrome Web Store Signals (MCP + CLI)

[![CI](https://github.com/tuonili/b2b-intel/actions/workflows/ci.yml/badge.svg)](https://github.com/tuonili/b2b-intel/actions/workflows/ci.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**Fresh B2B intelligence every morning, built only from official public records.** This repo ships
`b2b-intel-mcp`: a zero-dependency Python CLI and MCP server that gives you, Claude Desktop, Cursor,
Cline or Hermes instant access to today's free previews and the live pack catalog.

- 🌐 **Live storefront:** <https://tuonili.github.io/b2b-intel/>
- 🤖 **Machine-readable catalog:** [`llms.txt`](https://tuonili.github.io/b2b-intel/llms.txt) · [`manifest.json`](https://tuonili.github.io/b2b-intel/manifest.json)

## What's inside the daily run

| Dataset | Source (public records) | What you get | Free preview |
| --- | --- | --- | --- |
| **SEC Form D funded startups** | SEC EDGAR Form D filings | Newly funded US companies: industry, city/state, phone, offering vs. sold amounts, SEC filing URL, `is_tech`, `funding_tier`, 0–100 `lead_score` | [`sample_form_d_preview.csv`](https://tuonili.github.io/b2b-intel/sample_form_d_preview.csv) |
| **UK / EU / US government tenders** | UK Contracts Finder, UK Find a Tender, EU TED, US SAM.gov | Active tenders sorted by value: buyer, value, currency, deadline, `days_to_deadline`, `is_tech_tender` | [`sample_gov_tenders_preview.csv`](https://tuonili.github.io/b2b-intel/sample_gov_tenders_preview.csv) |
| **Chrome Web Store signals** | Public Chrome Web Store listings | AI & productivity extensions: users, rating, category, store URL, `growth_signal` (`high_velocity`, `emerging`, `underserved_niche`, `standard`) | [`sample_cws_preview.csv`](https://tuonili.github.io/b2b-intel/sample_cws_preview.csv) |

Every record is scored deterministically (rule-based, no ML). `manifest.json` carries verified per-source
counts and an error log — a count of 0 means the source failed; records are never fabricated or backfilled.
Previews never include executive names.

## Data packs & Pro Suite

Full packs (CSV + JSON + `executive_brief.md` + `manifest.json`) unlock instantly with keyless **Base USDC**
checkout via Shieldz. Browse everything on the [storefront](https://tuonili.github.io/b2b-intel/).

| Product | Price | Checkout |
| --- | --- | --- |
| Daily SEC Form D Funded Startups Feed | $19 USDC | [Unlock](https://shieldz.cash/unlock/AIJSRZwSNAJ_neiFkKJM) |
| US/EU/UK Government Procurement Radar | $29 USDC | [Unlock](https://shieldz.cash/unlock/Hh9_A1_hcp6sa5GmC8xv) |
| Chrome Extension Market Signals | $9 USDC | [Unlock](https://shieldz.cash/unlock/y5MdzPMBZzy1y2C6dbgS) |
| All-in-One Daily Bundle (all 3 packs) | $39 USDC | [Unlock](https://shieldz.cash/unlock/oV749dVXg0XtYKir2O1n) |
| **Pro B2B Enrichment & Multi-Source Automation Suite** (self-hosted Python: full pipeline + 8 pure-Python scrapers with offline tests) | **$29 USDC** | [Unlock](https://shieldz.cash/unlock/rOb0ryXNbyiJ4EIk_SEX) |

> Daily pack links rotate. The table above shows the current links; the CLI (`b2b-intel catalog`) and every
> MCP tool always read the **live** links from `llms.txt`, so you never get a stale checkout URL.

## Install (zero clone)

Requires Python 3.9+. No third-party dependencies.

```bash
# Run the MCP server straight from GitHub with uv
uvx --from git+https://github.com/tuonili/b2b-intel.git b2b-intel mcp

# Or install the CLI globally
pipx install git+https://github.com/tuonili/b2b-intel.git
b2b-intel --version   # b2b-intel-mcp 0.1.0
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

### Tools

| Tool | Arguments (all optional) | Returns |
| --- | --- | --- |
| `b2b_intel_summary` | `base_url`, `timeout` | Manifest (run date, counts, classification, source errors) + live checkout links |
| `b2b_intel_form_d_preview` | `min_score`, `tech_only`, `funding_tier`, `state`, `query`, `limit`, `base_url`, `timeout` | Matching Form D rows + count + pack/bundle/Pro checkout URLs |
| `b2b_intel_tenders_preview` | `tech_only`, `source`, `min_value`, `max_days_to_deadline`, `query`, `limit`, `base_url`, `timeout` | Matching tender rows + checkout URLs |
| `b2b_intel_cws_preview` | `growth_signal`, `min_users`, `min_rating`, `query`, `limit`, `base_url`, `timeout` | Matching Chrome Web Store rows + checkout URLs |
| `b2b_intel_catalog` | `base_url`, `timeout` | Structured packs (`title`, `price_usd`, `checkout_url`, `description`, `pack_id`) + raw `llms.txt` |

Invalid arguments, unknown tools and network failures come back as `isError: true` results; the server keeps running.

### Resources

| URI | MIME type |
| --- | --- |
| `b2b-intel://manifest` | `application/json` |
| `b2b-intel://llms` | `text/markdown` |

### Prompts

| Prompt | Arguments | Use it to |
| --- | --- | --- |
| `daily_funded_prospects` | `min_score`, `state` | Rank today's funded companies as outbound prospects |
| `gov_it_rfp_triage` | `source` | Bid/no-bid triage of tech tenders by deadline and value |
| `chrome_niche_opportunity` | — | Find underserved Chrome extension niches |

Example asks in Claude/Cursor: *"Which tech startups raised money in California today?"*, *"Any UK IT tenders
closing within 30 days?"*, *"Show me underserved AI extension niches."*

## CLI usage

```bash
b2b-intel summary --format markdown                 # today's counts + checkout links
b2b-intel form-d --tech-only --min-score 70         # funded tech startups (JSON)
b2b-intel form-d --state CA --tier seed --format csv --out ca_seed.csv
b2b-intel tenders --tech-only --source uk --max-days 30 --format jsonl
b2b-intel tenders --min-value 1000000 --query framework
b2b-intel cws --signal underserved_niche --min-users 10000
b2b-intel catalog --format markdown                 # live packs & Pro Suite
b2b-intel mcp -v                                    # stdio MCP server, logs to stderr
```

Shared options: `--base-url URL`, `--timeout SECONDS` (default 15), `--out PATH`, `-v/--verbose`.
Exit codes: `0` success, `1` runtime/IO/fetch error, `2` invalid arguments.

### Configuration & security

| Variable | Purpose |
| --- | --- |
| `B2B_INTEL_BASE_URL` | Override the storefront base URL (default `https://tuonili.github.io/b2b-intel/`) |
| `B2B_INTEL_ALLOW_PRIVATE_NETWORK=1` | Allow private/loopback base URLs (e.g. a local mirror); same as `--allow-private-network` |

By default only `http(s)` URLs on public hosts are fetched: loopback, RFC 1918/ULA, link-local (including cloud
metadata endpoints), CGNAT, multicast and reserved addresses, and `localhost` / `*.local` / `*.internal` names
are refused — before connecting, after DNS resolution and on every redirect. Requests use
`User-Agent: b2b-intel-mcp/0.1.0 (+https://github.com/tuonili/b2b-intel)`.

This package only reads the public GitHub Pages artifacts listed above; it contains no scraping pipeline code.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v   # 100% offline tests
python3 scripts/mcp_smoke.py                              # offline MCP stdio smoke test
```

## Related

- [web-intel-cli](https://github.com/tuonili/web-intel-cli) — companion zero-dependency web intelligence CLI.

## License

[MIT](LICENSE) © 2026 tuonili

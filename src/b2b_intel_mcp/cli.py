"""Command-line interface: ``b2b-intel`` / ``b2b-intel-mcp``.

Exit codes: 0 success, 1 runtime/IO/fetch error, 2 invalid CLI arguments.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, TextIO

from . import __version__
from . import client as c

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2

PROG_DESCRIPTION = (
    "Daily SEC Form D funded startups, UK/EU/US gov tenders & Chrome Web Store signals "
    "from the public b2b-intel storefront (CLI + MCP stdio server)."
)
PROG_EPILOG = (
    "Storefront: https://tuonili.github.io/b2b-intel/  |  Full daily packs & $29 Pro Suite: "
    "run 'b2b-intel catalog' or 'b2b-intel recommend --goal \"funded startups\"'. "
    "Data schema (offline): 'b2b-intel schema'."
)


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected an integer, got {!r}".format(value))
    if number <= 0:
        raise argparse.ArgumentTypeError("must be > 0")
    return number


def _non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected an integer, got {!r}".format(value))
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def _non_negative_float(value: str) -> float:
    number = c.to_optional_float(value)
    if number is None:
        raise argparse.ArgumentTypeError("expected a number, got {!r}".format(value))
    if number < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    shared = common.add_argument_group("shared options")
    shared.add_argument("--base-url", default=None, metavar="URL",
                        help="storefront base URL (default: $B2B_INTEL_BASE_URL or {})".format(c.DEFAULT_BASE_URL))
    shared.add_argument("--timeout", type=_positive_int, default=c.DEFAULT_TIMEOUT, metavar="SECONDS",
                        help="HTTP timeout in seconds (default: %(default)s)")
    shared.add_argument("--out", metavar="PATH", default=None, help="write output to PATH instead of stdout")
    shared.add_argument("-v", "--verbose", action="store_true", help="log diagnostics to stderr")
    shared.add_argument("--allow-private-network", action="store_true",
                        help="allow private/loopback base URLs (or set {}=1)".format(c.ENV_ALLOW_PRIVATE))

    parser = argparse.ArgumentParser(description=PROG_DESCRIPTION, epilog=PROG_EPILOG)
    parser.add_argument("--version", action="version", version="b2b-intel-mcp {}".format(__version__))
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("summary", parents=[common], help="today's manifest counts + checkout links")
    p.add_argument("--format", choices=("json", "markdown"), default="json")

    p = sub.add_parser("form-d", parents=[common], help="SEC Form D funded-startup preview rows")
    p.add_argument("--min-score", type=_non_negative_int, default=0, metavar="INT", help="minimum lead_score (0-100)")
    p.add_argument("--tech-only", action="store_true", help="only is_tech leads")
    p.add_argument("--operating-only", action="store_true",
                   help="only operating companies: drop pooled investment funds, SPVs and feeders (v6)")
    p.add_argument("--tier", default=None, metavar="STR", help="funding tier (seed, series_a_b, growth, undisclosed)")
    p.add_argument("--state", default=None, metavar="STR", help="US state / region code, e.g. CA")
    p.add_argument("--query", default=None, metavar="STR", help="case-insensitive text search")
    p.add_argument("--limit", type=_non_negative_int, default=10, metavar="INT")
    p.add_argument("--format", choices=("json", "jsonl", "csv"), default="json")

    p = sub.add_parser("tenders", parents=[common], help="UK/EU/US government tender preview rows")
    p.add_argument("--tech-only", action="store_true", help="only is_tech_tender rows")
    p.add_argument("--source", default=None, metavar="STR", help="source substring, e.g. UK_CONTRACTS_FINDER, ted, sam")
    p.add_argument("--min-value", type=_non_negative_float, default=0.0, metavar="FLOAT")
    p.add_argument("--max-days", type=_non_negative_int, default=None, metavar="INT", help="max days_to_deadline")
    p.add_argument("--query", default=None, metavar="STR")
    p.add_argument("--limit", type=_non_negative_int, default=10, metavar="INT")
    p.add_argument("--format", choices=("json", "jsonl", "csv"), default="json")

    p = sub.add_parser("cws", parents=[common], help="Chrome Web Store market-signal preview rows")
    p.add_argument("--signal", default=None, metavar="STR",
                   help="growth signal (high_velocity, emerging, underserved_niche, standard)")
    p.add_argument("--min-users", type=_non_negative_int, default=0, metavar="INT")
    p.add_argument("--min-rating", type=_non_negative_float, default=0.0, metavar="FLOAT")
    p.add_argument("--query", default=None, metavar="STR")
    p.add_argument("--limit", type=_non_negative_int, default=10, metavar="INT")
    p.add_argument("--format", choices=("json", "jsonl", "csv"), default="json")

    p = sub.add_parser("catalog", parents=[common], help="full daily packs & Pro Suite checkout catalog (llms.txt)")
    p.add_argument("--format", choices=("json", "markdown"), default="json")

    p = sub.add_parser("recommend", parents=[common], help="recommend the best-fit pack for a goal (live llms.txt prices)")
    p.add_argument("--goal", default="", metavar="TEXT",
                   help="what you need, e.g. 'funded startups', 'IT tenders', 'chrome niche', 'self-hosted pipeline'")
    p.add_argument("--max-budget", type=_non_negative_float, default=None, metavar="USD",
                   help="only packs priced at or below USD")
    p.add_argument("--self-hosted", action="store_true", help="prefer the self-hosted Pro Suite")
    p.add_argument("--format", choices=("json", "markdown"), default="json")

    p = sub.add_parser("schema", parents=[common], help="offline v6 data schema of all 3 datasets (no fetch)",
                       description="Print the b2b-intel data schema ({}): every field, since-version and preview "
                                   "vs. full-pack availability. Works offline.".format(c.SCHEMA_VERSION))
    p.add_argument("--format", choices=("markdown", "json"), default="markdown")

    sub.add_parser("mcp", parents=[common], help="run the MCP stdio server (logs only to stderr)",
                   description="Start the zero-dependency MCP (JSON-RPC 2.0) server on stdin/stdout.")
    return parser


# ----------------------------------------------------------------------------- formatting


def to_json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def format_rows(rows: Sequence[Dict[str, Any]], fmt: str) -> str:
    if fmt == "jsonl":
        return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    if fmt == "csv":
        fields: List[str] = []
        for row in rows:
            fields.extend(k for k in row if k not in fields)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        if fields:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in fields})
        return buf.getvalue()
    return to_json(list(rows))


def _md(value: Any) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def _price(value: Any) -> str:
    if value is None:
        return "-"
    return "${:g} USDC".format(value)


def catalog_markdown(catalog: Sequence[Dict[str, Any]], *, with_description: bool = True) -> str:
    if not catalog:
        return "_No checkout links found in llms.txt._\n"
    lines = ["| Pack | Price | Checkout |", "| --- | --- | --- |"]
    for e in catalog:
        lines.append("| {} | {} | {} |".format(_md(e.get("title")), _price(e.get("price_usd")), _md(e.get("checkout_url"))))
    if with_description:
        lines.append("")
        for e in catalog:
            if e.get("description"):
                lines.append("- **{}**: {}".format(_md(e.get("title")), _md(e.get("description"))))
    return "\n".join(lines) + "\n"


CLASSIFICATION_LABELS = (
    ("form_d_operating_leads", "Form D operating companies (v6)"),
    ("form_d_b2b_icp_leads", "Form D B2B ICP leads (v5)"),
    ("form_d_tech_leads", "Form D tech leads"),
    ("form_d_funding_tiers", "Form D funding tiers"),
    ("gov_tech_tenders", "Tech tenders"),
    ("cws_growth_signals", "Chrome Web Store growth signals"),
)


def _metric(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join("{}: {}".format(_md(k), _md(v)) for k, v in value.items()) or "-"
    if isinstance(value, (list, tuple)):
        return ", ".join(_md(v) for v in value) or "-"
    return _md(value)


def classification_markdown(classification: Any, schema_version: Any = None) -> List[str]:
    """Markdown lines for the manifest ``classification`` block (v6/v5 metrics first, unknown keys kept)."""
    if not isinstance(classification, dict) or not classification:
        return []
    lines = ["", "## Classification ({})".format(_md(schema_version or "-")), "",
             "| Metric | Key | Value |", "| --- | --- | --- |"]
    known = dict(CLASSIFICATION_LABELS)
    keys = [k for k, _ in CLASSIFICATION_LABELS if k in classification]
    keys += [k for k in classification if k not in known]
    for key in keys:
        lines.append("| {} | `{}` | {} |".format(_md(known.get(key, key)), _md(key), _metric(classification[key])))
    operating = c.to_optional_int(classification.get("form_d_operating_leads"))
    if operating is not None and not isinstance(classification.get("form_d_operating_leads"), (dict, list)):
        lines += ["", "Operating companies: {} Form D leads (v6 `is_operating_company`; pooled investment funds, "
                  "SPVs and feeders excluded).".format(operating)]
    return lines


def recommendations_markdown(report: Dict[str, Any]) -> str:
    goal = str(report.get("goal") or "").strip()
    lines = ["# b2b-intel pack recommendations", "",
             "- Goal: {}".format(_md(goal) if goal else "_(none: general best fit)_")]
    if report.get("max_budget_usd") is not None:
        lines.append("- Max budget: {}".format(_price(report.get("max_budget_usd"))))
    if report.get("self_hosted"):
        lines.append("- Self-hosted: yes")
    if report.get("run_date"):
        lines.append("- Data run: {} (schema {})".format(_md(report.get("run_date")), _md(report.get("schema_version") or "-")))
    if report.get("manifest_error"):
        lines.append("- manifest.json unavailable: {}".format(_md(report.get("manifest_error"))))
    lines.append("")
    recs = report.get("recommendations") or []
    if not recs:
        lines.append("_No pack in llms.txt matches these constraints._")
    else:
        lines += ["| # | Pack | Price | Checkout |", "| --- | --- | --- | --- |"]
        for r in recs:
            lines.append("| {} | {} | {} | {} |".format(r.get("rank"), _md(r.get("title")), _price(r.get("price_usd")),
                                                     _md(r.get("checkout_url"))))
        for r in recs:
            lines += ["", "## {}. {}".format(r.get("rank"), _md(r.get("title"))), "", _md(r.get("rationale")), ""]
            if r.get("record_count") is not None:
                lines.append("- Records in today's run: {}".format(r.get("record_count")))
            lines.append("- Full pack unlocks beyond the free 10-row preview:")
            lines += ["  - {}".format(_md(u)) for u in r.get("unlocks") or r.get("v5_unlocks") or []]
    excluded = report.get("excluded") or []
    if excluded:
        lines += ["", "Excluded by budget: " + ", ".join(
            "{} ({})".format(_md(e.get("title")), _price(e.get("price_usd"))) for e in excluded)]
    return "\n".join(lines) + "\n"


def summary_markdown(summary: Dict[str, Any]) -> str:
    counts = summary.get("counts") or {}
    lines = [
        "# b2b-intel daily summary ({})".format(summary.get("run_date") or "unknown date"),
        "",
        "- Storefront: {}".format(summary.get("storefront")),
        "- llms.txt: {}".format(summary.get("llms_txt")),
        "- Generated (UTC): {}".format(summary.get("generated_at_utc") or "-"),
        "- Schema: {}".format(summary.get("schema_version") or "-"),
        "",
        "## Verified record counts",
        "",
        "| Dataset | Records |",
        "| --- | --- |",
    ]
    if isinstance(counts, dict):
        for key, value in counts.items():
            lines.append("| {} | {} |".format(_md(key), _md(value)))
    lines += classification_markdown(summary.get("classification"), summary.get("schema_version"))
    errors = summary.get("source_errors") or {}
    if errors:
        lines += ["", "## Source errors", ""]
        lines += ["- {}: {}".format(_md(k), _md(v)) for k, v in dict(errors).items()]
    lines += ["", "## Full daily packs (Base USDC checkout)", ""]
    return "\n".join(lines) + "\n" + catalog_markdown(summary.get("checkout") or [], with_description=False)


# ----------------------------------------------------------------------------- commands


def _kw(args: argparse.Namespace, transport: Optional[c.Transport]) -> Dict[str, Any]:
    return {"transport": transport, "timeout": args.timeout, "allow_private": args.allow_private_network}


def cmd_summary(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    summary = c.fetch_summary(args.base_url, **_kw(args, transport))
    return summary_markdown(summary) if args.format == "markdown" else to_json(summary)


def cmd_catalog(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    catalog = c.parse_checkout_catalog(c.fetch_llms_txt(args.base_url, **_kw(args, transport)))
    return catalog_markdown(catalog) if args.format == "markdown" else to_json(catalog)


def cmd_form_d(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    rows = c.fetch_form_d_preview(args.base_url, **_kw(args, transport))
    rows = c.filter_form_d(rows, min_score=args.min_score, tech_only=args.tech_only, funding_tier=args.tier,
                           state=args.state, query=args.query, limit=args.limit,
                           operating_only=args.operating_only)
    return format_rows(rows, args.format)


def cmd_tenders(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    rows = c.fetch_tenders_preview(args.base_url, **_kw(args, transport))
    rows = c.filter_tenders(rows, tech_only=args.tech_only, source=args.source, min_value=args.min_value,
                            max_days_to_deadline=args.max_days, query=args.query, limit=args.limit)
    return format_rows(rows, args.format)


def cmd_cws(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    rows = c.fetch_cws_preview(args.base_url, **_kw(args, transport))
    rows = c.filter_cws(rows, growth_signal=args.signal, min_users=args.min_users, min_rating=args.min_rating,
                        query=args.query, limit=args.limit)
    return format_rows(rows, args.format)


def cmd_recommend(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    report = c.fetch_recommendations(args.base_url, goal=args.goal, max_budget_usd=args.max_budget,
                                     self_hosted=args.self_hosted, **_kw(args, transport))
    return recommendations_markdown(report) if args.format == "markdown" else to_json(report)


def cmd_schema(args: argparse.Namespace, transport: Optional[c.Transport]) -> str:
    """Offline: render :func:`client.schema_markdown` or the JSON schema (no network access)."""
    if args.format == "json":
        return to_json(c.schema_json())
    text = c.schema_markdown()
    return text if text.endswith("\n") else text + "\n"


COMMANDS: Dict[str, Callable[[argparse.Namespace, Optional[c.Transport]], str]] = {
    "summary": cmd_summary,
    "catalog": cmd_catalog,
    "recommend": cmd_recommend,
    "form-d": cmd_form_d,
    "tenders": cmd_tenders,
    "cws": cmd_cws,
    "schema": cmd_schema,
}


def _setup_logging(verbose: bool, stream: TextIO) -> None:
    root = logging.getLogger("b2b_intel_mcp")
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(stream)  # never stdout: stdout carries data / JSON-RPC
    handler.setFormatter(logging.Formatter("b2b-intel: %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if verbose else logging.WARNING)
    root.propagate = False


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    transport: Optional[c.Transport] = None,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    if argv is None:
        argv = sys.argv[1:]
        # MCP clients often launch the bare ``b2b-intel-mcp`` command: default to the server.
        exe = os.path.basename(sys.argv[0] or "").lower()
        if not argv and exe in ("b2b-intel-mcp", "b2b-intel-mcp.exe"):
            argv = ["mcp"]
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv))
    except SystemExit as exc:  # --help / --version (0) or usage error (2)
        code = exc.code
        return code if isinstance(code, int) else (EXIT_OK if code is None else EXIT_USAGE)
    if not args.command:
        parser.print_help(err)
        return EXIT_USAGE

    _setup_logging(args.verbose, err)
    try:
        args.base_url = c.resolve_base_url(args.base_url, allow_private=args.allow_private_network)
    except c.UnsafeURLError as exc:
        err.write("b2b-intel: error: invalid --base-url: {}\n".format(exc))
        return EXIT_USAGE

    if args.command == "mcp":
        from .mcp_server import serve

        return serve(stdin if stdin is not None else sys.stdin, out, base_url=args.base_url,
                     timeout=args.timeout, transport=transport, allow_private=args.allow_private_network)

    try:
        text = COMMANDS[args.command](args, transport)
    except c.B2BIntelError as exc:
        err.write("b2b-intel: error: {}\n".format(exc))
        return EXIT_ERROR
    except (OSError, ValueError) as exc:
        err.write("b2b-intel: error: {}\n".format(exc))
        return EXIT_ERROR

    try:
        if args.out:
            with open(args.out, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            logging.getLogger("b2b_intel_mcp.cli").info("wrote %d bytes to %s", len(text.encode("utf-8")), args.out)
        else:
            out.write(text)
            out.flush()
    except OSError as exc:
        err.write("b2b-intel: error: cannot write output: {}\n".format(exc))
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

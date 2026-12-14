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
    "run 'b2b-intel catalog'."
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
                           state=args.state, query=args.query, limit=args.limit)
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


COMMANDS: Dict[str, Callable[[argparse.Namespace, Optional[c.Transport]], str]] = {
    "summary": cmd_summary,
    "catalog": cmd_catalog,
    "form-d": cmd_form_d,
    "tenders": cmd_tenders,
    "cws": cmd_cws,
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

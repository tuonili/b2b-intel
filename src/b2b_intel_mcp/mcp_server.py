"""Zero-dependency MCP (JSON-RPC 2.0) stdio server.

Accepts newline-delimited JSON *and* ``Content-Length:`` framed messages on stdin and
answers with newline-delimited JSON on stdout. Diagnostics go to stderr only.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from typing import Any, Callable, Dict, List, Optional, TextIO, Tuple

from . import __version__
from . import client as c

LOG = logging.getLogger("b2b_intel_mcp.mcp")

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "b2b-intel-mcp"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INSTRUCTIONS = (
    "b2b-intel exposes today's public previews (top-10 rows) of three daily public-records datasets: "
    "SEC Form D funded startups, UK/EU/US government tenders and Chrome Web Store market signals. "
    "Every tool result includes live Base USDC checkout links (parsed from llms.txt) for the full daily "
    "packs and the $29 self-hosted Pro Automation Suite. Data uses schema v6 (v5-compatible; see the "
    "b2b-intel://schema resource); b2b_intel_form_d_preview accepts operating_only=true to drop pooled "
    "investment funds / SPVs / feeders, and b2b_intel_recommend_pack picks the best-fit pack for a goal and "
    "budget. Storefront: "
    + c.DEFAULT_BASE_URL
)


class JsonRpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class ToolArgumentError(ValueError):
    """Invalid ``tools/call`` arguments (reported as ``isError`` results)."""


# ----------------------------------------------------------------------------- tool schemas

_COMMON_PROPS: Dict[str, Dict[str, Any]] = {
    "base_url": {"type": "string", "description": "Storefront base URL (default: public GitHub Pages site)."},
    "timeout": {"type": "integer", "minimum": 1, "maximum": 120, "description": "HTTP timeout in seconds (default 15)."},
}
_LIMIT = {"type": "integer", "minimum": 0, "maximum": 1000, "description": "Maximum rows to return (default 10)."}
_QUERY = {"type": "string", "description": "Case-insensitive text search."}


def _schema(props: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    merged = dict(props)
    merged.update(_COMMON_PROPS)
    return {"type": "object", "properties": merged, "additionalProperties": False}


TOOLS: List[Dict[str, Any]] = [
    {
        "name": "b2b_intel_summary",
        "description": "Today's b2b-intel manifest (run date, schema_version, verified per-source counts, v6 "
                       "classification incl. v5 form_d_b2b_icp_leads and v6 form_d_operating_leads, source "
                       "errors) plus live checkout links for "
                       "the full daily packs and Pro Suite.",
        "inputSchema": _schema({}),
    },
    {
        "name": "b2b_intel_form_d_preview",
        "description": "Free preview of today's SEC Form D funded-startup leads (company, industry, city, state, "
                       "phone, offering/sold amounts, SEC filing URL, is_tech, funding_tier, lead_score) with "
                       "filters (operating_only drops pooled investment funds / SPVs / feeders, v6), plus "
                       "checkout URLs for the full daily pack.",
        "inputSchema": _schema({
            "min_score": {"type": "integer", "minimum": 0, "maximum": 100, "description": "Minimum lead_score."},
            "tech_only": {"type": "boolean", "description": "Only is_tech leads."},
            "operating_only": {"type": "boolean", "description": "Only operating companies: drop pooled investment "
                                                              "funds, SPVs and feeders (v6 is_operating_company "
                                                              "rules)."},
            "funding_tier": {"type": "string", "description": "seed, series_a_b, growth or undisclosed."},
            "state": {"type": "string", "description": "US state / region code, e.g. CA."},
            "query": _QUERY,
            "limit": _LIMIT,
        }),
    },
    {
        "name": "b2b_intel_tenders_preview",
        "description": "Free preview of today's UK/EU/US government tenders (source, title, buyer, value, currency, "
                       "deadline, days_to_deadline, is_tech_tender) with filters, plus checkout URLs for the full pack.",
        "inputSchema": _schema({
            "tech_only": {"type": "boolean", "description": "Only is_tech_tender rows."},
            "source": {"type": "string", "description": "Source substring: UK_CONTRACTS_FINDER, UK_FIND_A_TENDER, TED, SAM."},
            "min_value": {"type": "number", "minimum": 0, "description": "Minimum value_amount."},
            "max_days_to_deadline": {"type": "integer", "minimum": 0, "description": "Maximum days to deadline."},
            "query": _QUERY,
            "limit": _LIMIT,
        }),
    },
    {
        "name": "b2b_intel_cws_preview",
        "description": "Free preview of today's Chrome Web Store AI/productivity extension signals (name, category, "
                       "users, rating, store URL, growth_signal) with filters, plus checkout URLs for the full pack.",
        "inputSchema": _schema({
            "growth_signal": {"type": "string", "description": "high_velocity, emerging, underserved_niche or standard."},
            "min_users": {"type": "integer", "minimum": 0, "description": "Minimum users."},
            "min_rating": {"type": "number", "minimum": 0, "maximum": 5, "description": "Minimum rating (0-5)."},
            "query": _QUERY,
            "limit": _LIMIT,
        }),
    },
    {
        "name": "b2b_intel_catalog",
        "description": "Structured checkout catalog (full daily packs, bundle and $29 Pro Self-Hosted Suite) parsed "
                       "live from llms.txt, plus the raw llms.txt.",
        "inputSchema": _schema({}),
    },
    {
        "name": "b2b_intel_recommend_pack",
        "description": "Recommend the best-fit b2b-intel pack(s) for a goal and budget (deterministic keyword "
                       "matching over the live llms.txt catalog). Returns ranked packs with title, price_usd, live "
                       "Base USDC checkout_url, rationale, unlocks (alias v5_unlocks: what the full pack adds "
                       "beyond the 10-row preview, incl. v6 columns) and today's manifest record count.",
        "inputSchema": _schema({
            "goal": {"type": "string", "description": "What the buyer needs, e.g. 'funded startups', 'IT tenders', "
                                                       "'chrome niche', 'everything', 'self-hosted pipeline'."},
            "max_budget_usd": {"type": "number", "minimum": 0, "description": "Only packs priced at or below this."},
            "self_hosted": {"type": "boolean", "description": "Prefer the self-hosted Pro Suite."},
        }),
    },
]
_TOOL_INDEX = {tool["name"]: tool for tool in TOOLS}

SCHEMA_URI = "b2b-intel://schema"

RESOURCES: List[Dict[str, Any]] = [
    {"uri": "b2b-intel://manifest", "name": "manifest.json", "mimeType": "application/json",
     "description": "Today's run manifest: verified counts, classification, source errors, pack zip paths."},
    {"uri": "b2b-intel://llms", "name": "llms.txt", "mimeType": "text/markdown",
     "description": "Machine-readable storefront catalog with live checkout links."},
    {"uri": SCHEMA_URI, "name": "schema.md", "mimeType": "text/markdown",
     "description": "v6 schemas (v5 fields included) of form_d_funded_leads, gov_tenders_digest and "
                    "cws_market_signals: preview vs. full-pack fields (executives / primary_executive are full "
                    "pack only)."},
]
RESOURCE_URIS = tuple(r["uri"] for r in RESOURCES)

PROMPTS: List[Dict[str, Any]] = [
    {
        "name": "daily_funded_prospects",
        "description": "Turn today's SEC Form D filings into a ranked B2B prospect list (operating companies).",
        "arguments": [
            {"name": "min_score", "description": "Minimum lead_score (0-100), e.g. 60.", "required": False},
            {"name": "state", "description": "US state / region code, e.g. CA.", "required": False},
        ],
    },
    {
        "name": "gov_it_rfp_triage",
        "description": "Triage today's technology government tenders (RFPs) by value and deadline.",
        "arguments": [
            {"name": "source", "description": "Optional source filter, e.g. UK_CONTRACTS_FINDER, TED, SAM.", "required": False},
        ],
    },
    {
        "name": "chrome_niche_opportunity",
        "description": "Spot underserved Chrome extension niches from today's Web Store signals.",
        "arguments": [],
    },
    {
        "name": "b2b_intel_brief",
        "description": "Daily b2b-intel brief: summary + matching previews + the best-fit Base USDC pack.",
        "arguments": [
            {"name": "focus", "description": "startups, tenders, extensions or all (default all).", "required": False},
        ],
    },
]
_PROMPT_INDEX = {p["name"]: p for p in PROMPTS}

BRIEF_FOCUS: Dict[str, Dict[str, str]] = {
    "startups": {"label": "newly funded startups (SEC Form D)", "goal": "funded startups icp",
                 "calls": "b2b_intel_form_d_preview with operating_only=true and tech_only=true (and again with "
                          "operating_only=true and min_score=60 if fewer than 3 rows match)"},
    "tenders": {"label": "government tenders / RFPs", "goal": "gov tenders rfp",
                "calls": "b2b_intel_tenders_preview with tech_only=true (and again without tech_only if nothing "
                         "matches)"},
    "extensions": {"label": "Chrome Web Store extension niches", "goal": "chrome extension niche",
                   "calls": "b2b_intel_cws_preview with growth_signal='underserved_niche', then with "
                            "growth_signal='emerging'"},
    "all": {"label": "all three datasets", "goal": "all",
            "calls": "b2b_intel_form_d_preview (operating_only=true, tech_only=true), b2b_intel_tenders_preview "
                     "(tech_only=true) and "
                     "b2b_intel_cws_preview (limit=5)"},
}
_FOCUS_ALIASES = {
    "startup": "startups", "form d": "startups", "form_d": "startups", "formd": "startups", "funded": "startups",
    "tender": "tenders", "rfp": "tenders", "gov": "tenders", "gov_tenders": "tenders", "procurement": "tenders",
    "extension": "extensions", "chrome": "extensions", "cws": "extensions",
    "bundle": "all", "everything": "all",
}


# ----------------------------------------------------------------------------- argument checks


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    return True


def check_tool_arguments(tool_name: str, arguments: Any) -> Dict[str, Any]:
    """Validate ``arguments`` against the tool's input schema; ``null`` values count as absent."""
    if arguments is None:
        return {}
    if not isinstance(arguments, dict):
        raise ToolArgumentError("arguments must be an object")
    props = _TOOL_INDEX[tool_name]["inputSchema"]["properties"]
    clean: Dict[str, Any] = {}
    for key, value in arguments.items():
        if key not in props:
            raise ToolArgumentError("unknown argument {!r} for {}".format(key, tool_name))
        if value is None:
            continue
        spec = props[key]
        if not _type_ok(value, spec["type"]):
            raise ToolArgumentError("argument {!r} must be of type {}".format(key, spec["type"]))
        if "minimum" in spec and value < spec["minimum"]:
            raise ToolArgumentError("argument {!r} must be >= {}".format(key, spec["minimum"]))
        if "maximum" in spec and value > spec["maximum"]:
            raise ToolArgumentError("argument {!r} must be <= {}".format(key, spec["maximum"]))
        clean[key] = value
    return clean


# ----------------------------------------------------------------------------- server


class MCPServer:
    """Transport-agnostic MCP request handler (feed it parsed JSON-RPC messages)."""

    def __init__(self, *, base_url: Optional[str] = None, timeout: int = c.DEFAULT_TIMEOUT,
                 transport: Optional[c.Transport] = None, allow_private: bool = False) -> None:
        self.base_url = base_url
        self.timeout = timeout
        self.transport = transport
        self.allow_private = allow_private
        self.initialized = False
        self._methods: Dict[str, Callable[[Dict[str, Any]], Any]] = {
            "initialize": self._initialize,
            "ping": lambda params: {},
            "tools/list": lambda params: {"tools": TOOLS},
            "tools/call": self._tools_call,
            "resources/list": lambda params: {"resources": RESOURCES},
            "resources/templates/list": lambda params: {"resourceTemplates": []},
            "resources/read": self._resources_read,
            "prompts/list": lambda params: {"prompts": PROMPTS},
            "prompts/get": self._prompts_get,
        }

    # -- JSON-RPC plumbing ------------------------------------------------------

    def handle_text(self, text: str) -> Optional[Any]:
        try:
            message = json.loads(text)
        except ValueError as exc:
            return _error(None, PARSE_ERROR, "Parse error: {}".format(exc))
        return self.handle_message(message)

    def handle_message(self, message: Any) -> Optional[Any]:
        if isinstance(message, list):
            if not message:
                return _error(None, INVALID_REQUEST, "Invalid Request: empty batch")
            replies = [r for r in (self._handle_single(m) for m in message) if r is not None]
            return replies or None
        return self._handle_single(message)

    def _handle_single(self, message: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(message, dict):
            return _error(None, INVALID_REQUEST, "Invalid Request: expected an object")
        is_notification = "id" not in message
        msg_id = message.get("id")
        if msg_id is not None and (isinstance(msg_id, bool) or not isinstance(msg_id, (str, int, float))):
            return _error(None, INVALID_REQUEST, "Invalid Request: bad id")
        method = message.get("method")
        if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
            if is_notification and "method" not in message:
                return None  # stray response from the client: ignore
            return _error(msg_id, INVALID_REQUEST, "Invalid Request")
        if is_notification:
            if method == "notifications/initialized":
                self.initialized = True
            LOG.debug("notification %s", method)
            return None
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _error(msg_id, INVALID_PARAMS, "params must be an object")
        handler = self._methods.get(method)
        if handler is None:
            return _error(msg_id, METHOD_NOT_FOUND, "Method not found: {}".format(method))
        try:
            result = handler(params)
        except JsonRpcError as exc:
            return _error(msg_id, exc.code, exc.message, exc.data)
        except Exception as exc:  # never crash the server
            LOG.exception("internal error in %s", method)
            return _error(msg_id, INTERNAL_ERROR, "Internal error: {}".format(exc))
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    # -- lifecycle --------------------------------------------------------------

    def _initialize(self, params: Dict[str, Any]) -> Dict[str, Any]:
        LOG.debug("initialize from %s (protocol %s)", params.get("clientInfo"), params.get("protocolVersion"))
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
            "instructions": INSTRUCTIONS,
        }

    # -- helpers ----------------------------------------------------------------

    def _fetch_kw(self, args: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
        base = c.resolve_base_url(args.get("base_url") or self.base_url, allow_private=self.allow_private)
        return base, {"transport": self.transport, "timeout": args.get("timeout", self.timeout),
                      "allow_private": self.allow_private}

    def _catalog(self, base: str, kw: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        try:
            return c.parse_checkout_catalog(c.fetch_llms_txt(base, **kw)), None
        except c.B2BIntelError as exc:
            LOG.warning("could not load checkout catalog: %s", exc)
            return [], str(exc)

    def _preview(self, args: Dict[str, Any], dataset: str, filename: str,
                 fetch: Callable[..., List[Dict[str, Any]]], filt: Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]],
                 filters: Dict[str, Any]) -> Dict[str, Any]:
        base, kw = self._fetch_kw(args)
        rows = fetch(base, **kw)
        matched = filt(rows)
        catalog, catalog_error = self._catalog(base, kw)
        payload: Dict[str, Any] = {
            "dataset": dataset,
            "source": base + filename,
            "preview_rows": len(rows),
            "count": len(matched),
            "filters": filters,
            "rows": matched,
            "checkout": c.checkout_links(catalog, [dataset, "bundle", "pro_suite"]),
            "note": "Free preview = top-10 rows of today's run. The full daily pack (CSV + JSON) unlocks "
                    "instantly via the Base USDC checkout links above.",
        }
        if catalog_error:
            payload["checkout_error"] = catalog_error
        return payload

    # -- tools ------------------------------------------------------------------

    def call_tool(self, name: str, arguments: Any) -> Dict[str, Any]:
        if name not in _TOOL_INDEX:
            raise ToolArgumentError("unknown tool: {}".format(name))
        args = check_tool_arguments(name, arguments)
        if name == "b2b_intel_summary":
            base, kw = self._fetch_kw(args)
            manifest = c.fetch_manifest(base, **kw)
            catalog, error = self._catalog(base, kw)
            summary = c.build_summary(manifest, catalog, base)
            if error:
                summary["checkout_error"] = error
            return summary
        if name == "b2b_intel_catalog":
            base, kw = self._fetch_kw(args)
            raw = c.fetch_llms_txt(base, **kw)
            return {"source": base + c.LLMS_FILE, "packs": c.parse_checkout_catalog(raw), "llms_txt": raw}
        if name == "b2b_intel_recommend_pack":
            base, kw = self._fetch_kw(args)
            return c.fetch_recommendations(base, goal=args.get("goal") or "", max_budget_usd=args.get("max_budget_usd"),
                                           self_hosted=bool(args.get("self_hosted")), **kw)
        limit = args.get("limit", 10)
        if name == "b2b_intel_form_d_preview":
            f = {k: args.get(k) for k in ("min_score", "tech_only", "operating_only", "funding_tier", "state", "query")}
            return self._preview(args, "form_d", c.FORM_D_FILE, c.fetch_form_d_preview, lambda rows: c.filter_form_d(
                rows, min_score=f["min_score"] or 0, tech_only=bool(f["tech_only"]), funding_tier=f["funding_tier"],
                state=f["state"], query=f["query"], limit=limit, operating_only=bool(f["operating_only"])),
                dict(f, limit=limit))
        if name == "b2b_intel_tenders_preview":
            f = {k: args.get(k) for k in ("tech_only", "source", "min_value", "max_days_to_deadline", "query")}
            return self._preview(args, "gov_tenders", c.TENDERS_FILE, c.fetch_tenders_preview, lambda rows: c.filter_tenders(
                rows, tech_only=bool(f["tech_only"]), source=f["source"], min_value=f["min_value"] or 0.0,
                max_days_to_deadline=f["max_days_to_deadline"], query=f["query"], limit=limit), dict(f, limit=limit))
        f = {k: args.get(k) for k in ("growth_signal", "min_users", "min_rating", "query")}
        return self._preview(args, "cws", c.CWS_FILE, c.fetch_cws_preview, lambda rows: c.filter_cws(
            rows, growth_signal=f["growth_signal"], min_users=f["min_users"] or 0, min_rating=f["min_rating"] or 0.0,
            query=f["query"], limit=limit), dict(f, limit=limit))

    def _tools_call(self, params: Dict[str, Any]) -> Dict[str, Any]:
        name = params.get("name")
        try:
            if not isinstance(name, str) or not name:
                raise ToolArgumentError("tools/call requires a string 'name'")
            payload = self.call_tool(name, params.get("arguments"))
        except (ToolArgumentError, c.B2BIntelError) as exc:
            LOG.info("tool %s failed: %s", name, exc)
            return {"content": [{"type": "text", "text": "Error: {}".format(exc)}], "isError": True}
        except Exception as exc:  # defensive: report, never crash
            LOG.exception("tool %s crashed", name)
            return {"content": [{"type": "text", "text": "Error: unexpected failure: {}".format(exc)}], "isError": True}
        text = json.dumps(payload, indent=2, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": False}

    # -- resources --------------------------------------------------------------

    def _resources_read(self, params: Dict[str, Any]) -> Dict[str, Any]:
        uri = params.get("uri")
        if not isinstance(uri, str):
            raise JsonRpcError(INVALID_PARAMS, "resources/read requires a string 'uri'")
        if uri not in RESOURCE_URIS:
            raise JsonRpcError(INVALID_PARAMS, "Unknown resource: {}".format(uri))
        if uri == SCHEMA_URI:  # static, offline documentation
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": c.schema_markdown()}]}
        base, kw = self._fetch_kw({})
        try:
            if uri == "b2b-intel://manifest":
                mime, text = "application/json", json.dumps(c.fetch_manifest(base, **kw), indent=2, ensure_ascii=False)
            else:
                mime, text = "text/markdown", c.fetch_llms_txt(base, **kw)
        except c.B2BIntelError as exc:
            raise JsonRpcError(INTERNAL_ERROR, "Failed to read {}: {}".format(uri, exc))
        return {"contents": [{"uri": uri, "mimeType": mime, "text": text}]}

    # -- prompts ----------------------------------------------------------------

    def _prompts_get(self, params: Dict[str, Any]) -> Dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or name not in _PROMPT_INDEX:
            raise JsonRpcError(INVALID_PARAMS, "Unknown prompt: {}".format(name))
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise JsonRpcError(INVALID_PARAMS, "prompt arguments must be an object")
        for key, value in arguments.items():
            if not isinstance(value, str):
                raise JsonRpcError(INVALID_PARAMS, "prompt argument {!r} must be a string".format(key))
        args = {k: v.strip() for k, v in arguments.items() if v.strip()}
        return {"description": _PROMPT_INDEX[name]["description"],
                "messages": [{"role": "user", "content": {"type": "text", "text": _prompt_text(name, args)}}]}


def _brief_text(focus_arg: Optional[str]) -> str:
    raw = (focus_arg or "all").strip().casefold()
    focus = _FOCUS_ALIASES.get(raw, raw)
    if focus not in BRIEF_FOCUS:
        raise JsonRpcError(INVALID_PARAMS, "focus must be one of: {}".format(", ".join(BRIEF_FOCUS)))
    spec = BRIEF_FOCUS[focus]
    return (
        "Prepare a concise b2b-intel daily brief focused on {label}.\n"
        "1. Call the b2b_intel_summary tool: report the run date, schema_version (v6), verified record counts, the "
        "v6 classification metrics (e.g. form_d_operating_leads, form_d_b2b_icp_leads, gov_tech_tenders, "
        "cws_growth_signals) and any source_errors (a count of 0 means the source failed; never invent records).\n"
        "2. Call {calls}. For Form D, operating_only=true drops pooled investment funds, SPVs and feeders so only "
        "operating companies remain. Highlight the 3-5 most actionable preview rows with one line each on why they "
        "matter.\n"
        "3. Read the b2b-intel://schema resource and explain briefly which v5/v6 fields are only in the full pack "
        "(e.g. executives / primary_executive, is_b2b_icp, funding_completion_pct, is_operating_company, "
        "sec_website / sic_code / state_of_inc, opportunity_score, deduplicated tenders) versus the free 10-row "
        "preview. Leads with a sec_website can be enriched with web-intel-cli: "
        "`uvx --from git+https://github.com/tuonili/web-intel-cli.git web-intel audit <domain> --discover` "
        "(domain, tech stack and AI-readiness).\n"
        "4. Call the b2b_intel_recommend_pack tool with goal={goal!r} and recommend the single best-matching Base "
        "USDC pack: title, price, the checkout_url exactly as returned (never invent or reuse old links) and its "
        "unlocks. Mention the All-in-One Bundle or the self-hosted Pro Suite as alternatives when relevant.\n"
        "Only use facts returned by the tools."
    ).format(label=spec["label"], calls=spec["calls"], goal=spec["goal"])


def _prompt_text(name: str, args: Dict[str, str]) -> str:
    if name == "b2b_intel_brief":
        return _brief_text(args.get("focus"))
    if name == "daily_funded_prospects":
        score = args.get("min_score", "60")
        if not re.fullmatch(r"\d{1,3}", score) or int(score) > 100:
            raise JsonRpcError(INVALID_PARAMS, "min_score must be an integer between 0 and 100")
        call = "min_score={}".format(int(score))
        if "state" in args:
            call += ", state={!r}".format(args["state"])
        call += ", operating_only=true"
        return (
            "Call the b2b_intel_form_d_preview tool with {call}. Using today's SEC Form D filings, build a ranked "
            "B2B prospect list: for each company give the name, industry group, location, amount raised vs. "
            "offered, funding tier and lead_score, plus one sentence on why it is (or is not) a good outbound "
            "target this week. Flag tech companies first. operating_only=true keeps only operating companies "
            "(pooled investment funds, SPVs and feeders are dropped). Full-pack leads with a sec_website can be "
            "enriched with web-intel-cli: `uvx --from git+https://github.com/tuonili/web-intel-cli.git web-intel "
            "audit <domain> --discover`. Finish with the checkout link for the full daily "
            "SEC Form D pack and the $29 Pro Self-Hosted Suite returned by the tool."
        ).format(call=call)
    if name == "gov_it_rfp_triage":
        call = "tech_only=true" + (", source={!r}".format(args["source"]) if "source" in args else "")
        return (
            "Call the b2b_intel_tenders_preview tool with {call}. Triage today's technology government tenders: "
            "group them by urgency (days_to_deadline <= 14, 15-30, > 30), show buyer, value and currency, and "
            "recommend a bid / no-bid with a one-line rationale. If nothing matches, call it again without "
            "tech_only and pick the closest IT-adjacent tenders. Finish with the checkout link for the full "
            "Government Procurement Radar pack returned by the tool."
        ).format(call=call)
    return (
        "Call the b2b_intel_cws_preview tool with growth_signal='underserved_niche', then again with "
        "growth_signal='emerging'. Identify Chrome extension niches where demand (users) is proven but quality "
        "(rating) is weak or competition is thin. For the top 3 opportunities give the niche, evidence from the "
        "rows, and a differentiated product idea. Finish with the checkout link for the full Chrome Extension "
        "Market Signals pack returned by the tool."
    )


def _error(msg_id: Any, code: int, message: str, data: Any = None) -> Dict[str, Any]:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": msg_id, "error": err}


# ----------------------------------------------------------------------------- stdio framing

_HEADER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*:")


class _Reader:
    """Line/byte reader over a text or binary stream (prefers ``.buffer`` for exact Content-Length)."""

    def __init__(self, stream: Any) -> None:
        self.stream = getattr(stream, "buffer", None) or stream

    @staticmethod
    def _text(data: Any) -> str:
        return data.decode("utf-8", errors="replace") if isinstance(data, (bytes, bytearray)) else data

    def readline(self) -> Optional[str]:
        data = self.stream.readline()
        return self._text(data) if data else None

    def read(self, size: int) -> Optional[str]:
        chunks: List[Any] = []
        remaining = size
        while remaining > 0:
            data = self.stream.read(remaining)
            if not data:
                return None
            chunks.append(data)
            remaining -= len(data)
        if not chunks:
            return ""
        joined = b"".join(chunks) if isinstance(chunks[0], (bytes, bytearray)) else "".join(chunks)
        return self._text(joined)


def read_messages(stream: Any):
    """Yield raw JSON payload strings from NDJSON or ``Content-Length`` framed input."""
    reader = _Reader(stream)
    while True:
        line = reader.readline()
        if line is None:
            return
        stripped = line.strip()
        if not stripped:
            continue
        if stripped[0] in "{[" or not _HEADER.match(stripped):
            yield stripped
            continue
        headers: Dict[str, str] = {}
        while True:
            key, _, value = stripped.partition(":")
            headers[key.strip().lower()] = value.strip()
            nxt = reader.readline()
            if nxt is None:
                return
            stripped = nxt.strip()
            if not stripped:
                break
        try:
            length = int(headers.get("content-length", ""))
        except ValueError:
            LOG.warning("dropping frame with invalid Content-Length header: %r", headers)
            yield ""  # produces a parse error reply
            continue
        body = reader.read(max(0, length))
        if body is None:
            return
        yield body


def serve(stdin: Optional[Any] = None, stdout: Optional[TextIO] = None, **server_kwargs: Any) -> int:
    """Run the stdio loop until EOF. Returns a process exit code."""
    inp = stdin if stdin is not None else sys.stdin
    out = stdout if stdout is not None else sys.stdout
    server = MCPServer(**server_kwargs)
    LOG.debug("%s %s MCP server ready (protocol %s)", SERVER_NAME, __version__, PROTOCOL_VERSION)
    try:
        for payload in read_messages(inp):
            response = server.handle_text(payload)
            if response is None:
                continue
            out.write(json.dumps(response, separators=(",", ":")) + "\n")
            out.flush()
    except KeyboardInterrupt:
        LOG.debug("interrupted")
    except BrokenPipeError:
        LOG.debug("client closed stdout")
    LOG.debug("stdin closed, shutting down")
    return 0

"""Zero-dependency client for the public b2b-intel storefront artifacts.

Only public GitHub Pages files are consumed: ``manifest.json``, ``llms.txt``
and the three ``sample_*_preview.csv`` previews. Checkout links are never
hardcoded here; they are parsed live from ``llms.txt``.
"""

from __future__ import annotations

import csv
import http.client
import io
import ipaddress
import json
import logging
import math
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Union

from . import __version__

LOG = logging.getLogger("b2b_intel_mcp.client")

DEFAULT_BASE_URL = "https://tuonili.github.io/b2b-intel/"
DEFAULT_TIMEOUT = 15
USER_AGENT = "b2b-intel-mcp/{} (+https://github.com/tuonili/b2b-intel)".format(__version__)
ENV_BASE_URL = "B2B_INTEL_BASE_URL"
ENV_ALLOW_PRIVATE = "B2B_INTEL_ALLOW_PRIVATE_NETWORK"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5

MANIFEST_FILE = "manifest.json"
LLMS_FILE = "llms.txt"
FORM_D_FILE = "sample_form_d_preview.csv"
TENDERS_FILE = "sample_gov_tenders_preview.csv"
CWS_FILE = "sample_cws_preview.csv"

Transport = Callable[[str], str]
IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]
Row = Dict[str, Any]


class B2BIntelError(Exception):
    """Base class for all b2b-intel-mcp errors."""


class UnsafeURLError(B2BIntelError, ValueError):
    """Raised when a URL is malformed or points at a non-public host."""


class FetchError(B2BIntelError):
    """Raised when a public artifact cannot be fetched."""


class ParseError(B2BIntelError):
    """Raised when a public artifact cannot be parsed."""


_TRUTHY = frozenset({"1", "true", "yes", "y", "t", "on"})


def env_allows_private(environ: Optional[Mapping[str, str]] = None) -> bool:
    """True when ``B2B_INTEL_ALLOW_PRIVATE_NETWORK`` is set to a truthy value (e.g. ``1``)."""
    env = os.environ if environ is None else environ
    return str(env.get(ENV_ALLOW_PRIVATE, "")).strip().lower() in _TRUTHY


# ----------------------------------------------------------------------------- URL safety

_LOCAL_HOSTNAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa")
_EXTRA_BLOCKED = tuple(
    ipaddress.ip_network(n) for n in ("0.0.0.0/8", "100.64.0.0/10", "192.0.0.0/24", "198.18.0.0/15")
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_IPV4_LEGACY = re.compile(r"^(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+)){0,3}$", re.IGNORECASE)
_BAD_URL_CHARS = re.compile(r"[\x00-\x20\x7f\\]")


def parse_ip_literal(host: str) -> Optional[IPAddress]:
    """Return the IP a host literal denotes, including legacy IPv4 forms like ``127.1`` or ``0x7f000001``."""
    candidate = (host or "").strip().strip("[]").split("%", 1)[0].rstrip(".")
    if not candidate:
        return None
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        pass
    if _IPV4_LEGACY.match(candidate):
        try:
            return ipaddress.IPv4Address(socket.inet_aton(candidate))
        except (OSError, ValueError):
            return None
    return None


def is_unsafe_ip(ip: IPAddress) -> bool:
    """True for loopback, private (RFC 1918/ULA), link-local, CGNAT, multicast, reserved or unspecified IPs."""
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in _NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is None and ip.teredo:
            embedded = ip.teredo[1]
        if embedded is not None:
            return is_unsafe_ip(embedded)
        if ip.is_site_local:
            return True
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    ):
        return True
    return any(ip.version == net.version and ip in net for net in _EXTRA_BLOCKED)


def is_local_hostname(host: str) -> bool:
    """True for ``localhost``, ``*.local``, ``*.internal`` and single-label (search-domain) names."""
    name = (host or "").strip().rstrip(".").lower()
    if not name or name in _LOCAL_HOSTNAMES or name.endswith(_LOCAL_SUFFIXES):
        return True
    return "." not in name


def _check_host(host: str) -> None:
    ip = parse_ip_literal(host)
    if ip is not None:
        if is_unsafe_ip(ip):
            raise UnsafeURLError("refusing non-public address {} (set {}=1 to allow)".format(host, ENV_ALLOW_PRIVATE))
        return
    if is_local_hostname(host):
        raise UnsafeURLError("refusing local hostname {!r} (set {}=1 to allow)".format(host, ENV_ALLOW_PRIVATE))


def _split_checked(url: Any, allow_private: bool) -> urllib.parse.SplitResult:
    if not isinstance(url, str) or not url.strip():
        raise UnsafeURLError("URL must be a non-empty string")
    url = url.strip()
    if _BAD_URL_CHARS.search(url):
        raise UnsafeURLError("URL must not contain whitespace, backslashes or control characters")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in ("http", "https"):
        raise UnsafeURLError("URL must use http:// or https:// (got {!r})".format(url))
    if not parts.hostname:
        raise UnsafeURLError("URL must include a host (got {!r})".format(url))
    try:
        parts.port
    except ValueError as exc:
        raise UnsafeURLError("invalid port in URL {!r}".format(url)) from exc
    if parts.username is not None or parts.password is not None:
        raise UnsafeURLError("credentials in URLs are not allowed")
    if not (allow_private or env_allows_private()):
        _check_host(parts.hostname)
    return parts


def _netloc(parts: urllib.parse.SplitResult) -> str:
    host = parts.hostname or ""
    netloc = "[{}]".format(host) if ":" in host else host
    return netloc + (":{}".format(parts.port) if parts.port is not None else "")


def validate_base_url(url: str, *, allow_private: bool = False) -> str:
    """Validate a storefront base URL and return it normalised (lower-case scheme/host, trailing ``/``).

    Only ``http``/``https`` URLs with a public host are accepted unless ``allow_private``
    is true or ``B2B_INTEL_ALLOW_PRIVATE_NETWORK=1`` is set. Raises :class:`UnsafeURLError`.
    """
    parts = _split_checked(url, allow_private)
    path = parts.path or "/"
    if not path.endswith("/"):
        path += "/"
    return urllib.parse.urlunsplit((parts.scheme.lower(), _netloc(parts), path, "", ""))


def validate_url(url: str, *, allow_private: bool = False) -> str:
    """Validate a full fetch/redirect URL (path and query kept, fragment dropped)."""
    parts = _split_checked(url, allow_private)
    return urllib.parse.urlunsplit((parts.scheme.lower(), _netloc(parts), parts.path or "/", parts.query, ""))


def check_resolved_host(host: str, port: Optional[int] = None, *, allow_private: bool = False) -> None:
    """Resolve ``host`` and refuse it if any address is non-public (DNS-based SSRF guard)."""
    if allow_private or env_allows_private() or parse_ip_literal(host) is not None:
        return
    try:
        infos = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise FetchError("DNS resolution failed for {}: {}".format(host, exc)) from exc
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        except ValueError:
            continue
        if is_unsafe_ip(ip):
            raise UnsafeURLError("{} resolves to non-public address {}".format(host, ip))


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validates every redirect target (scheme, host, resolved IPs) before following it."""

    max_redirections = MAX_REDIRECTS

    def __init__(self, allow_private: bool = False) -> None:
        super().__init__()
        self.allow_private = allow_private

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        target = urllib.parse.urljoin(req.full_url, newurl)
        try:
            safe = validate_url(target, allow_private=self.allow_private)
            parts = urllib.parse.urlsplit(safe)
            check_resolved_host(parts.hostname or "", parts.port, allow_private=self.allow_private)
        except UnsafeURLError as exc:
            raise FetchError("refusing unsafe redirect to {}: {}".format(target, exc)) from exc
        LOG.debug("redirect %s -> %s", req.full_url, safe)
        return super().redirect_request(req, fp, code, msg, headers, safe)


def make_urllib_transport(timeout: float = DEFAULT_TIMEOUT, *, allow_private: bool = False) -> Transport:
    """Build the default stdlib transport (SSRF-checked, redirect-checked, size-capped)."""
    allow = bool(allow_private or env_allows_private())
    opener = urllib.request.build_opener(SafeRedirectHandler(allow))

    def transport(url: str) -> str:
        safe = validate_url(url, allow_private=allow)
        parts = urllib.parse.urlsplit(safe)
        check_resolved_host(parts.hostname or "", parts.port, allow_private=allow)
        request = urllib.request.Request(safe, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
        LOG.debug("GET %s (timeout=%ss)", safe, timeout)
        try:
            with opener.open(request, timeout=timeout) as response:
                data = response.read(MAX_RESPONSE_BYTES + 1)
                charset = response.headers.get_content_charset() or "utf-8"
        except B2BIntelError:
            raise
        except urllib.error.HTTPError as exc:
            raise FetchError("HTTP {} fetching {}".format(exc.code, safe)) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, B2BIntelError):
                raise exc.reason
            raise FetchError("failed to fetch {}: {}".format(safe, exc.reason)) from exc
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise FetchError("failed to fetch {}: {}".format(safe, exc)) from exc
        if len(data) > MAX_RESPONSE_BYTES:
            raise FetchError("response from {} exceeds {} bytes".format(safe, MAX_RESPONSE_BYTES))
        try:
            return data.decode(charset, errors="replace")
        except LookupError:
            return data.decode("utf-8", errors="replace")

    return transport


# ----------------------------------------------------------------------------- fetching


def resolve_base_url(base_url: Optional[str] = None, *, allow_private: bool = False) -> str:
    """``base_url`` > ``$B2B_INTEL_BASE_URL`` > :data:`DEFAULT_BASE_URL`, validated."""
    candidate = base_url or os.environ.get(ENV_BASE_URL, "").strip() or DEFAULT_BASE_URL
    return validate_base_url(candidate, allow_private=allow_private)


def fetch_text(
    filename: str,
    base_url: Optional[str] = None,
    *,
    transport: Optional[Transport] = None,
    timeout: float = DEFAULT_TIMEOUT,
    allow_private: bool = False,
) -> str:
    """Fetch ``filename`` relative to the validated storefront base URL."""
    url = urllib.parse.urljoin(resolve_base_url(base_url, allow_private=allow_private), filename)
    fetch = transport if transport is not None else make_urllib_transport(timeout, allow_private=allow_private)
    try:
        body = fetch(url)
    except B2BIntelError:
        raise
    except Exception as exc:  # injected transports may raise anything
        raise FetchError("failed to fetch {}: {}".format(url, exc)) from exc
    if isinstance(body, (bytes, bytearray)):
        body = bytes(body).decode("utf-8", errors="replace")
    if not isinstance(body, str):
        raise FetchError("transport returned {} for {}, expected str".format(type(body).__name__, url))
    return body


def parse_manifest(text: str) -> Dict[str, Any]:
    try:
        data = json.loads(text.lstrip("﻿"))
    except ValueError as exc:
        raise ParseError("manifest.json is not valid JSON: {}".format(exc)) from exc
    if not isinstance(data, dict):
        raise ParseError("manifest.json must contain a JSON object")
    return data


def fetch_manifest(base_url: Optional[str] = None, *, transport: Optional[Transport] = None,
                   timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> Dict[str, Any]:
    """Fetch and parse ``manifest.json``."""
    return parse_manifest(fetch_text(MANIFEST_FILE, base_url, transport=transport, timeout=timeout,
                                     allow_private=allow_private))


def fetch_llms_txt(base_url: Optional[str] = None, *, transport: Optional[Transport] = None,
                   timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> str:
    """Fetch the raw ``llms.txt`` catalog."""
    return fetch_text(LLMS_FILE, base_url, transport=transport, timeout=timeout, allow_private=allow_private)


# ----------------------------------------------------------------------------- safe converters


def to_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        if isinstance(value, (bool, int, float)):
            number = float(value)
        else:
            text = str(value).strip().replace(",", "").replace("_", "").strip("$£€ ")
            if not text:
                return None
            number = float(text)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def to_float(value: Any, default: float = 0.0) -> float:
    number = to_optional_float(value)
    return default if number is None else number


def to_optional_int(value: Any) -> Optional[int]:
    number = to_optional_float(value)
    return None if number is None else int(number)


def to_int(value: Any, default: int = 0) -> int:
    number = to_optional_int(value)
    return default if number is None else number


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return value is not None and str(value).strip().lower() in _TRUTHY


# ----------------------------------------------------------------------------- CSV previews


def parse_csv_rows(text: str) -> List[Row]:
    """Parse CSV text into dicts with stripped keys/values (BOM, blank rows and ragged rows tolerated)."""
    if not isinstance(text, str):
        raise ParseError("CSV payload must be text")
    body = text.lstrip("﻿")
    rows: List[Row] = []
    if not body.strip():
        return rows
    try:
        for raw in csv.DictReader(io.StringIO(body)):
            row = {str(k).strip(): (v.strip() if isinstance(v, str) else "") for k, v in raw.items() if k is not None}
            if any(v != "" for v in row.values()):
                rows.append(row)
    except csv.Error as exc:
        raise ParseError("invalid CSV: {}".format(exc)) from exc
    return rows


def _convert(rows: List[Row], *, floats: Sequence[str] = (), ints: Sequence[str] = (),
             optional_ints: Sequence[str] = (), bools: Sequence[str] = ()) -> List[Row]:
    for row in rows:
        for key in floats:
            if key in row:
                row[key] = to_float(row[key])
        for key in ints:
            if key in row:
                row[key] = to_int(row[key])
        for key in optional_ints:
            if key in row:
                row[key] = to_optional_int(row[key])
        for key in bools:
            if key in row:
                row[key] = to_bool(row[key])
    return rows


def parse_form_d_csv(text: str) -> List[Row]:
    return _convert(parse_csv_rows(text), floats=("total_offering_amount", "total_amount_sold"),
                    ints=("lead_score",), bools=("is_tech",))


def parse_tenders_csv(text: str) -> List[Row]:
    return _convert(parse_csv_rows(text), floats=("value_amount",), optional_ints=("days_to_deadline",),
                    bools=("is_tech_tender",))


def parse_cws_csv(text: str) -> List[Row]:
    return _convert(parse_csv_rows(text), ints=("users",), floats=("rating",))


def fetch_form_d_preview(base_url: Optional[str] = None, *, transport: Optional[Transport] = None,
                         timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> List[Row]:
    """Fetch ``sample_form_d_preview.csv`` (amounts -> float, lead_score -> int, is_tech -> bool)."""
    return parse_form_d_csv(fetch_text(FORM_D_FILE, base_url, transport=transport, timeout=timeout,
                                       allow_private=allow_private))


def fetch_tenders_preview(base_url: Optional[str] = None, *, transport: Optional[Transport] = None,
                          timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> List[Row]:
    """Fetch ``sample_gov_tenders_preview.csv`` (value -> float, days -> int|None, is_tech_tender -> bool)."""
    return parse_tenders_csv(fetch_text(TENDERS_FILE, base_url, transport=transport, timeout=timeout,
                                        allow_private=allow_private))


def fetch_cws_preview(base_url: Optional[str] = None, *, transport: Optional[Transport] = None,
                      timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> List[Row]:
    """Fetch ``sample_cws_preview.csv`` (users -> int, rating -> float)."""
    return parse_cws_csv(fetch_text(CWS_FILE, base_url, transport=transport, timeout=timeout,
                                    allow_private=allow_private))


# ----------------------------------------------------------------------------- checkout catalog

CHECKOUT_HOSTS = frozenset({"shieldz.cash", "www.shieldz.cash"})
CHECKOUT_PREFIX = "/unlock/"
_LINK = re.compile(r"^\s*[-*+]\s+\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)(?P<rest>.*)$")
_LABEL_PRICE = re.compile(
    r"^(?P<title>.*?)\s*[—–|-]+\s*\$\s*(?P<price>[0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:USDC|USD)?\s*$",
    re.IGNORECASE,
)
_PACK_ID = re.compile(r"^[A-Za-z0-9_-]{4,128}$")


def categorize_pack(title: str) -> str:
    t = (title or "").lower()
    if "suite" in t or "self-hosted" in t:
        return "pro_suite"
    if "bundle" in t or "all-in-one" in t:
        return "bundle"
    if "form d" in t:
        return "form_d"
    if "tender" in t or "procurement" in t:
        return "gov_tenders"
    if "chrome" in t or "extension" in t:
        return "cws"
    return "other"


def parse_checkout_catalog(llms_text: str) -> List[Dict[str, Any]]:
    """Extract checkout entries from ``llms.txt`` markdown bullets.

    Recognises ``- [Title — $Price USDC](https://shieldz.cash/unlock/<id>): description`` and returns
    dicts with ``title``, ``price_usd``, ``checkout_url``, ``description``, ``pack_id`` (plus
    ``currency`` and ``category``). Links to any other host or path are ignored; duplicates are dropped.
    """
    if not isinstance(llms_text, str):
        return []
    entries: List[Dict[str, Any]] = []
    seen = set()
    for line in llms_text.splitlines():
        match = _LINK.match(line)
        if not match:
            continue
        url = match.group("url").strip()
        parts = urllib.parse.urlsplit(url)
        if parts.scheme.lower() != "https" or (parts.hostname or "").lower() not in CHECKOUT_HOSTS:
            continue
        if not parts.path.startswith(CHECKOUT_PREFIX) or "@" in parts.netloc:
            continue
        pack_id = parts.path[len(CHECKOUT_PREFIX):].strip("/")
        if not _PACK_ID.match(pack_id) or pack_id in seen:
            continue
        seen.add(pack_id)
        label = match.group("label").strip()
        priced = _LABEL_PRICE.match(label)
        title = priced.group("title").strip() if priced else label
        price = to_optional_float(priced.group("price")) if priced else None
        description = re.sub(r"^\s*[:—–-]+\s*", "", match.group("rest")).strip()
        entries.append({
            "title": title,
            "price_usd": price,
            "currency": "USDC",
            "checkout_url": "https://shieldz.cash{}{}".format(CHECKOUT_PREFIX, pack_id),
            "description": description,
            "pack_id": pack_id,
            "category": categorize_pack(title),
        })
    return entries


def checkout_links(catalog: Iterable[Mapping[str, Any]], categories: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """Compact ``{title, price_usd, checkout_url}`` list, optionally restricted to categories."""
    wanted = set(categories) if categories else None
    return [
        {"title": e.get("title"), "price_usd": e.get("price_usd"), "checkout_url": e.get("checkout_url")}
        for e in catalog
        if wanted is None or e.get("category") in wanted
    ]


# ----------------------------------------------------------------------------- filtering


def _norm(value: Any) -> str:
    return "" if value is None else str(value).strip().casefold()


def _key(value: Any) -> str:
    return re.sub(r"[\s\-]+", "_", _norm(value))


def _matches_query(row: Mapping[str, Any], query: Optional[str], fields: Sequence[str]) -> bool:
    needle = _norm(query)
    if not needle:
        return True
    return any(needle in _norm(row.get(field)) for field in fields)


def _apply_limit(rows: List[Row], limit: Optional[int]) -> List[Row]:
    if limit is None:
        return rows
    return rows[: max(0, int(limit))]


def filter_form_d(rows: Iterable[Mapping[str, Any]], *, min_score: Optional[int] = 0, tech_only: bool = False,
                  funding_tier: Optional[str] = None, state: Optional[str] = None,
                  query: Optional[str] = None, limit: Optional[int] = 10) -> List[Row]:
    """Filter Form D preview rows (case-insensitive, ``None``-safe). ``limit=None`` returns all matches."""
    floor = to_int(min_score)
    tier = _key(funding_tier)
    st = _norm(state)
    out: List[Row] = []
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        if to_int(row.get("lead_score")) < floor:
            continue
        if tech_only and not to_bool(row.get("is_tech")):
            continue
        if tier and _key(row.get("funding_tier")) != tier:
            continue
        if st and _norm(row.get("state")) != st:
            continue
        if not _matches_query(row, query, ("company_name", "industry_group", "city", "state", "funding_tier")):
            continue
        out.append(dict(row))
    return _apply_limit(out, limit)


def filter_tenders(rows: Iterable[Mapping[str, Any]], *, tech_only: bool = False, source: Optional[str] = None,
                   min_value: Optional[float] = 0.0, max_days_to_deadline: Optional[int] = None,
                   query: Optional[str] = None, limit: Optional[int] = 10) -> List[Row]:
    """Filter tender preview rows. ``source`` is a case-insensitive substring (``uk`` matches both UK feeds)."""
    floor = to_float(min_value)
    src = _key(source)
    out: List[Row] = []
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        if tech_only and not to_bool(row.get("is_tech_tender")):
            continue
        if src and src not in _key(row.get("source")):
            continue
        if floor > 0 and to_float(row.get("value_amount")) < floor:
            continue
        if max_days_to_deadline is not None:
            days = to_optional_int(row.get("days_to_deadline"))
            if days is None or days > int(max_days_to_deadline):
                continue
        if not _matches_query(row, query, ("title", "buyer", "source", "currency")):
            continue
        out.append(dict(row))
    return _apply_limit(out, limit)


def filter_cws(rows: Iterable[Mapping[str, Any]], *, growth_signal: Optional[str] = None,
               min_users: Optional[int] = 0, min_rating: Optional[float] = 0.0,
               query: Optional[str] = None, limit: Optional[int] = 10) -> List[Row]:
    """Filter Chrome Web Store preview rows (case-insensitive, ``None``-safe)."""
    signal = _key(growth_signal)
    users_floor = to_int(min_users)
    rating_floor = to_float(min_rating)
    out: List[Row] = []
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        if signal and _key(row.get("growth_signal")) != signal:
            continue
        if to_int(row.get("users")) < users_floor:
            continue
        if to_float(row.get("rating")) < rating_floor:
            continue
        if not _matches_query(row, query, ("name", "category", "query_matched", "growth_signal")):
            continue
        out.append(dict(row))
    return _apply_limit(out, limit)


# ----------------------------------------------------------------------------- summary


def build_summary(manifest: Mapping[str, Any], catalog: Sequence[Mapping[str, Any]], base_url: str) -> Dict[str, Any]:
    """Combine the manifest with parsed checkout links into one JSON-friendly summary."""
    return {
        "storefront": base_url,
        "llms_txt": urllib.parse.urljoin(base_url, LLMS_FILE),
        "run_date": manifest.get("run_date"),
        "generated_at_utc": manifest.get("generated_at_utc"),
        "schema_version": manifest.get("schema_version"),
        "counts": manifest.get("counts", {}),
        "classification": manifest.get("classification", {}),
        "source_errors": manifest.get("source_errors", {}),
        "manifest": dict(manifest),
        "checkout": [dict(e) for e in catalog],
    }


def fetch_summary(base_url: Optional[str] = None, *, transport: Optional[Transport] = None,
                  timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> Dict[str, Any]:
    """Fetch ``manifest.json`` + ``llms.txt`` and return :func:`build_summary`."""
    base = resolve_base_url(base_url, allow_private=allow_private)
    kw = dict(transport=transport, timeout=timeout, allow_private=allow_private)
    manifest = fetch_manifest(base, **kw)  # type: ignore[arg-type]
    catalog = parse_checkout_catalog(fetch_llms_txt(base, **kw))  # type: ignore[arg-type]
    return build_summary(manifest, catalog, base)


# ----------------------------------------------------------------------------- v5 schema

SCHEMA_VERSION = "v5"
PREVIEW_ROWS = 10

# (name, type, since, description) -- mirrors the public schema documented in llms.txt.
DATASET_SCHEMAS: List[Dict[str, Any]] = [
    {
        "category": "form_d",
        "dataset": "form_d_funded_leads",
        "title": "SEC Form D funded leads",
        "label": "Form D startups",
        "preview_file": FORM_D_FILE,
        "count_key": "form_d_leads",
        "preview_columns": ("company_name", "industry_group", "city", "state", "phone", "total_offering_amount",
                            "total_amount_sold", "sec_filing_url", "is_tech", "funding_tier", "lead_score"),
        "full_pack_only": ("executives", "primary_executive"),
        "fields": (
            ("company_name", "string", "", "issuer name as filed"),
            ("cik", "string", "", "SEC Central Index Key, leading zeros stripped"),
            ("accession_number", "string", "", "SEC filing accession number"),
            ("industry_group", "string", "", "Form D industry group, e.g. Other Technology"),
            ("entity_type", "string", "", "e.g. Corporation, Limited Liability Company"),
            ("year_of_inc", "string", "", "year of incorporation, when disclosed"),
            ("city", "string", "", "issuer city"),
            ("state", "string", "", "issuer state / region"),
            ("zip_code", "string", "", "issuer ZIP code"),
            ("phone", "string", "", "issuer business phone number from the filing"),
            ("date_of_first_sale", "string", "", "YYYY-MM-DD, when disclosed"),
            ("total_offering_amount", "number", "", "USD; 0 when filed as Indefinite"),
            ("total_amount_sold", "number", "", "USD"),
            ("total_remaining", "string", "", "remaining amount as filed (number or Indefinite)"),
            ("investor_count", "integer", "", "investors already invested"),
            ("executives", "list of strings", "", "related persons named in the filing"),
            ("sec_filing_url", "string", "", "public EDGAR filing index URL"),
            ("is_tech", "boolean", "v4", "technology / software / AI / biotech / fintech keyword match"),
            ("funding_tier", "string", "v4", "growth, series_a_b, seed or undisclosed"),
            ("lead_score", "integer 0-100", "v4", "deterministic outbound lead score"),
            ("sec_cik_url", "string", "v5", "public EDGAR company page for the CIK"),
            ("primary_executive", "string", "v5", "first related person named in the filing"),
            ("executive_count", "integer", "v5", "number of related persons in the filing"),
            ("funding_completion_pct", "number 0-100", "v5", "total_amount_sold / total_offering_amount x 100, capped"),
            ("is_b2b_icp", "boolean", "v5", "tech, money sold and not a pooled investment vehicle"),
        ),
        "v5_changes": ("buyer-value fields `sec_cik_url`, `primary_executive`, `executive_count`, "
                       "`funding_completion_pct` and `is_b2b_icp`",),
        "notes": ("Sort order: `lead_score` desc, then `total_amount_sold` desc.",),
    },
    {
        "category": "gov_tenders",
        "dataset": "gov_tenders_digest",
        "title": "Government procurement tenders",
        "label": "gov tenders",
        "preview_file": TENDERS_FILE,
        "count_key": "gov_tenders",
        "preview_columns": ("source", "title", "buyer", "value_amount", "currency", "deadline", "days_to_deadline",
                            "is_tech_tender"),
        "full_pack_only": (),
        "fields": (
            ("source", "string", "", "UK_CONTRACTS_FINDER, UK_FIND_A_TENDER, EU_TED or US_SAM_GOV"),
            ("country", "string", "", "UK, US or the TED buyer country code"),
            ("title", "string", "", "notice title"),
            ("buyer", "string", "", "contracting authority"),
            ("value_amount", "number", "", "0 when no value is published"),
            ("currency", "string", "", "currency code"),
            ("reference", "string", "", "upstream notice / tender id"),
            ("published_at", "string", "", "ISO-8601 publication time"),
            ("deadline", "string", "", "ISO-8601 deadline; may be empty"),
            ("notice_url", "string", "", "public notice page"),
            ("days_to_deadline", "integer or null", "v4", "whole days from the run date to the deadline"),
            ("is_tech_tender", "boolean", "v4 (v5 precision)", "IT / ICT / software / cloud / AI / cybersecurity tender"),
            ("description", "string", "v4", "tender description where the source provides one"),
        ),
        "v5_changes": ("cross-portal deduplication (`dedupe_gov_tenders`): same title + buyer + deadline day merged, "
                       "richer record kept",
                       "higher-precision `is_tech_tender` (procurement boilerplate ignored)"),
        "notes": ("Sort order: `value_amount` desc, then soonest `deadline`; expired notices are dropped.",),
    },
    {
        "category": "cws",
        "dataset": "cws_market_signals",
        "title": "Chrome Web Store market signals",
        "label": "Chrome extensions",
        "preview_file": CWS_FILE,
        "count_key": "cws_signals",
        "preview_columns": ("name", "category", "users", "rating", "query_matched", "store_url", "growth_signal"),
        "full_pack_only": (),
        "fields": (
            ("name", "string", "", "listing name"),
            ("category", "string", "", "store category"),
            ("users", "integer", "", "installed users"),
            ("rating", "number 0-5", "", "average rating"),
            ("rating_count", "integer", "", "number of ratings"),
            ("item_id", "string", "", "32-char extension id"),
            ("store_url", "string", "", "public listing URL"),
            ("summary", "string", "", "short listing description"),
            ("query_matched", "string", "", "search queries that surfaced the listing"),
            ("growth_signal", "string", "v4", "high_velocity, underserved_niche, emerging or standard"),
            ("opportunity_score", "integer 0-100", "v5", "reach + underserved replacement + proven demand + reviews"),
        ),
        "v5_changes": ("`opportunity_score` (0-100) for every listing",),
        "notes": (),
    },
]


def dataset_schema(category: str) -> Optional[Dict[str, Any]]:
    """Return the :data:`DATASET_SCHEMAS` entry for ``form_d``, ``gov_tenders`` or ``cws``."""
    return next((d for d in DATASET_SCHEMAS if d["category"] == category), None)


def _codes(names: Iterable[str]) -> str:
    return ", ".join("`{}`".format(n) for n in names)


def _field_groups(ds: Mapping[str, Any]) -> Dict[str, List[str]]:
    preview = set(ds["preview_columns"])
    private = set(ds["full_pack_only"])
    groups: Dict[str, List[str]] = {"private": [], "v5": [], "extra": []}
    for name, _ftype, since, _desc in ds["fields"]:
        if name in private:
            groups["private"].append(name)
        elif name in preview:
            continue
        elif since.startswith("v5"):
            groups["v5"].append(name)
        else:
            groups["extra"].append(name)
    return groups


def schema_markdown() -> str:
    """Markdown documentation of the v5 schemas of all three datasets (preview vs. full-pack fields)."""
    lines = [
        "# b2b-intel data schema ({})".format(SCHEMA_VERSION),
        "",
        "Three daily datasets built only from official public records. The free previews (`sample_*_preview.csv`) "
        "carry the top {} rows and a subset of columns; the full daily packs (CSV + JSON + `executive_brief.md` + "
        "`manifest.json`) carry every field below. All v4 files and preview columns are unchanged in v5.".format(
            PREVIEW_ROWS),
        "",
    ]
    for ds in DATASET_SCHEMAS:
        preview = set(ds["preview_columns"])
        private = set(ds["full_pack_only"])
        lines += [
            "## {} (`{}`)".format(ds["title"], ds["dataset"]),
            "",
            "- Free preview: `{}` (top {} rows)".format(ds["preview_file"], PREVIEW_ROWS),
            "- Preview columns: {}".format(_codes(ds["preview_columns"])),
            "- `manifest.json` count key: `counts.{}`".format(ds["count_key"]),
            "",
            "| Field | Type | Since | Availability | Description |",
            "| --- | --- | --- | --- | --- |",
        ]
        for name, ftype, since, desc in ds["fields"]:
            if name in private:
                where = "full pack only (never in previews)"
            elif name in preview:
                where = "preview + full pack"
            else:
                where = "full pack"
            lines.append("| `{}` | {} | {} | {} | {} |".format(name, ftype, since or "-", where, desc))
        lines.append("")
        lines += ["- v5: {}".format(change) for change in ds.get("v5_changes", ())]
        lines += ["- {}".format(note) for note in ds.get("notes", ())]
        lines.append("")
    lines += [
        "## Full-pack only fields",
        "",
        "`executives` and `primary_executive` (Form D related persons) are only shipped in the paid full pack and are "
        "never published in the free previews. Every other field marked `full pack` is also absent from the previews.",
        "",
        "## Classification summary (`manifest.json`)",
        "",
        "`classification` carries `form_d_tech_leads`, `form_d_funding_tiers`, `gov_tech_tenders`, "
        "`cws_growth_signals` and the v5 `form_d_b2b_icp_leads`. A count of 0 in `counts` means the source failed or "
        "returned nothing; records are never fabricated or backfilled.",
        "",
    ]
    return "\n".join(lines)


def manifest_record_count(category: str, manifest: Optional[Mapping[str, Any]]) -> Optional[int]:
    """Today's record count for a pack category from ``manifest.json`` (``bundle`` = sum of all 3)."""
    if not isinstance(manifest, Mapping):
        return None
    counts = manifest.get("counts")
    if not isinstance(counts, Mapping):
        return None
    if category == "bundle":
        values = [to_optional_int(counts.get(d["count_key"])) for d in DATASET_SCHEMAS]
        return None if any(v is None for v in values) else sum(v for v in values if v is not None)
    ds = dataset_schema(category)
    return None if ds is None else to_optional_int(counts.get(ds["count_key"]))


def pack_v5_unlocks(category: str, manifest: Optional[Mapping[str, Any]] = None) -> List[str]:
    """What the full pack of ``category`` unlocks beyond the free 10-row preview (v5 schema)."""
    count = manifest_record_count(category, manifest)
    ds = dataset_schema(category)
    if ds is not None:
        groups = _field_groups(ds)
        if count is not None:
            out = ["All {} records of today's run (the free preview shows only the top {})".format(count, PREVIEW_ROWS)]
        else:
            out = ["The complete daily dataset (the free preview shows only the top {} rows)".format(PREVIEW_ROWS)]
        if groups["private"]:
            out.append("Full-pack only: {} (never in previews)".format(_codes(groups["private"])))
        if groups["v5"]:
            out.append("v5 columns: {}".format(_codes(groups["v5"])))
        else:
            out += ["v5: {}".format(change) for change in ds.get("v5_changes", ())]
        if groups["extra"]:
            out.append("Extra columns: {}".format(_codes(groups["extra"])))
        out.append("CSV + JSON + `executive_brief.md` + `manifest.json`")
        return out
    if category == "bundle":
        if count is not None:
            out = ["All 3 full daily packs in one zip ({} records today)".format(count)]
        else:
            out = ["All 3 full daily packs in one zip"]
        for item in DATASET_SCHEMAS:
            groups = _field_groups(item)
            parts = []
            if groups["private"]:
                parts.append("full-pack only {}".format(_codes(groups["private"])))
            if groups["v5"]:
                parts.append("v5 {}".format(_codes(groups["v5"])))
            else:
                parts += ["v5 {}".format(change) for change in item.get("v5_changes", ())]
            out.append("{}: {}".format(item["title"], "; ".join(parts)))
        out.append("Previews, `executive_brief.md` and `manifest.json` included")
        return out
    if category == "pro_suite":
        return [
            "Self-hosted Python source of the `b2b-intel` pipeline that produces every v5 field of all 3 datasets",
            "Run it on your own schedule and infrastructure instead of buying daily packs",
            "Ships with offline tests (see the live llms.txt description)",
        ]
    return []


# ----------------------------------------------------------------------------- pack advisor

DATASET_CATEGORIES = ("form_d", "gov_tenders", "cws")
RECOMMEND_CATEGORIES = ("bundle", "pro_suite", "form_d", "gov_tenders", "cws")
_GENERIC_FIT = {"bundle": 5, "pro_suite": 4, "form_d": 3, "gov_tenders": 2, "cws": 1}
GOAL_KEYWORDS: Dict[str, Sequence[str]] = {
    "form_d": ("startup", "startups", "form d", "formd", "sec", "edgar", "vc", "vcs", "venture", "funded",
               "funding", "fundraise", "raised", "icp", "lead", "leads", "prospect", "prospects", "outbound"),
    "gov_tenders": ("tender", "tenders", "rfp", "rfps", "rfq", "procurement", "gov", "government", "public sector",
                    "bid", "bids", "contract", "contracts", "ted", "sam gov"),
    "cws": ("chrome", "extension", "extensions", "cws", "niche", "niches", "browser", "web store", "plugin",
            "plugins"),
    "bundle": ("all", "bundle", "everything", "all in one", "complete"),
    "pro_suite": ("self hosted", "selfhosted", "pipeline", "automation", "automate", "scraper", "scrapers",
                  "scraping", "python", "source", "code"),
}
_GOAL_PATTERNS = {
    cat: tuple(
        (kw, re.compile("(?<![a-z0-9])" + "\\s+".join(re.escape(w) for w in kw.split()) + "(?![a-z0-9])"))
        for kw in kws
    )
    for cat, kws in GOAL_KEYWORDS.items()
}
_PACK_PITCH = {
    "form_d": "Daily SEC Form D funded startups: newly funded US companies scored for outbound (is_tech, "
              "funding_tier, lead_score) plus v5 B2B ICP and funding-completion fields.",
    "gov_tenders": "Active UK/EU/US government tenders sorted by value with deadlines, v5 cross-portal "
                   "deduplication and higher-precision tech flags.",
    "cws": "Chrome Web Store AI & productivity listings with growth_signal and the v5 opportunity_score for "
           "spotting extension niches.",
    "bundle": "All three daily packs (Form D, gov tenders, Chrome Web Store) in one zip.",
    "pro_suite": "Self-hosted Python pipeline source: generate the v5 datasets yourself on your own schedule.",
}


def match_goal(goal: Optional[str]) -> Dict[str, List[str]]:
    """Map pack categories to the ``goal`` keywords they matched (case-insensitive, whole words)."""
    text = re.sub("[-_./]+", " ", str(goal or "")[:500].casefold())
    hits: Dict[str, List[str]] = {}
    for cat in RECOMMEND_CATEGORIES:
        found = [kw for kw, pattern in _GOAL_PATTERNS[cat] if pattern.search(text)]
        if found:
            hits[cat] = found
    return hits


def _today_line(category: str, manifest: Optional[Mapping[str, Any]]) -> str:
    if not isinstance(manifest, Mapping):
        return ""
    count = manifest_record_count(category, manifest)
    if count is None:
        return ""
    cls = manifest.get("classification")
    cls = cls if isinstance(cls, Mapping) else {}
    date = manifest.get("run_date")
    prefix = "Today's run ({})".format(date) if date else "Today's run"
    extras: List[str] = []
    if category == "form_d":
        noun = "Form D leads"
        for key, label in (("form_d_tech_leads", "tech"), ("form_d_b2b_icp_leads", "v5 B2B ICP")):
            value = to_optional_int(cls.get(key))
            if value is not None:
                extras.append("{} {}".format(value, label))
    elif category == "gov_tenders":
        noun = "active tenders"
        value = to_optional_int(cls.get("gov_tech_tenders"))
        if value is not None:
            extras.append("{} tech".format(value))
    elif category == "cws":
        noun = "extension listings"
        signals = cls.get("cws_growth_signals")
        if isinstance(signals, Mapping):
            for key in ("underserved_niche", "high_velocity", "emerging"):
                value = to_optional_int(signals.get(key))
                if value is not None:
                    extras.append("{} {}".format(value, key))
    else:
        noun = "records across 3 datasets"
    return "{}: {} {}{}.".format(prefix, count, noun, " ({})".format(", ".join(extras)) if extras else "")


def _bundle_savings(catalog: Sequence[Mapping[str, Any]], bundle_price: Optional[float]) -> str:
    if bundle_price is None:
        return ""
    cheapest: Dict[str, float] = {}
    for entry in catalog:
        if not isinstance(entry, Mapping):
            continue
        price = to_optional_float(entry.get("price_usd"))
        cat = entry.get("category")
        if cat in DATASET_CATEGORIES and price is not None:
            cheapest[cat] = min(price, cheapest.get(cat, price))
    if len(cheapest) != len(DATASET_CATEGORIES):
        return ""
    separate = sum(cheapest.values())
    if separate <= bundle_price:
        return ""
    return "Saves ${:g} vs. buying the 3 packs separately (${:g}).".format(separate - bundle_price, separate)


def _rank_packs(catalog: Optional[Iterable[Mapping[str, Any]]], manifest: Optional[Mapping[str, Any]], goal: Any,
                max_budget_usd: Any, self_hosted: bool):
    budget = None
    if max_budget_usd is not None:
        budget = to_optional_float(max_budget_usd)
        if budget is None or budget < 0:
            raise ValueError("max_budget_usd must be a number >= 0")
    entries = [e for e in (catalog or ()) if isinstance(e, Mapping)]
    hits = match_goal(goal)
    datasets = [cat for cat in DATASET_CATEGORIES if cat in hits]
    # The bundle beats any single pack once the goal spans 2+ datasets.
    best_dataset = max((10 * len(hits[d]) + _GENERIC_FIT[d] for d in datasets), default=0)
    scored = []
    excluded: List[Dict[str, Any]] = []
    for index, entry in enumerate(entries):
        cat = entry.get("category") or categorize_pack(str(entry.get("title") or ""))
        if cat not in _GENERIC_FIT or not entry.get("checkout_url"):
            continue
        price = to_optional_float(entry.get("price_usd"))
        if budget is not None and (price is None or price > budget):
            excluded.append({"title": entry.get("title"), "category": cat, "price_usd": price,
                             "checkout_url": entry.get("checkout_url"),
                             "reason": "over budget" if price is not None else "price unknown"})
            continue
        matched = list(hits.get(cat, ()))
        score = 10 * len(matched) + _GENERIC_FIT[cat]
        if cat == "bundle" and len(datasets) == 1:
            score += 4
        elif cat == "bundle" and len(datasets) >= 2:
            score = max(score, best_dataset) + 6
        if cat == "pro_suite" and self_hosted:
            score += 50
        scored.append((-score, price if price is not None else float("inf"), index, cat, score, price, matched, entry))
    scored.sort(key=lambda item: item[:3])
    recommendations: List[Dict[str, Any]] = []
    for rank, (_neg, _sort_price, _index, cat, score, price, matched, entry) in enumerate(scored, 1):
        parts = [_PACK_PITCH[cat]]
        if matched:
            parts.append("Matches your goal: {}.".format(", ".join(matched)))
        covered = cat == "bundle" and bool(datasets)
        if covered:
            labels = [str((dataset_schema(d) or {}).get("label", d)) for d in datasets]
            parts.append("Covers every dataset you asked about ({}).".format(", ".join(labels)))
        if cat == "pro_suite" and self_hosted:
            parts.append("You asked for a self-hosted option.")
        if not matched and not covered and not (cat == "pro_suite" and self_hosted):
            parts.append("Alternative pick." if (hits or self_hosted) else "General best-fit pick.")
        if cat == "bundle":
            parts.append(_bundle_savings(entries, price))
        parts.append(_today_line(cat, manifest))
        recommendations.append({
            "rank": rank,
            "title": entry.get("title"),
            "category": cat,
            "price_usd": price,
            "currency": entry.get("currency") or "USDC",
            "checkout_url": entry.get("checkout_url"),
            "pack_id": entry.get("pack_id"),
            "description": entry.get("description") or "",
            "score": score,
            "matched_keywords": matched,
            "rationale": " ".join(p for p in parts if p),
            "v5_unlocks": pack_v5_unlocks(cat, manifest),
            "record_count": manifest_record_count(cat, manifest),
        })
    return recommendations, excluded, hits


def recommend_packs(catalog: Optional[Iterable[Mapping[str, Any]]], manifest: Optional[Mapping[str, Any]] = None, *,
                    goal: str = "", max_budget_usd: Optional[float] = None,
                    self_hosted: bool = False) -> List[Dict[str, Any]]:
    """Rank live ``llms.txt`` catalog entries for a buyer goal (deterministic, offline).

    ``goal`` keywords map to packs (startup / form d / vc / funded / icp -> Form D; tender / rfp /
    procurement / gov -> Gov Tenders; chrome / extension / cws / niche -> CWS; all / bundle /
    everything -> Bundle; self-hosted / pipeline / automation / scraper / python / source -> Pro Suite).
    Packs priced above ``max_budget_usd`` (or with an unknown price when a budget is set) are dropped;
    ``self_hosted`` boosts the Pro Suite. An empty or generic goal ranks Bundle, Pro Suite, then the
    individual packs. Only entries from ``catalog`` are returned -- no URL or price is invented.
    """
    return _rank_packs(catalog, manifest, goal, max_budget_usd, bool(self_hosted))[0]


def build_recommendations(catalog: Optional[Iterable[Mapping[str, Any]]], manifest: Optional[Mapping[str, Any]] = None,
                          *, goal: str = "", max_budget_usd: Optional[float] = None, self_hosted: bool = False,
                          base_url: Optional[str] = None) -> Dict[str, Any]:
    """JSON-friendly report around :func:`recommend_packs` (goal, matched categories, exclusions)."""
    recommendations, excluded, hits = _rank_packs(catalog, manifest, goal, max_budget_usd, bool(self_hosted))
    meta = manifest if isinstance(manifest, Mapping) else {}
    report: Dict[str, Any] = {
        "goal": str(goal or ""),
        "max_budget_usd": to_optional_float(max_budget_usd),
        "self_hosted": bool(self_hosted),
        "matched_categories": [cat for cat in RECOMMEND_CATEGORIES if cat in hits],
        "generic": not hits and not self_hosted,
        "run_date": meta.get("run_date"),
        "schema_version": meta.get("schema_version"),
        "count": len(recommendations),
        "recommendations": recommendations,
        "excluded": excluded,
        "note": "Prices and checkout links are parsed live from llms.txt (Base USDC). Free previews carry only "
                "the top {} rows; v5_unlocks lists what each full pack adds.".format(PREVIEW_ROWS),
    }
    if base_url:
        report["storefront"] = base_url
        report["llms_txt"] = urllib.parse.urljoin(base_url, LLMS_FILE)
    return report


def fetch_recommendations(base_url: Optional[str] = None, *, goal: str = "", max_budget_usd: Optional[float] = None,
                          self_hosted: bool = False, transport: Optional[Transport] = None,
                          timeout: float = DEFAULT_TIMEOUT, allow_private: bool = False) -> Dict[str, Any]:
    """Fetch ``llms.txt`` (required) and ``manifest.json`` (optional) and return :func:`build_recommendations`."""
    base = resolve_base_url(base_url, allow_private=allow_private)
    kw = dict(transport=transport, timeout=timeout, allow_private=allow_private)
    catalog = parse_checkout_catalog(fetch_llms_txt(base, **kw))  # type: ignore[arg-type]
    manifest: Optional[Dict[str, Any]] = None
    manifest_error = None
    try:
        manifest = fetch_manifest(base, **kw)  # type: ignore[arg-type]
    except B2BIntelError as exc:
        LOG.warning("could not load manifest for recommendations: %s", exc)
        manifest_error = str(exc)
    report = build_recommendations(catalog, manifest, goal=goal, max_budget_usd=max_budget_usd,
                                   self_hosted=self_hosted, base_url=base)
    if manifest_error:
        report["manifest_error"] = manifest_error
    return report

"""b2b-intel-mcp: zero-dependency CLI & MCP server for the public b2b-intel storefront.

Only the public GitHub Pages artifacts published at
https://tuonili.github.io/b2b-intel/ are consumed (``manifest.json``,
``llms.txt`` and the ``sample_*_preview.csv`` previews).
"""

__version__ = "0.3.0"

from .client import (  # noqa: E402  (client imports __version__)
    DEFAULT_BASE_URL,
    USER_AGENT,
    B2BIntelError,
    FetchError,
    ParseError,
    UnsafeURLError,
    build_recommendations,
    fetch_cws_preview,
    fetch_form_d_preview,
    fetch_llms_txt,
    fetch_manifest,
    fetch_recommendations,
    fetch_tenders_preview,
    filter_cws,
    filter_form_d,
    filter_tenders,
    is_pooled_fund_row,
    pack_unlocks,
    pack_v5_unlocks,
    parse_checkout_catalog,
    recommend_packs,
    schema_json,
    schema_markdown,
    validate_base_url,
)

__all__ = [
    "__version__",
    "DEFAULT_BASE_URL",
    "USER_AGENT",
    "B2BIntelError",
    "FetchError",
    "ParseError",
    "UnsafeURLError",
    "build_recommendations",
    "fetch_cws_preview",
    "fetch_form_d_preview",
    "fetch_llms_txt",
    "fetch_manifest",
    "fetch_recommendations",
    "fetch_tenders_preview",
    "filter_cws",
    "filter_form_d",
    "filter_tenders",
    "is_pooled_fund_row",
    "pack_unlocks",
    "pack_v5_unlocks",
    "parse_checkout_catalog",
    "recommend_packs",
    "schema_json",
    "schema_markdown",
    "validate_base_url",
]

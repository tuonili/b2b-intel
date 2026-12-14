# Verification — b2b-intel-mcp 0.2.0

Recorded 2026-12-14 17:38 UTC on Linux with `python3` (Python 3.9.25). All commands run offline from the repository root.

| # | Command | Exit code |
| --- | --- | --- |
| 1 | `PYTHONPATH=src python3 -m unittest discover -s tests -v` | 0 |
| 2 | `PYTHONPATH=src python3 -m pytest -v` | 0 |
| 3 | `PYTHONPATH=src python3 scripts/mcp_smoke.py` | 0 |
| 4 | `python3 -m json.tool server.json >/dev/null` | 0 |
| 5 | `python3 -m json.tool glama.json >/dev/null` | 0 |
| 6 | `python3 -m json.tool .well-known/agent-card.json >/dev/null` | 0 |
| 7 | `python3 -m json.tool .well-known/mcp.json >/dev/null` | 0 |

## 1. `PYTHONPATH=src python3 -m unittest discover -s tests -v`

Exit code: `0`

```text
test_fetch_error_exit_1 (test_b2b_intel_mcp.TestCLI) ... ok
test_form_d_formats (test_b2b_intel_mcp.TestCLI) ... ok
test_invalid_args_exit_2 (test_b2b_intel_mcp.TestCLI) ... ok
test_mcp_subcommand (test_b2b_intel_mcp.TestCLI) ... ok
test_out_file (test_b2b_intel_mcp.TestCLI) ... ok
test_summary (test_b2b_intel_mcp.TestCLI) ... ok
test_tenders_cws_catalog (test_b2b_intel_mcp.TestCLI) ... ok
test_verbose_logs_to_stderr (test_b2b_intel_mcp.TestCLI) ... ok
test_version_and_help (test_b2b_intel_mcp.TestCLI) ... ok
test_label_variants_and_garbage (test_b2b_intel_mcp.TestCatalog) ... ok
test_parse_checkout_catalog (test_b2b_intel_mcp.TestCatalog) ... ok
test_env_base_url_and_bytes (test_b2b_intel_mcp.TestFetch) ... ok
test_errors (test_b2b_intel_mcp.TestFetch) ... ok
test_fetch_manifest_and_llms (test_b2b_intel_mcp.TestFetch) ... ok
test_summary (test_b2b_intel_mcp.TestFetch) ... ok
test_unsafe_env_base_url_rejected (test_b2b_intel_mcp.TestFetch) ... ok
test_cws (test_b2b_intel_mcp.TestFilters) ... ok
test_filters_do_not_mutate (test_b2b_intel_mcp.TestFilters) ... ok
test_form_d (test_b2b_intel_mcp.TestFilters) ... ok
test_none_safe (test_b2b_intel_mcp.TestFilters) ... ok
test_tenders (test_b2b_intel_mcp.TestFilters) ... ok
test_catalog_failure_degrades (test_b2b_intel_mcp.TestMCPServer) ... ok
test_initialize_and_ping (test_b2b_intel_mcp.TestMCPServer) ... ok
test_preview_tools (test_b2b_intel_mcp.TestMCPServer) ... ok
test_prompts (test_b2b_intel_mcp.TestMCPServer) ... ok
test_protocol_errors (test_b2b_intel_mcp.TestMCPServer) ... ok
test_resources (test_b2b_intel_mcp.TestMCPServer) ... ok
test_summary_and_catalog_tools (test_b2b_intel_mcp.TestMCPServer) ... ok
test_tool_errors_do_not_crash (test_b2b_intel_mcp.TestMCPServer) ... ok
test_tools_list (test_b2b_intel_mcp.TestMCPServer) ... ok
test_metadata_files (test_b2b_intel_mcp.TestPackage) ... ok
test_version_and_user_agent (test_b2b_intel_mcp.TestPackage) ... ok
test_converters (test_b2b_intel_mcp.TestPreviews) ... ok
test_cws_types (test_b2b_intel_mcp.TestPreviews) ... ok
test_form_d_types (test_b2b_intel_mcp.TestPreviews) ... ok
test_tenders_types (test_b2b_intel_mcp.TestPreviews) ... ok
test_errors (test_b2b_intel_mcp.TestRecommendCLI) ... ok
test_help_lists_recommend (test_b2b_intel_mcp.TestRecommendCLI) ... ok
test_json (test_b2b_intel_mcp.TestRecommendCLI) ... ok
test_markdown (test_b2b_intel_mcp.TestRecommendCLI) ... ok
test_budget (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_deterministic_and_report (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_generic_goal_orders_by_fit (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_goal_keywords (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_manifest_counts_and_v5_unlocks (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_multi_dataset_goal_prefers_bundle (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_only_live_entries (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_self_hosted_flag (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_unknown_price_dropped_under_budget (test_b2b_intel_mcp.TestRecommendPacks) ... ok
test_recommend_tool (test_b2b_intel_mcp.TestRecommendTool) ... ok
test_recommend_tool_errors (test_b2b_intel_mcp.TestRecommendTool) ... ok
test_brief_prompt (test_b2b_intel_mcp.TestSchemaResourceAndBrief) ... ok
test_schema_matches_published_previews (test_b2b_intel_mcp.TestSchemaResourceAndBrief) ... ok
test_schema_resource_is_offline (test_b2b_intel_mcp.TestSchemaResourceAndBrief) ... ok
test_bad_content_length (test_b2b_intel_mcp.TestStdio) ... ok
test_ndjson_and_content_length (test_b2b_intel_mcp.TestStdio) ... ok
test_text_stream_and_truncated_frame (test_b2b_intel_mcp.TestStdio) ... ok
test_no_hardcoded_checkout_links_in_package (test_b2b_intel_mcp.TestV020Metadata) ... ok
test_nojekyll (test_b2b_intel_mcp.TestV020Metadata) ... ok
test_package_exports (test_b2b_intel_mcp.TestV020Metadata) ... ok
test_pyproject_and_server_json (test_b2b_intel_mcp.TestV020Metadata) ... ok
test_well_known_agent_card (test_b2b_intel_mcp.TestV020Metadata) ... ok
test_well_known_mcp_json (test_b2b_intel_mcp.TestV020Metadata) ... ok
test_summary_json_and_tool_v5 (test_b2b_intel_mcp.TestV5Summary) ... ok
test_summary_markdown_v5 (test_b2b_intel_mcp.TestV5Summary) ... ok
test_summary_markdown_without_classification (test_b2b_intel_mcp.TestV5Summary) ... ok
test_accepts_and_normalises (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_allow_private_flag_and_env (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_default_transport_rejects_before_network (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_default_transport_sets_user_agent (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_dns_resolution_guard (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_redirect_validation (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_rejects_bad_scheme_or_host (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_rejects_credentials (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_rejects_local_hostnames (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok
test_rejects_private_and_special_addresses (test_b2b_intel_mcp.TestValidateBaseUrl) ... ok

----------------------------------------------------------------------
Ran 76 tests in 0.117s

OK
```

## 2. `PYTHONPATH=src python3 -m pytest -v`

Exit code: `0`

```text
============================= test session starts ==============================
platform linux -- Python 3.9.25, pytest-8.4.2, pluggy-1.6.0 -- /usr/bin/python3
cachedir: .pytest_cache
rootdir: .
configfile: pyproject.toml
testpaths: tests
collecting ... collected 76 items

tests/test_b2b_intel_mcp.py::TestPackage::test_metadata_files PASSED     [  1%]
tests/test_b2b_intel_mcp.py::TestPackage::test_version_and_user_agent PASSED [  2%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_accepts_and_normalises PASSED [  3%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_allow_private_flag_and_env PASSED [  5%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_default_transport_rejects_before_network PASSED [  6%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_default_transport_sets_user_agent PASSED [  7%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_dns_resolution_guard PASSED [  9%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_redirect_validation PASSED [ 10%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_rejects_bad_scheme_or_host PASSED [ 11%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_rejects_credentials PASSED [ 13%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_rejects_local_hostnames PASSED [ 14%]
tests/test_b2b_intel_mcp.py::TestValidateBaseUrl::test_rejects_private_and_special_addresses PASSED [ 15%]
tests/test_b2b_intel_mcp.py::TestFetch::test_env_base_url_and_bytes PASSED [ 17%]
tests/test_b2b_intel_mcp.py::TestFetch::test_errors PASSED               [ 18%]
tests/test_b2b_intel_mcp.py::TestFetch::test_fetch_manifest_and_llms PASSED [ 19%]
tests/test_b2b_intel_mcp.py::TestFetch::test_summary PASSED              [ 21%]
tests/test_b2b_intel_mcp.py::TestFetch::test_unsafe_env_base_url_rejected PASSED [ 22%]
tests/test_b2b_intel_mcp.py::TestCatalog::test_label_variants_and_garbage PASSED [ 23%]
tests/test_b2b_intel_mcp.py::TestCatalog::test_parse_checkout_catalog PASSED [ 25%]
tests/test_b2b_intel_mcp.py::TestPreviews::test_converters PASSED        [ 26%]
tests/test_b2b_intel_mcp.py::TestPreviews::test_cws_types PASSED         [ 27%]
tests/test_b2b_intel_mcp.py::TestPreviews::test_form_d_types PASSED      [ 28%]
tests/test_b2b_intel_mcp.py::TestPreviews::test_tenders_types PASSED     [ 30%]
tests/test_b2b_intel_mcp.py::TestFilters::test_cws PASSED                [ 31%]
tests/test_b2b_intel_mcp.py::TestFilters::test_filters_do_not_mutate PASSED [ 32%]
tests/test_b2b_intel_mcp.py::TestFilters::test_form_d PASSED             [ 34%]
tests/test_b2b_intel_mcp.py::TestFilters::test_none_safe PASSED          [ 35%]
tests/test_b2b_intel_mcp.py::TestFilters::test_tenders PASSED            [ 36%]
tests/test_b2b_intel_mcp.py::TestCLI::test_fetch_error_exit_1 PASSED     [ 38%]
tests/test_b2b_intel_mcp.py::TestCLI::test_form_d_formats PASSED         [ 39%]
tests/test_b2b_intel_mcp.py::TestCLI::test_invalid_args_exit_2 PASSED    [ 40%]
tests/test_b2b_intel_mcp.py::TestCLI::test_mcp_subcommand PASSED         [ 42%]
tests/test_b2b_intel_mcp.py::TestCLI::test_out_file PASSED               [ 43%]
tests/test_b2b_intel_mcp.py::TestCLI::test_summary PASSED                [ 44%]
tests/test_b2b_intel_mcp.py::TestCLI::test_tenders_cws_catalog PASSED    [ 46%]
tests/test_b2b_intel_mcp.py::TestCLI::test_verbose_logs_to_stderr PASSED [ 47%]
tests/test_b2b_intel_mcp.py::TestCLI::test_version_and_help PASSED       [ 48%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_catalog_failure_degrades PASSED [ 50%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_initialize_and_ping PASSED [ 51%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_preview_tools PASSED    [ 52%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_prompts PASSED          [ 53%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_protocol_errors PASSED  [ 55%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_resources PASSED        [ 56%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_summary_and_catalog_tools PASSED [ 57%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_tool_errors_do_not_crash PASSED [ 59%]
tests/test_b2b_intel_mcp.py::TestMCPServer::test_tools_list PASSED       [ 60%]
tests/test_b2b_intel_mcp.py::TestStdio::test_bad_content_length PASSED   [ 61%]
tests/test_b2b_intel_mcp.py::TestStdio::test_ndjson_and_content_length PASSED [ 63%]
tests/test_b2b_intel_mcp.py::TestStdio::test_text_stream_and_truncated_frame PASSED [ 64%]
tests/test_b2b_intel_mcp.py::TestV020Metadata::test_no_hardcoded_checkout_links_in_package PASSED [ 65%]
tests/test_b2b_intel_mcp.py::TestV020Metadata::test_nojekyll PASSED      [ 67%]
tests/test_b2b_intel_mcp.py::TestV020Metadata::test_package_exports PASSED [ 68%]
tests/test_b2b_intel_mcp.py::TestV020Metadata::test_pyproject_and_server_json PASSED [ 69%]
tests/test_b2b_intel_mcp.py::TestV020Metadata::test_well_known_agent_card PASSED [ 71%]
tests/test_b2b_intel_mcp.py::TestV020Metadata::test_well_known_mcp_json PASSED [ 72%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_budget PASSED      [ 73%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_deterministic_and_report PASSED [ 75%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_generic_goal_orders_by_fit PASSED [ 76%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_goal_keywords PASSED [ 77%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_manifest_counts_and_v5_unlocks PASSED [ 78%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_multi_dataset_goal_prefers_bundle PASSED [ 80%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_only_live_entries PASSED [ 81%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_self_hosted_flag PASSED [ 82%]
tests/test_b2b_intel_mcp.py::TestRecommendPacks::test_unknown_price_dropped_under_budget PASSED [ 84%]
tests/test_b2b_intel_mcp.py::TestRecommendCLI::test_errors PASSED        [ 85%]
tests/test_b2b_intel_mcp.py::TestRecommendCLI::test_help_lists_recommend PASSED [ 86%]
tests/test_b2b_intel_mcp.py::TestRecommendCLI::test_json PASSED          [ 88%]
tests/test_b2b_intel_mcp.py::TestRecommendCLI::test_markdown PASSED      [ 89%]
tests/test_b2b_intel_mcp.py::TestRecommendTool::test_recommend_tool PASSED [ 90%]
tests/test_b2b_intel_mcp.py::TestRecommendTool::test_recommend_tool_errors PASSED [ 92%]
tests/test_b2b_intel_mcp.py::TestSchemaResourceAndBrief::test_brief_prompt PASSED [ 93%]
tests/test_b2b_intel_mcp.py::TestSchemaResourceAndBrief::test_schema_matches_published_previews PASSED [ 94%]
tests/test_b2b_intel_mcp.py::TestSchemaResourceAndBrief::test_schema_resource_is_offline PASSED [ 96%]
tests/test_b2b_intel_mcp.py::TestV5Summary::test_summary_json_and_tool_v5 PASSED [ 97%]
tests/test_b2b_intel_mcp.py::TestV5Summary::test_summary_markdown_v5 PASSED [ 98%]
tests/test_b2b_intel_mcp.py::TestV5Summary::test_summary_markdown_without_classification PASSED [100%]

============================== 76 passed in 0.23s ==============================
```

## 3. `PYTHONPATH=src python3 scripts/mcp_smoke.py`

Exit code: `0`

```text
initialize     -> protocolVersion=2024-11-05 server=b2b-intel-mcp 0.2.0
tools/list     -> b2b_intel_summary, b2b_intel_form_d_preview, b2b_intel_tenders_preview, b2b_intel_cws_preview, b2b_intel_catalog, b2b_intel_recommend_pack
prompts/list   -> daily_funded_prospects, gov_it_rfp_triage, chrome_niche_opportunity, b2b_intel_brief
resources/list -> b2b-intel://manifest (application/json), b2b-intel://llms (text/markdown), b2b-intel://schema (text/markdown)
ping           -> {}
OK: 5 responses, stdout clean JSON-RPC
```

## 4. `python3 -m json.tool server.json >/dev/null`

Exit code: `0`

```text
(no output)
```

## 5. `python3 -m json.tool glama.json >/dev/null`

Exit code: `0`

```text
(no output)
```

## 6. `python3 -m json.tool .well-known/agent-card.json >/dev/null`

Exit code: `0`

```text
(no output)
```

## 7. `python3 -m json.tool .well-known/mcp.json >/dev/null`

Exit code: `0`

```text
(no output)
```

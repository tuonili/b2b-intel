"""Offline unit tests for b2b-intel-mcp (no live HTTP: every fetch uses an injected transport)."""

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
import urllib.request
from unittest import mock

import b2b_intel_mcp
from b2b_intel_mcp import cli, client as c, mcp_server as m

BASE = "https://tuonili.github.io/b2b-intel/"

MANIFEST = {
    "run_date": "2026-12-14",
    "generated_at_utc": "2026-12-14T00:01:34+00:00",
    "counts": {"form_d_leads": 25, "gov_tenders": 123, "cws_signals": 19},
    "schema_version": "v4",
    "classification": {"form_d_tech_leads": 4},
    "source_errors": {},
}

LLMS = """# B2B Public Intelligence Data Packs

## Data packs (Base USDC checkout)

- [Daily SEC Form D Funded Startups Feed — $19 USDC](https://shieldz.cash/unlock/AIJSRZwSNAJ_neiFkKJM): newly filed SEC Form D issuers. Files: `form_d_funded_leads.csv`.
- [US/EU/UK Government Procurement Radar — $29 USDC](https://shieldz.cash/unlock/Hh9_A1_hcp6sa5GmC8xv): active public tenders.
- [Chrome Extension Market Signals — $9 USDC](https://shieldz.cash/unlock/y5MdzPMBZzy1y2C6dbgS): Chrome Web Store listings.
- [All-in-One Daily Bundle (all 3 packs) — $39 USDC](https://shieldz.cash/unlock/oV749dVXg0XtYKir2O1n): every CSV/JSON file above.
- [Pro B2B Enrichment & Multi-Source Automation Suite (self-hosted Python) — $29 USDC](https://shieldz.cash/unlock/rOb0ryXNbyiJ4EIk_SEX): full pipeline source.
- [Duplicate Form D — $19 USDC](https://shieldz.cash/unlock/AIJSRZwSNAJ_neiFkKJM): duplicate, must be dropped.
- [Insecure — $1 USDC](http://shieldz.cash/unlock/insecureLINK): http, must be dropped.
- [Elsewhere — $1 USDC](https://evil.example/unlock/abcdEFGH): wrong host, must be dropped.

## Free previews

- [manifest.json](https://tuonili.github.io/b2b-intel/manifest.json): run date.
"""

FORM_D = """﻿company_name,industry_group,city,state,phone,total_offering_amount,total_amount_sold,sec_filing_url,is_tech,funding_tier,lead_score
Stemonds Inc.,Other Technology,IRVINE,CA,(949) 656-6501,10000000.0,7300000.0,https://www.sec.gov/a,True,series_a_b,100
"Realty Force Technologies, Inc.",Other Technology,DENVER,CO,7206647676,600000.0,300000.0,https://www.sec.gov/b,True,seed,80
APE6 LLC,Pooled Investment Fund,NEW YORK,NY,347-614-2682,75000000.0,75000000.0,https://www.sec.gov/c,False,growth,65
Broken Row LLC,Residential,SAN DIEGO,ca,,n/a,,https://www.sec.gov/d,maybe,undisclosed,

"""

TENDERS = """source,title,buyer,value_amount,currency,deadline,days_to_deadline,is_tech_tender
UK_FIND_A_TENDER,Active Oldham Strategic Partnership,Oldham Council,20000000.0,GBP,2027-01-29T12:00:00Z,46,False
UK_CONTRACTS_FINDER,Specialised Military Containers,UNITE PROCUREMENT,2500000.0,GBP,2027-01-11T16:00:00Z,28,True
UK_CONTRACTS_FINDER,Customer Relationship Management Platform (CRM),Bedford College,800000.0,GBP,2027-01-11T12:00:00Z,28,True
EU_TED,Cloud hosting services,Ville de Lyon,,EUR,,,true
"""

CWS = """name,category,users,rating,query_matched,store_url,growth_signal
dassi: AI Agent for Chrome,productivity/workflow,100000,4.77,ai agent,https://chromewebstore.google.com/detail/a,emerging
Monica: All-In-One AI Assist,productivity/tools,3000000,4.83,ai agent,https://chromewebstore.google.com/detail/b,high_velocity
Thunderbit: AI Web Scraper,productivity/workflow,"100,000",3.87,ai agent,https://chromewebstore.google.com/detail/c,underserved_niche
AI Agent Utils,productivity/tools,8,,ai agent,https://chromewebstore.google.com/detail/d,standard
"""

FILES = {
    "manifest.json": json.dumps(MANIFEST),
    "llms.txt": LLMS,
    "sample_form_d_preview.csv": FORM_D,
    "sample_gov_tenders_preview.csv": TENDERS,
    "sample_cws_preview.csv": CWS,
}


class FakeTransport:
    def __init__(self, files=None, fail=()):
        self.files = dict(FILES if files is None else files)
        self.fail = set(fail)
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        name = url.rsplit("/", 1)[-1]
        if name in self.fail or name not in self.files:
            raise OSError("simulated network failure for " + name)
        return self.files[name]


class EnvMixin:
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(c.ENV_BASE_URL, None)
        os.environ.pop(c.ENV_ALLOW_PRIVATE, None)


class TestPackage(unittest.TestCase):
    def test_version_and_user_agent(self):
        self.assertEqual(b2b_intel_mcp.__version__, "0.3.0")
        self.assertEqual(c.USER_AGENT, "b2b-intel-mcp/0.3.0 (+https://github.com/tuonili/b2b-intel)")
        self.assertEqual(c.DEFAULT_BASE_URL, BASE)

    def test_metadata_files(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "server.json"), encoding="utf-8") as fh:
            server = json.load(fh)
        self.assertEqual(server["name"], "io.github.tuonili/b2b-intel")
        self.assertEqual(server["version"], "0.3.0")
        self.assertEqual(server["repository"], {"url": "https://github.com/tuonili/b2b-intel", "source": "github"})
        with open(os.path.join(root, "glama.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["maintainers"], ["tuonili"])


class TestValidateBaseUrl(EnvMixin, unittest.TestCase):
    def test_accepts_and_normalises(self):
        self.assertEqual(c.validate_base_url(BASE), BASE)
        self.assertEqual(c.validate_base_url("HTTPS://Example.COM"), "https://example.com/")
        self.assertEqual(c.validate_base_url("https://example.com/sub?x=1#f"), "https://example.com/sub/")
        self.assertEqual(c.validate_base_url("http://8.8.8.8:8080/a/"), "http://8.8.8.8:8080/a/")

    def test_rejects_bad_scheme_or_host(self):
        for url in ("", "   ", None, 42, "ftp://example.com/", "file:///etc/passwd", "javascript:alert(1)",
                    "https://", "https:///path", "example.com", "https://exa mple.com/", "https://example.com:99999/",
                    "https://ex\\ample.com/"):
            with self.subTest(url=url):
                with self.assertRaises(c.UnsafeURLError):
                    c.validate_base_url(url)

    def test_rejects_credentials(self):
        with self.assertRaises(c.UnsafeURLError):
            c.validate_base_url("https://user" + ":" + "x" + "@example.com/")

    def test_rejects_private_and_special_addresses(self):
        for host in ("127.0.0.1", "127.1", "0x7f000001", "2130706433", "0177.0.0.1", "[::1]", "10.0.0.5",
                     "172.16.3.4", "192.168.1.1", "[fd00::1]", "[fd00:ec2::254]", "169.254.169.254", "[fe80::1]",
                     "100.64.1.1", "224.0.0.1", "240.0.0.1", "0.0.0.0", "[::]", "[::ffff:127.0.0.1]",
                     "[::ffff:169.254.169.254]", "[64:ff9b::a00:1]", "[2002:7f00:1::]", "255.255.255.255"):
            with self.subTest(host=host):
                with self.assertRaises(c.UnsafeURLError):
                    c.validate_base_url("http://{}/".format(host))

    def test_rejects_local_hostnames(self):
        for host in ("localhost", "LOCALHOST.", "printer.local", "metadata.google.internal", "app.localhost",
                     "intranet"):
            with self.subTest(host=host):
                with self.assertRaises(c.UnsafeURLError):
                    c.validate_base_url("https://{}/".format(host))

    def test_allow_private_flag_and_env(self):
        self.assertEqual(c.validate_base_url("http://127.0.0.1:8000", allow_private=True), "http://127.0.0.1:8000/")
        self.assertEqual(c.validate_base_url("http://localhost:8000/x", allow_private=True), "http://localhost:8000/x/")
        os.environ[c.ENV_ALLOW_PRIVATE] = "1"
        self.assertEqual(c.validate_base_url("http://10.1.2.3/"), "http://10.1.2.3/")
        # scheme rules still apply with private networks allowed
        with self.assertRaises(c.UnsafeURLError):
            c.validate_base_url("file:///etc/hosts")

    def test_dns_resolution_guard(self):
        fake = [(2, 1, 6, "", ("10.0.0.7", 443))]
        with mock.patch("socket.getaddrinfo", return_value=fake):
            with self.assertRaises(c.UnsafeURLError):
                c.check_resolved_host("rebind.example.com")
            c.check_resolved_host("rebind.example.com", allow_private=True)
        public = [(2, 1, 6, "", ("185.199.108.153", 443))]
        with mock.patch("socket.getaddrinfo", return_value=public):
            c.check_resolved_host("tuonili.github.io")

    def test_redirect_validation(self):
        handler = c.SafeRedirectHandler()
        req = urllib.request.Request("https://tuonili.github.io/b2b-intel/manifest.json")
        with self.assertRaises(c.FetchError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")
        with self.assertRaises(c.FetchError):
            handler.redirect_request(req, None, 302, "Found", {}, "file:///etc/passwd")
        new = handler.redirect_request(req, None, 302, "Found", {}, "https://8.8.8.8/b2b-intel/manifest.json")
        self.assertEqual(new.full_url, "https://8.8.8.8/b2b-intel/manifest.json")

    def test_default_transport_rejects_before_network(self):
        transport = c.make_urllib_transport(5)
        with mock.patch("urllib.request.OpenerDirector.open") as opener:
            with self.assertRaises(c.UnsafeURLError):
                transport("http://127.0.0.1/manifest.json")
            opener.assert_not_called()

    def test_default_transport_sets_user_agent(self):
        captured = {}

        class Resp(io.BytesIO):
            headers = mock.Mock(get_content_charset=lambda: "utf-8")

        def fake_open(self, request, timeout=None):
            captured["ua"] = request.get_header("User-agent")
            captured["timeout"] = timeout
            return Resp(b"{}")

        with mock.patch("urllib.request.OpenerDirector.open", fake_open):
            body = c.make_urllib_transport(7)("https://8.8.8.8/manifest.json")
        self.assertEqual(body, "{}")
        self.assertEqual(captured, {"ua": c.USER_AGENT, "timeout": 7})


class TestFetch(EnvMixin, unittest.TestCase):
    def test_fetch_manifest_and_llms(self):
        t = FakeTransport()
        self.assertEqual(c.fetch_manifest(transport=t)["run_date"], "2026-12-14")
        self.assertIn("Data packs", c.fetch_llms_txt(BASE, transport=t))
        self.assertEqual(t.urls, [BASE + "manifest.json", BASE + "llms.txt"])

    def test_env_base_url_and_bytes(self):
        os.environ[c.ENV_BASE_URL] = "https://mirror.example.org/packs"
        t = FakeTransport({"manifest.json": json.dumps(MANIFEST).encode("utf-8")})
        self.assertEqual(c.fetch_manifest(transport=t)["schema_version"], "v4")
        self.assertEqual(t.urls, ["https://mirror.example.org/packs/manifest.json"])

    def test_unsafe_env_base_url_rejected(self):
        os.environ[c.ENV_BASE_URL] = "http://169.254.169.254/"
        t = FakeTransport()
        with self.assertRaises(c.UnsafeURLError):
            c.fetch_manifest(transport=t)
        self.assertEqual(t.urls, [])

    def test_errors(self):
        with self.assertRaises(c.FetchError):
            c.fetch_manifest(transport=FakeTransport(fail={"manifest.json"}))
        with self.assertRaises(c.ParseError):
            c.fetch_manifest(transport=FakeTransport({"manifest.json": "not json"}))
        with self.assertRaises(c.ParseError):
            c.fetch_manifest(transport=FakeTransport({"manifest.json": "[1, 2]"}))
        with self.assertRaises(c.FetchError):
            c.fetch_llms_txt(transport=lambda url: 123)

    def test_summary(self):
        s = c.fetch_summary(transport=FakeTransport())
        self.assertEqual(s["counts"]["gov_tenders"], 123)
        self.assertEqual(s["llms_txt"], BASE + "llms.txt")
        self.assertEqual(len(s["checkout"]), 5)


class TestCatalog(unittest.TestCase):
    def test_parse_checkout_catalog(self):
        packs = c.parse_checkout_catalog(LLMS)
        self.assertEqual([p["pack_id"] for p in packs], [
            "AIJSRZwSNAJ_neiFkKJM", "Hh9_A1_hcp6sa5GmC8xv", "y5MdzPMBZzy1y2C6dbgS", "oV749dVXg0XtYKir2O1n",
            "rOb0ryXNbyiJ4EIk_SEX"])
        first = packs[0]
        self.assertEqual(first["title"], "Daily SEC Form D Funded Startups Feed")
        self.assertEqual(first["price_usd"], 19.0)
        self.assertEqual(first["checkout_url"], "https://shieldz.cash/unlock/AIJSRZwSNAJ_neiFkKJM")
        self.assertTrue(first["description"].startswith("newly filed SEC Form D issuers"))
        self.assertEqual([p["category"] for p in packs], ["form_d", "gov_tenders", "cws", "bundle", "pro_suite"])
        self.assertEqual([p["price_usd"] for p in packs], [19.0, 29.0, 9.0, 39.0, 29.0])

    def test_label_variants_and_garbage(self):
        text = ("* [Plain Pack](https://shieldz.cash/unlock/AbCdEf12)\n"
                "- [Hyphen Pack - $1,299.50 USD](https://www.shieldz.cash/unlock/ZZZZ_9999/): desc\n"
                "- [Bad id — $5 USDC](https://shieldz.cash/unlock/a%2e%2e)\n"
                "not a bullet [x — $1 USDC](https://shieldz.cash/unlock/notbullet1)\n")
        packs = c.parse_checkout_catalog(text)
        self.assertEqual(len(packs), 2)
        self.assertIsNone(packs[0]["price_usd"])
        self.assertEqual(packs[0]["title"], "Plain Pack")
        self.assertEqual(packs[1]["price_usd"], 1299.5)
        self.assertEqual(packs[1]["checkout_url"], "https://shieldz.cash/unlock/ZZZZ_9999")
        self.assertEqual(c.parse_checkout_catalog(""), [])
        self.assertEqual(c.parse_checkout_catalog(None), [])


class TestPreviews(EnvMixin, unittest.TestCase):
    def test_form_d_types(self):
        rows = c.fetch_form_d_preview(transport=FakeTransport())
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["company_name"], "Stemonds Inc.")
        self.assertIsInstance(rows[0]["total_offering_amount"], float)
        self.assertEqual(rows[0]["lead_score"], 100)
        self.assertIs(rows[0]["is_tech"], True)
        self.assertIs(rows[2]["is_tech"], False)
        self.assertEqual(rows[1]["company_name"], "Realty Force Technologies, Inc.")
        broken = rows[3]
        self.assertEqual((broken["total_offering_amount"], broken["total_amount_sold"]), (0.0, 0.0))
        self.assertEqual(broken["lead_score"], 0)
        self.assertIs(broken["is_tech"], False)

    def test_tenders_types(self):
        rows = c.fetch_tenders_preview(transport=FakeTransport())
        self.assertEqual(rows[0]["value_amount"], 20000000.0)
        self.assertEqual(rows[0]["days_to_deadline"], 46)
        self.assertIs(rows[1]["is_tech_tender"], True)
        self.assertIsNone(rows[3]["days_to_deadline"])
        self.assertEqual(rows[3]["value_amount"], 0.0)
        self.assertIs(rows[3]["is_tech_tender"], True)

    def test_cws_types(self):
        rows = c.fetch_cws_preview(transport=FakeTransport())
        self.assertEqual(rows[1]["users"], 3000000)
        self.assertEqual(rows[2]["users"], 100000)
        self.assertAlmostEqual(rows[0]["rating"], 4.77)
        self.assertEqual(rows[3]["rating"], 0.0)

    def test_converters(self):
        self.assertEqual(c.to_float("$1,234.5"), 1234.5)
        self.assertEqual(c.to_float("nan"), 0.0)
        self.assertEqual(c.to_float("inf", default=-1.0), -1.0)
        self.assertEqual(c.to_int("42.9"), 42)
        self.assertIsNone(c.to_optional_int(""))
        self.assertIsNone(c.to_optional_int(None))
        self.assertTrue(c.to_bool(" TRUE "))
        self.assertTrue(c.to_bool(1))
        self.assertFalse(c.to_bool("False"))
        self.assertFalse(c.to_bool(None))
        self.assertEqual(c.parse_csv_rows(""), [])
        self.assertEqual(c.parse_csv_rows("a,b\n1,2,3\n"), [{"a": "1", "b": "2"}])


class TestFilters(unittest.TestCase):
    def setUp(self):
        self.form_d = c.parse_form_d_csv(FORM_D)
        self.tenders = c.parse_tenders_csv(TENDERS)
        self.cws = c.parse_cws_csv(CWS)

    def names(self, rows, key="company_name"):
        return [r[key] for r in rows]

    def test_form_d(self):
        self.assertEqual(len(c.filter_form_d(self.form_d)), 4)
        self.assertEqual(len(c.filter_form_d(self.form_d, min_score=80)), 2)
        self.assertEqual(len(c.filter_form_d(self.form_d, tech_only=True)), 2)
        self.assertEqual(self.names(c.filter_form_d(self.form_d, funding_tier="SEED")),
                         ["Realty Force Technologies, Inc."])
        self.assertEqual(self.names(c.filter_form_d(self.form_d, funding_tier="series a b")), ["Stemonds Inc."])
        self.assertEqual(self.names(c.filter_form_d(self.form_d, state="ca")), ["Stemonds Inc.", "Broken Row LLC"])
        self.assertEqual(self.names(c.filter_form_d(self.form_d, query="denver")), ["Realty Force Technologies, Inc."])
        self.assertEqual(len(c.filter_form_d(self.form_d, limit=1)), 1)
        self.assertEqual(c.filter_form_d(self.form_d, limit=0), [])
        self.assertEqual(len(c.filter_form_d(self.form_d, limit=None, min_score=None, query="")), 4)

    def test_none_safe(self):
        rows = [{}, {"lead_score": None, "state": None}, None, "junk"]
        self.assertEqual(len(c.filter_form_d(rows)), 2)
        self.assertEqual(c.filter_form_d(rows, state="CA", query="x"), [])
        self.assertEqual(len(c.filter_tenders([{}])), 1)
        self.assertEqual(c.filter_tenders([{}], max_days_to_deadline=5), [])
        self.assertEqual(len(c.filter_cws([{}])), 1)
        self.assertEqual(c.filter_cws(None), [])

    def test_filters_do_not_mutate(self):
        out = c.filter_form_d(self.form_d, limit=1)
        out[0]["company_name"] = "changed"
        self.assertEqual(self.form_d[0]["company_name"], "Stemonds Inc.")

    def test_tenders(self):
        self.assertEqual(len(c.filter_tenders(self.tenders, tech_only=True)), 3)
        self.assertEqual(len(c.filter_tenders(self.tenders, source="uk")), 3)
        self.assertEqual(len(c.filter_tenders(self.tenders, source="uk contracts finder")), 2)
        self.assertEqual(len(c.filter_tenders(self.tenders, source="ted")), 1)
        self.assertEqual(len(c.filter_tenders(self.tenders, min_value=1000000)), 2)
        self.assertEqual(len(c.filter_tenders(self.tenders, max_days_to_deadline=30)), 2)
        self.assertEqual(self.names(c.filter_tenders(self.tenders, query="crm"), "title"),
                         ["Customer Relationship Management Platform (CRM)"])
        self.assertEqual(len(c.filter_tenders(self.tenders, query="BEDFORD")), 1)

    def test_cws(self):
        self.assertEqual(self.names(c.filter_cws(self.cws, growth_signal="Underserved Niche"), "name"),
                         ["Thunderbit: AI Web Scraper"])
        self.assertEqual(len(c.filter_cws(self.cws, min_users=100000)), 3)
        self.assertEqual(len(c.filter_cws(self.cws, min_rating=4.5)), 2)
        self.assertEqual(len(c.filter_cws(self.cws, query="workflow")), 2)
        self.assertEqual(len(c.filter_cws(self.cws, limit=2)), 2)


def run_cli(argv, transport=None, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv, transport=transport or FakeTransport(), stdin=stdin, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


class TestCLI(EnvMixin, unittest.TestCase):
    def test_version_and_help(self):
        code, out, _ = run_cli(["--version"])
        self.assertEqual((code, out.strip()), (0, "b2b-intel-mcp 0.3.0"))
        for argv in (["--help"], ["mcp", "--help"], ["form-d", "--help"]):
            code, out, _ = run_cli(argv)
            self.assertEqual(code, 0)
            self.assertIn("usage:", out)

    def test_invalid_args_exit_2(self):
        for argv in ([], ["nope"], ["form-d", "--limit", "x"], ["form-d", "--limit", "-1"],
                     ["summary", "--format", "csv"], ["tenders", "--min-value", "abc"], ["cws", "--timeout", "0"],
                     ["catalog", "--base-url", "http://127.0.0.1/"], ["summary", "--base-url", "ftp://x.org/"]):
            with self.subTest(argv=argv):
                self.assertEqual(run_cli(argv)[0], 2)

    def test_summary(self):
        code, out, _ = run_cli(["summary"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["run_date"], "2026-12-14")
        self.assertEqual(len(data["checkout"]), 5)
        code, out, _ = run_cli(["summary", "--format", "markdown"])
        self.assertEqual(code, 0)
        self.assertIn("# b2b-intel daily summary (2026-12-14)", out)
        self.assertIn("| gov_tenders | 123 |", out)
        self.assertIn("https://shieldz.cash/unlock/rOb0ryXNbyiJ4EIk_SEX", out)

    def test_form_d_formats(self):
        code, out, _ = run_cli(["form-d", "--tech-only", "--min-score", "80"])
        self.assertEqual(code, 0)
        self.assertEqual([r["lead_score"] for r in json.loads(out)], [100, 80])
        code, out, _ = run_cli(["form-d", "--state", "NY", "--format", "jsonl"])
        self.assertEqual([json.loads(l)["company_name"] for l in out.splitlines()], ["APE6 LLC"])
        code, out, _ = run_cli(["form-d", "--tier", "seed", "--format", "csv"])
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("company_name,industry_group"))
        self.assertIn('"Realty Force Technologies, Inc."', lines[1])
        self.assertEqual(len(lines), 2)

    def test_tenders_cws_catalog(self):
        code, out, _ = run_cli(["tenders", "--tech-only", "--source", "uk", "--max-days", "30", "--query", "crm"])
        self.assertEqual((code, len(json.loads(out))), (0, 1))
        code, out, _ = run_cli(["cws", "--signal", "high_velocity", "--min-users", "1000", "--min-rating", "4"])
        self.assertEqual([r["name"] for r in json.loads(out)], ["Monica: All-In-One AI Assist"])
        code, out, _ = run_cli(["catalog"])
        self.assertEqual(len(json.loads(out)), 5)
        code, out, _ = run_cli(["catalog", "--format", "markdown"])
        self.assertIn("| Chrome Extension Market Signals | $9 USDC | https://shieldz.cash/unlock/y5MdzPMBZzy1y2C6dbgS |", out)

    def test_out_file(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, "leads.csv")
        code, out, _ = run_cli(["form-d", "--format", "csv", "--out", path])
        self.assertEqual((code, out), (0, ""))
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(len(fh.read().splitlines()), 5)
        code, _, err = run_cli(["form-d", "--out", os.path.join(tmp, "missing", "x.json")])
        self.assertEqual(code, 1)
        self.assertIn("cannot write output", err)

    def test_fetch_error_exit_1(self):
        code, out, err = run_cli(["form-d"], transport=FakeTransport(fail={"sample_form_d_preview.csv"}))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("simulated network failure", err)
        code, _, _ = run_cli(["summary"], transport=FakeTransport({"manifest.json": "{bad"}))
        self.assertEqual(code, 1)

    def test_verbose_logs_to_stderr(self):
        code, out, err = run_cli(["catalog", "-v", "--base-url", "http://127.0.0.1:9/", "--allow-private-network"])
        self.assertEqual(code, 0)
        json.loads(out)

    def test_mcp_subcommand(self):
        stdin = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n")
        code, out, err = run_cli(["mcp", "-v"], stdin=stdin)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertIn("MCP server ready", err)


def rpc(server, method, params=None, msg_id=1):
    msg = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        msg["params"] = params
    return server.handle_message(msg)


def tool(server, name, arguments=None):
    result = rpc(server, "tools/call", {"name": name, "arguments": arguments or {}})["result"]
    payload = None if result["isError"] else json.loads(result["content"][0]["text"])
    return result, payload


class TestMCPServer(EnvMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.transport = FakeTransport()
        self.server = m.MCPServer(transport=self.transport)

    def test_initialize_and_ping(self):
        result = rpc(self.server, "initialize", {"protocolVersion": "2024-11-05"})["result"]
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertEqual(result["serverInfo"], {"name": "b2b-intel-mcp", "version": "0.3.0"})
        self.assertIn("tools", result["capabilities"])
        self.assertIsNone(self.server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertTrue(self.server.initialized)
        self.assertEqual(rpc(self.server, "ping", msg_id="abc"), {"jsonrpc": "2.0", "id": "abc", "result": {}})

    def test_protocol_errors(self):
        self.assertEqual(self.server.handle_text("{nope")["error"]["code"], -32700)
        self.assertEqual(rpc(self.server, "does/not/exist")["error"]["code"], -32601)
        self.assertEqual(self.server.handle_message({"id": 1, "method": "ping"})["error"]["code"], -32600)
        self.assertEqual(self.server.handle_message([1])[0]["error"]["code"], -32600)
        self.assertEqual(self.server.handle_message([])["error"]["code"], -32600)
        self.assertEqual(rpc(self.server, "tools/list", params=[1])["error"]["code"], -32602)
        batch = self.server.handle_message([{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                            {"jsonrpc": "2.0", "method": "notifications/cancelled"}])
        self.assertEqual(batch, [{"jsonrpc": "2.0", "id": 1, "result": {}}])

    def test_tools_list(self):
        tools = rpc(self.server, "tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], [
            "b2b_intel_summary", "b2b_intel_form_d_preview", "b2b_intel_tenders_preview", "b2b_intel_cws_preview",
            "b2b_intel_catalog", "b2b_intel_recommend_pack"])
        for t in tools:
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertIn("base_url", t["inputSchema"]["properties"])

    def test_summary_and_catalog_tools(self):
        result, payload = tool(self.server, "b2b_intel_summary")
        self.assertFalse(result["isError"])
        self.assertEqual(payload["manifest"]["run_date"], "2026-12-14")
        self.assertEqual(len(payload["checkout"]), 5)
        _, payload = tool(self.server, "b2b_intel_catalog")
        self.assertEqual(payload["packs"][4]["pack_id"], "rOb0ryXNbyiJ4EIk_SEX")
        self.assertIn("# B2B Public Intelligence Data Packs", payload["llms_txt"])

    def test_preview_tools(self):
        _, p = tool(self.server, "b2b_intel_form_d_preview", {"min_score": 80, "tech_only": True, "state": "co"})
        self.assertEqual((p["count"], p["rows"][0]["company_name"]), (1, "Realty Force Technologies, Inc."))
        self.assertEqual([x["checkout_url"].rsplit("/", 1)[1] for x in p["checkout"]],
                         ["AIJSRZwSNAJ_neiFkKJM", "oV749dVXg0XtYKir2O1n", "rOb0ryXNbyiJ4EIk_SEX"])
        _, p = tool(self.server, "b2b_intel_tenders_preview",
                    {"tech_only": True, "min_value": 1000000, "max_days_to_deadline": 30, "source": "UK"})
        self.assertEqual(p["count"], 1)
        self.assertEqual(p["checkout"][0]["title"], "US/EU/UK Government Procurement Radar")
        _, p = tool(self.server, "b2b_intel_cws_preview", {"growth_signal": "emerging", "min_rating": 4.5, "limit": 5})
        self.assertEqual([r["name"] for r in p["rows"]], ["dassi: AI Agent for Chrome"])
        self.assertEqual(p["filters"]["limit"], 5)
        _, p = tool(self.server, "b2b_intel_cws_preview", {"query": None})
        self.assertEqual(p["count"], 4)

    def test_tool_errors_do_not_crash(self):
        bad_calls = [
            ("no_such_tool", {}),
            ("b2b_intel_form_d_preview", {"limit": "5"}),
            ("b2b_intel_form_d_preview", {"tech_only": "yes"}),
            ("b2b_intel_form_d_preview", {"min_score": 1.5}),
            ("b2b_intel_form_d_preview", {"min_score": 101}),
            ("b2b_intel_tenders_preview", {"min_value": True}),
            ("b2b_intel_cws_preview", {"limit": -1}),
            ("b2b_intel_cws_preview", {"bogus": 1}),
            ("b2b_intel_summary", {"base_url": "http://169.254.169.254/"}),
            ("b2b_intel_summary", {"timeout": 0}),
        ]
        for name, args in bad_calls:
            with self.subTest(name=name, args=args):
                result, _ = tool(self.server, name, args)
                self.assertTrue(result["isError"])
                self.assertTrue(result["content"][0]["text"].startswith("Error:"))
        result = rpc(self.server, "tools/call", {"name": "b2b_intel_summary", "arguments": "x"})["result"]
        self.assertTrue(result["isError"])
        result = rpc(self.server, "tools/call", {})["result"]
        self.assertTrue(result["isError"])
        failing = m.MCPServer(transport=FakeTransport(fail={"sample_cws_preview.csv"}))
        result, _ = tool(failing, "b2b_intel_cws_preview")
        self.assertTrue(result["isError"])
        self.assertIn("simulated network failure", result["content"][0]["text"])
        self.assertEqual(rpc(failing, "ping")["result"], {})

    def test_catalog_failure_degrades(self):
        server = m.MCPServer(transport=FakeTransport(fail={"llms.txt"}))
        result, payload = tool(server, "b2b_intel_form_d_preview")
        self.assertFalse(result["isError"])
        self.assertEqual(payload["checkout"], [])
        self.assertIn("checkout_error", payload)

    def test_resources(self):
        resources = rpc(self.server, "resources/list")["result"]["resources"]
        self.assertEqual([(r["uri"], r["mimeType"]) for r in resources],
                         [("b2b-intel://manifest", "application/json"), ("b2b-intel://llms", "text/markdown"),
                          ("b2b-intel://schema", "text/markdown")])
        content = rpc(self.server, "resources/read", {"uri": "b2b-intel://manifest"})["result"]["contents"][0]
        self.assertEqual(json.loads(content["text"])["counts"]["cws_signals"], 19)
        content = rpc(self.server, "resources/read", {"uri": "b2b-intel://llms"})["result"]["contents"][0]
        self.assertEqual(content["mimeType"], "text/markdown")
        self.assertEqual(rpc(self.server, "resources/read", {"uri": "b2b-intel://nope"})["error"]["code"], -32602)
        self.assertEqual(rpc(self.server, "resources/read", {})["error"]["code"], -32602)
        failing = m.MCPServer(transport=FakeTransport(fail={"manifest.json"}))
        self.assertEqual(rpc(failing, "resources/read", {"uri": "b2b-intel://manifest"})["error"]["code"], -32603)

    def test_prompts(self):
        prompts = rpc(self.server, "prompts/list")["result"]["prompts"]
        self.assertEqual([p["name"] for p in prompts],
                         ["daily_funded_prospects", "gov_it_rfp_triage", "chrome_niche_opportunity", "b2b_intel_brief"])
        res = rpc(self.server, "prompts/get", {"name": "daily_funded_prospects",
                                               "arguments": {"min_score": "70", "state": "CA"}})["result"]
        text = res["messages"][0]["content"]["text"]
        self.assertIn("min_score=70, state='CA'", text)
        self.assertEqual(res["messages"][0]["role"], "user")
        text = rpc(self.server, "prompts/get", {"name": "gov_it_rfp_triage", "arguments": {"source": "TED"}}
                   )["result"]["messages"][0]["content"]["text"]
        self.assertIn("source='TED'", text)
        self.assertIn("result", rpc(self.server, "prompts/get", {"name": "chrome_niche_opportunity"}))
        for params in ({"name": "nope"}, {}, {"name": "daily_funded_prospects", "arguments": {"min_score": 70}},
                       {"name": "daily_funded_prospects", "arguments": {"min_score": "abc"}},
                       {"name": "gov_it_rfp_triage", "arguments": ["TED"]}):
            with self.subTest(params=params):
                self.assertEqual(rpc(self.server, "prompts/get", params)["error"]["code"], -32602)


class TestStdio(EnvMixin, unittest.TestCase):
    def _frame(self, obj):
        body = json.dumps(obj, ensure_ascii=False)
        return "Content-Length: {}\r\nContent-Type: application/json\r\n\r\n{}".format(len(body.encode("utf-8")), body)

    def test_ndjson_and_content_length(self):
        data = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
                + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n\n"
                + self._frame({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                + self._frame({"jsonrpc": "2.0", "id": 3, "method": "prompts/get",
                               "params": {"name": "gov_it_rfp_triage", "arguments": {"source": "München"}}})
                + "not json\n"
                + json.dumps({"jsonrpc": "2.0", "id": 4, "method": "resources/list"}) + "\n")
        stdin = io.TextIOWrapper(io.BytesIO(data.encode("utf-8")), encoding="utf-8")
        out = io.StringIO()
        self.assertEqual(m.serve(stdin, out, transport=FakeTransport()), 0)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r.get("id") for r in replies], [1, 2, 3, None, 4])
        self.assertEqual(len(replies[1]["result"]["tools"]), 6)
        self.assertIn("München", replies[2]["result"]["messages"][0]["content"]["text"])
        self.assertEqual(replies[3]["error"]["code"], -32700)

    def test_text_stream_and_truncated_frame(self):
        data = self._frame({"jsonrpc": "2.0", "id": 9, "method": "ping"}) + "Content-Length: 500\r\n\r\n{"
        out = io.StringIO()
        self.assertEqual(m.serve(io.StringIO(data), out), 0)
        self.assertEqual(out.getvalue(), '{"jsonrpc":"2.0","id":9,"result":{}}\n')

    def test_bad_content_length(self):
        out = io.StringIO()
        m.serve(io.StringIO("Content-Length: abc\r\n\r\n" + json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n"), out)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["result"], {})


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MANIFEST_V5 = dict(MANIFEST, schema_version="v5", classification={
    "form_d_tech_leads": 2,
    "form_d_funding_tiers": {"seed": 2, "series_a_b": 1},
    "gov_tech_tenders": 3,
    "cws_growth_signals": {"emerging": 1, "high_velocity": 1, "underserved_niche": 1, "standard": 1},
    "form_d_b2b_icp_leads": 3,
    "future_metric": 7,
})
FILES_V5 = dict(FILES, **{"manifest.json": json.dumps(MANIFEST_V5)})

URL_FORM_D = "https://shieldz.cash/unlock/AIJSRZwSNAJ_neiFkKJM"
URL_TENDERS = "https://shieldz.cash/unlock/Hh9_A1_hcp6sa5GmC8xv"
URL_CWS = "https://shieldz.cash/unlock/y5MdzPMBZzy1y2C6dbgS"
URL_BUNDLE = "https://shieldz.cash/unlock/oV749dVXg0XtYKir2O1n"
URL_PRO = "https://shieldz.cash/unlock/rOb0ryXNbyiJ4EIk_SEX"


def _load_json(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return json.load(fh)


class TestMetadata(unittest.TestCase):
    def test_pyproject_and_server_json(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as fh:
            pyproject = fh.read()
        self.assertIn('version = "0.3.0"', pyproject)
        self.assertIn("dependencies = []", pyproject)
        self.assertEqual(_load_json("server.json")["version"], b2b_intel_mcp.__version__)

    def test_well_known_mcp_json(self):
        server = _load_json("server.json")
        mcp = _load_json(".well-known", "mcp.json")
        for key in ("name", "title", "version", "websiteUrl", "repository"):
            self.assertEqual(mcp[key], server[key], key)
        self.assertEqual(mcp["version"], "0.3.0")
        self.assertEqual(mcp["protocolVersion"], m.PROTOCOL_VERSION)
        runners = {t["runner"]: t for t in mcp["transports"]}
        self.assertEqual(set(runners), {"uvx", "pipx"})
        self.assertTrue(all(t["type"] == "stdio" for t in mcp["transports"]))
        self.assertEqual(runners["uvx"]["args"],
                         ["--from", "git+https://github.com/tuonili/b2b-intel.git", "b2b-intel", "mcp"])
        self.assertIn("git+https://github.com/tuonili/b2b-intel.git", runners["pipx"]["args"])
        self.assertEqual(mcp["capabilities"]["tools"], [t["name"] for t in m.TOOLS])
        self.assertEqual(mcp["capabilities"]["resources"], [r["uri"] for r in m.RESOURCES])
        self.assertEqual(mcp["capabilities"]["prompts"], [p["name"] for p in m.PROMPTS])

    def test_well_known_agent_card(self):
        card = _load_json(".well-known", "agent-card.json")
        self.assertEqual(card["name"], "b2b-intel")
        self.assertEqual(card["url"], BASE)
        self.assertEqual(card["version"], "0.3.0")
        for key in ("description", "capabilities", "defaultInputModes", "defaultOutputModes", "skills"):
            self.assertIn(key, card)
        skill_ids = [s["id"] for s in card["skills"]]
        self.assertEqual(skill_ids, [t["name"] for t in m.TOOLS])
        for skill in card["skills"]:
            self.assertTrue(skill["name"] and skill["description"] and skill["tags"])
        text = json.dumps(card)
        self.assertIn(BASE + "llms.txt", text)
        self.assertIn(BASE + "manifest.json", text)
        self.assertIn("uvx --from git+https://github.com/tuonili/b2b-intel.git b2b-intel mcp", text)
        self.assertNotIn("shieldz.cash", text)  # checkout links live only in llms.txt

    def test_nojekyll(self):
        path = os.path.join(ROOT, ".nojekyll")
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.path.getsize(path), 0)

    def test_package_exports(self):
        self.assertIs(b2b_intel_mcp.recommend_packs, c.recommend_packs)
        self.assertIs(b2b_intel_mcp.fetch_recommendations, c.fetch_recommendations)
        self.assertIs(b2b_intel_mcp.schema_markdown, c.schema_markdown)
        for name in b2b_intel_mcp.__all__:
            self.assertTrue(hasattr(b2b_intel_mcp, name), name)

    def test_no_hardcoded_checkout_links_in_package(self):
        pkg = os.path.join(ROOT, "src", "b2b_intel_mcp")
        for name in os.listdir(pkg):
            if name.endswith(".py"):
                with open(os.path.join(pkg, name), encoding="utf-8") as fh:
                    self.assertIsNone(re.search(r"shieldz\.cash/unlock/[A-Za-z0-9_-]{4,}", fh.read()), name)


class TestRecommendPacks(unittest.TestCase):
    def setUp(self):
        self.catalog = c.parse_checkout_catalog(LLMS)
        self.live_urls = {e["checkout_url"] for e in self.catalog}

    def cats(self, recs):
        return [r["category"] for r in recs]

    def test_generic_goal_orders_by_fit(self):
        for goal in ("", "   ", "what should I buy?", "small business"):
            with self.subTest(goal=goal):
                recs = c.recommend_packs(self.catalog, goal=goal)
                self.assertEqual(self.cats(recs), ["bundle", "pro_suite", "form_d", "gov_tenders", "cws"])
                self.assertEqual([r["rank"] for r in recs], [1, 2, 3, 4, 5])
                self.assertTrue(all("General best-fit pick." in r["rationale"] for r in recs[1:]))

    def test_goal_keywords(self):
        cases = {
            "Funded startup ICP leads": ("form_d", URL_FORM_D, 19.0),
            "VC-backed companies from Form-D": ("form_d", URL_FORM_D, 19.0),
            "IT RFP / procurement": ("gov_tenders", URL_TENDERS, 29.0),
            "sam.gov contracts": ("gov_tenders", URL_TENDERS, 29.0),
            "Chrome extension niche": ("cws", URL_CWS, 9.0),
            "CWS": ("cws", URL_CWS, 9.0),
            "give me everything": ("bundle", URL_BUNDLE, 39.0),
            "all-in-one bundle": ("bundle", URL_BUNDLE, 39.0),
            "self-hosted python pipeline": ("pro_suite", URL_PRO, 29.0),
            "scraper source for automation": ("pro_suite", URL_PRO, 29.0),
        }
        for goal, (cat, url, price) in cases.items():
            with self.subTest(goal=goal):
                top = c.recommend_packs(self.catalog, goal=goal)[0]
                self.assertEqual((top["category"], top["checkout_url"], top["price_usd"]), (cat, url, price))
                self.assertTrue(top["matched_keywords"])
                self.assertIn("Matches your goal", top["rationale"])

    def test_multi_dataset_goal_prefers_bundle(self):
        recs = c.recommend_packs(self.catalog, goal="startups and gov tenders")
        self.assertEqual(self.cats(recs)[:3], ["bundle", "gov_tenders", "form_d"])
        recs = c.recommend_packs(self.catalog, goal="startups, tenders and chrome extensions")
        self.assertEqual(recs[0]["category"], "bundle")
        self.assertIn("Covers every dataset you asked about", recs[0]["rationale"])
        self.assertIn("Saves $18 vs. buying the 3 packs separately ($57).", recs[0]["rationale"])

    def test_budget(self):
        self.assertEqual(self.cats(c.recommend_packs(self.catalog, goal="everything", max_budget_usd=20)),
                         ["form_d", "cws"])
        self.assertEqual(self.cats(c.recommend_packs(self.catalog, max_budget_usd=29)),
                         ["pro_suite", "form_d", "gov_tenders", "cws"])
        self.assertEqual(c.recommend_packs(self.catalog, max_budget_usd=5), [])
        self.assertEqual(c.recommend_packs(self.catalog, max_budget_usd=0), [])
        for bad in (-1, "abc", float("nan")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    c.recommend_packs(self.catalog, max_budget_usd=bad)
        report = c.build_recommendations(self.catalog, goal="tenders", max_budget_usd=20)
        self.assertEqual({e["category"]: e["reason"] for e in report["excluded"]},
                         {"gov_tenders": "over budget", "bundle": "over budget", "pro_suite": "over budget"})

    def test_unknown_price_dropped_under_budget(self):
        catalog = c.parse_checkout_catalog("- [Daily SEC Form D Feed](https://shieldz.cash/unlock/AbCdEf12)\n")
        self.assertEqual(len(c.recommend_packs(catalog)), 1)
        self.assertEqual(c.recommend_packs(catalog, max_budget_usd=100), [])
        report = c.build_recommendations(catalog, max_budget_usd=100)
        self.assertEqual(report["excluded"][0]["reason"], "price unknown")

    def test_self_hosted_flag(self):
        recs = c.recommend_packs(self.catalog, goal="startups", self_hosted=True)
        self.assertEqual(recs[0]["category"], "pro_suite")
        self.assertIn("self-hosted option", recs[0]["rationale"])
        self.assertEqual(recs[1]["category"], "form_d")
        recs = c.recommend_packs(self.catalog, self_hosted=True, max_budget_usd=20)
        self.assertNotIn("pro_suite", self.cats(recs))

    def test_manifest_counts_and_v5_unlocks(self):
        recs = {r["category"]: r for r in c.recommend_packs(self.catalog, MANIFEST_V5, goal="startups")}
        self.assertEqual(recs["form_d"]["record_count"], 25)
        self.assertEqual(recs["gov_tenders"]["record_count"], 123)
        self.assertEqual(recs["cws"]["record_count"], 19)
        self.assertEqual(recs["bundle"]["record_count"], 167)
        self.assertIsNone(recs["pro_suite"]["record_count"])
        unlocks = " ".join(recs["form_d"]["v5_unlocks"])
        for needle in ("All 25 records", "`executives`", "`primary_executive`", "`is_b2b_icp`",
                       "`funding_completion_pct`", "`sec_cik_url`", "`executive_count`"):
            self.assertIn(needle, unlocks)
        self.assertIn("dedupe_gov_tenders", " ".join(recs["gov_tenders"]["v5_unlocks"]))
        self.assertIn("`opportunity_score`", " ".join(recs["cws"]["v5_unlocks"]))
        self.assertIn("167 records today", recs["bundle"]["v5_unlocks"][0])
        self.assertIn("3 v5 B2B ICP", recs["form_d"]["rationale"])
        for rec in recs.values():
            self.assertTrue(rec["v5_unlocks"])
            self.assertIn(rec["checkout_url"], self.live_urls)
        no_manifest = c.recommend_packs(self.catalog, goal="startups")[0]
        self.assertIsNone(no_manifest["record_count"])
        self.assertIn("complete daily dataset", no_manifest["v5_unlocks"][0])

    def test_only_live_entries(self):
        self.assertEqual(c.recommend_packs([]), [])
        self.assertEqual(c.recommend_packs(None), [])
        other = c.parse_checkout_catalog("- [Plain Pack — $3 USDC](https://shieldz.cash/unlock/AbCdEf12)\n")
        self.assertEqual(c.recommend_packs(other), [])
        rotated = LLMS.replace("AIJSRZwSNAJ_neiFkKJM", "RotatedFormD_0001")
        top = c.recommend_packs(c.parse_checkout_catalog(rotated), goal="form d")[0]
        self.assertEqual(top["checkout_url"], "https://shieldz.cash/unlock/RotatedFormD_0001")
        recs = c.recommend_packs(self.catalog + ["junk", None, {"title": "No URL Bundle", "category": "bundle"}])
        self.assertEqual(len(recs), 5)

    def test_deterministic_and_report(self):
        a = c.build_recommendations(self.catalog, MANIFEST_V5, goal="Chrome niche", base_url=BASE)
        b = c.build_recommendations(self.catalog, MANIFEST_V5, goal="Chrome niche", base_url=BASE)
        self.assertEqual(a, b)
        self.assertEqual(a["matched_categories"], ["cws"])
        self.assertFalse(a["generic"])
        self.assertEqual((a["run_date"], a["schema_version"], a["count"]), ("2026-12-14", "v5", 5))
        self.assertEqual(a["llms_txt"], BASE + "llms.txt")
        self.assertTrue(c.build_recommendations(self.catalog)["generic"])
        json.dumps(a)  # JSON-serialisable


class TestRecommendCLI(EnvMixin, unittest.TestCase):
    def test_json(self):
        code, out, err = run_cli(["recommend", "--goal", "funded startups"], transport=FakeTransport(FILES_V5))
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(data["goal"], "funded startups")
        self.assertEqual(data["recommendations"][0]["checkout_url"], URL_FORM_D)
        self.assertEqual(data["recommendations"][0]["record_count"], 25)
        self.assertEqual(data["schema_version"], "v5")
        code, out, _ = run_cli(["recommend", "--max-budget", "10"])
        self.assertEqual([r["category"] for r in json.loads(out)["recommendations"]], ["cws"])
        code, out, _ = run_cli(["recommend", "--self-hosted", "--format", "json"])
        self.assertEqual(json.loads(out)["recommendations"][0]["checkout_url"], URL_PRO)

    def test_markdown(self):
        code, out, _ = run_cli(["recommend", "--goal", "funded startups", "--format", "markdown"],
                               transport=FakeTransport(FILES_V5))
        self.assertEqual(code, 0)
        self.assertIn("# b2b-intel pack recommendations", out)
        self.assertIn("- Goal: funded startups", out)
        self.assertIn("| 1 | Daily SEC Form D Funded Startups Feed | $19 USDC | {} |".format(URL_FORM_D), out)
        self.assertIn("Full-pack only: `executives`, `primary_executive` (never in previews)", out)
        self.assertIn("- Records in today's run: 25", out)
        code, out, _ = run_cli(["recommend", "--max-budget", "1", "--format", "markdown"])
        self.assertEqual(code, 0)
        self.assertIn("_No pack in llms.txt matches these constraints._", out)
        self.assertIn("Excluded by budget:", out)
        code, out, _ = run_cli(["recommend", "--format", "markdown"])
        self.assertIn("_(none: general best fit)_", out)

    def test_errors(self):
        for argv in (["recommend", "--max-budget", "-5"], ["recommend", "--max-budget", "abc"],
                     ["recommend", "--format", "csv"], ["recommend", "--base-url", "http://10.0.0.1/"]):
            with self.subTest(argv=argv):
                self.assertEqual(run_cli(argv)[0], 2)
        code, out, err = run_cli(["recommend"], transport=FakeTransport(fail={"llms.txt"}))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("simulated network failure", err)
        code, out, _ = run_cli(["recommend", "--format", "markdown"], transport=FakeTransport(fail={"manifest.json"}))
        self.assertEqual(code, 0)
        self.assertIn("manifest.json unavailable", out)

    def test_help_lists_recommend(self):
        code, out, _ = run_cli(["--help"])
        self.assertIn("recommend", out)
        code, out, _ = run_cli(["recommend", "--help"])
        for flag in ("--goal", "--max-budget", "--self-hosted", "--format"):
            self.assertIn(flag, out)


class TestRecommendTool(EnvMixin, unittest.TestCase):
    def test_recommend_tool(self):
        server = m.MCPServer(transport=FakeTransport(FILES_V5))
        result, payload = tool(server, "b2b_intel_recommend_pack", {"goal": "gov tenders rfp", "max_budget_usd": 30})
        self.assertFalse(result["isError"])
        self.assertEqual(payload["recommendations"][0]["category"], "gov_tenders")
        self.assertEqual(payload["recommendations"][0]["checkout_url"], URL_TENDERS)
        self.assertEqual(payload["recommendations"][0]["record_count"], 123)
        self.assertEqual([e["category"] for e in payload["excluded"]], ["bundle"])
        _, payload = tool(server, "b2b_intel_recommend_pack", {"self_hosted": True})
        self.assertEqual(payload["recommendations"][0]["category"], "pro_suite")
        _, payload = tool(server, "b2b_intel_recommend_pack")
        self.assertTrue(payload["generic"])
        self.assertEqual(payload["recommendations"][0]["category"], "bundle")

    def test_recommend_tool_errors(self):
        server = m.MCPServer(transport=FakeTransport())
        for args in ({"max_budget_usd": -1}, {"max_budget_usd": "5"}, {"self_hosted": "yes"}, {"goal": 5},
                     {"budget": 5}):
            with self.subTest(args=args):
                result, _ = tool(server, "b2b_intel_recommend_pack", args)
                self.assertTrue(result["isError"])
        result, _ = tool(m.MCPServer(transport=FakeTransport(fail={"llms.txt"})), "b2b_intel_recommend_pack")
        self.assertTrue(result["isError"])
        result, payload = tool(m.MCPServer(transport=FakeTransport(fail={"manifest.json"})), "b2b_intel_recommend_pack")
        self.assertFalse(result["isError"])
        self.assertIn("manifest_error", payload)
        self.assertIsNone(payload["recommendations"][0]["record_count"])


class TestSchemaResourceAndBrief(EnvMixin, unittest.TestCase):
    def test_schema_resource_is_offline(self):
        transport = FakeTransport({})
        server = m.MCPServer(transport=transport)
        content = rpc(server, "resources/read", {"uri": "b2b-intel://schema"})["result"]["contents"][0]
        self.assertEqual(transport.urls, [])
        self.assertEqual((content["uri"], content["mimeType"]), ("b2b-intel://schema", "text/markdown"))
        text = content["text"]
        for needle in ("# b2b-intel data schema (v6)", "`form_d_funded_leads`", "`gov_tenders_digest`",
                       "`cws_market_signals`", "| `primary_executive` | string | v5 | full pack only (never in previews) |",
                       "| `executives` | list of strings | - | full pack only (never in previews) |",
                       "| `lead_score` | integer 0-100 | v4 | preview + full pack |",
                       "| `is_b2b_icp` | boolean | v5 | full pack |", "dedupe_gov_tenders", "`opportunity_score`",
                       "form_d_b2b_icp_leads"):
            self.assertIn(needle, text)
        self.assertEqual(text, c.schema_markdown())

    def test_schema_matches_published_previews(self):
        for ds in c.DATASET_SCHEMAS:
            with self.subTest(dataset=ds["dataset"]):
                with open(os.path.join(ROOT, ds["preview_file"]), encoding="utf-8") as fh:
                    header = fh.readline().strip().lstrip("﻿").split(",")
                self.assertEqual(tuple(header), ds["preview_columns"])
                names = [f[0] for f in ds["fields"]]
                self.assertTrue(set(ds["preview_columns"]) <= set(names))
                self.assertFalse(set(ds["full_pack_only"]) & set(ds["preview_columns"]))

    def test_brief_prompt(self):
        server = m.MCPServer(transport=FakeTransport())
        listed = {p["name"]: p for p in rpc(server, "prompts/list")["result"]["prompts"]}
        self.assertEqual(listed["b2b_intel_brief"]["arguments"][0]["name"], "focus")
        self.assertFalse(listed["b2b_intel_brief"]["arguments"][0]["required"])

        def text(arguments=None):
            params = {"name": "b2b_intel_brief"}
            if arguments is not None:
                params["arguments"] = arguments
            return rpc(server, "prompts/get", params)["result"]["messages"][0]["content"]["text"]

        default = text()
        for needle in ("b2b_intel_summary", "b2b-intel://schema", "b2b_intel_recommend_pack", "goal='all'",
                       "Base USDC", "b2b_intel_form_d_preview", "b2b_intel_tenders_preview", "b2b_intel_cws_preview"):
            self.assertIn(needle, default)
        self.assertEqual(text({"focus": "  "}), default)
        self.assertEqual(text({"focus": "bundle"}), default)
        startups = text({"focus": "startups"})
        self.assertIn("b2b_intel_form_d_preview", startups)
        self.assertIn("goal='funded startups icp'", startups)
        self.assertNotIn("b2b_intel_cws_preview", startups)
        self.assertIn("goal='gov tenders rfp'", text({"focus": "Tenders"}))
        self.assertIn("growth_signal='underserved_niche'", text({"focus": "extensions"}))
        self.assertEqual(text({"focus": "Chrome"}), text({"focus": "extensions"}))
        for arguments in ({"focus": "weather"}, {"focus": 3}, ["all"]):
            with self.subTest(arguments=arguments):
                reply = rpc(server, "prompts/get", {"name": "b2b_intel_brief", "arguments": arguments})
                self.assertEqual(reply["error"]["code"], -32602)


class TestV5Summary(EnvMixin, unittest.TestCase):
    def test_summary_markdown_v5(self):
        code, out, _ = run_cli(["summary", "--format", "markdown"], transport=FakeTransport(FILES_V5))
        self.assertEqual(code, 0)
        self.assertIn("- Schema: v5", out)
        self.assertIn("## Classification (v5)", out)
        self.assertIn("| Form D B2B ICP leads (v5) | `form_d_b2b_icp_leads` | 3 |", out)
        self.assertIn("| Form D funding tiers | `form_d_funding_tiers` | seed: 2, series_a_b: 1 |", out)
        self.assertIn("| Tech tenders | `gov_tech_tenders` | 3 |", out)
        self.assertIn("| future_metric | `future_metric` | 7 |", out)
        self.assertLess(out.index("form_d_b2b_icp_leads"), out.index("form_d_tech_leads"))
        self.assertLess(out.index("## Classification"), out.index("## Full daily packs"))

    def test_summary_markdown_without_classification(self):
        files = dict(FILES, **{"manifest.json": json.dumps(dict(MANIFEST, classification={}))})
        code, out, _ = run_cli(["summary", "--format", "markdown"], transport=FakeTransport(files))
        self.assertEqual(code, 0)
        self.assertNotIn("## Classification", out)
        code, out, _ = run_cli(["summary", "--format", "markdown"])
        self.assertIn("| Form D tech leads | `form_d_tech_leads` | 4 |", out)

    def test_summary_json_and_tool_v5(self):
        code, out, _ = run_cli(["summary"], transport=FakeTransport(FILES_V5))
        data = json.loads(out)
        self.assertEqual((data["schema_version"], data["classification"]["form_d_b2b_icp_leads"]), ("v5", 3))
        desc = m._TOOL_INDEX["b2b_intel_summary"]["description"]
        self.assertIn("v5", desc)
        self.assertNotIn("v4", desc)
        _, payload = tool(m.MCPServer(transport=FakeTransport(FILES_V5)), "b2b_intel_summary")
        self.assertEqual(payload["classification"]["form_d_b2b_icp_leads"], 3)


# ----------------------------------------------------------------------------- 0.3.0 / schema v6


def _no_network(*args, **kwargs):
    raise AssertionError("tests must stay offline: a real network call was attempted")


_NETWORK_GUARDS = []


def setUpModule():
    """Hard offline guard: any real socket connect or DNS lookup fails the run (tests use FakeTransport)."""
    for target in ("socket.socket.connect", "socket.socket.connect_ex", "socket.create_connection",
                   "socket.getaddrinfo"):
        patcher = mock.patch(target, _no_network)
        patcher.start()
        _NETWORK_GUARDS.append(patcher)


def tearDownModule():
    while _NETWORK_GUARDS:
        _NETWORK_GUARDS.pop().stop()


MANIFEST_V6 = {
    "run_date": "2026-12-15",
    "generated_at_utc": "2026-12-15T08:01:43+00:00",
    "counts": {"form_d_leads": 80, "gov_tenders": 133, "cws_signals": 39},
    "schema_version": "v6",
    "classification": {
        "form_d_tech_leads": 1,
        "form_d_funding_tiers": {"growth": 1, "seed": 35, "series_a_b": 12, "undisclosed": 32},
        "gov_tech_tenders": 10,
        "cws_growth_signals": {"emerging": 5, "high_velocity": 4, "standard": 25, "underserved_niche": 5},
        "form_d_b2b_icp_leads": 1,
        "form_d_operating_leads": 11,
    },
    "source_errors": {},
}
V6_FORM_D_FIELDS = ("is_operating_company", "sec_website", "sic_code", "sic_description", "state_of_inc")

# Realistic v6 rows (preview columns + v6 full-pack columns); websites / SIC values are illustrative fixtures.
FORM_D_V6 = """company_name,industry_group,entity_type,city,state,phone,total_offering_amount,total_amount_sold,sec_filing_url,is_tech,funding_tier,lead_score,is_operating_company,sec_website,sic_code,sic_description,state_of_inc
"Veriti Intelligence, Inc",Other Technology,Corporation,JACKSON,MI,574-584-5034,1500000.0,100000.0,https://www.sec.gov/Archives/edgar/data/2169895/000216989526000001/0002169895-26-000001-index.htm,True,seed,80,True,https://veriti.example,7372,Services-Prepackaged Software,DE
"Archimedes Vascular, Inc.",Other Health Care,Corporation,IRVINE,CA,205-542-7292,16599993.0,9399995.0,https://www.sec.gov/Archives/edgar/data/2169698/000216969826000001/0002169698-26-000001-index.htm,False,series_a_b,65,True,,,,DE
Stout Park LLC,Restaurants,Limited Liability Company,NEW YORK,NY,2124046150,2000000.0,500000.0,https://www.sec.gov/Archives/edgar/data/2170166/000217016626000001/0002170166-26-000001-index.htm,False,seed,45,True,,5812,Retail-Eating Places,NY
Granite Peak Opportunities LP,Pooled Investment Fund,Limited Partnership,DALLAS,TX,214-555-0100,50000000.0,30000000.0,https://www.sec.gov/e,False,growth,65,False,,,,DE
Acme Growth SPV I LLC,Other,Limited Liability Company,AUSTIN,TX,512-555-0199,3000000.0,2500000.0,https://www.sec.gov/f,False,series_a_b,65,,,,,
"""
FILES_V6 = dict(FILES, **{"manifest.json": json.dumps(MANIFEST_V6), "sample_form_d_preview.csv": FORM_D_V6})
V6_OPERATING = ["Veriti Intelligence, Inc", "Archimedes Vascular, Inc.", "Stout Park LLC"]
FIXTURE_OPERATING = ["Stemonds Inc.", "Realty Force Technologies, Inc.", "Broken Row LLC"]
WEB_INTEL = "uvx --from git+https://github.com/tuonili/web-intel-cli.git web-intel audit <domain> --discover"
README_V6_LINKS = (
    "https://shieldz.cash/unlock/liJ8YWy7ZFx3KKug9Qds",
    "https://shieldz.cash/unlock/pwczEO-_Od4r8aURf-hq",
    "https://shieldz.cash/unlock/CBBQeh4ipC4JJpios3XA",
    "https://shieldz.cash/unlock/iIHIjmQ3jNqiIsPXvt7u",
    "https://shieldz.cash/unlock/rOb0ryXNbyiJ4EIk_SEX",
)


class TestV6Schema(unittest.TestCase):
    def test_schema_version_and_v6_fields(self):
        self.assertEqual(c.SCHEMA_VERSION, "v6")
        ds = c.dataset_schema("form_d")
        fields = {f[0]: f for f in ds["fields"]}
        for name in V6_FORM_D_FIELDS:
            with self.subTest(field=name):
                self.assertEqual(fields[name][2], "v6")
                self.assertNotIn(name, ds["preview_columns"])
                self.assertNotIn(name, ds["full_pack_only"])
        self.assertEqual(fields["is_operating_company"][1], "boolean")
        for name in V6_FORM_D_FIELDS[1:]:
            self.assertEqual(fields[name][1], "string")
        self.assertEqual(ds["full_pack_only"], ("executives", "primary_executive"))
        self.assertEqual(ds["preview_columns"][-1], "lead_score")
        self.assertIn('always false when industry_group contains "pooled investment"', fields["is_tech"][3])
        changes = " ".join(ds["v6_changes"])
        for needle in ("`is_operating_company`", "80 Form D filings", "top 25 operating leads", "`sec_website`"):
            self.assertIn(needle, changes)
        self.assertIn("50 notices per call", " ".join(c.dataset_schema("gov_tenders")["v6_changes"]))
        self.assertIn("4 search queries per run", " ".join(c.dataset_schema("cws")["v6_changes"]))
        for item in c.DATASET_SCHEMAS:
            self.assertTrue(item["v5_changes"] and item["v6_changes"], item["dataset"])

    def test_schema_markdown_v6(self):
        text = c.schema_markdown()
        self.assertTrue(text.startswith("# b2b-intel data schema (v6)"))
        for needle in ("| `is_operating_company` | boolean | v6 | full pack |",
                       "| `sec_website` | string | v6 | full pack |", "| `sic_code` | string | v6 | full pack |",
                       "| `sic_description` | string | v6 | full pack |", "| `state_of_inc` | string | v6 | full pack |",
                       "| `is_b2b_icp` | boolean | v5 | full pack |",
                       "| `company_name` | string | - | preview + full pack |",
                       "| `primary_executive` | string | v5 | full pack only (never in previews) |",
                       "- v5 fields (full pack): `sec_cik_url`",
                       "- v6 fields (full pack): `is_operating_company`, `sec_website`, `sic_code`, `sic_description`, "
                       "`state_of_inc`",
                       "- v6: widened US SAM.gov coverage (50 notices per call)",
                       "- v6: widened Chrome Web Store coverage (4 search queries per run)",
                       "classification.form_d_operating_leads", "`form_d_b2b_icp_leads`", "--operating-only",
                       "`operating_only`", WEB_INTEL):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertNotIn("| `sec_website` | string | v6 | preview", text)

    def test_schema_json(self):
        data = c.schema_json()
        self.assertEqual(data["schema_version"], "v6")
        self.assertEqual([d["dataset"] for d in data["datasets"]],
                         ["form_d_funded_leads", "gov_tenders_digest", "cws_market_signals"])
        self.assertIn("form_d_operating_leads", data["classification_keys"])
        form_d = {f["name"]: f for f in data["datasets"][0]["fields"]}
        for name in V6_FORM_D_FIELDS:
            self.assertEqual((form_d[name]["since"], form_d[name]["availability"]), ("v6", "full pack"))
        self.assertEqual(form_d["executives"]["availability"], "full pack only (never in previews)")
        self.assertEqual(form_d["lead_score"]["availability"], "preview + full pack")
        self.assertIsNone(form_d["company_name"]["since"])
        self.assertEqual(json.loads(json.dumps(data)), data)


class TestPooledFundRow(unittest.TestCase):
    POOLED = (
        {"company_name": "APE6 LLC", "industry_group": "Pooled Investment Fund"},
        {"company_name": "Quant Strategies LLC", "industry_group": "Hedge Fund"},
        {"company_name": "Plain Holdings LLC", "industry_group": "Other", "entity_type": "Private Equity Fund"},
        {"company_name": "Seedling LP", "industry_group": "Venture Capital Fund"},
        {"company_name": "Harbor Lofts LLC", "industry_group": "Other Real Estate"},
        {"company_name": "Acme Growth SPV I, LLC", "industry_group": "Other"},
        {"company_name": "Blue Harbor Master Series LLC - Series 12",
         "industry_group": "Other Banking and Financial Services"},
        {"company_name": "Northwind Opportunities, L.P.", "industry_group": ""},
        {"company_name": "Granite Capital Partners III", "industry_group": None},
        {"company_name": "Orbit Ventures LP"},
        {"company_name": "Atlas Offshore Feeder Ltd", "industry_group": "Other"},
        {"company_name": "Summit FUND II", "industry_group": "Other Banking and Financial Services"},
        {"company_name": "Veriti Intelligence, Inc", "industry_group": "Other Technology", "is_operating_company": "False"},
        {"company_name": "Stout Park LLC", "industry_group": "Restaurants", "is_operating_company": False},
        {"company_name": "Stout Park LLC", "industry_group": "Restaurants", "is_operating_company": 0},
        {"company_name": "Summit Fund II", "is_operating_company": "maybe"},  # not boolean-like -> heuristics
    )
    OPERATING = (
        {"company_name": "Acme Fund Technologies", "industry_group": "Other Technology"},
        {"company_name": "Helix Biotech Fund Inc.", "industry_group": "Biotechnology"},
        {"company_name": "Cloudnine SaaS, Inc.", "industry_group": "Other Technology"},
        {"company_name": "Stackly Capital Partners SaaS", "industry_group": "SaaS"},
        {"company_name": "Stout Park LLC", "industry_group": "Restaurants"},
        {"company_name": "Archimedes Vascular, Inc.", "industry_group": "Other Health Care"},
        {"company_name": "Fundbox Inc", "industry_group": "Other"},
        {"company_name": "Refund Logistics Fund Manufacturing Co", "industry_group": "Manufacturing"},
        {"company_name": "Pharma Feeder Systems", "industry_group": "Pharmaceuticals"},
        {"company_name": "Telco SPV Networks", "industry_group": "Telecommunications"},
        {"company_name": "Fund Compute Corp", "industry_group": "Computers"},
        {"company_name": "Real Fund LP", "industry_group": "Pooled Investment Fund", "is_operating_company": "true"},
        {"company_name": "Real Fund LP", "industry_group": "Pooled Investment Fund", "is_operating_company": True},
        {"company_name": "Plain Co", "industry_group": "Retailing", "is_operating_company": ""},
        {"company_name": "Plain Co", "industry_group": "Retailing", "is_operating_company": None},
        {"company_name": "Plain Co", "industry_group": "Retailing", "is_operating_company": "unknown"},
        {},
    )

    def test_pooled(self):
        for row in self.POOLED:
            with self.subTest(row=row):
                self.assertIs(c.is_pooled_fund_row(row), True)

    def test_operating(self):
        for row in self.OPERATING:
            with self.subTest(row=row):
                self.assertIs(c.is_pooled_fund_row(row), False)

    def test_non_mapping_and_purity(self):
        for value in (None, "junk", 3, ["fund"]):
            self.assertFalse(c.is_pooled_fund_row(value))
        row = {"company_name": "Acme Growth SPV I, LLC", "industry_group": "Other"}
        snapshot = dict(row)
        self.assertEqual([c.is_pooled_fund_row(row) for _ in range(3)], [True, True, True])
        self.assertEqual(row, snapshot)
        self.assertIs(b2b_intel_mcp.is_pooled_fund_row, c.is_pooled_fund_row)

    def test_to_optional_bool(self):
        for value, expected in ((True, True), ("TRUE", True), ("yes", True), (1, True), ("False", False),
                                ("0", False), (0, False), ("", None), (None, None), ("maybe", None),
                                (float("nan"), None)):
            with self.subTest(value=value):
                self.assertIs(c.to_optional_bool(value), expected)


class TestOperatingOnlyFilter(EnvMixin, unittest.TestCase):
    def names(self, rows):
        return [r["company_name"] for r in rows]

    def test_fixture_rows(self):
        rows = c.parse_form_d_csv(FORM_D)
        self.assertEqual(self.names(c.filter_form_d(rows, operating_only=True)), FIXTURE_OPERATING)
        self.assertEqual(len(c.filter_form_d(rows)), 4)  # default unchanged (backward compatible)
        self.assertEqual(len(c.filter_form_d(rows, operating_only=False)), 4)

    def test_v6_rows(self):
        rows = c.parse_form_d_csv(FORM_D_V6)
        self.assertEqual([r["is_operating_company"] for r in rows], [True, True, True, False, None])
        self.assertEqual((rows[0]["sec_website"], rows[0]["sic_code"], rows[0]["state_of_inc"]),
                         ("https://veriti.example", "7372", "DE"))
        self.assertEqual(self.names(c.filter_form_d(rows, operating_only=True, limit=None)), V6_OPERATING)
        self.assertEqual(self.names(c.filter_form_d(rows, operating_only=True, tech_only=True)),
                         ["Veriti Intelligence, Inc"])
        self.assertEqual(self.names(c.filter_form_d(rows, operating_only=True, min_score=60)), V6_OPERATING[:2])
        self.assertEqual(self.names(c.filter_form_d(rows, operating_only=True, state="ny")), ["Stout Park LLC"])
        self.assertEqual(len(c.filter_form_d(rows, limit=None)), 5)

    def test_published_sample_preview(self):
        with open(os.path.join(ROOT, c.FORM_D_FILE), encoding="utf-8") as fh:
            rows = c.parse_form_d_csv(fh.read())
        self.assertTrue(0 < len(rows) <= c.PREVIEW_ROWS)
        expected = [r for r in rows if not c.is_pooled_fund_row(r)]
        self.assertEqual(c.filter_form_d(rows, operating_only=True, limit=None), expected)
        flags = [c.is_pooled_fund_row(r) for r in rows]
        self.assertEqual(flags, sorted(flags))  # v6 preview: operating companies first, pooled funds only backfill
        pooled = dict(rows[0], company_name="Granite Peak Opportunities LP", industry_group="Pooled Investment Fund",
                      is_tech=False)
        self.assertNotIn(pooled, c.filter_form_d(rows + [pooled], operating_only=True, limit=None))
        self.assertIn(pooled, c.filter_form_d(rows + [pooled], limit=None))

    def test_fetch_form_d_preview_operating_only(self):
        transport = FakeTransport(FILES_V6)
        self.assertEqual(self.names(c.fetch_form_d_preview(transport=transport, operating_only=True)), V6_OPERATING)
        self.assertEqual(len(c.fetch_form_d_preview(transport=transport)), 5)


class TestV6Classification(EnvMixin, unittest.TestCase):
    def test_classification_markdown(self):
        text = "\n".join(cli.classification_markdown(MANIFEST_V6["classification"], "v6"))
        self.assertIn("## Classification (v6)", text)
        self.assertIn("| Form D operating companies (v6) | `form_d_operating_leads` | 11 |", text)
        self.assertIn("Operating companies: 11 Form D leads", text)
        self.assertLess(text.index("form_d_operating_leads"), text.index("form_d_b2b_icp_leads"))
        v5 = "\n".join(cli.classification_markdown(MANIFEST_V5["classification"], "v5"))
        self.assertNotIn("Operating companies", v5)
        self.assertNotIn("form_d_operating_leads", v5)

    def test_summary_markdown_v6(self):
        code, out, err = run_cli(["summary", "--format", "markdown"], transport=FakeTransport(FILES_V6))
        self.assertEqual((code, err), (0, ""))
        for needle in ("- Schema: v6", "## Classification (v6)",
                       "| Form D operating companies (v6) | `form_d_operating_leads` | 11 |", "Operating companies: 11",
                       "| Form D B2B ICP leads (v5) | `form_d_b2b_icp_leads` | 1 |"):
            self.assertIn(needle, out)

    def test_today_line(self):
        self.assertEqual(c._today_line("form_d", MANIFEST_V6),
                         "Today's run (2026-12-15): 80 Form D leads (11 operating, 1 tech, 1 v5 B2B ICP).")
        self.assertEqual(c._today_line("form_d", MANIFEST_V5),
                         "Today's run (2026-12-14): 25 Form D leads (2 tech, 3 v5 B2B ICP).")
        self.assertEqual(c._today_line("bundle", MANIFEST_V6), "Today's run (2026-12-15): 252 records across 3 datasets.")
        self.assertEqual(c._today_line("form_d", None), "")

    def test_summary_tool_v6(self):
        _, payload = tool(m.MCPServer(transport=FakeTransport(FILES_V6)), "b2b_intel_summary")
        self.assertEqual((payload["schema_version"], payload["classification"]["form_d_operating_leads"]), ("v6", 11))
        self.assertIn("form_d_operating_leads", m._TOOL_INDEX["b2b_intel_summary"]["description"])


class TestPackUnlocksV6(unittest.TestCase):
    def setUp(self):
        self.catalog = c.parse_checkout_catalog(LLMS)

    def test_v5_alias_is_backward_compatible(self):
        self.assertIs(c.pack_v5_unlocks, c.pack_unlocks)
        self.assertIs(b2b_intel_mcp.pack_unlocks, c.pack_unlocks)
        self.assertIs(b2b_intel_mcp.pack_v5_unlocks, c.pack_unlocks)
        for cat in ("form_d", "gov_tenders", "cws", "bundle", "pro_suite", "other"):
            for manifest in (None, MANIFEST, MANIFEST_V5, MANIFEST_V6):
                self.assertEqual(c.pack_v5_unlocks(cat, manifest), c.pack_unlocks(cat, manifest))
        self.assertEqual(c.pack_unlocks("other"), [])

    def test_v6_unlocks(self):
        form_d = " ".join(c.pack_unlocks("form_d", MANIFEST_V6))
        for needle in ("All 80 records", "`executives`", "`is_b2b_icp`", "top 25 operating leads",
                       "v6 columns: `is_operating_company`, `sec_website`, `sic_code`, `sic_description`, "
                       "`state_of_inc`"):
            self.assertIn(needle, form_d)
        self.assertIn("v6: widened US SAM.gov coverage (50 notices per call)", c.pack_unlocks("gov_tenders", MANIFEST_V6))
        self.assertIn("dedupe_gov_tenders", " ".join(c.pack_unlocks("gov_tenders", MANIFEST_V6)))
        self.assertIn("v6: widened Chrome Web Store coverage (4 search queries per run)",
                      c.pack_unlocks("cws", MANIFEST_V6))
        bundle = c.pack_unlocks("bundle", MANIFEST_V6)
        self.assertIn("252 records today", bundle[0])
        self.assertIn("v6 `is_operating_company`", " ".join(bundle))
        self.assertIn("v5 and v6", c.pack_unlocks("pro_suite", MANIFEST_V6)[0])
        self.assertIn("`sec_website`", " ".join(c.pack_unlocks("form_d")))  # no manifest -> current schema (v6)

    def test_older_manifest_keeps_v5_output(self):
        for manifest in (MANIFEST, MANIFEST_V5):
            for cat in ("form_d", "gov_tenders", "cws", "bundle", "pro_suite"):
                with self.subTest(schema=manifest["schema_version"], cat=cat):
                    self.assertNotIn("v6", " ".join(c.pack_unlocks(cat, manifest)))
        self.assertIn("`is_b2b_icp`", " ".join(c.pack_unlocks("form_d", MANIFEST_V5)))

    def test_recommendations_carry_unlocks_and_v5_alias(self):
        recs = c.recommend_packs(self.catalog, MANIFEST_V6, goal="operating company with sec website and SIC codes")
        top = recs[0]
        self.assertEqual(top["category"], "form_d")
        for kw in ("operating", "operating company", "sic", "sec website"):
            self.assertIn(kw, top["matched_keywords"])
        self.assertIn("11 operating, 1 tech, 1 v5 B2B ICP", top["rationale"])
        self.assertIn("SEC EDGAR", top["rationale"])
        for rec in recs:
            self.assertTrue(rec["unlocks"])
            self.assertEqual(rec["unlocks"], rec["v5_unlocks"])
        report = c.build_recommendations(self.catalog, MANIFEST_V6, goal="startups")
        self.assertIn("v5_unlocks", report["note"])
        self.assertEqual(report["schema_version"], "v6")
        json.dumps(report)


class TestV6CLI(EnvMixin, unittest.TestCase):
    def test_schema_markdown(self):
        transport = FakeTransport({})
        for argv in (["schema"], ["schema", "--format", "markdown"]):
            with self.subTest(argv=argv):
                code, out, err = run_cli(argv, transport=transport)
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(out.startswith("# b2b-intel data schema (v6)"))
                self.assertEqual(out.rstrip("\n"), c.schema_markdown().rstrip("\n"))
                self.assertTrue(out.endswith("\n"))
        self.assertEqual(transport.urls, [])  # offline

    def test_schema_json(self):
        transport = FakeTransport({})
        code, out, _ = run_cli(["schema", "--format", "json"], transport=transport)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["schema_version"], c.SCHEMA_VERSION)
        self.assertEqual(data, json.loads(json.dumps(c.schema_json())))
        names = [f["name"] for f in data["datasets"][0]["fields"]]
        for name in V6_FORM_D_FIELDS:
            self.assertIn(name, names)
        self.assertEqual(transport.urls, [])

    def test_schema_out_and_errors(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "schema.json")
        code, out, _ = run_cli(["schema", "--format", "json", "--out", path])
        self.assertEqual((code, out), (0, ""))
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["schema_version"], "v6")
        md_path = os.path.join(tmp, "schema.md")
        self.assertEqual(run_cli(["schema", "--out", md_path])[0], 0)
        with open(md_path, encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("# b2b-intel data schema (v6)"))
        self.assertEqual(run_cli(["schema", "--format", "csv"])[0], 2)
        self.assertIn("schema", run_cli(["--help"])[1])
        self.assertIn("--format", run_cli(["schema", "--help"])[1])

    def test_form_d_operating_only(self):
        code, out, err = run_cli(["form-d", "--operating-only"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([r["company_name"] for r in json.loads(out)], FIXTURE_OPERATING)
        code, out, _ = run_cli(["form-d", "--operating-only", "--format", "csv"], transport=FakeTransport(FILES_V6))
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 4)  # header + 3 operating companies
        self.assertIn("is_operating_company", lines[0])
        self.assertNotIn("SPV", out)
        self.assertNotIn("Granite Peak", out)
        code, out, _ = run_cli(["form-d", "--operating-only", "--tech-only"], transport=FakeTransport(FILES_V6))
        self.assertEqual([r["company_name"] for r in json.loads(out)], ["Veriti Intelligence, Inc"])
        code, out, _ = run_cli(["form-d"], transport=FakeTransport(FILES_V6))
        self.assertEqual(len(json.loads(out)), 5)
        self.assertIn("--operating-only", run_cli(["form-d", "--help"])[1])


class TestV6MCP(EnvMixin, unittest.TestCase):
    def text(self, server, name, arguments=None):
        params = {"name": name}
        if arguments is not None:
            params["arguments"] = arguments
        return rpc(server, "prompts/get", params)["result"]["messages"][0]["content"]["text"]

    def test_form_d_tool_schema(self):
        spec = m._TOOL_INDEX["b2b_intel_form_d_preview"]
        self.assertEqual(spec["inputSchema"]["properties"]["operating_only"]["type"], "boolean")
        self.assertFalse(spec["inputSchema"]["additionalProperties"])
        self.assertIn("operating_only", spec["description"])

    def test_form_d_tool_operating_only(self):
        server = m.MCPServer(transport=FakeTransport())
        result, payload = tool(server, "b2b_intel_form_d_preview", {"operating_only": True})
        self.assertFalse(result["isError"])
        self.assertEqual((payload["preview_rows"], payload["count"]), (4, 3))
        self.assertEqual([r["company_name"] for r in payload["rows"]], FIXTURE_OPERATING)
        self.assertIs(payload["filters"]["operating_only"], True)
        self.assertTrue(payload["checkout"])
        for value in (False, None):
            _, payload = tool(server, "b2b_intel_form_d_preview", {"operating_only": value})
            self.assertEqual(payload["count"], 4)
        server6 = m.MCPServer(transport=FakeTransport(FILES_V6))
        _, payload = tool(server6, "b2b_intel_form_d_preview", {"operating_only": True, "tech_only": True})
        self.assertEqual([r["company_name"] for r in payload["rows"]], ["Veriti Intelligence, Inc"])
        self.assertEqual(payload["rows"][0]["sec_website"], "https://veriti.example")

    def test_form_d_tool_operating_only_invalid_type(self):
        server = m.MCPServer(transport=FakeTransport())
        for value in ("yes", "true", 1, 0, [True], {"x": 1}):
            with self.subTest(value=value):
                result, payload = tool(server, "b2b_intel_form_d_preview", {"operating_only": value})
                self.assertTrue(result["isError"])
                self.assertIsNone(payload)
                self.assertIn("operating_only", result["content"][0]["text"])
                self.assertIn("boolean", result["content"][0]["text"])
        self.assertEqual(rpc(server, "ping")["result"], {})

    def test_prompts_mention_operating_only_and_web_intel(self):
        server = m.MCPServer(transport=FakeTransport())
        prospects = self.text(server, "daily_funded_prospects", {"min_score": "70", "state": "CA"})
        self.assertIn("min_score=70, state='CA', operating_only=true", prospects)
        self.assertIn("sec_website", prospects)
        self.assertIn(WEB_INTEL, prospects)
        self.assertIn("min_score=60, operating_only=true", self.text(server, "daily_funded_prospects"))
        brief = self.text(server, "b2b_intel_brief")
        for needle in ("operating_only=true", "schema_version (v6)", "form_d_operating_leads", "sec_website",
                       "is_operating_company", WEB_INTEL, "goal='all'"):
            self.assertIn(needle, brief)
        self.assertIn("operating_only=true and tech_only=true", self.text(server, "b2b_intel_brief", {"focus": "startups"}))
        self.assertIn("v6", m.INSTRUCTIONS)
        self.assertIn("operating_only", m.INSTRUCTIONS)

    def test_schema_resource_v6(self):
        transport = FakeTransport({})
        server = m.MCPServer(transport=transport)
        content = rpc(server, "resources/read", {"uri": "b2b-intel://schema"})["result"]["contents"][0]
        self.assertEqual(content["text"], c.schema_markdown())
        self.assertIn("(v6)", content["text"])
        self.assertEqual(transport.urls, [])
        self.assertIn("v6", {r["uri"]: r for r in m.RESOURCES}["b2b-intel://schema"]["description"])

    def test_recommend_tool_v6(self):
        server = m.MCPServer(transport=FakeTransport(FILES_V6))
        _, payload = tool(server, "b2b_intel_recommend_pack", {"goal": "operating companies with SIC codes"})
        top = payload["recommendations"][0]
        self.assertEqual((top["category"], top["checkout_url"], top["record_count"]), ("form_d", URL_FORM_D, 80))
        self.assertEqual(top["unlocks"], top["v5_unlocks"])
        self.assertIn("`sec_website`", " ".join(top["unlocks"]))
        self.assertIn("unlocks", m._TOOL_INDEX["b2b_intel_recommend_pack"]["description"])


class TestV030Release(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(b2b_intel_mcp.__version__, "0.3.0")
        for parts in (("server.json",), (".well-known", "mcp.json"), (".well-known", "agent-card.json")):
            with self.subTest(parts=parts):
                self.assertEqual(_load_json(*parts)["version"], "0.3.0")
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as fh:
            pyproject = fh.read()
        self.assertIn('version = "0.3.0"', pyproject)
        self.assertIn("dependencies = []", pyproject)

    def test_json_files_valid(self):
        for parts in (("server.json",), ("glama.json",), ("manifest.json",), (".well-known", "mcp.json"),
                      (".well-known", "agent-card.json")):
            with self.subTest(parts=parts):
                self.assertIsInstance(_load_json(*parts), dict)

    def test_agent_card_v6(self):
        card = _load_json(".well-known", "agent-card.json")
        self.assertEqual(card["x-b2b-intel"]["schema_version"], "v6")
        self.assertIn("schema v6", card["description"])
        skills = {s["id"]: s for s in card["skills"]}
        self.assertIn("form_d_operating_leads", skills["b2b_intel_summary"]["description"])
        self.assertIn("operating_only", skills["b2b_intel_form_d_preview"]["description"])
        self.assertNotIn("shieldz.cash", json.dumps(card))

    def test_llms_txt_documents_v6_fields(self):
        with open(os.path.join(ROOT, "llms.txt"), encoding="utf-8") as fh:
            llms = fh.read()
        for name in V6_FORM_D_FIELDS + ("form_d_operating_leads",):
            self.assertIn("`{}`".format(name), llms)

    def test_readme(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        badge = ("[![MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-tuonili-b2b-intel-d2e15a18/badge.svg)]"
                 "(https://www.tensorblock.co/mcp/servers/github-tuonili-b2b-intel-d2e15a18)")
        self.assertIn(badge, readme)
        self.assertLess(readme.index(badge), readme.index("**Fresh B2B intelligence"))
        for needle in ("## What's new in 0.3.0", "b2b-intel form-d --operating-only", "b2b-intel schema",
                       "`operating_only`", "form_d_operating_leads", "`sec_website`", "`sic_code`", "`state_of_inc`",
                       "b2b-intel-mcp 0.3.0", "b2b-intel-mcp/0.3.0", WEB_INTEL) + README_V6_LINKS:
            with self.subTest(needle=needle):
                self.assertIn(needle, readme)
        for stale in ("LnLtsT8KdW8NUIGfb0TU", "seNSLbuoVzWf32BgzB8M", "hu4b9FAyqh_80nbzZ19G", "uicdAa5T1wvPAzuoX-QU",
                      "b2b-intel-mcp 0.2.0"):
            self.assertNotIn(stale, readme)

    def test_no_private_pipeline_imports(self):
        pkg = os.path.join(ROOT, "src", "b2b_intel_mcp")
        for name in os.listdir(pkg):
            if name.endswith(".py"):
                with open(os.path.join(pkg, name), encoding="utf-8") as fh:
                    text = fh.read()
                self.assertIsNone(re.search(r"^\s*(?:import|from)\s+(?:pipeline|actors)\b", text, re.M), name)
                self.assertNotIn("pipeline.py", text, name)


if __name__ == "__main__":
    unittest.main()

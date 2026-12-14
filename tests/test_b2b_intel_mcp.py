"""Offline unit tests for b2b-intel-mcp (no live HTTP: every fetch uses an injected transport)."""

import contextlib
import io
import json
import os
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
        self.assertEqual(b2b_intel_mcp.__version__, "0.1.0")
        self.assertEqual(c.USER_AGENT, "b2b-intel-mcp/0.1.0 (+https://github.com/tuonili/b2b-intel)")
        self.assertEqual(c.DEFAULT_BASE_URL, BASE)

    def test_metadata_files(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "server.json"), encoding="utf-8") as fh:
            server = json.load(fh)
        self.assertEqual(server["name"], "io.github.tuonili/b2b-intel")
        self.assertEqual(server["version"], "0.1.0")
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
        self.assertEqual((code, out.strip()), (0, "b2b-intel-mcp 0.1.0"))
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
        self.assertEqual(result["serverInfo"], {"name": "b2b-intel-mcp", "version": "0.1.0"})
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
            "b2b_intel_catalog"])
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
                         [("b2b-intel://manifest", "application/json"), ("b2b-intel://llms", "text/markdown")])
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
                         ["daily_funded_prospects", "gov_it_rfp_triage", "chrome_niche_opportunity"])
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
        self.assertEqual(len(replies[1]["result"]["tools"]), 5)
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


if __name__ == "__main__":
    unittest.main()

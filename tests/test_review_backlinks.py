import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "skills" / "backlink-review" / "scripts" / "review_backlinks.py"
)
SPEC = importlib.util.spec_from_file_location("review_backlinks", SCRIPT)
REVIEW = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = REVIEW
SPEC.loader.exec_module(REVIEW)

PROPERTY = "https://store.example/shop/"


class BacklinkReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def csv(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8-sig")
        return path

    def review(self, text, **options):
        path = self.csv("links.csv", text)
        return REVIEW.review(PROPERTY, [path], **options)

    def test_combines_source_observations_and_preserves_exact_input(self):
        gsc = self.csv(
            "recent.csv",
            "Bağlantı veren sayfa;Son tarama\n"
            "https://Publisher.Example/list?b=2&a=1#section;2026-12-08\n",
        )
        bing = self.csv(
            "bing.csv",
            "SOURCE URL,Target URL,Anchor Text\n"
            "https://publisher.example/list?b=2&a=1,https://store.example/shop/product,Prize\n",
        )
        with patch.object(REVIEW.audit_site, "fetch_once") as request:
            data = REVIEW.review(PROPERTY, [gsc], [bing])
        request.assert_not_called()
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["property"], PROPERTY)
        self.assertEqual(data["coverage"]["status"], "insufficient_evidence")
        self.assertEqual(len(data["sources"]), 1)
        source = data["sources"][0]
        self.assertEqual(source["source_url"], "https://publisher.example/list?b=2&a=1")
        self.assertEqual(source["verification"]["status"], "unchecked")
        self.assertEqual([x["provider"] for x in source["observations"]], ["gsc", "bing"])
        self.assertEqual(source["observations"][0]["raw_source_url"],
                         "https://Publisher.Example/list?b=2&a=1#section")
        self.assertEqual(source["observations"][0]["last_crawled"], "2026-12-08")
        self.assertEqual(source["observations"][1]["raw_target_url"],
                         "https://store.example/shop/product")

    def test_aggregate_export_and_wrong_property_type_are_rejected(self):
        path = self.csv("domains.csv", "Linking site,External links\npublisher.example,42\n")
        with self.assertRaisesRegex(ValueError, "kaynak"):
            REVIEW.review(PROPERTY, [path])
        for property_url in ("sc-domain:store.example", PROPERTY + "?test=1", PROPERTY + "#fragment",
                             PROPERTY + "%2e%2e/other"):
            with self.subTest(property_url=property_url), self.assertRaises(ValueError):
                REVIEW.review(property_url, [path])

    def test_original_turkish_latest_and_sample_exports(self):
        latest = self.csv("Latest links.csv", "Bağlantı verilen sayfa,Son tarama\n"
                          "https://publisher.example/article,2026-12-09\n")
        sample = self.csv("More sample links.csv", "Bağlantı verilen sayfa\nhttps://publisher.example/article\n")
        before = [p.read_bytes() for p in (latest, sample)]
        data = REVIEW.review(PROPERTY, [latest, sample])
        self.assertEqual(data["coverage"]["input_rows"], 2)
        self.assertEqual(data["coverage"]["source_pages"], 1)
        self.assertEqual(data["sources"][0]["source_url"], "https://publisher.example/article")
        self.assertEqual([x["last_crawled"] for x in data["sources"][0]["observations"]], ["2026-12-09", None])
        self.assertEqual([p.read_bytes() for p in (latest, sample)], before)

    def test_ambiguous_turkish_heading_requires_a_google_source_export_shape(self):
        with self.assertRaisesRegex(ValueError, "kaynak"):
            self.review("Bağlantı verilen sayfa,Harici bağlantılar\nhttps://store.example/shop/,20\n")
        data = self.review("Kaynak URL,Bağlantı verilen sayfa\n"
                           "https://publisher.example/article,https://store.example/shop/\n")
        self.assertEqual(data["sources"][0]["source_url"], "https://publisher.example/article")
        bing = self.csv("bing.csv", "Bağlantı verilen sayfa,Hedef URL\n"
                        "https://publisher.example/article,https://store.example/shop/\n")
        google = self.csv("google.csv", "Linking page\nhttps://publisher.example/article\n")
        with self.assertRaisesRegex(ValueError, "kaynak"):
            REVIEW.review(PROPERTY, [google], [bing])

    def test_empty_link_export_is_not_a_clean_result(self):
        data = self.review("More sample links\n")
        self.assertEqual(data["coverage"]["status"], "insufficient_evidence")
        self.assertEqual(data["sources"], [])

    def test_private_malformed_and_protected_sources_are_not_fetched(self):
        contents = (
            "Linking page\n"
            "https://127.0.0.1/secret\n"
            "https://user:pass@public.example/article\n"
            "https://public.example/wrong-%ZZ\n"
            "https://store.example/own\n"
            "https://www.old-store.example/legitimate\n"
        )
        with patch.object(REVIEW.audit_site, "fetch_once") as request:
            data = self.review(contents + "https://public.example/" + "x" * 2_048 + "\n",
                               protected_hosts=["old-store.example"], check_limit=10)
        request.assert_not_called()
        self.assertEqual(len(data["sources"]), 2)
        self.assertEqual(data["coverage"]["skipped_rows"]["invalid_source"], 4)
        self.assertTrue(all(row["verification"]["status"] == "protected" for row in data["sources"]))

    def test_www_property_protects_apex_origin(self):
        csv = self.csv("recent.csv", "Latest links\nhttps://store.example/index\n")
        with patch.object(REVIEW.audit_site, "fetch_once") as request:
            data = REVIEW.review("https://www.store.example/", [csv], check_limit=1)
        request.assert_not_called()
        self.assertEqual(data["sources"][0]["verification"]["status"], "protected")

    def test_observed_link_requires_exact_property_and_records_href_anchor_and_rel(self):
        html = (
            '<base href="https://store.example/shop/">'
            '<a href="product?variant=2#sizes" href="/elsewhere" rel="UGC nofollow" rel="">'
            'An <b>example</b> product</a>'
            '<a href="https://store.example/shop-too/product">Wrong path</a>'
            '<a href="http://store.example/shop/product">Wrong scheme</a>'
            '<a href="https://store.example/shop/%2e%2e/other">Ambiguous dot segment</a>'
            '<a href="https://store.example/shop/x%2foutside">Encoded separator</a>'
            '<template><a href="https://store.example/shop/hidden">Inert</a></template>'
        )

        def response(url, *_):
            self.assertEqual(REVIEW.urlsplit(url).hostname, "publisher.example")
            if url.endswith("/robots.txt"):
                return REVIEW.audit_site.Response(url, 404)
            return REVIEW.audit_site.Response(
                url, 200, {"content-type": "text/html; charset=UTF-8"}, html.encode(),
            )

        with patch.object(REVIEW.audit_site, "fetch_once", side_effect=response) as request:
            data = self.review("Latest Links\nhttps://publisher.example/article\n", check_limit=1)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(data["coverage"]["status"], "checked_with_observed")
        observation = data["sources"][0]["verification"]
        self.assertEqual(observation["status"], "observed")
        self.assertEqual(observation["links"], [{
            "href": "product?variant=2#sizes",
            "target_url": "https://store.example/shop/product?variant=2",
            "anchor": "An example product",
            "rel": ["nofollow", "ugc"],
            "base_url": "https://store.example/shop/",
        }])

    def test_cross_host_redirect_and_truncated_html_remain_unverified(self):
        def response(url, *_):
            if url.endswith("/robots.txt"):
                return REVIEW.audit_site.Response(url, 404)
            if url.endswith("redirect"):
                return REVIEW.audit_site.Response(url, 302, {"location": "https://other.example/"})
            self.assertEqual(REVIEW.urlsplit(url).hostname, "publisher.example")
            return REVIEW.audit_site.Response(
                url, 200, {"content-type": "text/html"},
                b'<a href="https://store.example/shop/">Truncated</a>', truncated=True,
            )

        with patch.object(REVIEW.audit_site, "fetch_once", side_effect=response) as request:
            data = self.review("Linking page\nhttps://publisher.example/redirect\n"
                               "https://publisher.example/partial\n", check_limit=2)
        self.assertNotIn("https://other.example/", [call.args[0] for call in request.call_args_list])
        self.assertEqual(data["coverage"]["status"], "insufficient_evidence")
        self.assertEqual([r["verification"]["status"] for r in data["sources"]], ["unverified"] * 2)

    def test_blocked_robots_rate_limit_and_successful_zero_links_differ(self):
        def response(url, *_):
            if url == "https://blocked.example/robots.txt":
                return REVIEW.audit_site.Response(url, 200, body=b"User-agent: *\nDisallow: /\n")
            if url.endswith("/robots.txt"):
                return REVIEW.audit_site.Response(url, 404)
            if url == "https://rate.example/a":
                return REVIEW.audit_site.Response(url, 429)
            self.assertEqual(url, "https://zero.example/a")
            return REVIEW.audit_site.Response(url, 200, {"content-type": "text/html"}, b"<p>No link</p>")

        csv = ("Linking page\nhttps://blocked.example/a\nhttps://rate.example/a\n"
               "https://rate.example/b\nhttps://zero.example/a\n")
        with patch.object(REVIEW.audit_site, "fetch_once", side_effect=response) as request:
            data = self.review(csv, check_limit=4)
            zero = self.review("Linking page\nhttps://zero.example/a\n", check_limit=1)
        self.assertNotIn("https://blocked.example/a", [call.args[0] for call in request.call_args_list])
        self.assertNotIn("https://rate.example/b", [call.args[0] for call in request.call_args_list])
        self.assertEqual(data["coverage"]["status"], "partial")
        self.assertEqual(zero["coverage"]["status"], "checked_no_observed")
        self.assertEqual(zero["sources"][0]["verification"]["status"], "not_observed")

    def test_liveness_distinguishes_robots_rules_access_and_both_timeout_stages(self):
        paths = ("blocked", "forbidden", "dns-error", "robots-timeout", "page-timeout")

        def response(url, *_):
            parts = REVIEW.urlsplit(url)
            role = parts.hostname.split(".")[0]
            if parts.path == "/robots.txt":
                if role == "blocked":
                    return REVIEW.audit_site.Response(url, 200, body=b"User-agent: *\nDisallow: /\n")
                if role == "forbidden":
                    return REVIEW.audit_site.Response(url, 403)
                if role == "dns-error":
                    raise OSError("DNS resolution blocked")
                if role == "robots-timeout":
                    raise TimeoutError("robots request timed out")
                return REVIEW.audit_site.Response(url, 404)
            self.assertEqual(role, "page-timeout")
            raise TimeoutError("source request timed out")

        export = "Linking page\n" + "".join(f"https://{name}.example/article\n" for name in paths)
        with patch.object(REVIEW.audit_site, "fetch_once", side_effect=response) as request:
            data = self.review(export, check_limit=len(paths))
        result = {REVIEW.urlsplit(r["source_url"]).hostname.split(".")[0]: r["verification"]
                  for r in data["sources"]}
        self.assertEqual({role: evidence["reason_code"] for role, evidence in result.items()}, {
            "blocked": "robots_denied", "forbidden": "robots_unavailable", "dns-error": "robots_unavailable",
            "robots-timeout": "robots_timeout", "page-timeout": "source_timeout",
        })
        self.assertEqual(result["blocked"]["robots"]["http_status"], 200)
        self.assertEqual(result["forbidden"]["robots"]["http_status"], 403)
        self.assertIn("DNS resolution blocked", result["dns-error"]["robots"]["error"])
        self.assertIn("robots request timed out", result["robots-timeout"]["robots"]["error"])
        self.assertTrue(all(evidence["status"] == "unverified" and evidence["links"] == []
                            for evidence in result.values()))
        self.assertEqual([x.args[0] for x in request.call_args_list if not x.args[0].endswith("/robots.txt")],
                         ["https://page-timeout.example/article"])

    def test_command_uses_explicit_json_output(self):
        path = self.csv("sample.csv", "More sample links\nhttps://publisher.example/article\n")
        output = self.folder / "review.json"
        with patch.object(sys, "argv", [str(SCRIPT), "--property", PROPERTY, "--gsc", str(path),
                                        "--output", str(output)]):
            self.assertEqual(REVIEW.main(), 0)
        self.assertEqual(json.loads(output.read_text())["property"], PROPERTY)


if __name__ == "__main__":
    unittest.main()

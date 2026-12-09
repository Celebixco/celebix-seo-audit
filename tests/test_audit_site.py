import importlib.util
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "celebix-seo-audit" / "scripts" / "audit_site.py"
SPEC = importlib.util.spec_from_file_location("audit_site", SCRIPT)
AUDIT = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = AUDIT
SPEC.loader.exec_module(AUDIT)


class PublicAuditTest(unittest.TestCase):
    def test_private_targets_and_credentials_are_rejected(self):
        for url in (
            "http://127.0.0.1/", "https://[::1]/", "https://[::ffff:7f00:1]/",
            "http://localhost/", "https://user:pass@example.com/",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                AUDIT.normalize_url(url)
        fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.20", 443))]
        with patch.object(AUDIT.socket, "getaddrinfo", return_value=fake_dns), self.assertRaises(ValueError):
            AUDIT.public_addresses("example.com", 443)

    def test_robots_specificity_and_anchors(self):
        body = b"""User-agent: *
Disallow: /private
Disallow: /*?sort=*

User-agent: Googlebot
Disallow: /catalog/*
Allow: /catalog/public$
Disallow:
Sitemap: https://example.com/sitemap.xml
"""
        robots = AUDIT.Robots.parse(AUDIT.Response("https://example.com/robots.txt", 200, body=body))
        self.assertFalse(robots.allows("https://example.com/private", "celebixseoaudit"))
        self.assertFalse(robots.allows("https://example.com/shop?sort=asc", "celebixseoaudit"))
        self.assertTrue(robots.allows("https://example.com/catalog/public", "googlebot"))
        self.assertFalse(robots.allows("https://example.com/catalog/public-beyond", "googlebot"))
        self.assertEqual(robots.sitemaps, ["https://example.com/sitemap.xml"])

    def test_external_redirect_stops_before_network_request(self):
        fixture = AUDIT.Response("https://example.com/", 302, {"location": "https://other.example.com/"})
        with patch.object(AUDIT, "fetch_once", return_value=fixture) as request:
            result = AUDIT.fetch(fixture.url, {"example.com"}, 1, 10, None)
        self.assertEqual(request.call_count, 1)
        self.assertIn("outside", result.error)
        self.assertEqual(result.redirects[0]["location"], "https://other.example.com/")

    def test_audit_links_sitemaps_and_static_evidence(self):
        site = "https://example.com"
        main = b"""<!DOCTYPE html><html lang="tr">
          <head><title>Celebix Demo</title><link rel="canonical" href="/">
          <link rel="alternate" hreflang="en" href="/en">
          <script type="application/ld+json">{"@type":"LocalBusiness"}</script></head>
          <body><h1>Yerel <span>hizmet</span></h1>
          <a href="/hizmet">Hizmet</a><a href="tel:+903334441122">Ara</a></body></html>"""
        sitemap = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/hizmet</loc></url>
          <url><loc>https://example.com/sitemap-only</loc></url>
          </urlset>"""
        fixtures = {
            site + "/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /private"),
            site + "/sitemap.xml": (200, "application/xml", sitemap),
            site + "/": (200, "text/html", main),
            site + "/hizmet": (200, "text/html", b"<title>Hizmet</title><h1>Hizmet</h1>"),
            site + "/sitemap-only": (200, "text/html", b'<meta name="robots" content="noindex">'),
        }

        def response(url, *_):
            status, content_type, body = fixtures[url]
            return AUDIT.Response(url, status, {"content-type": content_type}, body)

        with patch.object(AUDIT, "fetch_once", side_effect=response):
            report = AUDIT.audit(site + "/", max_pages=3, max_sitemaps=2, timeout=1)
        self.assertEqual(report["coverage"]["pages_attempted"], 3)
        self.assertEqual(report["pages"][0]["h1"], ["Yerel hizmet"])
        self.assertEqual(report["pages"][0]["titles"], ["Celebix Demo"])
        self.assertEqual(report["pages"][0]["canonicals"], [site + "/"])
        self.assertEqual(report["pages"][0]["hreflang"], [{"lang": "en", "url": site + "/en"}])
        self.assertEqual(report["pages"][0]["contact_links"], ["tel:+903334441122"])
        self.assertEqual(report["pages"][0]["schema_types"], ["LocalBusiness"])
        self.assertEqual(report["observations"]["sitemap_only_candidates"], [site + "/sitemap-only"])
        issue_types = {issue["check"] for issue in report["issues"]}
        self.assertIn("sitemap_url_with_indexing_directive", issue_types)
        self.assertIn("missing_html_title", issue_types)

    def test_robots_rate_limit_stops_additional_requests(self):
        robots = AUDIT.Response("https://example.com/robots.txt", 429)
        with patch.object(AUDIT, "fetch_once", return_value=robots) as request:
            report = AUDIT.audit("https://example.com/", 30, 10, 1)
        self.assertTrue(report["coverage"]["rate_limited"])
        self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()

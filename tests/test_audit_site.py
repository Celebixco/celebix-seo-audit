import importlib.util
import io
import json
import socket
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch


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

    def test_dns_failure_recovers_crawl_using_pinned_public_addresses(self):
        site = "https://example.com/"
        target_ip = "104.21.32.190"

        def connect(host, port, ip, timeout, tls):
            connection = Mock()

            def request(method, path, headers):
                if host == "cloudflare-dns.com":
                    self.assertEqual(ip, "1.1.1.1")
                    self.assertIn("name=example.com", path)
                    self.assertIsNotNone(tls)
                    response = {"Status": 0, "Answer": []}
                    if path.endswith("type=A"):
                        response["Answer"].append({"type": 1, "data": target_ip})
                    body = json.dumps(response).encode()
                    status, content_type = 200, "application/dns-json"
                else:
                    self.assertEqual(host, "example.com")
                    self.assertEqual(ip, target_ip)
                    self.assertIsNotNone(tls)
                    status, content_type, body = {
                        "/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /private"),
                        "/sitemap.xml": (404, "text/plain", b""),
                        "/": (200, "text/html", b'<title>Local audit</title><a href="/private">Private</a>'),
                    }[path]
                reply = Mock(wraps=io.BytesIO(body))
                reply.status = status
                reply.getheaders = Mock(return_value=[("content-type", content_type)])
                connection.getresponse.return_value = reply

            connection.request.side_effect = request
            return connection

        with patch.object(AUDIT.socket, "getaddrinfo", side_effect=socket.gaierror("temporary DNS failure")) as lookup:
            with patch.object(AUDIT, "PinnedHTTPConnection", side_effect=connect):
                report = AUDIT.audit(site, max_pages=2, max_sitemaps=1, timeout=1)

        self.assertEqual(report["pages"][0].get("titles"), ["Local audit"])
        self.assertIsNone(report["pages"][1]["status"])
        self.assertIn("robots.txt", report["pages"][1]["error"])
        self.assertEqual(report["coverage"]["pages_fetched"], 1)
        self.assertEqual(report["coverage"]["dns_fallback"]["resolved_hosts"], ["example.com"])
        self.assertEqual(lookup.call_count, 1)

    def test_dns_fallback_rejects_mixed_public_and_private_answers(self):
        resolver = Mock()
        a = b'{"Status":0,"Answer":[{"type":1,"data":"104.21.32.190"},{"type":1,"data":"10.0.0.1"}]}'
        aaaa = b'{"Status":0}'
        resolver.getresponse.side_effect = [Mock(status=200, read=Mock(return_value=body)) for body in (a, aaaa)]
        with patch.object(AUDIT.socket, "getaddrinfo", side_effect=socket.gaierror("temporary DNS failure")):
            with patch.object(AUDIT, "PinnedHTTPConnection", return_value=resolver) as connect:
                report = AUDIT.audit("https://example.com/", max_pages=2, max_sitemaps=1, timeout=1)

        self.assertEqual(report["coverage"]["pages_fetched"], 0)
        self.assertEqual(report["coverage"]["dns_fallback"]["unresolved_hosts"], ["example.com"])
        self.assertIn("exclusively to public addresses", report["robots"][0]["error"])
        self.assertEqual([call.args[0] for call in connect.call_args_list], ["cloudflare-dns.com"] * 2)

    def test_unrecovered_dns_failure_emits_json_and_fails_cli(self):
        with patch.object(AUDIT.socket, "getaddrinfo", side_effect=socket.gaierror("temporary DNS failure")):
            with patch.object(AUDIT, "PinnedHTTPConnection", side_effect=OSError("resolver unavailable")):
                with patch.object(sys, "argv", [str(SCRIPT), "https://example.com/"]):
                    with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                        status = AUDIT.main()

        self.assertEqual(status, 1)
        coverage = json.loads(stdout.getvalue())["coverage"]
        self.assertEqual(coverage["pages_fetched"], 0)
        self.assertEqual(coverage["dns_fallback"]["unresolved_hosts"], ["example.com"])
        self.assertIn("DNS", stderr.getvalue())

    def test_connection_failure_after_fallback_resolution_fails_cli(self):
        with (
            patch.object(AUDIT.socket, "getaddrinfo", side_effect=socket.gaierror("temporary DNS failure")),
            patch.object(AUDIT, "resolve_public_dns", return_value=["104.21.32.190"]),
            patch.object(AUDIT, "PinnedHTTPConnection") as connect,
            patch.object(sys, "argv", [str(SCRIPT), "https://example.com/"]),
            redirect_stdout(io.StringIO()) as stdout,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            connect.return_value.request.side_effect = OSError("connection failed")
            status = AUDIT.main()

        report = json.loads(stdout.getvalue())
        self.assertEqual(status, 1)
        self.assertEqual(report["coverage"]["dns_fallback"]["resolved_hosts"], ["example.com"])
        self.assertEqual(report["coverage"]["pages_fetched"], 0)
        self.assertIn("connection failed", report["robots"][0]["error"])
        self.assertIn("DNS", stderr.getvalue())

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

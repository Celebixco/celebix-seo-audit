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

    def test_transport_timeout_survives_as_typed_fetch_evidence(self):
        url = "https://example.com/"
        for failure in (socket.timeout("socket read timed out"), TimeoutError("connection timed out")):
            with self.subTest(failure=failure):
                with patch.object(AUDIT, "public_addresses", return_value=["93.184.216.34"]):
                    with patch.object(AUDIT, "PinnedHTTPConnection") as connection:
                        connection.return_value.request.side_effect = failure
                        result = AUDIT.fetch(url, {"example.com"}, 1, 10, None)
                self.assertEqual(result.error_kind, "timeout")
                self.assertEqual(result.error, str(failure))
                self.assertIsNone(result.status)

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

    def test_opt_in_link_context_preserves_visible_text_and_anchor_ranges(self):
        url = "https://example.com/source"
        body = """
            <p>Outside the content.</p>
            <main>
              <nav><p>Menu.</p></nav>
              <h2>Heading.</h2>
              <div role="heading"><p>ARIA heading.</p></div>
              <pre><p>Preformatted paragraph.</p></pre>
              <details><summary><p>Summary control.</p></summary></details>
              <p hidden>Hidden paragraph.</p>
              <div aria-hidden="true"><p>Hidden parent.</p></div>
              <p style="display: none !important">Hidden style.</p>
              <p>First sentence. Visible <b>terms</b> after.</p>
              <p>Try <a href="/target">an <em>existing</em> link</a> and
              <code>some code</code> with <button>controls</button>.</p>
              <p>Use <span hidden>ignored</span>examples.</p>
              <footer><p>Footer.</p></footer>
            </main>
        """.encode()
        page = AUDIT.Response(url, 200, {"content-type": "text/html"}, body)
        hosts = {"example.com"}
        self.assertNotIn("link_context", AUDIT.page_record(page, hosts, True, url))
        record = AUDIT.page_record(page, hosts, True, url, include_link_context=True)
        paragraphs = record["link_context"]
        self.assertEqual([p["text"] for p in paragraphs], [
            "First sentence. Visible terms after.",
            "Try an existing link and some code with controls.",
            "Use examples.",
        ])
        self.assertEqual([p["intro"] for p in paragraphs], [True, False, False])
        anchored = [paragraphs[1]["text"][start:end] for start, end in paragraphs[1]["links"]]
        self.assertEqual(anchored, ["an existing link", "some code", "controls"])
        self.assertEqual(record["internal_links"], ["https://example.com/target"])

    def test_opt_in_link_context_marks_partial_evidence(self):
        url = "https://example.com/source"
        page = AUDIT.Response(url, 200, {"content-type": "text/html"}, b"""
            <div role="main"><p>Some content here.</p></div>
        """)
        with patch.object(AUDIT, "MAX_LINK_CONTEXT_CHARS", 5):
            record = AUDIT.page_record(page, {"example.com"}, True, url, include_link_context=True)
        self.assertTrue(record["link_context_truncated"])
        page.truncated = True
        record = AUDIT.page_record(page, {"example.com"}, True, url, include_link_context=True)
        self.assertTrue(record["link_context_truncated"])
        self.assertNotIn("link_context", record)

    def test_seed_urls_precede_discovered_urls_and_obey_robots(self):
        site = "https://example.com"
        pages = {
            "/": b'<a href="/discovered">Discovery</a>',
            "/selected": b"<article><p>Evidence.</p></article>",
            "/discovered": b"<article><p>Discovered.</p></article>",
        }

        def response(url, *_):
            path = AUDIT.urlsplit(url).path
            if path == "/robots.txt":
                return AUDIT.Response(url, 200, body=b"User-agent: *\nDisallow: /blocked\n")
            if path == "/sitemap.xml":
                return AUDIT.Response(url, 404)
            return AUDIT.Response(url, 200, {"content-type": "text/html"}, pages[path])

        seeds = [site + "/selected", site + "/selected#duplicate", site + "/blocked"]
        with patch.object(AUDIT, "fetch_once", side_effect=response) as request:
            report = AUDIT.audit(site + "/", 4, 1, 1, include_link_context=True, seed_urls=seeds)
        self.assertEqual([page["requested_url"] for page in report["pages"]], [
            site + "/", site + "/selected", site + "/blocked", site + "/discovered",
        ])
        self.assertEqual(report["pages"][1]["link_context"][0]["text"], "Evidence.")
        self.assertIsNone(report["pages"][2]["status"])
        self.assertNotIn(site + "/blocked", [call.args[0] for call in request.call_args_list])

    def test_seed_urls_reject_other_hosts_and_excess_budget_before_fetching(self):
        site = "https://example.com/"
        with patch.object(AUDIT, "fetch_once") as request:
            with self.assertRaisesRegex(ValueError, "audited site"):
                AUDIT.audit(site, 3, 1, 1, seed_urls=["https://other.example.com/"])
            with self.assertRaisesRegex(ValueError, "page budget"):
                AUDIT.audit(site, 1, 1, 1, seed_urls=[site + "selected"])
        request.assert_not_called()

    def test_redirect_destination_still_receives_a_direct_audit_when_seeded(self):
        site = "http://example.com/"
        destination = "https://example.com/"

        def response(url, *_):
            if url.endswith("/robots.txt"):
                return AUDIT.Response(url, 200, body=b"User-agent: *\nAllow: /")
            if url.endswith("/sitemap.xml"):
                return AUDIT.Response(url, 404)
            if url == site:
                return AUDIT.Response(url, 301, {"location": destination})
            return AUDIT.Response(url, 200, {"content-type": "text/html"}, b"<main><p>Evidence.</p></main>")

        with patch.object(AUDIT, "fetch_once", side_effect=response):
            report = AUDIT.audit(site, 2, 1, 1, seed_urls=[destination])
        first, direct = report["pages"]
        self.assertEqual(first["url"], destination)
        self.assertEqual(direct["requested_url"], destination)
        self.assertEqual(direct["redirects"], [])


if __name__ == "__main__":
    unittest.main()

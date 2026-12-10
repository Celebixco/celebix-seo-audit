#!/usr/bin/env python3
"""Collect evidence from a bounded sample of public pages using ordinary GETs."""

from __future__ import annotations

import argparse
import gzip
import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import sys
import xml.etree.ElementTree as ET
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit


USER_AGENT = "CelebixSeoAudit/0.1"
HTML_LIMIT = 2 * 1024 * 1024
PAGE_READ_LIMIT = HTML_LIMIT + 128 * 1024
SITEMAP_READ_LIMIT = 5 * 1024 * 1024
MAX_SITEMAP_URLS = 10_000
MAX_INTERNAL_LINKS = 1_000
MAX_LINK_CONTEXT_CHARS = 100_000
MAX_LINK_CONTEXT_PARAGRAPHS = 300
MAX_LINK_CONTEXT_DEPTH = 128
DNS_RESPONSE_LIMIT = 32_000
REDIRECTS = {301, 302, 303, 307, 308}
NON_PAGE_EXTENSIONS = re.compile(
    r"\.(?:css|js|pdf|jpg|jpeg|png|gif|webp|svg|ico|avif|woff2?|mp[34]|zip|xml|json|txt)$",
    re.IGNORECASE,
)


def normalize_url(value):
    parts = urlsplit(value.strip())
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("Enter a full HTTP(S) website URL.")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URLs containing credentials are unsupported.")
    hostname = parts.hostname.rstrip(".").lower()
    port = 443 if scheme == "https" else 80
    if parts.port not in {None, port}:
        raise ValueError("Audit URLs must use the standard port for their scheme.")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        name = hostname.encode("idna").decode("ascii")
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", name):
            raise ValueError("The URL must identify a public website host.")
    else:
        if not is_public_address(address):
            raise ValueError("The URL must identify a public website host.")
        name = f"[{address}]" if address.version == 6 else str(address)
    path = quote(parts.path or "/", safe="/:@!$&'()*+,;=-._~%")
    query = quote(parts.query, safe="/?:@!$&'()*+,;=-._~%")
    return urlunsplit((scheme, name, path, query, ""))


def is_public_address(address):
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast and not address.is_reserved


def public_addresses(hostname, port):
    records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return require_public_addresses(record[4][0] for record in records)


def require_public_addresses(values):
    addresses = list(dict.fromkeys(values))
    if not addresses or not all(is_public_address(ipaddress.ip_address(ip)) for ip in addresses):
        raise ValueError("The host does not resolve exclusively to public addresses.")
    return addresses


def origin(url):
    scheme, netloc = urlsplit(url)[:2]
    return f"{scheme}://{netloc}"


def resolve_url(base, value):
    try:
        return normalize_url(urljoin(base, value))
    except (ValueError, UnicodeError):
        return None


def matches_robots_path(path, pattern):
    anchored = pattern.endswith("$")
    value = pattern[:-1] if anchored else pattern
    first, *wildcards = value.split("*")
    if not path.startswith(first):
        return False
    if not wildcards:
        return not anchored or path == first
    start = len(first)
    end = len(path)
    if anchored:
        tail = wildcards.pop()
        if not path.endswith(tail):
            return False
        end -= len(tail)
    for literal in wildcards:
        position = path.find(literal, start, end)
        if position < 0:
            return False
        start = position + len(literal)
    return start <= end


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, ip, timeout, tls):
        super().__init__(host, port, timeout=timeout)
        self.peer_ip = ip
        self.tls = tls

    def connect(self):
        connection = socket.create_connection((self.peer_ip, self.port), self.timeout)
        if self.tls:
            try:
                connection = self.tls.wrap_socket(connection, server_hostname=self.host)
            except Exception:
                connection.close()
                raise
        self.sock = connection


def resolve_public_dns(hostname, timeout, tls):
    addresses = []
    for query_type, record_type in (("A", 1), ("AAAA", 28)):
        # Bootstrap the resolver by IP so it can run during a local DNS failure.
        connection = PinnedHTTPConnection("cloudflare-dns.com", 443, "1.1.1.1", timeout, tls)
        try:
            connection.request(
                "GET", f"/dns-query?name={quote(hostname, safe='')}&type={query_type}",
                headers={"Accept": "application/dns-json", "User-Agent": USER_AGENT},
            )
            reply = connection.getresponse()
            if reply.status != 200:
                raise OSError(f"DNS-over-HTTPS resolver returned HTTP {reply.status}.")
            body = reply.read(DNS_RESPONSE_LIMIT + 1)
            if len(body) > DNS_RESPONSE_LIMIT:
                raise OSError("DNS-over-HTTPS answer exceeded the size limit.")
            payload = json.loads(body)
            if not isinstance(payload, dict) or payload.get("TC") or payload.get("Status") != 0:
                raise OSError("DNS-over-HTTPS resolver returned no usable answer.")
            answers = payload.get("Answer", [])
            if not isinstance(answers, list):
                raise ValueError("Invalid DNS-over-HTTPS answer.")
            for answer in answers:
                if isinstance(answer, dict) and answer.get("type") == record_type:
                    address = answer.get("data")
                    if not isinstance(address, str):
                        raise ValueError("Invalid address in DNS-over-HTTPS answer.")
                    addresses.append(address)
        finally:
            connection.close()
    return require_public_addresses(addresses)


@dataclass
class Response:
    url: str
    status: int | None = None
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    truncated: bool = False
    redirects: list = field(default_factory=list)
    error: str | None = None
    error_kind: str | None = None


def fetch_once(url, timeout, limit, tls, *, addresses=None):
    parts = urlsplit(url)
    port = 443 if parts.scheme == "https" else 80
    if addresses is None:
        addresses = public_addresses(parts.hostname, port)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    last_error = None
    for ip in addresses[:3]:
        connection = PinnedHTTPConnection(
            parts.hostname, port, ip, timeout, tls if parts.scheme == "https" else None,
        )
        try:
            connection.request(
                "GET", path, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            )
            response = connection.getresponse()
            headers = {}
            for name, value in response.getheaders():
                name = name.lower()
                headers[name] = f"{headers[name]}, {value}" if name in headers else value
            result = Response(url, response.status, headers)
            if response.status in REDIRECTS:
                return result
            encoding = headers.get("content-encoding", "identity").lower()
            if encoding == "gzip":
                stream = gzip.GzipFile(fileobj=response)
            elif encoding == "identity":
                stream = response
            else:
                result.error = f"Unsupported response encoding: {encoding}"
                return result
            body = stream.read(limit + 1)
            if body.startswith(b"\x1f\x8b") and encoding == "identity" and limit == SITEMAP_READ_LIMIT:
                body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(limit + 1)
            result.truncated = len(body) > limit
            result.body = body[:limit]
            return result
        except (OSError, EOFError, http.client.HTTPException) as error:
            last_error = error
        finally:
            connection.close()
    if isinstance(last_error, (TimeoutError, socket.timeout)):
        raise last_error
    raise OSError(str(last_error) if last_error else "No response from a public address.")


def fetch(url, hosts, timeout, limit, tls, permit=None, request=None):
    request = request or fetch_once
    current = url
    history = []
    visited = set()
    for _ in range(6):
        if current in visited:
            return Response(current, redirects=history, error="Redirect loop.")
        visited.add(current)
        if permit and not permit(current):
            return Response(current, redirects=history, error="Disallowed by, or unable to read, robots.txt.")
        try:
            result = request(current, timeout, limit, tls)
        except (TimeoutError, socket.timeout) as error:
            return Response(current, redirects=history, error=str(error) or "Request timed out.",
                            error_kind="timeout")
        except (OSError, ValueError, UnicodeError, http.client.HTTPException) as error:
            return Response(current, redirects=history, error=str(error))
        result.redirects = history.copy()
        if result.status not in REDIRECTS:
            return result
        location = result.headers.get("location")
        destination = resolve_url(current, location) if location else None
        hop = {"url": current, "status": result.status, "location": location}
        history.append(hop)
        if not destination or urlsplit(destination).hostname not in hosts:
            result.redirects = history
            result.error = "Redirect outside the public site scope or invalid target."
            return result
        current = destination
    return Response(current, redirects=history, error="Redirect limit exceeded.")


@dataclass
class Robots:
    result: Response
    available: bool
    groups: list = field(default_factory=list)
    sitemaps: list = field(default_factory=list)

    @classmethod
    def parse(cls, response):
        if response.error or response.truncated:
            return cls(response, False)
        if response.status in {404, 410}:
            return cls(response, True)
        if response.status != 200:
            return cls(response, False)
        if response.body.lstrip().startswith((b"<!DOCTYPE html", b"<!doctype html", b"<html")):
            return cls(response, False)
        groups = []
        agents = []
        rules = []
        sitemaps = []
        for line in response.body.decode("utf-8-sig", errors="replace").splitlines():
            key, _, value = line.split("#", 1)[0].partition(":")
            key = key.strip().lower()
            value = value.strip()
            if key == "user-agent" and value:
                if rules:
                    groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(value.lower().split()[0])
            elif key in {"allow", "disallow"} and agents:
                rules.append((key == "allow", value))
            elif key == "sitemap" and value:
                sitemaps.append(value)
        if agents:
            groups.append((agents, rules))
        return cls(response, True, groups, sitemaps)

    def allows(self, url, product):
        if not self.available:
            return None
        product = product.lower()
        groups = []
        for agents, rules in self.groups:
            candidates = [len(agent) if agent != "*" else 0 for agent in agents
                          if agent == "*" or product.startswith(agent)]
            if candidates:
                groups.append((max(candidates), rules))
        if not groups:
            return True
        specificity = max(length for length, _ in groups)
        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        matches = []
        for length, rules in groups:
            if length != specificity:
                continue
            for allow, pattern in rules:
                if not pattern:
                    continue
                if matches_robots_path(path, pattern):
                    matches.append((len(pattern.rstrip("$").encode("utf-8")), allow))
        return max(matches)[1] if matches else True


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = None
        self.base = None
        self.titles = []
        self.h1 = []
        self.descriptions = []
        self.robots = []
        self.canonicals = []
        self.hreflang = []
        self.contacts = []
        self.hrefs = []
        self.types = set()
        self.capture = None
        self.text = []

    def handle_starttag(self, tag, attributes):
        attrs = {key: value or "" for key, value in attributes}
        if tag == "html":
            self.lang = attrs.get("lang") or None
        elif tag == "base" and not self.base:
            self.base = attrs.get("href") or None
        elif tag in {"title", "h1"}:
            self.capture, self.text = tag, []
        elif tag == "script" and attrs.get("type", "").lower() == "application/ld+json":
            self.capture, self.text = "script", []
        elif tag == "meta":
            name = attrs.get("name", "").lower()
            if name == "description":
                self.descriptions.append(attrs.get("content", ""))
            elif name in {"robots", "googlebot"}:
                self.robots.append({"name": name, "content": attrs.get("content", "")})
        elif tag == "link" and attrs.get("href"):
            relations = attrs.get("rel", "").lower().split()
            if "canonical" in relations:
                self.canonicals.append(attrs["href"])
            if "alternate" in relations and attrs.get("hreflang"):
                self.hreflang.append({"lang": attrs["hreflang"], "href": attrs["href"]})
        elif tag == "a" and attrs.get("href"):
            href = attrs["href"].strip()
            if href.lower().startswith(("tel:", "mailto:")):
                self.contacts.append(href)
            elif href and not href.startswith("#"):
                self.hrefs.append(href)

    def handle_data(self, data):
        if self.capture:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag != self.capture:
            return
        if tag == "title":
            self.titles.append(" ".join("".join(self.text).split()))
        elif tag == "h1":
            self.h1.append(" ".join("".join(self.text).split()))
        elif tag == "script":
            try:
                pending = [json.loads("".join(self.text))]
            except (ValueError, RecursionError):
                pending = []
            while pending:
                current = pending.pop()
                if isinstance(current, dict):
                    value = current.get("@type", [])
                    if isinstance(value, str):
                        self.types.add(value)
                    elif isinstance(value, list):
                        self.types.update(item for item in value if isinstance(item, str))
                    pending.extend(current.values())
                elif isinstance(current, list):
                    pending.extend(current)
        self.capture, self.text = None, []


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
EXCLUDED_LINK_CONTEXT_TAGS = {
    "aside", "audio", "canvas", "details", "dialog", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "nav", "noscript", "pre",
    "script", "style", "svg", "template", "video",
}
EXCLUDED_LINK_CONTEXT_ROLES = {
    "banner", "complementary", "contentinfo", "dialog", "form", "heading", "menu", "navigation", "search",
}
PROTECTED_LINK_CONTEXT_TAGS = {
    "a", "button", "code", "kbd", "label", "option", "samp", "select", "summary", "textarea",
}
PROTECTED_LINK_CONTEXT_ROLES = {"button", "checkbox", "link", "menuitem", "radio", "switch", "tab"}
PARAGRAPH_END_TAGS = {
    "address", "article", "aside", "blockquote", "div", "dl", "fieldset", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "main", "nav", "ol", "p", "pre", "section", "table", "ul",
}
HIDDEN_INLINE_STYLE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))\s*(?:!important\s*)?(?:;|$)",
    re.IGNORECASE,
)


@dataclass
class LinkContextFrame:
    tag: str
    main_content: bool
    excluded: bool
    protected: bool


def normalize_paragraph(fragments):
    text = []
    ranges = []

    def add(character, protected):
        index = len(text)
        text.append(character)
        if protected:
            if ranges and ranges[-1][1] == index:
                ranges[-1][1] += 1
            else:
                ranges.append([index, index + 1])

    space = protected_space = False
    for value, protected in fragments:
        for character in value:
            if character.isspace():
                space = bool(text)
                protected_space = protected_space or protected
                continue
            if space:
                add(" ", protected_space)
            space = protected_space = False
            add(character, protected)
    return "".join(text), ranges


class LinkContextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.frames = []
        self.fragments = None
        self.paragraphs = []
        self.characters = 0
        self.truncated = False

    def handle_starttag(self, tag, attributes):
        if self.truncated:
            return
        if self.fragments is not None and tag in PARAGRAPH_END_TAGS:
            self.handle_endtag("p")
        attrs = {key: value or "" for key, value in attributes}
        roles = set(attrs.get("role", "").lower().split())
        parent = self.frames[-1] if self.frames else LinkContextFrame("", False, False, False)
        frame = LinkContextFrame(
            tag,
            parent.main_content or tag in {"main", "article"} or "main" in roles,
            parent.excluded or tag in EXCLUDED_LINK_CONTEXT_TAGS or bool(roles & EXCLUDED_LINK_CONTEXT_ROLES)
            or "hidden" in attrs or "inert" in attrs or "popover" in attrs
            or attrs.get("aria-hidden", "").strip().lower() == "true"
            or bool(HIDDEN_INLINE_STYLE.search(attrs.get("style", ""))),
            parent.protected or tag in PROTECTED_LINK_CONTEXT_TAGS or bool(roles & PROTECTED_LINK_CONTEXT_ROLES),
        )
        if tag in VOID_TAGS:
            if tag == "br" and not frame.excluded:
                self.handle_data(" ")
            return
        if len(self.frames) >= MAX_LINK_CONTEXT_DEPTH:
            self.truncated = True
            return
        self.frames.append(frame)
        if tag == "p" and frame.main_content and not frame.excluded and not frame.protected:
            self.fragments = []

    def handle_data(self, data):
        if not self.truncated and self.fragments is not None and not self.frames[-1].excluded:
            self.characters += len(data)
            if self.characters > MAX_LINK_CONTEXT_CHARS:
                self.truncated = True
                return
            self.fragments.append((data, self.frames[-1].protected))

    def handle_endtag(self, tag):
        if self.truncated:
            return
        for index in range(len(self.frames) - 1, -1, -1):
            if self.frames[index].tag != tag:
                continue
            if any(frame.tag == "p" for frame in self.frames[index:]):
                self.finish_paragraph()
            del self.frames[index:]
            break

    def finish_paragraph(self):
        if self.fragments is None or self.truncated:
            return
        text, ranges = normalize_paragraph(self.fragments)
        self.fragments = None
        if not text:
            return
        if len(self.paragraphs) >= MAX_LINK_CONTEXT_PARAGRAPHS:
            self.truncated = True
            return
        self.paragraphs.append({"text": text, "links": ranges, "intro": not self.paragraphs})

    def close(self):
        super().close()
        self.finish_paragraph()


def decode_html(response):
    content_type = response.headers.get("content-type", "")
    charset = re.search(r"charset\s*=\s*[\"']?([\w-]+)", content_type, re.IGNORECASE)
    try:
        return response.body.decode(charset.group(1) if charset else "utf-8-sig", errors="replace")
    except LookupError:
        return response.body.decode("utf-8", errors="replace")


def parse_sitemap(response):
    if response.error or response.status != 200 or response.truncated:
        return None, []
    # The auditor only needs public URL lists, which do not require a document type.
    if b"<!doctype" in response.body.replace(b"\x00", b"").lower():
        return None, []
    try:
        root = ET.fromstring(response.body)
    except (ET.ParseError, LookupError, ValueError):
        return None, []
    tag = root.tag.rsplit("}", 1)[-1]
    if tag not in {"urlset", "sitemapindex"}:
        return None, []
    values = []
    entry_tag = "url" if tag == "urlset" else "sitemap"
    for entry in root:
        if entry.tag.rsplit("}", 1)[-1] != entry_tag:
            continue
        for child in entry:
            if child.tag.rsplit("}", 1)[-1] == "loc" and child.text:
                values.append(child.text.strip())
    return tag, values


def has_noindex(meta, headers):
    if any(re.search(r"\b(?:noindex|none)\b", entry["content"], re.I) for entry in meta):
        return True
    scope = None
    for value in headers.lower().split(","):
        part = value.strip()
        if ":" in part and not part.startswith(("unavailable_after:", "max-")):
            scope, part = (field.strip() for field in part.split(":", 1))
        if scope in {None, "googlebot"} and part in {"noindex", "none"}:
            return True
    return False


def page_record(result, hosts, google_allowed, requested_url, *, include_link_context=False):
    record = {
        "requested_url": requested_url, "url": result.url, "status": result.status,
        "redirects": result.redirects, "error": result.error,
        "content_type": result.headers.get("content-type"),
        "body_bytes_read": len(result.body), "body_truncated": result.truncated,
        "googlebot_robots_allowed": google_allowed,
        "x_robots_tag": result.headers.get("x-robots-tag"),
    }
    if result.status != 200 or result.error:
        return record
    content_type = (record["content_type"] or "").lower()
    if content_type and not any(value in content_type for value in ("text/html", "application/xhtml+xml")):
        return record
    parser = PageParser()
    html = decode_html(result)
    try:
        parser.feed(html)
        parser.close()
    except (ValueError, AssertionError) as error:
        record["error"] = f"HTML parse failed: {error}"
        return record
    base = resolve_url(result.url, parser.base) if parser.base else result.url
    resolved_links = (resolve_url(base or result.url, value) for value in parser.hrefs)
    links = list(dict.fromkeys(
        link for link in resolved_links
        if link and urlsplit(link).hostname in hosts and not NON_PAGE_EXTENSIONS.search(urlsplit(link).path)
    ))
    canonicals = [resolve_url(base or result.url, item) for item in parser.canonicals]
    record.update({
        "lang": parser.lang, "titles": parser.titles, "h1": parser.h1,
        "descriptions": parser.descriptions, "canonicals": canonicals,
        "hreflang": [{"lang": item["lang"], "url": resolve_url(base or result.url, item["href"])}
                     for item in parser.hreflang],
        "robots_meta": parser.robots,
        "noindex_observed": has_noindex(parser.robots, record["x_robots_tag"] or ""),
        "contact_links": list(dict.fromkeys(parser.contacts)),
        "schema_types": sorted(parser.types),
        "internal_links": links[:MAX_INTERNAL_LINKS],
        "internal_links_truncated": len(links) > MAX_INTERNAL_LINKS,
    })
    if include_link_context:
        if result.truncated:
            record["link_context_truncated"] = True
            return record
        context = LinkContextParser()
        try:
            context.feed(html)
            context.close()
        except (ValueError, AssertionError):
            record["link_context_truncated"] = True
        else:
            record["link_context"] = context.paragraphs
            record["link_context_truncated"] = context.truncated
    return record


def collect_issues(pages, sitemap_urls):
    issues = []

    def add(code, url, value):
        issues.append({"check": code, "url": url, "observed": value})

    titles = {}
    for page in pages:
        url = page["url"]
        status = page["status"]
        if page["error"] or status != 200:
            add("fetch_or_http_status", page["requested_url"], {
                "status": status, "error": page["error"], "redirects": page["redirects"],
            })
        if page["requested_url"] in sitemap_urls and page["redirects"]:
            add("redirecting_sitemap_url", page["requested_url"], page["redirects"])
        if "titles" not in page:
            continue
        if page["body_bytes_read"] >= HTML_LIMIT:
            add("html_at_or_above_2_mib", url, page["body_bytes_read"])
        if not any(page["titles"]) and not page["body_truncated"]:
            add("missing_html_title", url, page["titles"])
        elif len(page["titles"]) > 1:
            add("multiple_html_titles", url, page["titles"])
        if not any(page["h1"]) and not page["body_truncated"]:
            add("missing_html_h1", url, page["h1"])
        if len(set(page["canonicals"])) > 1 or None in page["canonicals"]:
            add("invalid_or_conflicting_canonicals", url, page["canonicals"])
        if url in sitemap_urls:
            if page["noindex_observed"] or page["googlebot_robots_allowed"] is False:
                add("sitemap_url_with_indexing_directive", url, {
                    "noindex_observed": page["noindex_observed"],
                    "googlebot_robots_allowed": page["googlebot_robots_allowed"],
                })
            if page["canonicals"] and all(canonical != url for canonical in page["canonicals"]):
                add("sitemap_url_with_different_canonical", url, page["canonicals"])
        for title in set(page["titles"]):
            if title:
                titles.setdefault(title.casefold(), set()).add(url)
    for title, urls in sorted(titles.items()):
        if len(urls) > 1:
            add("duplicate_title_in_sample", sorted(urls)[0], {"title": title, "urls": sorted(urls)})
    return issues


def audit(site, max_pages, max_sitemaps, timeout, *, include_link_context=False, seed_urls=()):
    hostname = urlsplit(site).hostname
    hosts = {hostname, hostname[4:] if hostname.startswith("www.") else f"www.{hostname}"}
    seeds = deque([site])
    seen_seeds = {site}
    for value in seed_urls:
        url = normalize_url(value)
        if urlsplit(url).hostname not in hosts:
            raise ValueError("Seed URLs must belong to the audited site.")
        if url not in seen_seeds:
            if len(seeds) >= max_pages:
                raise ValueError("Seed URLs and the starting URL must fit within the page budget.")
            seeds.append(url)
            seen_seeds.add(url)
    tls = ssl.create_default_context()
    robots = {}
    dns_recovered = {}
    dns_unresolved = set()

    def request(url, timeout, limit, tls):
        host = urlsplit(url).hostname
        if host not in dns_recovered:
            try:
                return fetch_once(url, timeout, limit, tls)
            except socket.gaierror:
                try:
                    dns_recovered[host] = resolve_public_dns(host, timeout, tls)
                except (OSError, ValueError, http.client.HTTPException) as error:
                    dns_unresolved.add(host)
                    raise OSError(f"System and fallback DNS lookup failed: {error}") from error
                dns_unresolved.discard(host)
        return fetch_once(url, timeout, limit, tls, addresses=dns_recovered[host])

    def robots_for(url):
        host_origin = origin(url)
        if host_origin not in robots:
            result = fetch(host_origin + "/robots.txt", hosts, timeout, 512_000, tls, request=request)
            robots[host_origin] = Robots.parse(result)
        return robots[host_origin]

    def permitted(url):
        return robots_for(url).allows(url, "celebixseoaudit") is True

    initial_robots = robots_for(site)
    candidates = initial_robots.sitemaps or [origin(site) + "/sitemap.xml"]
    sitemap_queue = deque(candidates)
    sitemap_records = []
    sitemap_seen = set()
    sitemap_urls = {}
    rate_limited = initial_robots.result.status == 429
    while sitemap_queue and len(sitemap_records) < max_sitemaps and not rate_limited:
        candidate = sitemap_queue.popleft()
        url = resolve_url(initial_robots.result.url, candidate)
        if url in sitemap_seen:
            continue
        sitemap_seen.add(url)
        if not url or urlsplit(url).hostname not in hosts:
            sitemap_records.append({"url": candidate, "error": "Outside the public site scope."})
            continue
        result = fetch(url, hosts, timeout, SITEMAP_READ_LIMIT, tls, permitted, request=request)
        rate_limited = result.status == 429 or any(item.result.status == 429 for item in robots.values())
        tag, locations = parse_sitemap(result)
        sitemap_records.append({
            "url": url, "final_url": result.url, "status": result.status, "format": tag,
            "loc_count": len(locations), "body_truncated": result.truncated, "error": result.error,
        })
        if tag == "sitemapindex":
            sitemap_queue.extend(locations[:max_sitemaps * 4])
        elif tag == "urlset":
            for item in locations:
                page_url = resolve_url(result.url, item)
                if (page_url and urlsplit(page_url).hostname in hosts
                        and len(sitemap_urls) < MAX_SITEMAP_URLS):
                    sitemap_urls.setdefault(page_url, result.url)

    queue = deque()
    sitemap_sample = deque(sitemap_urls)
    pages = []
    visited = set()
    observed_links = set()
    while (seeds or queue or sitemap_sample) and len(pages) < max_pages and not rate_limited:
        if seeds:
            url = seeds.popleft()
        else:
            use_sitemap = sitemap_sample and (not queue or len(pages) % 4 == 3)
            url = (sitemap_sample if use_sitemap else queue).popleft()
        if url in visited:
            continue
        visited.add(url)
        result = fetch(url, hosts, timeout, PAGE_READ_LIMIT, tls, permitted, request=request)
        if result.url not in seeds:
            visited.add(result.url)
        allowed = robots_for(result.url).allows(result.url, "googlebot")
        record = page_record(result, hosts, allowed, url, include_link_context=include_link_context)
        pages.append(record)
        links = record.get("internal_links", [])
        observed_links.update(links)
        queue.extend(link for link in links if link not in visited and not urlsplit(link).query)
        rate_limited = result.status == 429 or any(item.result.status == 429 for item in robots.values())

    sitemap_only = list(sitemap_urls.keys() - observed_links - {site})
    sitemap_only.sort()
    groups = Counter(
        urlsplit(page["url"]).path.strip("/").split("/", 1)[0] or "/"
        for page in pages if "titles" in page
    )
    return {
        "site": site,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "coverage": {
            "pages_attempted": len(pages), "pages_fetched": sum(page["status"] is not None for page in pages),
            "max_pages": max_pages,
            "page_budget_reached": len(pages) >= max_pages,
            "sitemaps_attempted": len(sitemap_records), "max_sitemaps": max_sitemaps,
            "sitemap_budget_reached": bool(sitemap_queue) and len(sitemap_records) >= max_sitemaps,
            "sitemap_urls_recorded": len(sitemap_urls),
            "sitemap_inventory_cap_reached": len(sitemap_urls) >= MAX_SITEMAP_URLS,
            "rate_limited": rate_limited,
            "dns_fallback": {"provider": "cloudflare_doh", "resolved_hosts": sorted(dns_recovered),
                             "unresolved_hosts": sorted(dns_unresolved)},
            "limitations": [
                "Bounded sample of static responses. JavaScript-rendered content and visual usability require a browser.",
                "Query URLs from HTML links are recorded as evidence but not followed during discovery.",
                "Googlebot robots evaluation covers common rules. Confirm uncertain cases with Search Console.",
                "Indexing, rankings, search traffic and business outcomes require independent evidence.",
                "Sitemap-only candidates lack observed links in this sample. A wider crawl can reveal incoming links.",
            ],
        },
        "robots": [
            {"url": base + "/robots.txt", "final_url": entry.result.url, "status": entry.result.status,
             "available": entry.available, "sitemaps": entry.sitemaps, "error": entry.result.error}
            for base, entry in sorted(robots.items())
        ],
        "sitemaps": sitemap_records,
        "pages": pages,
        "issues": collect_issues(pages, sitemap_urls),
        "observations": {
            "route_groups": dict(sorted(groups.items())),
            "sitemap_only_candidate_count": len(sitemap_only),
            "sitemap_only_candidates": sitemap_only[:50],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Public HTTP(S) website URL")
    parser.add_argument("--max-pages", type=int, default=30)
    parser.add_argument("--max-sitemaps", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=8)
    parser.add_argument("--include-link-context", action="store_true", help="Collect visible article and main paragraphs for link plans")
    parser.add_argument("--seed-url", action="append", default=[], help="Prioritize an additional same-site URL (repeatable)")
    args = parser.parse_args()
    if not 1 <= args.max_pages <= 200 or not 1 <= args.max_sitemaps <= 50 or not 0 < args.timeout <= 30:
        parser.error("Use 1–200 pages, 1–50 sitemaps, and a timeout above 0 and at most 30 seconds.")
    try:
        site = normalize_url(args.url)
        report = audit(
            site, args.max_pages, args.max_sitemaps, args.timeout, include_link_context=args.include_link_context,
            seed_urls=args.seed_url,
        )
    except (ValueError, UnicodeError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    coverage = report["coverage"]
    fallback = coverage["dns_fallback"]
    robots_received = any(entry["status"] is not None for entry in report["robots"])
    recovery_failed = fallback["unresolved_hosts"] or (fallback["resolved_hosts"] and not robots_received)
    if recovery_failed and not coverage["pages_fetched"]:
        print("DNS recovery failed before any page could be fetched. See robots and coverage in the JSON report.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

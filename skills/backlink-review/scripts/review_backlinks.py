#!/usr/bin/env python3
"""Collect backlink evidence from local CSVs and optional public HTML reads."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import io
import json
import re
import ssl
import sys
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "celebix-seo-audit" / "scripts"))
import audit_site
from analyze_gsc import normalize_header


MAX_CSV_BYTES = 32 * 1024 * 1024
MAX_SOURCE_HTML = 1024 * 1024
MAX_CHECKS = 50
MAX_URL_CHARS = 2_048
TIMEOUT = 5
CSV_HEADERS = {
    "source": (
        "source url", "linking page", "linking url", "referring page", "referring url",
        "linking pages", "kaynak url", "kaynak sayfa", "bağlantı veren sayfa",
        "bağlantı veren url",
    ),
    "gsc_source": (
        "latest links", "latest link", "more sample links", "sample links",
        "son bağlantılar", "en son bağlantılar", "en yeni bağlantılar",
        "daha fazla örnek bağlantı", "daha fazla örnek bağlantılar", "örnek bağlantılar",
    ),
    "target": (
        "target url", "destination url", "linked url", "linked page", "target url if different",
        "hedef url", "hedef sayfa", "hedef url farklıysa",
    ),
    "anchor": ("anchor text", "link text", "anchor", "bağlantı metni", "bağlantı yazısı"),
    "last_crawled": ("last crawled", "last crawl", "son tarama", "son taranma", "son tarama tarihi"),
    "discovered": ("discovery date", "first discovered", "first found", "keşfedilme tarihi"),
}
CSV_ALIASES = {
    normalize_header(header): field for field, headers in CSV_HEADERS.items() for header in headers
}
GSC_TURKISH_LINKING_PAGE = normalize_header("Bağlantı verilen sayfa")
INERT_TAGS = {"head", "noscript", "script", "style", "template"}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_address(value):
    address = value.strip()
    if not address or "\\" in address or any(c.isspace() or not c.isprintable() for c in address):
        raise ValueError("Geçerli bir HTTP(S) URL gerekli.")
    if re.search(r"%(?![0-9a-fA-F]{2})", address):
        raise ValueError("URL geçersiz yüzde kodlaması içeriyor.")
    normalized = audit_site.normalize_url(address)
    if len(normalized) > MAX_URL_CHARS:
        raise ValueError("URL 2.048 karakter sınırını aşıyor.")
    return normalized


def normalize_property(value):
    if "?" in value or "#" in value:
        raise ValueError("Mülk sorgu parametresi veya bölüm işareti içeremez.")
    property_url = normalize_address(value)
    if ambiguous_path(urlsplit(property_url).path):
        raise ValueError("Mülk yolu belirsiz nokta veya kodlanmış ayraç içeremez.")
    return property_url


def normalize_host(value):
    host = value.strip().lower().rstrip(".")
    if not re.fullmatch(r"[\w.-]+", host):
        raise ValueError("Korunan kaynak için yalnızca bir hostname belirtin.")
    return urlsplit(normalize_address(f"https://{host}/")).hostname


def ambiguous_path(path):
    return bool(re.search(r"%(?:25|2f|5c)", path, re.IGNORECASE)) or any(
        unquote(segment) in (".", "..") for segment in path.split("/")
    )


def in_property(target_url, property_url):
    target, scope = urlsplit(target_url), urlsplit(property_url)
    return (
        (target.scheme, target.netloc) == (scope.scheme, scope.netloc)
        and target.path.startswith(scope.path)
        and (scope.path == "/" or not ambiguous_path(target.path))
    )


def is_protected(host, protected_hosts):
    return any(host == known or host.endswith("." + known) for known in protected_hosts)


def csv_reader(content, provider):
    for delimiter in (",", ";", "\t"):
        reader = csv.reader(io.StringIO(content, newline=""), delimiter=delimiter, strict=True)
        try:
            headers = next(reader, [])
        except csv.Error:
            continue
        header_keys = [normalize_header(header) for header in headers]
        indexes = {}
        for index, key in enumerate(header_keys):
            field = CSV_ALIASES.get(key)
            if field == "gsc_source":
                field = "source" if provider == "gsc" else None
            if field is not None:
                indexes.setdefault(field, []).append(index)
        if provider == "gsc" and "source" not in indexes and header_keys.count(GSC_TURKISH_LINKING_PAGE) == 1:
            # The label is ambiguous outside the Latest links and More sample links CSVs.
            other_keys = [key for key in header_keys if key != GSC_TURKISH_LINKING_PAGE]
            if not other_keys or (len(other_keys) == 1 and CSV_ALIASES.get(other_keys[0]) in ("last_crawled", "discovered")):
                indexes["source"] = [header_keys.index(GSC_TURKISH_LINKING_PAGE)]
        if len(indexes.get("source", [])) == 1 and (provider == "gsc" or len(indexes.get("target", [])) == 1):
            fields = {field: columns[0] for field, columns in indexes.items() if len(columns) == 1}
            return reader, headers, fields
    raise ValueError("CSV'de tekil kaynak sayfa URL sütunu bulunamadı. Alan adı veya bağlantı metni özetini kullanmayın.")


def read_csv(path, provider, property_url, sources):
    with path.open("rb") as stream:
        data = stream.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise ValueError(f"{path.name}: CSV dosyası 32 MiB sınırını aşıyor.")
    counts = Counter()
    try:
        reader, headers, fields = csv_reader(data.decode("utf-8-sig"), provider)
        for number, row in enumerate(reader, start=2):
            if not row or not any(cell.strip() for cell in row):
                continue
            counts["rows"] += 1
            if len(row) != len(headers):
                counts["malformed"] += 1
                continue
            raw_source = row[fields["source"]]
            try:
                source = normalize_address(raw_source)
            except ValueError:
                counts["invalid_source"] += 1
                continue

            def field(name):
                return row[fields[name]] if name in fields else None

            raw_target = field("target")
            if raw_target or provider == "bing":
                try:
                    target = normalize_address(raw_target or "")
                except ValueError:
                    counts["invalid_target"] += 1
                    continue
                if not in_property(target, property_url):
                    counts["outside_property"] += 1
                    continue
            else:
                target = None
            sources.setdefault(source, []).append({
                "provider": provider,
                "file": path.name,
                "row": number,
                "raw_source_url": raw_source,
                "raw_target_url": raw_target,
                "reported_target_url": target,
                "reported_anchor": field("anchor"),
                "last_crawled": field("last_crawled"),
                "reported_discovery_date": field("discovered"),
            })
            counts["retained"] += 1
    except (csv.Error, ValueError) as error:
        raise ValueError(f"{path.name}: {error}") from error
    return {
        "provider": provider, "file": path.name, "sha256": hashlib.sha256(data).hexdigest(),
        "columns": headers, "counts": dict(counts),
    }


class SourceLinksParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.base = None
        self.current = None
        self.ignored = []

    def handle_starttag(self, tag, attrs):
        attributes = {}
        for key, value in attrs:
            attributes.setdefault(key, value)
        if tag == "base" and self.base is None and not any(x != "head" for x in self.ignored):
            self.base = attributes.get("href")
        if tag in INERT_TAGS:
            self.ignored.append(tag)
        if self.ignored:
            return
        if tag == "a":
            self.finish_link()
            href = attributes.get("href")
            if href:
                rel = sorted(set((attributes.get("rel") or "").lower().split()))
                self.current = (href, rel, [])
        elif self.current is not None and tag == "img" and attributes.get("alt"):
            self.current[2].append(attributes["alt"])
        elif self.current is not None and tag == "br":
            self.current[2].append(" ")

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
        elif tag == "a":
            self.finish_link()

    def handle_data(self, text):
        if self.current is not None and not self.ignored:
            self.current[2].append(text)

    def finish_link(self):
        if self.current is not None:
            href, rel, text = self.current
            self.links.append((href, rel, " ".join("".join(text).split())))
            self.current = None

    def close(self):
        super().close()
        self.finish_link()


def observed_links(response, property_url):
    parser = SourceLinksParser()
    parser.feed(audit_site.decode_html(response))
    parser.close()
    base = response.url
    if parser.base:
        try:
            base = normalize_address(urljoin(response.url, parser.base))
        except ValueError:
            pass
    result = []
    for href, rel, anchor in parser.links:
        try:
            target = normalize_address(urljoin(base, href))
        except ValueError:
            continue
        if in_property(target, property_url):
            evidence = {"href": href, "target_url": target, "anchor": anchor, "rel": rel}
            if base != response.url:
                evidence["base_url"] = base
            result.append(evidence)
    return result


def verification(status, reason, response=None, links=None, *, reason_code=None, robots=None):
    result = {
        "status": status, "reason": reason,
        "checked_at": timestamp() if response is not None else None,
        "final_url": response.url if response is not None else None,
        "http_status": response.status if response is not None else None,
        "links": links or [],
    }
    if reason_code is not None:
        result["reason_code"] = reason_code
    if robots is not None:
        result["robots"] = {
            "url": robots.url, "http_status": robots.status,
            "error": robots.error, "truncated": robots.truncated,
        }
    return result


def blocked_verification(response, robots, allowed):
    if allowed is False:
        code, reason = "robots_denied", "robots.txt kuralı kaynak URL taramasını engelliyor."
    elif robots.error_kind == "timeout":
        code, reason = "robots_timeout", "robots.txt okunurken zaman aşımı oluştu."
    else:
        code, reason = "robots_unavailable", "robots.txt okunamadı veya içeriği doğrulanamadı."
    return verification("unverified", reason, response, reason_code=code, robots=robots)


class PublicSourceReader:
    def __init__(self):
        self.tls = ssl.create_default_context()
        self.robots = {}
        self.rate_limited = set()

    def check(self, source, property_url):
        host = urlsplit(source).hostname
        hosts = {host}
        if host in self.rate_limited:
            return verification("unverified", "Bu kaynak host HTTP 429 döndürdü. Başka istek gönderilmedi.",
                                reason_code="host_rate_limited")

        blocked = None
        def permitted(url):
            nonlocal blocked
            site = audit_site.origin(url)
            if site not in self.robots:
                response = audit_site.fetch(f"{site}/robots.txt", hosts, TIMEOUT, 512_000, self.tls)
                self.robots[site] = audit_site.Robots.parse(response)
                if response.status == 429:
                    self.rate_limited.add(host)
            robots = self.robots[site]
            allowed = robots.allows(url, "celebixseoaudit")
            if allowed is not True:
                blocked = robots.result, allowed
            return allowed is True

        response = audit_site.fetch(source, hosts, TIMEOUT, MAX_SOURCE_HTML, self.tls, permitted)
        if blocked is not None:
            return blocked_verification(response, *blocked)
        if response.status == 429:
            self.rate_limited.add(host)
            return verification("unverified", "Kaynak sayfa HTTP 429 döndürdü.", response,
                                reason_code="source_rate_limited")
        if response.error_kind == "timeout":
            return verification("unverified", "Kaynak sayfa okunurken zaman aşımı oluştu.", response,
                                reason_code="source_timeout")
        if response.error or response.redirects:
            return verification("unverified", response.error or "Özgün kaynak URL yönleniyor.", response)
        if response.status in (404, 410):
            return verification("not_observed", "Özgün kaynak sayfa HTTP 404 veya 410 döndürdü.", response)
        content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if response.status != 200 or response.truncated or content_type not in ("text/html", "application/xhtml+xml"):
            return verification("unverified", "Tam ve başarılı kaynak HTML yanıtı alınamadı.", response)
        try:
            links = observed_links(response, property_url)
        except (AssertionError, ValueError):
            return verification("unverified", "Kaynak HTML çözümlenemedi.", response)
        if links:
            return verification("observed", "Tam kaynak HTML içinde bu mülke bağlantı görüldü.", response, links)
        return verification("not_observed", "Alınan statik HTML içinde bu mülke bağlantı görülmedi.", response)


def sample_sources(eligible, limit):
    grouped = {}
    for source in eligible:
        grouped.setdefault(urlsplit(source).hostname, []).append(source)
    groups = sorted(grouped.values(), key=lambda urls: (-len(urls), urls[0]))
    sample = []
    for position in range(max(map(len, groups), default=0)):
        for group in groups:
            if position < len(group):
                sample.append(group[position])
                if len(sample) == limit:
                    return sample
    return sample


def review(property_url, gsc_paths, bing_paths=(), *, protected_hosts=(), check_limit=0):
    if type(check_limit) is not int or not 0 <= check_limit <= MAX_CHECKS:
        raise ValueError("Canlı kontrol sınırı 0–50 arasında olmalı.")
    property_url = normalize_property(property_url)
    if not gsc_paths:
        raise ValueError("En az bir GSC kaynak sayfa CSV'si gerekli.")
    host = urlsplit(property_url).hostname
    protected = {host, host.removeprefix("www."), *(normalize_host(name) for name in protected_hosts)}
    sources = {}
    files = [
        read_csv(path, provider, property_url, sources)
        for provider, paths in (("gsc", gsc_paths), ("bing", bing_paths)) for path in paths
    ]
    eligible = [source for source in sorted(sources) if not is_protected(urlsplit(source).hostname, protected)]
    inspected = {}
    if check_limit and eligible:
        live = PublicSourceReader()
        inspected = {source: live.check(source, property_url) for source in sample_sources(eligible, check_limit)}
    entries = []
    for source, observations in sorted(sources.items()):
        if is_protected(urlsplit(source).hostname, protected):
            evidence = verification("protected", "Kaynak, mülke veya kullanıcı tarafından korunan bir hosta ait.")
        else:
            evidence = inspected.get(source) or verification("unchecked", "Kaynak canlı kontrol örnekleminde yer almadı.")
        entries.append({"source_url": source, "observations": observations, "verification": evidence})
    counts = Counter(entry["verification"]["status"] for entry in entries)
    conclusive = counts["observed"] + counts["not_observed"]
    totals = Counter()
    for file in files:
        totals.update(file["counts"])
    invalid_rows = totals["malformed"] + totals["invalid_source"] + totals["invalid_target"]
    if not conclusive:
        status = "insufficient_evidence"
    elif conclusive < len(eligible) or invalid_rows:
        status = "partial"
    else:
        status = "checked_with_observed" if counts["observed"] else "checked_no_observed"
    host_counts = Counter(urlsplit(source).hostname for source in sources)
    return {
        "schema_version": 1, "property": property_url, "protected_hosts": sorted(protected),
        "generated_at": timestamp(),
        "coverage": {
            "status": status, "input_files": files, "input_rows": totals["rows"],
            "source_pages": len(entries), "eligible_sources": len(eligible),
            "attempted_sources": len(inspected), "counts_by_status": dict(counts),
            "skipped_rows": {key: count for key, count in totals.items() if key not in ("rows", "retained")},
            "limitations": [
                "Dışa aktarımlar birer örneklemdir. Mülk kapsamını ve dosyanın üretim tarihini kaynaktan doğrulayın.",
                "Canlı gözlem statik HTML ile sınırlıdır. Bağlantının varlığı, spam veya ret kararı göstermez.",
            ],
        },
        "host_groups": [{"host": host, "source_count": count} for host, count in sorted(host_counts.items())],
        "sources": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--property", required=True, help="Exact Search Console URL-prefix property")
    parser.add_argument("--gsc", type=Path, action="append", required=True, help="GSC source page CSV (repeatable)")
    parser.add_argument("--bing", type=Path, action="append", default=[], help="Bing source/target URLs CSV")
    parser.add_argument("--protected-host", action="append", default=[], help="Host to exclude from live review")
    parser.add_argument("--check-limit", type=int, default=0, help="Public source URLs to check, 0–50 (default: 0)")
    parser.add_argument("--output", type=Path, help="Write review JSON to this path (default: stdout)")
    args = parser.parse_args()
    inputs = args.gsc + args.bing
    try:
        if args.output and any(
            args.output.resolve() == path.resolve()
            or (args.output.exists() and path.exists() and args.output.samefile(path))
            for path in inputs
        ):
            raise ValueError("JSON çıktı yolu, girdi CSV dosyasıyla aynı olamaz.")
        data = review(args.property, args.gsc, args.bing,
                      protected_hosts=args.protected_host, check_limit=args.check_limit)
        output = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

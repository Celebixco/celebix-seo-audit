#!/usr/bin/env python3
"""Build a read-only review plan from crawl evidence and Search Console analysis."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import parse_qsl, urlsplit


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "celebix-seo-audit" / "scripts"))
from audit_site import normalize_url


WORD = re.compile(r"[^\W_]+(?:[’'][^\W_]+)*")
SENTENCE_END = re.compile(r'[.!?]+(?:["”’\)\]]+)?(?=\s|$)')
ABBREVIATIONS = {"bkz", "dr", "doç", "örn", "prof", "sn", "vb", "vd", "vs", "mr", "mrs", "ms"}
TURKISH_CAPITALS = str.maketrans({"I": "ı", "İ": "i"})
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "gclid", "dclid", "fbclid", "msclkid",
}


@dataclass(frozen=True)
class Query:
    phrase: str
    target: str
    position: float
    impressions: int


@dataclass(frozen=True)
class Anchor:
    query: Query
    opportunity: Query


@dataclass(frozen=True)
class Match:
    anchor: Anchor
    paragraph: int
    start: int
    end: int
    text: str
    sentence: str


def url(value):
    if not isinstance(value, str):
        return None
    try:
        return normalize_url(value)
    except ValueError:
        return None


def phrase_keys(text):
    text = unicodedata.normalize("NFC", " ".join(text.replace("’", "'").split()))
    standard = text.casefold().replace("i\u0307", "i")
    turkish = text.translate(TURKISH_CAPITALS).casefold()
    return dict.fromkeys((standard, turkish))


def first_word_keys(text):
    match = WORD.search(text)
    return phrase_keys(match.group()) if match else ()


def same_site(address, hosts):
    return address is not None and urlsplit(address).hostname in hosts


def ready_page(page, address):
    return (
        page.get("status") == 200
        and not page.get("error")
        and not page.get("body_truncated")
        and url(page.get("requested_url")) == address
        and not page.get("redirects")
        and page.get("googlebot_robots_allowed") is True
        and page.get("noindex_observed") is False
    )


def audit_pages(pages, hosts, skips):
    targets = {}
    sources = {}
    aliases = {}
    for page in pages:
        if not isinstance(page, dict):
            skips["invalid_audit_page"] += 1
            continue
        address = url(page.get("url"))
        if not same_site(address, hosts):
            skips["invalid_audit_page"] += 1
            continue
        canonical = page.get("canonicals")
        if ready_page(page, address) and canonical in ([], [address]):
            sources[address] = page
            if canonical:
                targets[address] = page
        if page.get("status") != 200 or page.get("error"):
            continue
        requested = url(page.get("requested_url"))
        if same_site(requested, hosts) and requested != address and page.get("redirects"):
            aliases[requested] = address
        if isinstance(canonical, list) and len(canonical) == 1:
            canonical = url(canonical[0])
            if same_site(canonical, hosts) and canonical != address:
                aliases[address] = canonical
    return sources, targets, aliases


def canonical_link(address, aliases):
    visited = set()
    while address in aliases and address not in visited:
        visited.add(address)
        address = aliases[address]
    return address


def existing_target(address, aliases):
    resolved = canonical_link(url(address), aliases)
    if resolved:
        parts = urlsplit(resolved)
        params = parse_qsl(parts.query, keep_blank_values=True)
        if params and all(name.casefold() in TRACKING_PARAMS for name, _ in params):
            return canonical_link(parts._replace(query="").geturl(), aliases)
    return resolved


def query_rows(rows, hosts, minimum, skips):
    queries = defaultdict(list)
    scopes = set()
    destinations = defaultdict(set)
    for row in rows:
        if not isinstance(row, dict):
            skips["invalid_gsc_row"] += 1
            continue
        target = url(row.get("page"))
        if not target:
            skips["missing_query_url_pair"] += 1
            continue
        if not same_site(target, hosts):
            skips["outside_site_gsc_url"] += 1
            continue
        phrase = row.get("query")
        position = row.get("position")
        impressions = row.get("impressions")
        scope = row.get("scope", {})
        if (
            not isinstance(phrase, str) or not WORD.search(phrase)
            or type(position) not in (float, int) or not 1 <= position < math.inf
            or type(impressions) is not int or impressions < 1
            or not isinstance(scope, dict)
            or not all(isinstance(value, str) for value in scope.values())
            or row.get("issues")
        ):
            skips["invalid_gsc_row"] += 1
            continue
        scopes.add(tuple(sorted(scope.items())))
        for key in phrase_keys(phrase):
            destinations[key].add(target)
        if impressions < minimum:
            skips["below_minimum_impressions"] += 1
            continue
        key = next(iter(phrase_keys(phrase)))
        queries[(target, key)].append(Query(phrase, target, position, impressions))
    if len(scopes) > 1:
        raise ValueError("GSC rows mix scopes; export one country/device/search scope per plan.")
    checks = []
    for candidates in queries.values():
        if len(candidates) > 1:
            skips["duplicate_gsc_pair"] += len(candidates)
        else:
            checks.extend(candidates)
    return checks, destinations, dict(next(iter(scopes), ()))


def rank(anchor):
    row = anchor.opportunity
    return (row.position > 15, -row.impressions, row.position, row.target, row.phrase,
            anchor.query != row, -anchor.query.impressions, anchor.query.phrase)


def related_phrases(left, right):
    left_terms = set(WORD.findall(next(iter(phrase_keys(left)))))
    right_terms = set(WORD.findall(next(iter(phrase_keys(right)))))
    return min(len(left_terms), len(right_terms)) >= 2 and (
        left_terms <= right_terms or right_terms <= left_terms
    )


def anchor_index(queries, destinations, targets, skips):
    by_target = defaultdict(list)
    for row in queries:
        if row.position <= 20 and row.target in targets:
            by_target[row.target].append(row)
        elif 4 <= row.position <= 20:
            skips["unverified_or_ineligible_target"] += 1

    anchors = defaultdict(list)
    lengths = defaultdict(set)

    def add(choice, row):
        keys = phrase_keys(choice.phrase)
        if any(len(destinations[key]) > 1 for key in keys):
            skips["ambiguous_anchor_target"] += 1
            return
        for key in keys:
            anchors[key].append(Anchor(choice, row))
        count = len(WORD.findall(choice.phrase))
        for key in first_word_keys(choice.phrase):
            lengths[key].add(count)

    for rows in by_target.values():
        opportunities = [row for row in rows if 4 <= row.position <= 20]
        for row in opportunities:
            add(row, row)
        if opportunities:
            best = min(opportunities, key=lambda row: rank(Anchor(row, row)))
            # Queries in 4–10 already have their own opportunity rows. A
            # related query in 1–3 can contribute a separate anchor for the
            # strongest opportunity without pairing every query with every other.
            for row in rows:
                if row.position < 4 and related_phrases(row.phrase, best.phrase):
                    add(row, best)
    return anchors, lengths


def sentences(text):
    start = 0
    for end in SENTENCE_END.finditer(text):
        if end.group() == ".":
            previous = text[max(0, end.start() - 20):end.start()]
            words = WORD.findall(previous)
            if words and (len(words[-1]) == 1 or words[-1].isdigit() or words[-1].casefold() in ABBREVIATIONS):
                continue
        yield start, end.end()
        start = end.end()
    if text[start:].strip():
        yield start, len(text)


def valid_paragraph(block):
    if not isinstance(block, dict) or not isinstance(block.get("text"), str) or type(block.get("intro")) is not bool:
        return False
    links = block.get("links")
    return isinstance(links, list) and all(
        isinstance(span, list) and len(span) == 2
        and all(type(index) is int for index in span)
        and 0 <= span[0] < span[1] <= len(block["text"])
        for span in links
    )


def paragraph_matches(block, index, anchors, lengths, skips):
    text = block["text"]
    for number, (start, end) in enumerate(sentences(text)):
        sentence = text[start:end].strip()
        words = list(WORD.finditer(text, start, end))
        for offset, word in enumerate(words):
            sizes = set().union(*(lengths.get(key, ()) for key in phrase_keys(word.group())))
            for size in sorted(sizes):
                if offset + size > len(words):
                    continue
                left, right = word.start(), words[offset + size - 1].end()
                value = text[left:right]
                found = {item for key in phrase_keys(value) for item in anchors.get(key, ())}
                if not found:
                    continue
                if block["intro"] and number == 0:
                    skips["intro_sentence"] += 1
                    continue
                if any(left < last and first < right for first, last in block["links"]):
                    skips["protected_text"] += 1
                    continue
                for anchor in found:
                    yield Match(anchor, index, left, right, value, sentence)


def source_proposals(source, page, aliases, anchors, lengths, maximum, skips):
    contexts = page.get("link_context")
    existing = page.get("internal_links")
    if (
        not isinstance(contexts, list) or not contexts
        or not isinstance(existing, list) or not all(isinstance(link, str) for link in existing)
        or any(page.get(field) for field in ("link_context_truncated", "body_truncated", "internal_links_truncated"))
        or not all(valid_paragraph(block) for block in contexts)
    ):
        skips["incomplete_source_context"] += 1
        return []
    linked = {existing_target(address, aliases) for address in existing}
    matches = []
    for index, block in enumerate(contexts):
        for match in paragraph_matches(block, index, anchors, lengths, skips):
            target = match.anchor.opportunity.target
            if target == source:
                skips["self_link"] += 1
            elif target in linked:
                skips["already_linked"] += 1
            else:
                matches.append(match)

    selected = []
    spans = defaultdict(list)
    for match in sorted(matches, key=lambda item: (*rank(item.anchor), item.paragraph, item.start, -item.end)):
        row = match.anchor.opportunity
        if row.target in linked:
            skips["repeated_target"] += 1
            continue
        if any(match.start < right and left < match.end for left, right in spans[match.paragraph]):
            skips["overlapping_anchors"] += 1
            continue
        if len(selected) >= maximum:
            skips["page_link_limit"] += 1
            continue
        linked.add(row.target)
        spans[match.paragraph].append((match.start, match.end))
        reason = "Mevcut cümledeki ifade, aynı URL için doğrulanmış Search Console sorgusuyla eşleşiyor."
        if row.position > 15:
            reason += " Ortalama konum 15'in üzerinde ve en çok 20, ikincil öncelik."
        selected.append({
            "source_url": source,
            "sentence": match.sentence,
            "anchor": match.text,
            "target_url": row.target,
            "query": row.phrase,
            "position": row.position,
            "impressions": row.impressions,
            "reason": reason,
            "status": "planned",
            "anchor_query": match.anchor.query.phrase,
            "paragraph": match.paragraph + 1,
        })
    return selected


def plan(crawl, gsc, min_impressions=1, max_links_per_page=3):
    if not isinstance(crawl, dict) or not isinstance(crawl.get("pages"), list):
        raise ValueError("Beklenen girdi: audit_site.py tarama kaydı (pages).")
    if not isinstance(gsc, dict) or not isinstance(gsc.get("rows"), list):
        raise ValueError("Beklenen girdi: analyze_gsc.py sorgu analizi (rows).")
    if type(min_impressions) is not int or min_impressions < 1 or type(max_links_per_page) is not int or not 1 <= max_links_per_page <= 5:
        raise ValueError("Minimum gösterim en az 1, sayfa sınırı 1–5 olmalı.")
    site = url(crawl.get("site"))
    if not site:
        raise ValueError("Tarama kaydındaki site adresi geçersiz.")
    host = urlsplit(site).hostname
    hosts = {host, host[4:] if host.startswith("www.") else f"www.{host}"}
    skips = Counter()
    sources, targets, aliases = audit_pages(crawl["pages"], hosts, skips)
    queries, destinations, scope = query_rows(gsc["rows"], hosts, min_impressions, skips)
    anchors, lengths = anchor_index(queries, destinations, targets, skips)

    proposals = []
    for source, page in sorted(sources.items()):
        proposals.extend(source_proposals(source, page, aliases, anchors, lengths, max_links_per_page, skips))
    limitations = [
        "Yalnızca tarama örneğindeki doğrulanabilir statik metin ve GSC sorgu–URL kayıtları incelendi.",
        "Cümle eşleşmeleri inceleme adayıdır. Yayın öncesinde bağlamı ve hedef niyetini doğrula.",
    ]
    if not gsc.get("period"):
        limitations.append("Search Console raporunun dönem etiketi bilinmiyor.")
    unspecified = [label for key, label in (("country", "ülke"), ("device", "cihaz"), ("search_type", "arama türü"))
                   if key not in scope]
    if unspecified:
        limitations.append(f"Girdide belirtilmeyen Search Console kapsamı: {', '.join(unspecified)}.")
    gsc_coverage = gsc.get("coverage")
    if isinstance(gsc_coverage, dict) and gsc_coverage.get("unrecognized_columns"):
        limitations.append("Search Console girdisinde tanınmayan sütunlar var. Planı incelemeden önce kapsamı kaynaktan doğrula.")
    if not any("link_context" in page for page in sources.values()):
        limitations.append("Link bağlamı bulunamadı. Tarama komutunda --include-link-context kullan.")
    if not queries:
        limitations.append("Kullanılabilir doğrulanmış sorgu–URL satırı bulunamadı.")
    return {
        "site": site,
        "period": gsc.get("period"),
        "scope": scope,
        "coverage": {
            "pages_in_audit": len(crawl["pages"]),
            "source_pages": len(sources) - skips["incomplete_source_context"],
            "target_pages": len(targets),
            "gsc_rows": len(gsc["rows"]),
            "query_url_rows": len(queries),
            "skipped": dict(sorted(skips.items())),
            "limitations": limitations,
            "crawl_collected_at_utc": crawl.get("collected_at_utc"),
            "min_impressions": min_impressions,
            "max_links_per_page": max_links_per_page,
        },
        "proposals": proposals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crawl", type=Path, help="Crawl JSON with link context")
    parser.add_argument("gsc", type=Path, help="Search Console analysis JSON")
    parser.add_argument("--min-impressions", type=int, default=1)
    parser.add_argument("--max-links-per-page", type=int, default=3)
    parser.add_argument("--output", type=Path, help="Path for the review plan JSON")
    args = parser.parse_args()
    try:
        if args.output and args.output.resolve() in {args.crawl.resolve(), args.gsc.resolve()}:
            raise ValueError("Çıktı yolunun girdi yollarından farklı olması gerekir.")
        crawl = json.loads(args.crawl.read_text(encoding="utf-8-sig"))
        gsc = json.loads(args.gsc.read_text(encoding="utf-8-sig"))
        result = json.dumps(
            plan(crawl, gsc, args.min_impressions, args.max_links_per_page), ensure_ascii=False, indent=2, allow_nan=False,
        ) + "\n"
        if args.output:
            args.output.write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
    except (OSError, ValueError) as error:
        print(f"İç bağlantı planı hazırlanamadı: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

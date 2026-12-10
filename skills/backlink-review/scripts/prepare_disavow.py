#!/usr/bin/env python3
"""Preview or prepare an additive disavow file from approved evidence."""

import argparse
import codecs
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urldefrag, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "celebix-seo-audit" / "scripts"))
from audit_site import normalize_url


MAX_BYTES = 2_000_000
MAX_LINES = 100_000
MAX_URL_LENGTH = 2048
QUALIFIED_REL = {"nofollow", "sponsored", "ugc"}
MANUAL_ACTION_GATES = {"manual_action", "documented_likely_action"}
REMOVAL_OUTCOMES = {"not_removed", "not_possible"}
DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
NEWLINE = re.compile(rb"\r\n|\r|\n")
ENCODED_SEPARATOR = re.compile(r"%(?:25)*(?:2f|5c)", re.IGNORECASE)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def object_record(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label}: JSON nesnesi gereklidir.")
    return value


def record_array(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label}: liste gereklidir.")
    return value


def require_text(record, field):
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field}: gerekçe veya kayıt eksik.")
    return value


def host(value):
    if not isinstance(value, str) or not value:
        raise ValueError("Geçersiz alan adı.")
    normalized = value.rstrip(".").encode("idna").decode("ascii").lower()
    labels = normalized.split(".")
    if len(normalized) > 253 or len(labels) < 2 or not all(DOMAIN_LABEL.fullmatch(label) for label in labels):
        raise ValueError("Geçersiz alan adı.")
    return normalized


def exact_url(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > MAX_URL_LENGTH
        or "#" in value
        or "\\" in value
        or any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value)
        or re.search(r"%(?![0-9a-fA-F]{2})", value)
    ):
        raise ValueError("Tam bir HTTP(S) URL'si gerekir.")
    parts = urlsplit(value)
    port = parts.port
    # Preserve legal non-default ports in an existing list. No connection is made.
    if port is None or port == (443 if parts.scheme == "https" else 80):
        result = normalize_url(value)
    else:
        if port == 0 or parts.username is not None or not parts.hostname:
            raise ValueError("Geçersiz URL bağlantı noktası.")
        hostname = parts.hostname
        literal = f"[{hostname}]" if ":" in hostname else hostname
        normalized = urlsplit(normalize_url(parts._replace(netloc=literal).geturl()))
        result = normalized._replace(netloc=f"{normalized.netloc}:{port}").geturl()
    if len(result) > MAX_URL_LENGTH:
        raise ValueError(f"URL sınırı {MAX_URL_LENGTH} karakter.")
    return result


def url_prefix(value):
    result = exact_url(value)
    if "?" in value or ambiguous_path(urlsplit(result).path):
        raise ValueError("Sorgu ve belirsiz yol içermeyen Search Console URL öneki mülkü gerekir.")
    return result


def ambiguous_path(path):
    return bool(ENCODED_SEPARATOR.search(path)) or any(
        re.fullmatch(r"(?:\.|%(?:25)*2e){1,2}", part, re.IGNORECASE) for part in path.split("/")
    )


def inside_property(url, property_url):
    target, property_parts = map(urlsplit, (url, property_url))
    return (
        (target.scheme, target.netloc) == (property_parts.scheme, property_parts.netloc)
        and target.path.startswith(property_parts.path)
        and (property_parts.path == "/" or not ambiguous_path(target.path))
    )


def validated_list(data):
    if len(data) > MAX_BYTES:
        raise ValueError(f"Disavow dosyası boyut sınırı {MAX_BYTES} bayt.")
    raw = data.decode("utf-8-sig")
    lines = re.split(r"\r\n|\n|\r", raw)
    if lines[-1] == "":
        lines.pop()
    if len(lines) > MAX_LINES:
        raise ValueError(f"Disavow dosyası satır sınırı {MAX_LINES}.")
    urls, domains = set(), set()
    for line_number, value in enumerate(lines, 1):
        line = value.strip(" \t")
        try:
            if any((ord(character) < 32 and character != "\t") or ord(character) == 127 for character in value):
                raise ValueError("Denetim karakteri içeriyor.")
            if not line or line.startswith("#"):
                continue
            if line.startswith("domain:"):
                domains.add(host(line[len("domain:"):]))
            else:
                urls.add(exact_url(line))
        except ValueError as error:
            raise ValueError(f"Disavow satırı {line_number}: {error}") from error
    return urls, domains


def under_any(value, domains):
    labels = value.split(".")
    return any(".".join(labels[index:]) in domains for index in range(len(labels)))


def bounded_source_index(review, property_url):
    protected = {host(value) for value in record_array(review.get("protected_hosts"), "protected_hosts")}
    property_host = urlsplit(property_url).hostname
    protected.add(property_host)
    protected.add(property_host.removeprefix("www."))
    sources = {}
    for value in record_array(review.get("sources"), "sources"):
        record = object_record(value, "sources satırı")
        source = exact_url(record.get("source_url"))
        if source in sources:
            raise ValueError(f"İnceleme kaynağı tekrarlanmış: {source}")
        sources[source] = record
    return sources, protected


def eligible_link(link, source, property_url):
    if not isinstance(link, dict):
        return False
    href, rel = link.get("href"), link.get("rel")
    if not isinstance(href, str) or not href.strip() or not isinstance(rel, list):
        return False
    if any(not isinstance(value, str) for value in rel):
        return False
    tokens = {token for value in rel for token in value.casefold().split()}
    if tokens & QUALIFIED_REL:
        return False
    try:
        base = exact_url(link.get("base_url") or source)
        observed = exact_url(urldefrag(urljoin(base, href.strip())).url)
        target = exact_url(link.get("target_url"))
        return observed == target and inside_property(target, property_url)
    except ValueError:
        return False


def require_observed(source, record, property_url):
    evidence = object_record(record.get("verification"), "verification")
    if evidence.get("status") != "observed" or evidence.get("redirects") or exact_url(evidence.get("final_url")) != source:
        raise ValueError(f"Doğrudan gözlemlenmiş kaynak URL gerekli: {source}")
    if type(evidence.get("http_status")) is not int or evidence["http_status"] != 200:
        raise ValueError(f"Kaynak için HTTP 200 kanıtı gerekli: {source}")
    observed_at = require_text(evidence, "checked_at")
    try:
        checked_at = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"Geçersiz kaynak gözlem zamanı: {source}") from error
    if checked_at.utcoffset() is None:
        raise ValueError(f"Kaynak gözlem zamanı saat dilimi içermeli: {source}")
    links = record_array(evidence.get("links"), "links")
    if not any(eligible_link(link, source, property_url) for link in links):
        raise ValueError(f"Seçili mülke işaret eden nitelendirilmemiş bağlantı doğrulanamadı: {source}")


def append_urls(baseline, urls):
    if not urls:
        return baseline
    match = NEWLINE.search(baseline)
    newline = match.group() if match else b"\n"
    separator = b""
    if baseline not in (b"", codecs.BOM_UTF8) and not baseline.endswith((b"\r", b"\n")):
        separator = newline
    addition = newline.join(url.encode("utf-8") for url in urls) + newline
    return baseline + separator + addition


def prepare(review_bytes, approval_bytes, baseline):
    review = object_record(json.loads(review_bytes), "İnceleme")
    approval = object_record(json.loads(approval_bytes), "Onay")
    if type(review.get("schema_version")) is not int or review["schema_version"] != 1:
        raise ValueError("İnceleme kaydı şema sürümü desteklenmiyor.")
    property_url = url_prefix(review.get("property"))
    if url_prefix(approval.get("property")) != property_url:
        raise ValueError("Onay ile incelemenin Search Console mülkleri farklı.")
    review_hash = sha256(review_bytes)
    baseline_hash = "none" if baseline is None else sha256(baseline)
    if approval.get("review_sha256") != review_hash:
        raise ValueError("İnceleme kaydı onaylanan kopyayla eşleşmiyor.")
    if approval.get("baseline_sha256") != baseline_hash:
        raise ValueError("Mevcut liste onaylanan kopyayla eşleşmiyor.")
    require_text(approval, "approved_by")
    gate = object_record(approval.get("gate"), "gate")
    if not isinstance(gate.get("status"), str) or gate["status"] not in MANUAL_ACTION_GATES:
        raise ValueError("İlgili manuel işlem veya kanıta dayanan işlem riski kaydı gerekli.")
    require_text(gate, "scale_evidence")
    require_text(gate, "evidence")
    entries = record_array(approval.get("entries"), "entries")
    if not entries:
        raise ValueError("Onaylı kaynak URL listesi boş.")

    baseline_data = baseline if baseline is not None else b""
    urls, domains = validated_list(baseline_data)
    sources, protected = bounded_source_index(review, property_url)
    added, covered, seen = [], [], set()
    for value in entries:
        entry = object_record(value, "entries satırı")
        source = exact_url(entry.get("source_url"))
        require_text(entry, "reason")
        require_text(entry, "removal_evidence")
        if not isinstance(entry.get("removal_status"), str) or entry["removal_status"] not in REMOVAL_OUTCOMES:
            raise ValueError(f"Kaldırma sonucu gerekli: {source}")
        source_host = urlsplit(source).hostname
        if under_any(source_host, protected):
            raise ValueError(f"Korunan kaynak: {source}")
        if source not in sources:
            raise ValueError(f"Kaynak inceleme kaydında yok: {source}")
        require_observed(source, sources[source], property_url)
        if source in seen:
            continue
        seen.add(source)
        if source in urls or under_any(source_host, domains):
            covered.append(source)
        else:
            added.append(source)

    payload = append_urls(baseline_data, added)
    validated_list(payload)
    return payload, {
        "status": "preview" if added else "no_change",
        "property": property_url,
        "review_sha256": review_hash,
        "baseline_sha256": baseline_hash,
        "output_sha256": sha256(payload),
        "added": added,
        "already_covered": covered,
        "output": None,
    }


def write_new(path, payload):
    # Link the complete file into place without replacing an existing path.
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".disavow-")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
        os.link(temporary, path)
    finally:
        os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("approval", type=Path)
    baseline = parser.add_mutually_exclusive_group(required=True)
    baseline.add_argument("--baseline", type=Path, help="Current property disavow list")
    baseline.add_argument("--confirm-no-existing-list", action="store_true")
    parser.add_argument("--output", type=Path, help="Write a new .txt file without overwriting")
    args = parser.parse_args()
    try:
        if args.output is not None and args.output.suffix.lower() != ".txt":
            raise ValueError("Çıktı adı .txt ile bitmeli.")
        existing = args.baseline.read_bytes() if args.baseline is not None else None
        payload, summary = prepare(args.review.read_bytes(), args.approval.read_bytes(), existing)
        if args.output is not None and summary["added"]:
            write_new(args.output, payload)
            summary.update(status="prepared", output=str(args.output))
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(f"Reddetme dosyası hazırlanamadı: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

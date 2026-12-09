#!/usr/bin/env python3
"""Identify SEO opportunities in a local Search Console CSV export."""

import argparse
import csv
import json
import math
import re
import statistics
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit


def fold_text(value: str) -> str:
    return "".join(
        letter
        for letter in unicodedata.normalize("NFKD", value.casefold()).replace("ı", "i")
        if not unicodedata.combining(letter)
    )


def normalize_header(value: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", fold_text(value)).split())


HEADER_ALIASES = {
    "query": ("query", "queries", "top queries", "sorgu", "sorgular", "en çok yapılan sorgular", "en iyi sorgular"),
    "page": ("page", "pages", "top pages", "url", "sayfa", "sayfalar", "en çok ziyaret edilen sayfalar", "en iyi sayfalar"),
    "clicks": ("click", "clicks", "total clicks", "tıklama", "tıklamalar", "tıklama sayısı", "toplam tıklama"),
    "impressions": ("impression", "impressions", "total impressions", "gösterim", "gösterimler", "gösterim sayısı", "toplam gösterim"),
    "position": ("position", "average position", "avg position", "konum", "ortalama konum", "ortalama pozisyon", "pozisyon"),
    "ctr": ("ctr", "to", "click through rate", "tıklama oranı"),
    "date": ("date", "day", "tarih", "gün"),
    "country": ("country", "ülke"),
    "device": ("device", "cihaz"),
    "search_type": ("search type", "arama türü"),
    "search_appearance": ("search appearance", "arama görünümü"),
    "brand_class": ("brand class", "branded classification", "marka sınıfı"),
    "property": ("property", "site url", "mülk"),
}
REQUIRED = ("query", "clicks", "impressions", "position")
SCOPE_FIELDS = ("country", "device", "search_type", "search_appearance", "brand_class", "property")
HEADERS = {
    normalize_header(alias): field
    for field, aliases in HEADER_ALIASES.items()
    for alias in aliases
}

COMPARISON_EN = re.compile(
    r"\b(?:vs|versus|compare|compared|comparing|comparisons?|alternatives?|"
    r"competitors?|instead of|replacements?|better than|difference between|"
    r"switch from|switching from)\b"
)
# Fold Turkish accents only for matching. The original query remains in the report.
COMPARISON_TR = re.compile(
    r"\b(?:vs|versus|karsilastir[^\W\d_]*|alternatif[^\W\d_]*|yerine|"
    r"daha\s+iyi|farki|farklari|arasinda(?:ki)?\s+fark(?:lar)?i?|m[iu]\s+yoksa|"
    r"\w+\s+m[iu][\s,/?]+(?:\w+[\s.-]+){0,7}\w+\s+m[iu])\b"
)
PROMPT_LIKE = re.compile(
    r"(?:\bmy location is\b|^(?:act as|you are|give me a list of|create a table comparing)\s)"
)
UNAVAILABLE = {"", "-", "–", "—", "~", "n/a", "na", "null"}


@dataclass(frozen=True)
class Row:
    query: str
    page: Optional[str]
    day: Optional[date]
    scope: Tuple[str, ...]
    clicks: Optional[int]
    impressions: Optional[int]
    position: Optional[float]
    source_rows: Tuple[int, ...]
    issues: Tuple[str, ...]
    combined_days: Tuple[date, ...] = ()

    @property
    def ctr(self) -> Optional[float]:
        if self.clicks is not None and self.impressions:
            return self.clicks / self.impressions
        return None


def nonnegative_integer(value: str, number_format: str) -> int:
    if re.fullmatch(r"[0-9]+", value):
        return int(value)
    separators = {"en": (",",), "tr": (".",), "auto": (",", ".")}[number_format]
    for separator in (*separators, " "):
        escaped = re.escape(separator)
        if re.fullmatch(r"[0-9]{1,3}(?:" + escaped + r"[0-9]{3})+", value):
            return int(value.replace(separator, ""))
    # Spreadsheets may serialize integer cells with an all-zero decimal part.
    if number_format == "auto" and re.fullmatch(r"[0-9]+[.,]0{1,2}", value):
        return int(re.split(r"[.,]", value)[0])
    decimal = {"en": r"\.", "tr": ",", "auto": ""}[number_format]
    if decimal and re.fullmatch(r"[0-9]+" + decimal + r"0+", value):
        return int(re.split(r"[.,]", value)[0])
    raise ValueError("beklenen biçim negatif olmayan tam sayı")


def parse_position(value: str, number_format: str) -> float:
    decimal = {"en": ".", "tr": ","}.get(number_format)
    if decimal is None:
        decimal = "," if "," in value and "." not in value else "."
    if not re.fullmatch(r"[0-9]+(?:" + re.escape(decimal) + r"[0-9]+)?", value):
        raise ValueError("beklenen biçim ondalık ortalama konum")
    result = float(value.replace(decimal, "."))
    if not math.isfinite(result) or result < 1:
        raise ValueError("Search Console ortalama konumu 1 veya üstü olmalı")
    return result


def read_metric(record, columns, field, number_format, issues):
    value = record[columns[field]].strip().replace("\u00a0", " ").replace("\u202f", " ")
    if value.casefold() in UNAVAILABLE:
        issues.append(f"{field}: boş veya mevcut değil")
        return None
    try:
        if field == "position":
            return parse_position(value, number_format)
        return nonnegative_integer(value, number_format)
    except ValueError as error:
        issues.append(f"{field}: {error}")
        return None


def valid_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.hostname)
            and not (parsed.username or parsed.password)
            and not any(character.isspace() for character in value)
        )
    except ValueError:
        return False


def parse_day(value: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("YYYY-MM-DD biçimi gerekli")
    return date.fromisoformat(value)


def read_export(path: Path, number_format: str):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        first_line = handle.readline()
        delimiters = (",", ";", "\t")
        delimiter = max(
            delimiters,
            key=lambda mark: sum(
                normalize_header(field) in HEADERS
                for field in next(csv.reader([first_line], delimiter=mark), [])
            ),
        )
        handle.seek(0)
        reader = csv.reader(handle, delimiter=delimiter, strict=True)
        header = next(reader, [])
        columns: Dict[str, int] = {}
        unrecognized = []
        for index, name in enumerate(header):
            field = HEADERS.get(normalize_header(name))
            if field is None:
                unrecognized.append(name)
            elif field in columns:
                raise ValueError(f"yinelenen CSV sütunu: {field}")
            else:
                columns[field] = index
        missing = [field for field in REQUIRED if field not in columns]
        if missing:
            raise ValueError("gerekli CSV sütunları eksik: " + ", ".join(missing))

        def cell(record, field):
            return record[columns[field]].strip() if field in columns else ""

        rows = []
        skipped = []
        for record in reader:
            source = reader.line_num
            if not any(item.strip() for item in record):
                continue
            if len(record) != len(header):
                skipped.append({"line": source, "reason": "sütun sayısı başlıkla uyuşmuyor"})
                continue
            query = cell(record, "query")
            if not query:
                skipped.append({"line": source, "reason": "sorgu metni boş"})
                continue
            issues = []
            page = cell(record, "page") or None
            if page and not valid_url(page):
                issues.append("page: geçerli mutlak HTTP(S) adresi bulunamadı")
                page = None
            day = None
            if cell(record, "date"):
                try:
                    day = parse_day(cell(record, "date"))
                except ValueError:
                    issues.append("date: geçerli günlük tarih yok")
            rows.append(
                Row(
                    query=query,
                    page=page,
                    day=day,
                    scope=tuple(cell(record, field) for field in SCOPE_FIELDS),
                    clicks=read_metric(record, columns, "clicks", number_format, issues),
                    impressions=read_metric(record, columns, "impressions", number_format, issues),
                    position=read_metric(record, columns, "position", number_format, issues),
                    source_rows=(source,),
                    issues=tuple(issues),
                )
            )
    return rows, skipped, columns, unrecognized


def combine_days(rows: List[Row], unrecognized: List[str], columns: Dict[str, int]):
    groups = defaultdict(list)
    for row in rows:
        groups[(row.query, row.page, row.scope)].append(row)

    result = []
    duplicate_groups = 0
    for group in groups.values():
        if len(group) == 1:
            result.extend(group)
            continue
        first = group[0]
        daily_rows = all(
            row.day is not None and not row.issues and row.impressions for row in group
        )
        complete_scope = all(
            value for field, value in zip(SCOPE_FIELDS, first.scope) if field in columns
        )
        if (
            unrecognized
            or not daily_rows
            or not complete_scope
            or len({row.day for row in group}) != len(group)
        ):
            duplicate_groups += 1
            result.extend(group)
            continue
        impressions = sum(row.impressions for row in group)
        days = [row.day for row in group]
        result.append(
            replace(
                first,
                day=min(days),
                combined_days=tuple(sorted(days)),
                clicks=sum(row.clicks for row in group),
                impressions=impressions,
                position=sum(row.position * row.impressions for row in group) / impressions,
                source_rows=tuple(line for row in group for line in row.source_rows),
            )
        )
    return result, duplicate_groups


def row_record(row: Row) -> dict:
    folded = fold_text(row.query)
    signals = []
    if COMPARISON_EN.search(folded):
        signals.append("comparison_en")
    if COMPARISON_TR.search(folded):
        signals.append("comparison_tr")
    if PROMPT_LIKE.search(folded):
        signals.append("prompt_like_review")
    return {
        "key": row.source_rows[0],
        "query": row.query,
        "page": row.page,
        "clicks": row.clicks,
        "impressions": row.impressions,
        "ctr": round(row.ctr, 8) if row.ctr is not None else None,
        "position": round(row.position, 6) if row.position is not None else None,
        "scope": {field: value for field, value in zip(SCOPE_FIELDS, row.scope) if value},
        "day": row.day.isoformat() if row.day else None,
        "daily_end": row.combined_days[-1].isoformat() if row.combined_days else None,
        "observed_days": [day.isoformat() for day in row.combined_days],
        "source_rows": row.source_rows,
        "signals": signals,
        "issues": row.issues,
    }


def position_band(position: float) -> int:
    return next((end for end in (3, 7, 12, 20, 30) if position <= end), 999)


def nearest_rank(values: list, fraction: float):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def weak_ctr_reviews(records: list, min_impressions: int):
    cohorts = defaultdict(list)
    for record in records:
        if record["issues"] or record["position"] is None or record["ctr"] is None:
            continue
        if "prompt_like_review" in record["signals"]:
            continue
        key = (
            tuple(record["scope"].items()),
            record["day"],
            tuple(record["observed_days"]),
            bool(record["page"]),
            bool(record["signals"]),
            position_band(record["position"]),
        )
        cohorts[key].append(record)

    reviews = []
    evaluated = 0
    for cohort in cohorts.values():
        by_pair = defaultdict(list)
        for record in cohort:
            query = " ".join(record["query"].casefold().split())
            by_pair[(query, record["page"])].append(record)
        group = [entries[0] for entries in by_pair.values() if len(entries) == 1]
        if len(group) < 5:
            continue
        evaluated += 1
        impressions = nearest_rank([item["impressions"] for item in group], 0.75)
        rates = [item["ctr"] for item in group]
        low = nearest_rank(rates, 0.25)
        midpoint = statistics.median(rates)
        for record in group:
            if (
                record["impressions"] >= max(min_impressions, impressions)
                and record["ctr"] <= low
                and record["ctr"] < midpoint
            ):
                reviews.append(
                    {
                        "key": record["key"],
                        "peer_count": len(group),
                        "peer_impressions_p75": impressions,
                        "peer_ctr_p25": low,
                        "peer_ctr_median": midpoint,
                    }
                )
    return reviews, evaluated


def multiple_page_reviews(records: list) -> list:
    by_query = defaultdict(list)
    for row in records:
        if row["page"] is None:
            continue
        key = (" ".join(row["query"].casefold().split()), tuple(row["scope"].items()))
        by_query[key].append(row)
    return [
        {
            "query": matches[0]["query"],
            "scope": matches[0]["scope"],
            "pages": sorted({row["page"] for row in matches}),
            "keys": [row["key"] for row in matches],
        }
        for matches in by_query.values()
        if len({row["page"] for row in matches}) > 1
    ]


def analyze(path: Path, number_format: str = "auto", min_impressions: int = 0, period=None) -> dict:
    raw, skipped, columns, unrecognized = read_export(path, number_format)
    if period and any(row.day and not period[0] <= row.day <= period[1] for row in raw):
        raise ValueError("CSV'deki günlerden biri --period aralığının dışında")
    rows, duplicate_groups = combine_days(raw, unrecognized, columns)
    rows.sort(key=lambda row: (-(row.impressions or 0), row.source_rows[0]))
    records = [row_record(row) for row in rows]
    eligible = [
        row for row in records if row["impressions"] is not None and row["impressions"] > 0
        and row["impressions"] >= min_impressions
    ]
    weak_ctr, ctr_cohorts = weak_ctr_reviews(records, min_impressions) if not unrecognized else ([], 0)
    report = {
        "period": {"start": period[0].isoformat(), "end": period[1].isoformat()} if period else None,
        "coverage": {
            "csv_rows_read": len(raw),
            "rows_after_safe_aggregation": len(records),
            "rows_with_page": sum(bool(row["page"]) for row in records),
            "rows_with_metric_or_format_issues": sum(bool(row["issues"]) for row in records),
            "candidate_min_impressions": min_impressions,
            "ctr_cohorts_evaluated": ctr_cohorts,
            "unrecognized_columns": unrecognized,
            "skipped_rows": skipped,
        },
        "warnings": [
            "Sıra, dışa aktarılan ortalama konumdur. Canlı sıra veya dizin durumu değildir.",
            "Adaylar sayfa niyeti ve mevcut URL'ler doğrulanınca eyleme dönüştürülür.",
            "Birden fazla URL görünmesi tek başına çakışmayı veya birleştirme ihtiyacını kanıtlamaz.",
            "Sorgu biçimi işaretleri, sorgunun kaynağını kanıtlamaz. İşaretlenen kayıtlar korunur.",
            "Düşük TO, en az 5 benzer kayıttaki gösterim üst dörtte biri ve TO alt dörtte biri ile incelenir.",
        ],
        "rows": records,
        "position_4_to_20": [
            row["key"] for row in eligible if row["position"] is not None and 4 <= row["position"] <= 20
        ],
        "comparison_candidates": [
            row["key"] for row in eligible if any(signal.startswith("comparison_") for signal in row["signals"])
        ],
        "low_ctr_review": weak_ctr,
        "multi_url_review": multiple_page_reviews(records),
        "prompt_like_review": [
            row["key"] for row in records if "prompt_like_review" in row["signals"]
        ],
    }
    if any(not row["page"] for row in records):
        report["warnings"].append(
            "URL'siz kayıtlar sorgu adaylarıdır. Ayrı sorgu ve sayfa tablolarını eşleştirmeyin."
        )
    if duplicate_groups:
        report["warnings"].append(
            f"{duplicate_groups} grup, günlük kapsamı çakışabileceği veya kanıt eksik olduğu için birleştirilmedi."
        )
    if unrecognized:
        report["warnings"].append(
            "Tanınmayan sütunlar farklı veri kapsamlarını gizleyebileceği için TO emsal karşılaştırması yapılmadı."
        )
    if len(raw) >= 1000:
        report["warnings"].append(
            "Arayüz dışa aktarımının 1.000 satırda kesilebildiğini ve gizlilik nedeniyle sorguların atlanabildiğini kontrol edin."
        )
    return report


def parse_period(value: str) -> Tuple[date, date]:
    try:
        first, last = map(parse_day, value.split(".."))
    except ValueError as error:
        raise argparse.ArgumentTypeError("dönem YYYY-MM-DD..YYYY-MM-DD biçiminde olmalı") from error
    if first > last:
        raise argparse.ArgumentTypeError("başlangıç bitişten sonra olamaz")
    return first, last


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Search Console CSV dosyasından sorgu × URL fırsat raporu çıkar.",
        epilog="Asgari sütunlar: query, clicks, impressions, position. page olmadan URL eşleştirilmez. "
        "date, country, device, search_type, search_appearance, brand_class ve property isteğe bağlıdır.",
    )
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--number-format", choices=("auto", "en", "tr"), default="auto")
    parser.add_argument("--min-impressions", type=int, default=0, help="Aday seçimi için isteğe bağlı gösterim alt sınırı")
    parser.add_argument("--period", type=parse_period, help="Dışa aktarım dönemi etiketi, YYYY-MM-DD..YYYY-MM-DD")
    parser.add_argument("--output", type=Path, help="JSON dosyası. Varsayılan olarak standart çıktıya yazar.")
    args = parser.parse_args()
    if args.min_impressions < 0:
        parser.error("--min-impressions negatif olamaz")
    try:
        if args.output and args.output.resolve() == args.csv_file.resolve():
            raise ValueError("çıktı dosyası özgün CSV ile aynı olamaz")
        report = analyze(args.csv_file, args.number_format, args.min_impressions, args.period)
        result = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
    except (csv.Error, OSError, UnicodeError, ValueError) as error:
        print(f"Search Console CSV analizi başarısız: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

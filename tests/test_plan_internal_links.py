import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT / "skills/internal-link-opportunities/scripts/plan_internal_links.py"
GSC = ROOT / "skills/celebix-seo-audit/scripts/analyze_gsc.py"
SITE = "https://example.com"
SOURCE = SITE + "/rehber"
TARGET = SITE + "/zincir"


def page(url, paragraphs=(), **overrides):
    return dict(
        requested_url=url, url=url, status=200, error=None, redirects=[],
        body_truncated=False, googlebot_robots_allowed=True, noindex_observed=False,
        canonicals=[url], titles=["Zincir seçimi"], h1=["Zincir seçimi"],
        internal_links=[], internal_links_truncated=False, link_context=list(paragraphs),
    ) | overrides


def paragraph(text, intro=False, links=()):
    return {"text": text, "intro": intro, "links": list(links)}


def row(query="zincir seçimi", url=TARGET, position=12.5, impressions=18, **extra):
    return dict(query=query, page=url, position=position, impressions=impressions,
                scope={"device": "MOBILE", "country": "TUR"}, issues=[]) | extra


def evidence(paragraphs, rows=None, source_fields=None, target_fields=None):
    crawl = {
        "site": SITE + "/",
        "collected_at_utc": "2026-12-10T07:00:00+00:00",
        "pages": [page(SOURCE, paragraphs, **(source_fields or {})), page(TARGET, **(target_fields or {}))],
    }
    gsc = {
        "period": {"start": "2026-09-10", "end": "2026-12-09"},
        "rows": [row()] if rows is None else rows,
    }
    return crawl, gsc


class InternalLinkPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("plan_internal_links", PLANNER)
        cls.planner = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.planner
        spec.loader.exec_module(cls.planner)

    def plan(self, paragraphs, **kwargs):
        return self.planner.plan(*evidence(paragraphs, **kwargs))["proposals"]

    def test_uses_verified_11_to_15_query_and_preserves_original_sentence(self):
        text = "Zincir seçimi önemlidir. İkinci adımda ZİNCİR SEÇİMİ için boyu ölçün."
        proposals = self.plan([paragraph(text, intro=True)])
        self.assertEqual(len(proposals), 1)
        item = proposals[0]
        self.assertEqual(item["source_url"], SOURCE)
        self.assertEqual(item["sentence"], "İkinci adımda ZİNCİR SEÇİMİ için boyu ölçün.")
        self.assertEqual(item["anchor"], "ZİNCİR SEÇİMİ")
        self.assertEqual(item["target_url"], TARGET)
        self.assertEqual((item["query"], item["position"], item["impressions"]), ("zincir seçimi", 12.5, 18))
        self.assertEqual(item["status"], "planned")
        self.assertTrue(item["reason"])

    def test_skips_intro_partial_word_and_protected_anchor(self):
        linked = "Bu sayfada zincir seçimi rehberini okuyun."
        start = linked.index("zincir seçimi")
        paragraphs = [
            paragraph("Zincir seçimi hakkında giriş cümlesi.", intro=True),
            paragraph("Mağazanın zincir seçimimiz hakkında açıklaması var."),
            paragraph(linked, links=[[start, start + len("zincir seçimi")]]),
        ]
        self.assertEqual(self.plan(paragraphs), [])

    def test_ignores_existing_targets_self_links_and_incomplete_source(self):
        paragraphs = [paragraph("Doğru zincir seçimi için uzunluğu ölçün.")]
        for fields in (
            {"internal_links": [TARGET]},
            {"internal_links_truncated": True},
            {"body_truncated": True},
            {"link_context_truncated": True},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.plan(paragraphs, source_fields=fields), [])
        self.assertEqual(self.plan(paragraphs, rows=[row(url=SOURCE)]), [])

    def test_ignores_unverified_targets_and_query_only_input(self):
        paragraphs = [paragraph("Doğru zincir seçimi için uzunluğu ölçün.")]
        for fields in (
            {"status": 404},
            {"body_truncated": True},
            {"noindex_observed": True},
            {"googlebot_robots_allowed": None},
            {"canonicals": [SITE + "/diger"]},
            {"redirects": [{"url": TARGET, "status": 301}]},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.plan(paragraphs, target_fields=fields), [])
        self.assertEqual(self.plan(paragraphs, rows=[row(url=None)]), [])

    def test_source_without_declared_canonical_can_offer_a_link(self):
        proposals = self.plan([paragraph("Doğru zincir seçimi için uzunluğu ölçün.")],
                              source_fields={"canonicals": []})
        self.assertEqual([item["source_url"] for item in proposals], [SOURCE])
        self.assertEqual(self.plan([paragraph("Doğru zincir seçimi için uzunluğu ölçün.")],
                                   source_fields={"canonicals": [SITE + "/another"]}), [])

    def test_same_anchor_query_pointing_to_multiple_urls_is_ambiguous(self):
        second = SITE + "/diger-zincir"
        crawl, gsc = evidence(
            [paragraph("Doğru zincir seçimi için uzunluğu ölçün.")],
            rows=[row(), row(url=second)],
        )
        crawl["pages"].append(page(second))
        result = self.planner.plan(crawl, gsc)
        self.assertEqual(result["proposals"], [])
        self.assertGreater(result["coverage"]["skipped"].get("ambiguous_anchor_target", 0), 0)

    def test_duplicate_check_ignores_known_tracking_but_preserves_variant_parameters(self):
        paragraphs = [paragraph("Doğru zincir seçimi için uzunluğu ölçün.")]
        self.assertEqual(
            self.plan(paragraphs, source_fields={"internal_links": [TARGET + "?utm_source=nav&gclid=abc"]}),
            [],
        )
        proposals = self.plan(paragraphs, source_fields={"internal_links": [TARGET + "?variant=blue&utm_source=nav"]})
        self.assertEqual([item["target_url"] for item in proposals], [TARGET])

    def test_reports_unrecognized_search_columns_and_partial_scope(self):
        crawl, gsc = evidence([paragraph("Doğru zincir seçimi için uzunluğu ölçün.")])
        gsc["coverage"] = {"unrecognized_columns": ["Region"]}
        limitations = " ".join(self.planner.plan(crawl, gsc)["coverage"]["limitations"])
        self.assertIn("tanınmayan sütunlar", limitations)
        self.assertIn("arama türü", limitations)

    def test_repeated_run_keeps_one_proposal_per_pair(self):
        paragraphs = [
            paragraph("Doğru zincir seçimi için uzunluğu ölçün."),
            paragraph("Ölçü aldıktan sonra zincir seçimi kolaylaşır."),
        ]
        crawl, gsc = evidence(paragraphs)
        first = self.planner.plan(crawl, gsc)
        self.assertEqual(first, self.planner.plan(crawl, gsc))
        self.assertEqual(len(first["proposals"]), 1)

    def test_prefers_primary_position_band_before_applying_source_cap(self):
        alternate = SITE + "/gumus"
        crawl, gsc = evidence([
            paragraph("Gümüş kolye ve zincir seçimi için ölçü alın.")
        ], rows=[row("gümüş kolye", alternate, position=17.0, impressions=90), row()])
        crawl["pages"].append(page(alternate))
        items = self.planner.plan(crawl, gsc, max_links_per_page=1)["proposals"]
        self.assertEqual([item["target_url"] for item in items], [TARGET])

    def test_mixed_search_scopes_require_separate_runs(self):
        crawl, gsc = evidence(
            [paragraph("Doğru zincir seçimi için uzunluğu ölçün.")],
            rows=[row(), row(scope={"device": "DESKTOP", "country": "TUR"})],
        )
        with self.assertRaises(ValueError):
            self.planner.plan(crawl, gsc)

    def test_cli_reuses_real_gsc_analyzer_output(self):
        crawl, _ = evidence([paragraph("Doğru zincir seçimi için uzunluğu ölçün.")])
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            csv = folder / "search.csv"
            csv.write_text(
                "Sorgu,URL,Tıklamalar,Gösterimler,Pozisyon\n"
                f"zincir seçimi,{TARGET},1,18,12.5\n", encoding="utf-8",
            )
            audited = folder / "crawl.json"
            audited.write_text(json.dumps(crawl), encoding="utf-8")
            gsc = folder / "gsc.json"
            output = folder / "plan.json"
            subprocess.run([
                sys.executable, str(GSC), str(csv), "--period", "2026-09-10..2026-12-09",
                "--output", str(gsc),
            ], check=True, capture_output=True, text=True)
            subprocess.run([
                sys.executable, str(PLANNER), str(audited), str(gsc), "--output", str(output),
            ], check=True, capture_output=True, text=True)
            result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(result["period"], {"start": "2026-09-10", "end": "2026-12-09"})
        self.assertEqual(result["proposals"][0]["target_url"], TARGET)


if __name__ == "__main__":
    unittest.main()

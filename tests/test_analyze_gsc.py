"""Regression checks for data provenance and candidate decisions."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/celebix-seo-audit/scripts/analyze_gsc.py"


def run_report(content, *args):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "gsc.csv"
        path.write_text(content, encoding="utf-8-sig")
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path), *args],
            capture_output=True,
            text=True,
            check=False,
        )


class AnalyzeSearchConsoleTest(unittest.TestCase):
    def report(self, content, *args):
        response = run_report(content, *args)
        self.assertEqual(response.returncode, 0, response.stderr)
        return json.loads(response.stdout)

    def test_turkish_daily_rows_combine_with_weighted_position_by_device(self):
        result = self.report(
            "Sorgu;Sayfa;Tıklamalar;Gösterimler;Ortalama Konum;Tarih;Cihaz\n"
            "Alpha mı yoksa Beta;https://example.org/karsilastirma;20;1.000;10,0;2026-12-01;MOBİL\n"
            "Alpha mı yoksa Beta;https://example.org/karsilastirma;5;500;18,4;2026-12-02;MOBİL\n"
            "Alpha mı yoksa Beta;https://example.org/karsilastirma;1;25;5,2;2026-12-02;MASAÜSTÜ\n",
            "--period", "2026-12-01..2026-12-02",
        )
        grouped, single = result["rows"]
        self.assertEqual(grouped["source_rows"], [2, 3])
        self.assertEqual(grouped["observed_days"], ["2026-12-01", "2026-12-02"])
        self.assertEqual(grouped["impressions"], 1500)
        self.assertEqual(grouped["position"], 12.8)
        self.assertAlmostEqual(grouped["ctr"], 25 / 1500, places=7)
        self.assertEqual(single["scope"], {"device": "MASAÜSTÜ"})
        self.assertEqual(result["comparison_candidates"], [2, 4])
        self.assertEqual(result["position_4_to_20"], [2, 4])

    def test_query_only_review_is_local_to_cohort_and_keeps_prompt_like_rows(self):
        result = self.report(
            "Top queries,Clicks,Impressions,Position,CTR\n"
            "Alpha vs Beta,25,250,5.1,10%\n"
            "Beta vs Gamma,20,230,5.1,8.69%\n"
            "Gamma alternatives,4,40,5.1,10%\n"
            "Delta alternatives,2,400,5.1,0.5%\n"
            "Epsilon vs Gamma,10,200,5.1,5%\n"
            "Zeta vs Gamma my location is Türkiye,0,900,5.1,0%\n"
            "Unknown alternatives,2,,9.2,\n"
        )
        records = {row["key"]: row for row in result["rows"]}
        self.assertTrue(all(item["page"] is None for item in records.values()))
        self.assertEqual([entry["key"] for entry in result["low_ctr_review"]], [5])
        self.assertEqual(result["low_ctr_review"][0]["peer_ctr_p25"], 0.05)
        self.assertEqual(result["prompt_like_review"], [7])
        self.assertIn(7, result["comparison_candidates"])
        self.assertNotIn(8, result["comparison_candidates"])
        self.assertIsNone(records[8]["ctr"])
        self.assertEqual(result["multi_url_review"], [])

    def test_turkish_comparison_recognizes_question_pairs_and_difference_phrases(self):
        candidates = (
            "14 ayar mı 22 ayar mı",
            "zincirli mi zincirsiz mi",
            "kolye ucu ile kolye arasındaki fark",
            "14 AYAR MI / 22 AYAR MI",
            "beyaz altın mı gümüş mü",
            "14 ayar mı yoksa 22 ayar mı",
            "zincirsiz kolye alternatifleri",
        )
        single_questions = (
            "altın kolye pahalı mı",
            "zincirsiz kolye var mı",
            "kolye için fark eder mi",
            "kolye için mi mi",
        )
        result = self.report(
            "Sorgu,Tıklamalar,Gösterimler,Pozisyon\n"
            + "".join(f"{query},1,15,8.9\n" for query in (*candidates, *single_questions))
        )
        matched = tuple(
            row["query"] for row in result["rows"] if "comparison_tr" in row["signals"]
        )
        self.assertEqual(matched, candidates)
        self.assertEqual(result["comparison_candidates"], list(range(2, 2 + len(candidates))))

    def test_duplicate_daily_slices_preserve_metrics_and_flag_multiple_urls(self):
        result = self.report(
            "Query,Page,Clicks,Impressions,Position,Date,Country\n"
            "X alternatifi,https://example.org/a,3,90,9,2026-12-06,TUR\n"
            "X alternatifi,https://example.org/a,3,90,9,2026-12-06,TUR\n"
            "X alternatifi,https://example.org/b,1,40,11,2026-12-07,TUR\n"
            "X alternatifi,https://example.org/other,1,35,11,2026-12-07,USA\n"
        )
        self.assertEqual(result["coverage"]["rows_after_safe_aggregation"], 4)
        self.assertTrue(any("birleştirilmedi" in warning for warning in result["warnings"]))
        self.assertEqual(len(result["multi_url_review"]), 1)
        self.assertEqual(result["multi_url_review"][0]["pages"], ["https://example.org/a", "https://example.org/b"])

    def test_invalid_required_header_and_conflicting_period_are_errors(self):
        missing_header = run_report("Page,Clicks,Impressions,Position\nhttps://example.org,3,90,9\n")
        self.assertEqual(missing_header.returncode, 1)
        self.assertIn("query", missing_header.stderr)
        period = run_report(
            "Query,Clicks,Impressions,Position,Date\nX alternatifi,3,90,9,2026-12-06\n",
            "--period", "2026-12-01..2026-12-05",
        )
        self.assertEqual(period.returncode, 1)
        self.assertIn("--period aralığının dışında", period.stderr)


if __name__ == "__main__":
    unittest.main()

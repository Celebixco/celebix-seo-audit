import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "skills/seo-content-brief/scripts/verify_brief.py"
)
SPEC = importlib.util.spec_from_file_location("verify_brief", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)


def valid_brief():
    return {
        "status": "ready_for_review",
        "target": {
            "site": "https://example.com",
            "brand": "Example",
            "keyword": "zincirli mi zincirsiz mi",
            "market": "Türkiye",
            "audience": "İlk kez kolye ucu alan müşteriler",
            "goal": "Ürün kapsamını anlamayı kolaylaştırmak",
        },
        "research": {
            "date": "2026-12-09",
            "device": "mobile",
            "source": "Canlı arama",
            "results": [{
                "url": "https://competitor.example.com/kolye-ucu",
                "title": "Kolye uçları",
                "intent": "Ürün karşılaştırma",
                "format": "Kategori",
                "content_gap": "Zincir dahil bilgisi görünmüyor",
                "visual_gap": "Paket içeriği fotoğrafı bulunamadı",
            }],
            "limitations": [],
        },
        "decision": {
            "action": "update",
            "url": "https://www.example.com/kolye-ucu",
            "reason": "Mevcut kategori sorgunun ürün niyetini karşılıyor",
            "angle": "Paket içeriği üzerinden seçim",
            "angle_approval": "pending",
        },
        "sources": [{
            "id": "catalog",
            "kind": "first_party",
            "reference": "Onaylı mağaza kataloğu, sürüm 12",
            "date": "2026-12-09",
            "observation": "Bazı modeller zincirsiz sunuluyor",
        }],
        "questions": [{
            "id": "q1",
            "question": "Zincir dahil bilgisi nereden doğrulanabilir?",
            "reason": "Arama sonuçlarında paket bilgisi eksik",
            "answer": "Katalogdaki paket içeriği alanından",
            "source_ids": ["catalog"],
        }],
        "headline": "Kolye ucuyla birlikte zincir geliyor mu?",
        "sections": [{
            "heading": "Paket içeriğini kontrol edin",
            "purpose": "Dahil olan parçaları açıklamak",
            "claims": [{"text": "Bazı modeller zincirsiz sunuluyor", "source_ids": ["catalog"]}],
        }],
        "internal_links": [{
            "url": "https://example.com/zincirler",
            "anchor": "Zincir seçenekleri",
            "reason": "Zincirsiz ürün alan müşterilere destek",
        }],
        "visuals": [{
            "section": "Paket içeriğini kontrol edin",
            "format": "Ürün fotoğrafı",
            "purpose": "Paketteki parçaları göstermek",
            "source_ids": ["catalog"],
            "alt_text": "Ayrı sunulan kolye ucu ve zincir",
            "check": "Mobil görüntüde her iki parça seçilebilmeli",
        }],
    }


class BriefValidatorCliTests(unittest.TestCase):
    def run_cli(self, contents):
        with tempfile.TemporaryDirectory() as directory:
            brief = Path(directory) / "brief.json"
            brief.write_text(contents, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(SCRIPT), str(brief)],
                capture_output=True,
                text=True,
                check=False,
            )

    def test_cli_reports_malformed_json(self):
        result = self.run_cli("{")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Cannot read brief", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_rejects_non_object_records(self):
        result = self.run_cli(json.dumps([]))
        self.assertEqual(result.returncode, 1)
        self.assertIn("object required", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_accepts_brief_for_editor_review(self):
        result = self.run_cli(json.dumps(valid_brief()))
        self.assertEqual(result.returncode, 0, result.stderr)


class BriefValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SPEC.loader.exec_module(VALIDATOR)

    def test_accepts_update_and_new_with_evidence(self):
        brief = valid_brief()
        for action in ("update", "new"):
            with self.subTest(action=action):
                brief["decision"]["action"] = action
                self.assertEqual(VALIDATOR.validate_brief(brief), [])

    def test_accepts_pending_answers_and_claims_when_not_ready(self):
        brief = valid_brief()
        brief["status"] = "needs_input"
        brief["questions"][0].update(answer=None, source_ids=[])
        brief["sections"][0]["claims"][0]["source_ids"] = []
        self.assertEqual(VALIDATOR.validate_brief(brief), [])

    def test_accepts_hold_without_page_when_live_results_are_unavailable(self):
        brief = valid_brief()
        brief.update(status="needs_input", headline=None, sections=[], visuals=[])
        brief["visual_note"] = "Sayfa kararı bekleniyor"
        brief["decision"].update(action="hold", url=None, angle=None)
        brief["questions"][0].update(answer=None, source_ids=[])
        brief["research"].update(results=[], limitations=["Canlı arama erişimi yok"])
        self.assertEqual(VALIDATOR.validate_brief(brief), [])
        brief["research"]["limitations"] = []
        self.assertTrue(any("research.limitations" in error for error in VALIDATOR.validate_brief(brief)))

    def test_requires_an_explicit_review_status(self):
        brief = valid_brief()
        brief.pop("status")
        self.assertTrue(any(error.startswith("status:") for error in VALIDATOR.validate_brief(brief)))

    def test_ready_requires_answered_expert_questions(self):
        brief = valid_brief()
        brief["questions"][0].update(answer=None, source_ids=[])
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("questions[0].answer" in error for error in errors))
        brief["questions"] = []
        self.assertTrue(any("questions:" in error for error in VALIDATOR.validate_brief(brief)))

    def test_ready_requires_primary_or_first_party_evidence(self):
        brief = valid_brief()
        brief["sources"][0]["kind"] = "secondary"
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("questions[0].source_ids" in error for error in errors))
        self.assertTrue(any("sections[0].claims[0].source_ids" in error for error in errors))

    def test_ready_requires_evidence_backed_claims_somewhere_in_the_outline(self):
        brief = valid_brief()
        brief["sections"].append({
            "heading": "Nasıl devam edilir",
            "purpose": "Bir sonraki adımı göster",
            "claims": [],
        })
        self.assertEqual(VALIDATOR.validate_brief(brief), [])
        brief["sections"][0]["claims"] = []
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("sections" in error and "claim" in error for error in errors))
        brief["status"] = "needs_input"
        self.assertEqual(VALIDATOR.validate_brief(brief), [])

    def test_ready_visuals_require_evidence_but_pending_visuals_can_await_it(self):
        brief = valid_brief()
        brief["visuals"][0]["source_ids"] = []
        self.assertTrue(any("visuals[0].source_ids" in error for error in VALIDATOR.validate_brief(brief)))
        brief["status"] = "needs_input"
        self.assertEqual(VALIDATOR.validate_brief(brief), [])

    def test_hold_requires_pending_angle_and_explanation_even_with_visuals(self):
        brief = valid_brief()
        brief.update(status="needs_input", headline=None)
        brief["decision"].update(action="hold", url=None, angle=None, angle_approval="approved")
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("decision.angle_approval" in error for error in errors))
        self.assertTrue(any("visual_note" in error for error in errors))
        brief["decision"]["angle_approval"] = "pending"
        brief["visual_note"] = "Görsel fikri araştırma tamamlandığında değerlendirilecek."
        self.assertEqual(VALIDATOR.validate_brief(brief), [])

    def test_rejects_unknown_source_ids_even_when_pending(self):
        brief = valid_brief()
        brief["status"] = "needs_input"
        brief["visuals"][0]["source_ids"] = ["unlisted"]
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("visuals[0].source_ids" in error and "unlisted" in error for error in errors))

    def test_requires_a_visual_plan_or_a_reason(self):
        brief = valid_brief()
        brief["visuals"][0]["section"] = "Bilinmeyen bölüm"
        brief["visuals"][0]["check"] = ""
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("visuals[0].section" in error for error in errors))
        self.assertTrue(any("visuals[0].check" in error for error in errors))
        brief["visuals"] = []
        self.assertTrue(any("visual_note" in error for error in VALIDATOR.validate_brief(brief)))
        brief["visual_note"] = "Ürün bilgisi erişilebilir bir paragrafta yeterli"
        self.assertEqual(VALIDATOR.validate_brief(brief), [])

    def test_rejects_cross_site_targets_and_internal_links(self):
        brief = valid_brief()
        brief["decision"]["url"] = "https://wrong.example.org/kolye"
        brief["internal_links"][0]["url"] = "https://wrong.example.org/zincir"
        errors = VALIDATOR.validate_brief(brief)
        self.assertTrue(any("decision.url" in error for error in errors))
        self.assertTrue(any("internal_links[0].url" in error for error in errors))

    def test_checks_url_shape_and_actual_calendar_dates(self):
        brief = valid_brief()
        brief["target"]["site"] = "https://."
        brief["research"]["date"] = "2026-02-30"
        brief["sources"][0]["date"] = "20261209"
        errors = VALIDATOR.validate_brief(brief)
        for field in ("target.site", "research.date", "sources[0].date"):
            self.assertTrue(any(error.startswith(f"{field}:") for error in errors))

    def test_visual_note_can_be_null_when_a_plan_exists(self):
        brief = valid_brief()
        brief["visual_note"] = None
        self.assertEqual(VALIDATOR.validate_brief(brief), [])
        brief["visual_note"] = []
        self.assertTrue(any("visual_note" in error for error in VALIDATOR.validate_brief(brief)))

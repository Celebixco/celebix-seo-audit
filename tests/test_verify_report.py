import importlib.util
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "skills/celebix-seo-audit/scripts/verify_report.py"
)
SPEC = importlib.util.spec_from_file_location("verify_report", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def report_with_unverified_checks():
    return {
        "target": {
            "website": "https://example.com",
            "brand": "Example Brand",
            "business": "Example Business",
        },
        "mode": "audit",
        "checks": [
            {
                "id": check,
                "status": "unverified",
                "summary": "No observation yet",
                "reason": "The required source is not connected",
            }
            for check in VALIDATOR.REQUIRED_CHECKS
        ],
        "changes": [],
    }


class ReportCoverageTests(unittest.TestCase):
    def test_all_checks_can_report_a_specific_access_limit(self):
        self.assertEqual(VALIDATOR.validate_report(report_with_unverified_checks()), [])

    def test_missing_comparison_check_cannot_pass(self):
        report = report_with_unverified_checks()
        report["checks"] = [
            check for check in report["checks"] if check["id"] != "comparison_intent"
        ]
        self.assertIn(
            "checks: missing comparison_intent", VALIDATOR.validate_report(report)
        )

    def test_claimed_finding_requires_evidence_fix_and_verification(self):
        report = report_with_unverified_checks()
        report["checks"][1]["status"] = "finding"
        errors = VALIDATOR.validate_report(report)
        for field in ("evidence", "fix", "verify"):
            self.assertTrue(
                any(error.startswith(f"check technical_crawl.{field}:") for error in errors)
            )

    def test_applied_change_requires_apply_mode_and_evidence(self):
        report = report_with_unverified_checks()
        change = {
            "target": "https://example.com/about",
            "before": "About",
            "after": "About Example Business",
            "verification": "Read the live title",
            "status": "verified",
        }
        report["changes"] = [change]
        self.assertTrue(
            any("audit mode" in error for error in VALIDATOR.validate_report(report))
        )
        report["mode"] = "apply"
        self.assertTrue(
            any("changes[0].evidence" in error for error in VALIDATOR.validate_report(report))
        )
        change["evidence"] = ["The live URL returned the new title"]
        self.assertEqual(VALIDATOR.validate_report(report), [])


if __name__ == "__main__":
    unittest.main()

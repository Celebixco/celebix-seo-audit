import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/backlink-review/scripts"
PROPERTY = "https://store.example/"
SOURCE = "https://publisher.example/posts/promo?ref=partner"


def make_approval(root, review, baseline=None):
    approval = root / "approval.json"
    approval.write_text(json.dumps({
        "property": PROPERTY,
        "review_sha256": hashlib.sha256(review.read_bytes()).hexdigest(),
        "baseline_sha256": hashlib.sha256(baseline).hexdigest() if baseline is not None else "none",
        "approved_by": "Test reviewer",
        "gate": {
            "status": "manual_action",
            "scale_evidence": "Fictitious campaign inventory",
            "evidence": "Fictitious incoming links notice for the exact property",
        },
        "entries": [{
            "source_url": SOURCE,
            "reason": "Campaign evidence for the example link",
            "removal_status": "not_removed",
            "removal_evidence": "Example request and response recorded",
        }],
    }), encoding="utf-8")
    return approval


class BacklinkFlowTest(unittest.TestCase):
    def test_imported_but_unchecked_source_cannot_prepare_a_disavow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export = root / "latest.csv"
            export.write_text(f"Linking page,Last crawled\n{SOURCE},2026-12-09\n", encoding="utf-8")
            review = root / "review.json"
            subprocess.run([
                sys.executable, str(SCRIPTS / "review_backlinks.py"),
                "--property", PROPERTY, "--gsc", str(export), "--output", str(review),
            ], check=True, capture_output=True, text=True)

            imported = json.loads(review.read_text(encoding="utf-8"))
            self.assertEqual(imported["sources"][0]["source_url"], SOURCE)
            self.assertEqual(imported["sources"][0]["verification"]["status"], "unchecked")
            approval = make_approval(root, review)
            output = root / "disavow.txt"
            result = subprocess.run([
                sys.executable, str(SCRIPTS / "prepare_disavow.py"), str(review), str(approval),
                "--confirm-no-existing-list", "--output", str(output),
            ], capture_output=True, text=True)

            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())
            self.assertNotIn("Traceback", result.stderr)

    def test_observed_href_can_be_added_without_changing_baseline_bytes(self):
        spec = importlib.util.spec_from_file_location("backlink_flow_review", SCRIPTS / "review_backlinks.py")
        inventory = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inventory)
        pages = {
            "https://publisher.example/robots.txt": (b"User-agent: *\nAllow: /", "text/plain"),
            SOURCE: (b'<head><base href="https://store.example/"></head><a href="/collection#detail">Offer</a>',
                     "text/html"),
        }

        def fetch(url, *_):
            body, content_type = pages[url]
            return inventory.audit_site.Response(url, 200, {"content-type": content_type}, body)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export = root / "sample.csv"
            export.write_text(f"Linking page\n{SOURCE}\n", encoding="utf-8")
            with patch.object(inventory.audit_site, "fetch_once", side_effect=fetch):
                evidence = inventory.review(PROPERTY, [export], check_limit=1)
            self.assertEqual(evidence["sources"][0]["verification"]["status"], "observed")
            review = root / "review.json"
            review.write_text(json.dumps(evidence), encoding="utf-8")
            baseline = b"# Stored list\r\ndomain:historic.example\r\n"
            old_file = root / "old.txt"
            old_file.write_bytes(baseline)
            approval = make_approval(root, review, baseline)
            cmd = [sys.executable, str(SCRIPTS / "prepare_disavow.py"), str(review), str(approval),
                   "--baseline", str(old_file)]
            preview = subprocess.run(cmd, check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(preview.stdout)["added"], [SOURCE])
            output = root / "disavow.txt"
            subprocess.run(cmd + ["--output", str(output)], check=True, capture_output=True, text=True)
            self.assertEqual(output.read_bytes(), baseline + SOURCE.encode("ascii") + b"\r\n")
            self.assertEqual(old_file.read_bytes(), baseline)


if __name__ == "__main__":
    unittest.main()

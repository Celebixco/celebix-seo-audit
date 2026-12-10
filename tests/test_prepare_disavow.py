import codecs
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/backlink-review/scripts/prepare_disavow.py"
SPEC = importlib.util.spec_from_file_location("prepare_disavow", SCRIPT)
DISAVOW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DISAVOW)

PROPERTY = "https://store.example.com/shop/"
SOURCE = "https://unrelated.example.net/index?src=directory"


def encoded(record):
    return json.dumps(record).encode("utf-8")


def candidates(source=SOURCE, target=PROPERTY + "rings"):
    return {
        "schema_version": 1,
        "property": PROPERTY,
        "protected_hosts": ["old.example.org"],
        "sources": [{
            "source_url": source,
            "verification": {
                "status": "observed", "http_status": 200, "final_url": source,
                "checked_at": "2026-12-10T10:00:00+00:00",
                "links": [{"target_url": target, "href": target, "anchor": "ring", "rel": []}],
            },
        }],
    }


def approved(review, baseline, source=SOURCE):
    return {
        "property": PROPERTY, "review_sha256": DISAVOW.sha256(review),
        "baseline_sha256": "none" if baseline is None else DISAVOW.sha256(baseline),
        "approved_by": "Test property owner",
        "gate": {
            "status": "manual_action", "scale_evidence": "Documented paid placement campaign",
            "evidence": "Incoming-link manual action in the selected property",
        },
        "entries": [{
            "source_url": source, "reason": "Paid links confirmed in campaign record",
            "removal_status": "not_removed", "removal_evidence": "Removal request remained unresolved",
        }],
    }


class DisavowPreparationTests(unittest.TestCase):
    def prepare(self, review=None, baseline=None, source=SOURCE, modify_approval=None):
        review_data = encoded(review if review is not None else candidates(source))
        approval = approved(review_data, baseline, source)
        if modify_approval:
            modify_approval(approval)
        return DISAVOW.prepare(review_data, encoded(approval), baseline)

    def test_preview_preserves_original_bytes_and_adds_exact_source_url(self):
        baseline = codecs.BOM_UTF8 + b"# old list\r\n\r\ndomain:bad.example.org\r\nhttps://other.example.org/item?x=7"
        result, summary = self.prepare(baseline=baseline)
        self.assertEqual(result, baseline + b"\r\n" + SOURCE.encode() + b"\r\n")
        self.assertEqual(summary["status"], "preview")
        self.assertEqual(summary["added"], [SOURCE])
        self.assertEqual(summary["output_sha256"], DISAVOW.sha256(result))

    def test_existing_domain_and_exact_url_are_preserved_without_duplicate(self):
        for baseline in (b"domain:example.net\n", SOURCE.encode()):
            with self.subTest(baseline=baseline):
                payload, summary = self.prepare(baseline=baseline)
                self.assertEqual(payload, baseline)
                self.assertEqual(summary["status"], "no_change")
                self.assertEqual(summary["already_covered"], [SOURCE])

    def test_duplicate_approved_url_is_added_only_once(self):
        def duplicate(approval):
            approval["entries"] *= 2

        _, summary = self.prepare(modify_approval=duplicate)
        self.assertEqual(summary["added"], [SOURCE])

    def test_refuses_changed_property_review_or_baseline(self):
        cases = (
            ({"property": "http://store.example.com/shop/"}, "mülkleri farklı"),
            ({"review_sha256": "changed"}, "İnceleme kaydı onaylanan"),
            ({"baseline_sha256": "changed"}, "Mevcut liste onaylanan"),
        )
        for fields, expected in cases:
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, expected):
                self.prepare(modify_approval=lambda approval: approval.update(fields))

    def test_requires_gate_scale_and_removal_outcome(self):
        for field in ("scale_evidence", "evidence"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                self.prepare(modify_approval=lambda approval: approval["gate"].pop(field))
        with self.assertRaisesRegex(ValueError, "manuel işlem"):
            self.prepare(modify_approval=lambda approval: approval["gate"].update(status="watch"))
        with self.assertRaisesRegex(ValueError, "Kaldırma sonucu"):
            self.prepare(modify_approval=lambda approval: approval["entries"][0].update(removal_status="removed"))

    def test_refuses_unverified_redirected_and_qualified_links(self):
        for field, value in (
            ("status", "unverified"),
            ("final_url", "https://unrelated.example.net/elsewhere"),
        ):
            with self.subTest(field=field):
                review = candidates()
                review["sources"][0]["verification"][field] = value
                with self.assertRaisesRegex(ValueError, "Doğrudan gözlemlenmiş"):
                    self.prepare(review)
        review = candidates()
        links = review["sources"][0]["verification"]["links"]
        links[0]["rel"] = ["nofollow sponsored"]
        with self.assertRaisesRegex(ValueError, "nitelendirilmemiş"):
            self.prepare(review)
        links.append(dict(links[0], rel=[]))
        self.assertEqual(self.prepare(review)[1]["added"], [SOURCE])

    def test_observed_label_requires_http_200_evidence(self):
        for status in (None, 301, 403, "200", 200.0):
            with self.subTest(status=status):
                review = candidates()
                review["sources"][0]["verification"]["http_status"] = status
                with self.assertRaisesRegex(ValueError, "HTTP 200 kanıtı"):
                    self.prepare(review)

    def test_refuses_target_outside_exact_property_scope(self):
        for target in (
            "http://store.example.com/shop/rings",
            "https://www.store.example.com/shop/rings",
            "https://store.example.com/other/rings",
            "https://store.example.com/shop/%2e%2e/outside",
            "https://store.example.com/shop/rings%2F..%2f..%2foutside",
        ):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Seçili mülke"):
                self.prepare(candidates(target=target))

    def test_target_must_match_href_with_optional_base_and_fragment_handling(self):
        review = candidates()
        link = review["sources"][0]["verification"]["links"][0]
        link["href"] = "https://somewhere.example.com/paid"
        with self.assertRaisesRegex(ValueError, "Seçili mülke"):
            self.prepare(review)
        link.update(href="rings#carat", base_url=PROPERTY)
        self.assertEqual(self.prepare(review)[1]["added"], [SOURCE])
        link.pop("base_url")
        with self.assertRaisesRegex(ValueError, "Seçili mülke"):
            self.prepare(review)

    def test_refuses_protected_domains_and_new_domain_rules(self):
        for source in (
            "https://sub.old.example.org/",
            "http://www.store.example.com/old",
            "domain:unrelated.example.net",
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.prepare(source=source)

    def test_refuses_empty_approval_and_bad_baseline_encoding(self):
        with self.assertRaisesRegex(ValueError, "kaynak URL listesi boş"):
            self.prepare(modify_approval=lambda approval: approval["entries"].clear())
        with self.assertRaises(ValueError):
            self.prepare(baseline=b"# invalid utf8 \xff")

    def test_checks_total_size_and_counts_blank_lines_and_comments(self):
        with patch.object(DISAVOW, "MAX_BYTES", 20), self.assertRaisesRegex(ValueError, "boyut sınırı"):
            self.prepare()
        with patch.object(DISAVOW, "MAX_LINES", 2), self.assertRaisesRegex(ValueError, "satır sınırı"):
            self.prepare(baseline=b"# old\n\n")

    def test_cli_preview_exclusive_write_and_failure_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            review, approval, output = (folder / filename for filename in ("review.json", "approval.json", "disavow.txt"))
            review.write_bytes(encoded(candidates()))
            approval.write_bytes(encoded(approved(review.read_bytes(), None)))
            command = [sys.executable, str(SCRIPT), str(review), str(approval), "--confirm-no-existing-list"]
            preview = subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(preview.stdout)["status"], "preview")
            self.assertFalse(output.exists())
            result = subprocess.run(command + ["--output", str(output)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(result.stdout)["status"], "prepared")
            self.assertEqual(output.read_bytes(), SOURCE.encode() + b"\n")
            repeated = subprocess.run(command + ["--output", str(output)], capture_output=True, text=True)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertEqual(output.read_bytes(), SOURCE.encode() + b"\n")
            tampered = folder / "tampered.txt"
            review.write_bytes(review.read_bytes() + b" ")
            mismatch = subprocess.run(command + ["--output", str(tampered)], capture_output=True, text=True)
            self.assertNotEqual(mismatch.returncode, 0)
            self.assertFalse(tampered.exists())


if __name__ == "__main__":
    unittest.main()

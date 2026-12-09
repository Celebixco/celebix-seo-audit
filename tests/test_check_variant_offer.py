import importlib.util
import unittest
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "skills/celebix-seo-audit/scripts/check_variant_offer.py"
)
SPEC = importlib.util.spec_from_file_location("check_variant_offer", SCRIPT)
VARIANTS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VARIANTS)


def offer_evidence():
    offer = {"sku": "RING-52", "price": "1299.90", "currency": "TRY", "availability": "in_stock"}
    return {
        "catalog": {"sku": "RING-52", "single_sku": False},
        "offer": offer,
        "destination": dict(offer, cart_sku="RING-52"),
        "clean": dict(offer, sku="RING-50", cart_sku="RING-50"),
        "merchant": {"status": "not_used"},
    }


class VariantOfferTests(unittest.TestCase):
    def assert_decision(self, evidence, status, decision):
        result = VARIANTS.evaluate(evidence)
        self.assertEqual((result["status"], result["decision"]), (status, decision))
        return result

    def test_verified_distinct_sku_keeps_parameterized_offer(self):
        self.assert_decision(offer_evidence(), "pass", "keep_offer_url")

    def test_identical_static_offers_do_not_substitute_for_selected_sku(self):
        evidence = offer_evidence()
        evidence["clean"] = evidence["offer"].copy()
        evidence["destination"].pop("sku")
        evidence["catalog"] = None
        result = self.assert_decision(evidence, "unverified", "verify_evidence")
        self.assertEqual(result["missing"], ["catalog.sku", "destination.sku"])

    def test_wrong_destination_sku_is_a_finding_even_with_identical_terms(self):
        evidence = offer_evidence()
        evidence["destination"] = evidence["clean"].copy()
        result = self.assert_decision(evidence, "finding", "investigate_mismatch")
        self.assertIn("catalog.sku != destination.sku", result["mismatches"])

    def test_cart_sku_mismatch_overrules_matching_landing_and_offer(self):
        evidence = offer_evidence()
        evidence["destination"]["cart_sku"] = "RING-50"
        result = self.assert_decision(evidence, "finding", "investigate_mismatch")
        self.assertIn("destination.cart_sku != destination.sku", result["mismatches"])

    def test_catalog_proof_and_both_cart_observations_are_needed_for_clean_pilot(self):
        evidence = offer_evidence()
        evidence["clean"] = evidence["destination"].copy()
        self.assert_decision(evidence, "pass", "keep_offer_url")
        evidence["catalog"]["single_sku"] = True
        evidence["clean"].pop("cart_sku")
        result = self.assert_decision(evidence, "unverified", "verify_evidence")
        self.assertIn("clean.cart_sku", result["missing"])
        evidence["clean"]["cart_sku"] = "RING-52"
        evidence["clean"]["price"] = 1299.9
        self.assert_decision(evidence, "pass", "pilot_clean_url")

    def test_out_of_stock_offer_requires_observed_cart_block(self):
        evidence = offer_evidence()
        evidence["offer"]["availability"] = "out_of_stock"
        evidence["destination"]["availability"] = "out_of_stock"
        self.assert_decision(evidence, "finding", "investigate_mismatch")
        evidence["destination"].pop("cart_sku")
        self.assert_decision(evidence, "unverified", "verify_evidence")
        evidence["destination"]["cart_blocked"] = True
        self.assert_decision(evidence, "pass", "keep_offer_url")

    def test_merchant_landing_must_agree_with_feed_and_offer(self):
        evidence = offer_evidence()
        evidence["merchant"] = {"status": "unverified"}
        result = self.assert_decision(evidence, "unverified", "verify_evidence")
        self.assertIn("merchant.status", result["missing"])
        evidence["merchant"] = {
            "status": "verified",
            "feed": evidence["offer"].copy(),
            "landing": evidence["offer"].copy(),
        }
        self.assert_decision(evidence, "pass", "keep_offer_url")
        evidence["merchant"]["landing"].update(price="1399.90", currency="USD", availability="preorder")
        result = self.assert_decision(evidence, "finding", "investigate_mismatch")
        for name in ("price", "currency", "availability"):
            self.assertIn(f"merchant.feed.{name} != merchant.landing.{name}", result["mismatches"])


if __name__ == "__main__":
    unittest.main()

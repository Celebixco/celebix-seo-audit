#!/usr/bin/env python3
"""Compare collected catalog, storefront, and offer evidence for one variant URL."""

import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path


OFFER_FIELDS = ("sku", "price", "currency", "availability")
AVAILABILITY = {"in_stock", "out_of_stock", "preorder", "backorder"}


def field(record, name):
    value = record.get(name)
    if name == "price":
        try:
            price = Decimal(str(value))
        except InvalidOperation:
            return None
        return price if price.is_finite() and price >= 0 else None
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if name == "currency":
        return value.upper() if len(value) == 3 and value.isascii() and value.isalpha() else None
    if name == "availability":
        return value if value in AVAILABILITY else None
    return value


def evaluate(evidence):
    if not isinstance(evidence, dict):
        raise ValueError("Expected a JSON object.")
    missing = []
    mismatches = []

    def section(parent, key):
        value = parent.get(key)
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError(f"{key}: expected an object.")
        return value

    def collect(name, record, fields):
        values = {key: field(record, key) for key in fields}
        missing.extend(f"{name}.{key}" for key, value in values.items() if value is None)
        return values

    def compare(left_name, left, right_name, right, fields=OFFER_FIELDS):
        for key in fields:
            if left[key] is not None and right[key] is not None and left[key] != right[key]:
                mismatches.append(f"{left_name}.{key} != {right_name}.{key}")

    def check_cart(name, record, storefront):
        availability = storefront["availability"]
        if availability is None:
            return
        cart_sku = field(record, "cart_sku")
        if availability == "out_of_stock":
            if cart_sku:
                mismatches.append(f"{name}.cart_sku present for an out-of-stock offer")
            elif record.get("cart_blocked") is not True:
                missing.append(f"{name}.cart_blocked")
        elif record.get("cart_blocked") is True:
            mismatches.append(f"{name}.cart blocked for an orderable offer")
        elif cart_sku is None:
            missing.append(f"{name}.cart_sku")
        elif storefront["sku"] is not None and cart_sku != storefront["sku"]:
            mismatches.append(f"{name}.cart_sku != {name}.sku")

    catalog_record = section(evidence, "catalog")
    catalog = collect("catalog", catalog_record, ("sku",))
    offer = collect("offer", section(evidence, "offer"), OFFER_FIELDS)
    destination_record = section(evidence, "destination")
    destination = collect("destination", destination_record, OFFER_FIELDS)
    clean_record = section(evidence, "clean")
    clean = collect("clean", clean_record, OFFER_FIELDS)
    compare("catalog", catalog, "destination", destination, ("sku",))
    compare("offer", offer, "destination", destination)
    check_cart("destination", destination_record, destination)

    merchant = section(evidence, "merchant")
    if merchant.get("status") == "verified":
        feed = collect("merchant.feed", section(merchant, "feed"), OFFER_FIELDS)
        landing = collect("merchant.landing", section(merchant, "landing"), OFFER_FIELDS)
        compare("merchant.feed", feed, "merchant.landing", landing)
        compare("merchant.feed", feed, "destination", destination)
    elif merchant.get("status") != "not_used":
        missing.append("merchant.status")

    single_sku = catalog_record.get("single_sku") is True
    if single_sku and clean["sku"] is not None and destination["sku"] is not None:
        if clean["sku"] != destination["sku"]:
            mismatches.append("clean.sku and destination.sku disagree with a single-SKU catalog record")

    pilot = single_sku and clean == destination
    if pilot:
        check_cart("clean", clean_record, clean)

    if mismatches:
        status, decision = "finding", "investigate_mismatch"
    elif missing:
        status, decision = "unverified", "verify_evidence"
    elif pilot:
        status, decision = "pass", "pilot_clean_url"
    else:
        status, decision = "pass", "keep_offer_url"
    return {"status": status, "decision": decision, "mismatches": mismatches, "missing": missing}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="JSON with observed variant evidence")
    args = parser.parse_args()
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
        print(json.dumps(evaluate(evidence), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(2, f"Cannot read variant evidence: {error}\n")


if __name__ == "__main__":
    main()

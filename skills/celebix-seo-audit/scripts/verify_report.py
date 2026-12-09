#!/usr/bin/env python3
"""Validate the coverage and evidence fields of an Ax1 SEO report."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


REQUIRED_CHECKS = (
    "identity_and_access",
    "technical_crawl",
    "search_intent",
    "local_visibility",
    "local_profile_and_reputation",
    "local_site_and_conversion",
    "search_console_4_20",
    "comparison_intent",
    "programmatic_seo",
    "change_verification",
    "measurement",
)
CHECK_STATUSES = {"pass", "finding", "unverified", "not_applicable"}
CHANGE_STATUSES = {"planned", "verified", "unverified"}


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def require_text(record, fields, label, errors):
    for field in fields:
        if not filled(record.get(field)):
            errors.append(f"{label}.{field}: non-empty text required")


def require_evidence(record, label, errors):
    evidence = record.get("evidence")
    if not isinstance(evidence, list) or not evidence or not all(map(filled, evidence)):
        errors.append(f"{label}.evidence: one or more non-empty observations required")


def validate_target(target, errors):
    if not isinstance(target, dict):
        errors.append("target: object required")
        return
    require_text(target, ("website", "brand", "business"), "target", errors)
    website = target.get("website")
    if not filled(website):
        return
    try:
        url = urlsplit(website)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
            raise ValueError
    except ValueError:
        errors.append("target.website: absolute HTTP(S) URL without credentials required")


def validate_checks(checks, errors):
    if not isinstance(checks, list):
        errors.append("checks: array required")
        return
    seen = set()
    for index, check in enumerate(checks):
        label = f"checks[{index}]"
        if not isinstance(check, dict):
            errors.append(f"{label}: object required")
            continue
        check_id = check.get("id")
        if not isinstance(check_id, str) or check_id not in REQUIRED_CHECKS:
            errors.append(f"{label}.id: unknown check")
            continue
        if check_id in seen:
            errors.append(f"{label}.id: duplicate check {check_id}")
        seen.add(check_id)
        label = f"check {check_id}"
        require_text(check, ("summary",), label, errors)
        status = check.get("status")
        if not isinstance(status, str) or status not in CHECK_STATUSES:
            errors.append(f"{label}.status: unsupported status")
            continue
        if status != "unverified":
            require_evidence(check, label, errors)
        if status in {"unverified", "not_applicable"}:
            require_text(check, ("reason",), label, errors)
        if status == "finding":
            require_text(check, ("fix", "verify"), label, errors)
    missing = [check_id for check_id in REQUIRED_CHECKS if check_id not in seen]
    if missing:
        errors.append(f"checks: missing {', '.join(missing)}")


def validate_changes(changes, mode, errors):
    if not isinstance(changes, list):
        errors.append("changes: array required")
        return
    for index, change in enumerate(changes):
        label = f"changes[{index}]"
        if not isinstance(change, dict):
            errors.append(f"{label}: object required")
            continue
        require_text(change, ("target", "before", "after", "verification"), label, errors)
        status = change.get("status")
        if not isinstance(status, str) or status not in CHANGE_STATUSES:
            errors.append(f"{label}.status: unsupported status")
        elif mode == "audit" and status != "planned":
            errors.append(f"{label}.status: audit mode only allows planned changes")
        elif status == "verified":
            require_evidence(change, label, errors)
        elif status == "unverified":
            require_text(change, ("reason",), label, errors)


def validate_report(report):
    if not isinstance(report, dict):
        return ["report: object required"]
    errors = []
    validate_target(report.get("target"), errors)
    mode = report.get("mode")
    if mode not in ("audit", "apply"):
        errors.append("mode: audit or apply required")
    validate_checks(report.get("checks"), errors)
    validate_changes(report.get("changes"), mode, errors)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Path to the audit report JSON")
    arguments = parser.parse_args()
    try:
        report = json.loads(arguments.report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        parser.exit(2, f"Cannot read report: {error}\n")
    errors = validate_report(report)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Report structure verified. All {len(REQUIRED_CHECKS)} required checks are present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

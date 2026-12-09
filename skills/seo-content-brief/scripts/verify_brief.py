#!/usr/bin/env python3
"""Validate an Ax1 content brief and its evidence references offline."""

import argparse
from datetime import date
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit


SOURCE_KINDS = ("primary", "first_party", "secondary")


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def require_text(record, fields, label, errors):
    for field in fields:
        if not filled(record.get(field)):
            errors.append(f"{label}.{field}: non-empty text required")


def require_date(record, label, errors):
    value = record.get("date")
    try:
        valid = date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        valid = False
    if not valid:
        errors.append(f"{label}.date: ISO date (YYYY-MM-DD) required")


def objects(value, label, errors):
    if not isinstance(value, list):
        errors.append(f"{label}: array required")
        return
    for index, entry in enumerate(value):
        item_label = f"{label}[{index}]"
        if isinstance(entry, dict):
            yield entry, item_label
        else:
            errors.append(f"{item_label}: object required")


def url_host(value, label, errors):
    if filled(value) and not any(char.isspace() or char == "\\" for char in value):
        try:
            url = urlsplit(value)
            host = (url.hostname or "").rstrip(".").removeprefix("www.")
            if url.scheme in ("http", "https") and host and url.username is None:
                # Accessing port also rejects malformed and out-of-range values.
                url.port
                return host
        except ValueError:
            pass
    errors.append(f"{label}: absolute HTTP(S) URL without credentials required")
    return None


def require_site_url(value, label, site_host, errors):
    host = url_host(value, label, errors)
    if host and site_host and host != site_host:
        errors.append(f"{label}: URL must belong to the target site")


def validate_target(target, errors):
    if not isinstance(target, dict):
        errors.append("target: object required")
        return None
    require_text(target, ("brand", "keyword", "market", "audience", "goal"), "target", errors)
    return url_host(target.get("site"), "target.site", errors)


def validate_research(research, ready, errors):
    if not isinstance(research, dict):
        errors.append("research: object required")
        return
    require_text(research, ("device", "source"), "research", errors)
    require_date(research, "research", errors)
    results = research.get("results")
    if ready and not results:
        errors.append("research.results: at least one live result required for review")
    limitations = research.get("limitations")
    if not isinstance(limitations, list) or not all(map(filled, limitations)):
        errors.append("research.limitations: array of non-empty text required")
    elif not results and not limitations:
        errors.append("research.limitations: explain why no live results are available")
    for result, label in objects(results, "research.results", errors):
        url_host(result.get("url"), f"{label}.url", errors)
        require_text(result, ("title", "intent", "format", "content_gap", "visual_gap"), label, errors)


def validate_decision(decision, ready, site_host, errors):
    if not isinstance(decision, dict):
        errors.append("decision: object required")
        return None
    require_text(decision, ("reason",), "decision", errors)
    approval = decision.get("angle_approval")
    if approval not in ("pending", "approved"):
        errors.append("decision.angle_approval: pending or approved required")
    action = decision.get("action")
    if action == "hold":
        if ready:
            errors.append("decision.action: a held decision cannot be ready for review")
        if approval != "pending":
            errors.append("decision.angle_approval: pending required for a held decision")
        for field in ("url", "angle"):
            if field not in decision or decision[field] is not None:
                errors.append(f"decision.{field}: null required for a held decision")
    elif action in ("update", "new"):
        require_site_url(decision.get("url"), "decision.url", site_host, errors)
        require_text(decision, ("angle",), "decision", errors)
    else:
        errors.append("decision.action: update, new, or hold required")
    return action


def collect_sources(value, errors):
    sources = {}
    for source, label in objects(value, "sources", errors):
        require_text(source, ("id", "reference", "observation"), label, errors)
        require_date(source, label, errors)
        kind = source.get("kind")
        if kind not in SOURCE_KINDS:
            errors.append(f"{label}.kind: primary, first_party, or secondary required")
        source_id = source.get("id")
        if filled(source_id):
            if source_id in sources:
                errors.append(f"{label}.id: duplicate source {source_id}")
            sources[source_id] = kind
    return sources


def validate_refs(record, label, sources, errors, needs_primary=False):
    refs = record.get("source_ids")
    if not isinstance(refs, list) or not all(map(filled, refs)):
        errors.append(f"{label}.source_ids: array of source IDs required")
        return
    for source_id in refs:
        if source_id not in sources:
            errors.append(f"{label}.source_ids: unknown source {source_id}")
    if needs_primary and not any(sources.get(source_id) in ("primary", "first_party") for source_id in refs):
        errors.append(f"{label}.source_ids: primary or first_party evidence required for review")


def validate_questions(questions, ready, sources, errors):
    if not questions:
        errors.append("questions: at least one expert question required")
    seen = set()
    for question, label in objects(questions, "questions", errors):
        require_text(question, ("id", "question", "reason"), label, errors)
        question_id = question.get("id")
        if filled(question_id):
            if question_id in seen:
                errors.append(f"{label}.id: duplicate question {question_id}")
            seen.add(question_id)
        if ready and not filled(question.get("answer")):
            errors.append(f"{label}.answer: non-empty answer required for review")
        elif "answer" not in question or (question["answer"] is not None and not filled(question["answer"])):
            errors.append(f"{label}.answer: non-empty text or null required")
        validate_refs(question, label, sources, errors, needs_primary=ready)


def validate_sections(sections, ready, sources, errors):
    if ready and not sections:
        errors.append("sections: at least one planned section required for review")
    headings = set()
    has_claim = False
    for section, label in objects(sections, "sections", errors):
        require_text(section, ("heading", "purpose"), label, errors)
        heading = section.get("heading")
        if filled(heading):
            if heading in headings:
                errors.append(f"{label}.heading: duplicate section heading {heading}")
            headings.add(heading)
        for claim, claim_label in objects(section.get("claims"), f"{label}.claims", errors):
            has_claim = True
            require_text(claim, ("text",), claim_label, errors)
            validate_refs(claim, claim_label, sources, errors, needs_primary=ready)
    if ready and not has_claim:
        errors.append("sections: at least one source-backed claim required for review")
    return headings


def validate_visuals(brief, headings, sources, ready, hold, errors):
    visuals = brief.get("visuals")
    note = brief.get("visual_note")
    if hold and not filled(note):
        errors.append("visual_note: explain the visual plan status for a held decision")
    elif not visuals and not filled(note):
        errors.append("visual_note: explain why there are no planned visuals")
    elif note is not None and not filled(note):
        errors.append("visual_note: non-empty text or null required")
    for visual, label in objects(visuals, "visuals", errors):
        require_text(visual, ("format", "purpose", "alt_text", "check"), label, errors)
        section = visual.get("section")
        if not filled(section) or section not in headings:
            errors.append(f"{label}.section: matching section heading required")
        validate_refs(visual, label, sources, errors, needs_primary=ready)


def validate_brief(brief):
    if not isinstance(brief, dict):
        return ["brief: object required"]
    errors = []
    status = brief.get("status")
    if status not in ("needs_input", "ready_for_review"):
        errors.append("status: needs_input or ready_for_review required")
    ready = status == "ready_for_review"
    site_host = validate_target(brief.get("target"), errors)
    validate_research(brief.get("research"), ready, errors)
    action = validate_decision(brief.get("decision"), ready, site_host, errors)
    if action == "hold":
        if "headline" not in brief or brief["headline"] is not None:
            errors.append("headline: null required for a held decision")
    elif not filled(brief.get("headline")):
        errors.append("headline: non-empty H1 required")
    sources = collect_sources(brief.get("sources"), errors)
    validate_questions(brief.get("questions"), ready, sources, errors)
    headings = validate_sections(brief.get("sections"), ready, sources, errors)
    for link, label in objects(brief.get("internal_links"), "internal_links", errors):
        require_site_url(link.get("url"), f"{label}.url", site_host, errors)
        require_text(link, ("anchor", "reason"), label, errors)
    validate_visuals(brief, headings, sources, ready, action == "hold", errors)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path, help="Path to the content brief JSON")
    args = parser.parse_args()
    try:
        brief = json.loads(args.brief.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        parser.exit(2, f"Cannot read brief: {error}\n")
    errors = validate_brief(brief)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Brief structure verified ({brief['status']}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

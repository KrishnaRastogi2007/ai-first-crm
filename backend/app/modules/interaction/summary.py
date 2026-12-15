"""Shared facts for chat, manual and queued interaction summaries."""
import json

DETAIL_FIELDS = ("topics", "outcomes", "sentiment", "attendees", "materials", "samples")


def summary_source(record):
    # Only include reviewed fields. Exclude raw transcripts and earlier AI output.
    details = record.get("details") or {}
    return {
        "subject": record["subject"],
        "interaction_type": record.get("interaction_type"),
        "interaction_date": record.get("interaction_date"),
        "notes": record.get("notes"),
        "discussed_products": record.get("discussed_products") or [],
        "details": {key: details[key] for key in DETAIL_FIELDS if details.get(key)},
    }


def summary_text(record):
    facts = summary_source(record)
    facts.pop("subject")  # Passed separately to the provider.
    if not ((facts["notes"] or "").strip() or facts["details"] or facts["discussed_products"]):
        return ""
    return json.dumps(facts, ensure_ascii=False, default=str)

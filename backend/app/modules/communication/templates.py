"""CRM templates for manually initiated WhatsApp conversations."""
import re
from hashlib import sha256
import json

from fastapi import HTTPException

from app.modules.hcp.schemas import normalize_hcp_phone

TEMPLATE_FIELDS = {
    "hcp_name": "Doctor name",
    "rep_name": "Sender name",
    "hcp_organization": "Doctor organization",
    "hcp_specializations": "Doctor specializations",
    "assigned_rep_name": "Assigned representative",
    "product_name": "Selected brochure product",
    "brochure_url": "Selected brochure link",
    "discussed_products": "Last interaction approved products",
    "last_interaction_date": "Last interaction date (UTC)",
    "next_followup_date": "Next pending follow-up date (UTC)",
}
TOKEN = re.compile(r"{{\s*(" + "|".join(TEMPLATE_FIELDS) + r")\s*}}")


def validate_body(body: str):
    remainder = TOKEN.sub("", body)
    if "{" in remainder or "}" in remainder or chr(0) in body:
        raise ValueError("Use only supported template placeholders: " + ", ".join(TEMPLATE_FIELDS))
    return body


def used_fields(body: str) -> set[str]:
    return set(TOKEN.findall(body))


def normalize_phone(value: str | None) -> str:
    try:
        return normalize_hcp_phone(value or "")
    except ValueError:
        raise HTTPException(422, "Update the HCP phone with a valid number") from None


def render(row):
    phone = normalize_phone(row["phone"])
    missing = [field for field in sorted(used_fields(row["body"])) if not row.get(field)]
    if missing:
        labels = ", ".join(TEMPLATE_FIELDS[field] for field in missing)
        raise HTTPException(422, f"Template needs missing information: {labels}. Choose a brochure, update the record or select another template.")
    message = TOKEN.sub(lambda token: row[token.group(1)], row["body"])
    fingerprint = sha256(json.dumps([row["hcp_id"], row["id"], row["version"], phone, message, row["assigned_to"]],
                                     ensure_ascii=False).encode()).hexdigest()
    return phone, message, fingerprint

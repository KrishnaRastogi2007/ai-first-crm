"""CRM templates for manually initiated WhatsApp conversations."""
import re
from hashlib import sha256
import json

from fastapi import HTTPException

from app.modules.hcp.schemas import normalize_hcp_phone

TOKEN = re.compile(r"{{\s*(hcp_name|rep_name)\s*}}")


def validate_body(body: str):
    remainder = TOKEN.sub("", body)
    if "{" in remainder or "}" in remainder or chr(0) in body:
        raise ValueError("Use only {{hcp_name}} and {{rep_name}} placeholders")
    return body


def normalize_phone(value: str | None) -> str:
    try:
        return normalize_hcp_phone(value or "")
    except ValueError:
        raise HTTPException(422, "Update the HCP phone with a valid number") from None


def render(row):
    phone = normalize_phone(row["phone"])
    message = TOKEN.sub(lambda token: row[token.group(1)], row["body"])
    fingerprint = sha256(json.dumps([row["hcp_id"], row["id"], row["version"], phone, message, row["assigned_to"]],
                                     ensure_ascii=False).encode()).hexdigest()
    return phone, message, fingerprint

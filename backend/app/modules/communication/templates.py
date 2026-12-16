"""CRM templates for manually initiated WhatsApp conversations."""
import re
from hashlib import sha256
import json

from fastapi import HTTPException

TOKEN = re.compile(r"{{\s*(hcp_name|rep_name)\s*}}")


def validate_body(body: str):
    remainder = TOKEN.sub("", body)
    if "{" in remainder or "}" in remainder or chr(0) in body:
        raise ValueError("Use only {{hcp_name}} and {{rep_name}} placeholders")
    return body


def render(row):
    phone = re.sub(r"[ ()-]", "", row["phone"] or "")
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone):
        raise HTTPException(422, "Update the HCP phone with its international country code")
    message = TOKEN.sub(lambda token: row[token.group(1)], row["body"])
    fingerprint = sha256(json.dumps([row["hcp_id"], row["id"], row["version"], phone, message, row["assigned_to"]],
                                     ensure_ascii=False).encode()).hexdigest()
    return phone, message, fingerprint

"""Tool for updating an existing CRM interaction."""

from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.modules.interaction.schemas import ProductIDs
from app.tools.crm_request import crm_request




@tool
async def edit_interaction(
    config: RunnableConfig,
    interaction_id: int,
    interaction_type: str | None = None,
    subject: str | None = None,
    notes: str | None = None,
    interaction_date: str | None = None,
    clear_notes: bool = False,
    product_ids: ProductIDs | None = None,
    sentiment: Literal["positive", "neutral", "negative"] | None = None,
) -> dict[str, Any]:
    """Update an existing interaction.

    Use when the user asks to edit a previously recorded meeting,
    call, email, or other interaction. Only change fields supplied
    by the user; preserve all other existing fields. Set clear_notes
    only when the user explicitly asks to remove the existing notes.
    """

    if interaction_id < 1:
        return {
            "success": False,
            "error": "Interaction ID must be a positive integer.",
        }

    access_token = config.get("configurable", {}).get("__crm_access_token")

    if not access_token:
        return {
            "success": False,
            "error": "Authentication context is missing. Please log in first.",
        }

    if clear_notes and notes is not None:
        return {"success": False, "error": "Choose either new notes or clear_notes."}
    changes = {"interaction_type": interaction_type, "subject": subject,
               "notes": notes, "interaction_date": interaction_date, "sentiment": sentiment}
    payload = {key: value for key, value in changes.items() if value is not None}
    if product_ids is not None:
        payload["product_ids"] = product_ids
    if clear_notes:
        payload["notes"] = None
    if not payload:
        return {"success": False, "error": "Provide at least one field to edit."}

    existing = await crm_request(config, "GET", f"interactions/{interaction_id}")
    if "error" in existing:
        return {"success": False, **existing}
    if not isinstance(existing.get("updated_at"), str):
        return {"success": False, "error": "The interaction response is missing its version."}
    payload["expected_updated_at"] = existing["updated_at"]
    updated = await crm_request(config, "PATCH", f"interactions/{interaction_id}", json=payload)
    if "error" in updated:
        return {"success": False, **updated}
    return {"success": True, "data": updated}

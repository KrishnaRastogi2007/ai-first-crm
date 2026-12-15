from datetime import datetime
from typing import Any

from app.modules.interaction.schemas import InteractionDetails, ProductIDs
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.tools.crm_request import crm_request


@tool
async def log_interaction(
    config: RunnableConfig,
    hcp_id: int,
    interaction_type: str,
    subject: str,
    notes: str | None = None,
    interaction_date: datetime | None = None,
    details: InteractionDetails | None = None,
    product_ids: ProductIDs | None = None,
) -> dict[str, Any]:
    """Create an interaction record for a healthcare professional.

    Use when the user asks to log a meeting, call, email, or other
    interaction with an HCP.
    """
    access_token = config.get("configurable", {}).get("__crm_access_token")

    if not access_token:
        return {
            "success": False,
            "error": "Authentication context is missing. Please log in first.",
        }

    payload: dict[str, Any] = {
        "hcp_id": hcp_id,
        "interaction_type": interaction_type,
        "subject": subject,
        "notes": notes,
    }

    if interaction_date is not None:
        payload["interaction_date"] = interaction_date.isoformat()

    if product_ids is not None:
        payload["product_ids"] = product_ids

    if details is not None:
        payload["details"] = details.model_dump(mode="json")
    result = await crm_request(config, "POST", "interactions", json=payload)
    if "error" in result:
        return {"success": False, **result}
    return {"success": True, "data": result}

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.tools.crm_request import crm_request, tool_result


@tool
async def follow_up(config: RunnableConfig, interaction_id: int, due_date: str, notes: str = "") -> dict:
    """Schedule a follow-up for the current user. Supply an ISO datetime with timezone."""
    user = await crm_request(config, "GET", "users/me")
    if "error" in user:
        return tool_result(user)
    if not isinstance(user.get("id"), int):
        return tool_result({"error": "Unexpected CRM user response"})
    result = await crm_request(config, "POST", "followups", json={
        "assigned_to": user["id"], "interaction_id": interaction_id, "due_date": due_date, "notes": notes,
    })
    return tool_result(result)

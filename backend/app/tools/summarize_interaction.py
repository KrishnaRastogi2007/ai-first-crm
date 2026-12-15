from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.tools.crm_request import crm_request, tool_result


@tool
async def summarize_interaction(config: RunnableConfig, interaction_id: int) -> dict:
    """Fetch the source notes and subject for the assistant to summarize."""
    record = await crm_request(config, "GET", f"interactions/{interaction_id}")
    if "error" in record:
        return tool_result(record)
    if not all(field in record for field in ("subject", "notes", "interaction_date")):
        return tool_result({"error": "Unexpected CRM interaction response"})
    source = {field: record.get(field) for field in (
        "subject", "notes", "interaction_date", "details", "meeting_summary", "discussed_products",
    )}
    return tool_result(source)

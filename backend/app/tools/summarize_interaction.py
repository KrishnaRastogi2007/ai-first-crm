from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.tools.crm_request import crm_request


@tool
async def summarize_interaction(config: RunnableConfig, interaction_id: int) -> dict:
    """Fetch the source notes and subject for the assistant to summarize."""
    record = await crm_request(config, "GET", f"interactions/{interaction_id}")
    if "error" in record:
        return record
    return {field: record[field] for field in ("subject", "notes", "interaction_date")}

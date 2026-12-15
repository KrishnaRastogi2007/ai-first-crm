from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.tools.crm_request import crm_request, tool_result


@tool
async def interaction_history(
    config: RunnableConfig, hcp_id: int, page: int = 1, limit: int = 20,
) -> dict:
    """Retrieve a page of accessible interactions with a specific HCP."""
    result = await crm_request(
        config, "GET", "interactions", params={"hcp_id": hcp_id, "page": page, "limit": limit},
    )
    return tool_result(result)

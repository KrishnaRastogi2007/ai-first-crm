from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.tools.crm_request import crm_request


@tool
async def search_interaction(
    config: RunnableConfig, subject: str, page: int = 1, limit: int = 20,
) -> dict:
    """Find accessible interactions by subject."""
    return await crm_request(
        config, "GET", "interactions", params={"subject": subject, "page": page, "limit": limit},
    )

"""Read approved catalog products using the signed-in user's CRM access."""
from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import Field

from app.tools.crm_request import crm_request, tool_result


@tool
async def search_products(
    config: RunnableConfig,
    name: Annotated[str, Field(max_length=150)] = "",
    page: Annotated[int, Field(ge=1, le=100000)] = 1,
) -> dict:
    """Find approved product IDs and catalog details by name, or list approved products."""
    result = await crm_request(config, "GET", "products", params={
        "q": name, "status": "approved", "page": page,
    })
    return tool_result(result)

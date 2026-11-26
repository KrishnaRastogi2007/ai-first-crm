"""LangGraph nodes for the HCP agent."""

import logging
from typing import Any

from langchain_core.messages import SystemMessage
from langchain_core.runnables import RunnableConfig
from app.agents.hcp_agent.state import HCPAgentState

from app.agents.hcp_agent.prompts import HCP_SYSTEM_PROMPT
from app.agents.hcp_agent.tool_registry import get_hcp_tools
from app.integrations.llm import groq_client

logger = logging.getLogger(__name__)


async def call_model(
    state: HCPAgentState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Call Groq with the conversation and registered HCP tools."""

    tools = get_hcp_tools()
    model = groq_client.get_chat_model().bind_tools(tools)

    messages = [
        SystemMessage(content=HCP_SYSTEM_PROMPT),
        *state["messages"],
    ]

    response = await model.ainvoke(
        messages,
        config=config,
    )

    # Log token usage for this individual model call.
    usage = getattr(response, "usage_metadata", None)

    if usage:
        logger.info(
            "LLM token usage | input=%s output=%s total=%s",
            usage.get("input_tokens"),
            usage.get("output_tokens"),
            usage.get("total_tokens"),
        )
    else:
        logger.info("LLM token usage metadata unavailable")

    return {"messages": [response]}

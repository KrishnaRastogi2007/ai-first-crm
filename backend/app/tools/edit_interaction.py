"""
User:

"Change the sentiment from neutral to positive."

Agent:

edit_interaction

Existing interaction find karega aur update karega.

"""

"""Tool for updating an existing CRM interaction."""

import logging
from typing import Any

import httpx
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.core.config import settings
from app.core.security import ai_write_signature
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


@tool
async def edit_interaction(
    config: RunnableConfig,
    interaction_id: int,
    interaction_type: str | None = None,
    subject: str | None = None,
    notes: str | None = None,
    interaction_date: str | None = None,
    clear_notes: bool = False,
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

    access_token = config.get("configurable", {}).get("access_token")

    if not access_token:
        return {
            "success": False,
            "error": "Authentication context is missing. Please log in first.",
        }

    if clear_notes and notes is not None:
        return {"success": False, "error": "Choose either new notes or clear_notes."}
    changes = {"interaction_type": interaction_type, "subject": subject,
               "notes": notes, "interaction_date": interaction_date}
    payload = {key: value for key, value in changes.items() if value is not None}
    if clear_notes:
        payload["notes"] = None
    if not payload:
        return {"success": False, "error": "Provide at least one field to edit."}

    base_url = str(settings.API_BASE_URL).rstrip("/")
    url = f"{base_url}/api/v1/interactions/{interaction_id}"
    headers = {"Authorization": f"Bearer {access_token}",
               "X-CRM-Tool": ai_write_signature(access_token, "PATCH", urlsplit(url).path)}

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=3.0),
            follow_redirects=False,
        ) as client:
            # Fetch the existing record so unchanged fields are preserved.
            response = await client.get(url, headers=headers)

            if response.status_code in (401, 403):
                return {
                    "success": False,
                    "error": "You are not authorized to access this interaction.",
                }

            if response.status_code == 404:
                return {
                    "success": False,
                    "error": "Interaction not found.",
                }

            if response.status_code == 429:
                return {
                    "success": False,
                    "error": "Too many requests. Please try again later.",
                }

            if response.status_code >= 500:
                return {
                    "success": False,
                    "error": "The CRM API is temporarily unavailable.",
                }

            if not response.is_success:
                return {
                    "success": False,
                    "error": f"Could not retrieve interaction (HTTP {response.status_code}).",
                }

            try:
                existing = response.json()
            except ValueError:
                return {
                    "success": False,
                    "error": "The CRM API returned an invalid response.",
                }

            payload["expected_updated_at"] = existing["updated_at"]
            response = await client.patch(
                url,
                json=payload,
                headers=headers,
            )

        if response.status_code in (401, 403):
            return {
                "success": False,
                "error": "You are not authorized to update this interaction.",
            }

        if response.status_code == 404:
            return {
                "success": False,
                "error": "Interaction not found.",
            }

        if response.status_code == 422:
            return {
                "success": False,
                "error": "The updated interaction data was rejected by the API.",
            }

        if response.status_code == 409:
            return {"success": False, "error": "Interaction changed. Read the latest version before editing."}

        if response.status_code == 429:
            return {
                "success": False,
                "error": "Too many requests. Please try again later.",
            }

        if response.status_code >= 500:
            return {
                "success": False,
                "error": "The CRM API is temporarily unavailable.",
            }

        if not response.is_success:
            return {
                "success": False,
                "error": f"Interaction update failed (HTTP {response.status_code}).",
            }

        try:
            updated = response.json()
        except ValueError:
            return {
                "success": False,
                "error": "The CRM API returned an invalid response.",
            }

        return {"success": True, "data": updated}

    except httpx.TimeoutException:
        return {
            "success": False,
            "error": "The interaction request timed out.",
        }
    except httpx.RequestError:
        logger.warning("CRM interaction update request failed")
        return {
            "success": False,
            "error": "Could not connect to the CRM API.",
        }
    except (KeyError, TypeError):
        return {
            "success": False,
            "error": "The existing interaction response has an unexpected format.",
        }

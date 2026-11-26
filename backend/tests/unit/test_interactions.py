from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.modules.interaction.service import InteractionService


@pytest.mark.asyncio
async def test_reassigned_interaction_cannot_receive_stale_audio_upload():
    interactions = AsyncMock()
    interactions.get_by_id.side_effect = [
        SimpleNamespace(hcp_id=10), SimpleNamespace(hcp_id=20)
    ]
    service = InteractionService(interactions, AsyncMock())
    with pytest.raises(HTTPException) as error:
        await service.save_audio(1, 5, b"recording", "audio/wav")
    assert error.value.status_code == 409

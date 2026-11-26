from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.modules.followup.service import FollowUpService
from app.modules.followup.schemas import FollowUpPatch


@pytest.mark.asyncio
async def test_rep_cannot_relink_assigned_followup():
    repository = AsyncMock()
    repository.get_by_id.return_value = SimpleNamespace(interaction_id=7, assigned_to=2)
    service = FollowUpService(repository, AsyncMock(), AsyncMock())
    with pytest.raises(HTTPException) as error:
        await service.update_followup(1, FollowUpPatch(interaction_id=8), 2)
    assert error.value.status_code == 403
    repository.update.assert_not_awaited()

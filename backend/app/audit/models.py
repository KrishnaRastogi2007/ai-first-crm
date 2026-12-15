from datetime import datetime
from pydantic import BaseModel


class AuditEvent(BaseModel):
    id: int
    actor_name: str | None = None
    actor_role: str | None = None
    actor_id: int | None
    resource: str
    record_id: int
    action: str
    created_at: datetime
    changes: dict | None
    source: str | None

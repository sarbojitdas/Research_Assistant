from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ResearchSourceResponse(BaseModel):
    id: UUID
    task_id: UUID
    execution_id: UUID
    title: str | None
    url: str
    source_type: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ResearchReportResponse(BaseModel):
    id: UUID
    execution_id: UUID
    summary: str | None
    content: str
    format: str
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)
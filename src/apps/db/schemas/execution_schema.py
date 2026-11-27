from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, computed_field


class ResearchExecutionResponse(BaseModel):
    id: UUID
    task_id: UUID
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    generated_plan: dict | None
    provider_name: str | None
    model_name: str | None
    planner_duration_ms: int | None

    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def execution_id(self) -> UUID:
        return self.id


class ResearchExecutionListResponse(BaseModel):
    items: list[ResearchExecutionResponse]
    total: int

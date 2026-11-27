from datetime import datetime
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


ResearchDepth = Literal["quick", "standard", "deep"]

OutputFormat = Literal[
    "summary",
    "detailed_report",
    "academic_report",
]


class ResearchTaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    research_query: str = Field(min_length=10)
    research_depth: ResearchDepth = "standard"
    output_format: OutputFormat = "detailed_report"

    model_config = ConfigDict(extra="forbid")


class ResearchTaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    research_query: str | None = Field(default=None, min_length=10)
    research_depth: ResearchDepth | None = None
    output_format: OutputFormat | None = None

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def reject_explicit_nulls(self):
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ResearchTaskResponse(BaseModel):
    id: UUID
    title: str
    research_query: str
    research_depth: str
    output_format: str
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ResearchTaskListResponse(BaseModel):
    items: list[ResearchTaskResponse]
    page: int
    page_size: int
    total: int
"""Validated structured output for the autonomous research planner."""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ResearchQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question_id: str = Field(
        min_length=1,
        max_length=32,
        description="Stable identifier such as q1, used by related_questions.",
    )
    question: str = Field(
        min_length=8,
        max_length=500,
        description="A focused question the research process should answer.",
    )
    objective: str = Field(
        min_length=5,
        max_length=500,
        description="The specific information to establish when answering the question.",
    )
    priority: int = Field(
        default=3,
        ge=1,
        le=5,
        description="Relative priority from 1 (highest) to 5 (lowest).",
    )


class ResearchSubtopic(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=160, description="Subtopic title.")
    description: str = Field(
        min_length=5,
        max_length=600,
        description="The scope of this subtopic within the overall research.",
    )
    related_questions: list[str] = Field(
        min_length=1,
        max_length=12,
        description="Question identifiers from research_questions.",
    )


class ResearchPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    topic: str = Field(min_length=2, max_length=300, description="Research topic.")
    objective: str = Field(
        min_length=5,
        max_length=1000,
        description="What the overall research should establish.",
    )
    research_questions: list[ResearchQuestion] = Field(
        min_length=2,
        max_length=12,
        description="Distinct, answerable questions that structure the research.",
    )
    subtopics: list[ResearchSubtopic] = Field(
        min_length=1,
        max_length=10,
        description="Manageable topic areas that group the research questions.",
    )
    search_queries: list[str] = Field(
        min_length=2,
        max_length=12,
        description="Concise queries suitable for later search tools.",
    )
    research_methodology: str = Field(
        min_length=20,
        max_length=3000,
        description="A proposed research process, not a claim about findings.",
    )
    expected_outcomes: list[str] = Field(
        min_length=1,
        max_length=8,
        description="Deliverables or understanding the research should produce.",
    )

    @field_validator("search_queries", "expected_outcomes")
    @classmethod
    def validate_nonempty_items(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("list entries must not be empty")
        return cleaned

    @model_validator(mode="after")
    def validate_question_references_and_duplicates(self) -> Self:
        ids = [question.question_id.casefold() for question in self.research_questions]
        if len(ids) != len(set(ids)):
            raise ValueError("research question identifiers must be unique")

        questions = [" ".join(q.question.casefold().split()) for q in self.research_questions]
        if len(questions) != len(set(questions)):
            raise ValueError("research questions must be distinct")

        known_ids = set(ids)
        for subtopic in self.subtopics:
            references = [identifier.casefold() for identifier in subtopic.related_questions]
            if not set(references).issubset(known_ids):
                raise ValueError("subtopics may reference only known question identifiers")
        return self

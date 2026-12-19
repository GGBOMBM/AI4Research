from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class RunRequest(BaseModel):
    run_id: str | None = None
    task_id: str
    user_id: int = Field(gt=0)
    question: str = Field(min_length=3, max_length=2000)
    keywords: list[str] = Field(default_factory=list)
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("run_id", "task_id")
    @classmethod
    def validate_identifier(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not SAFE_ID_RE.match(value):
            raise ValueError("identifier contains unsafe characters")
        return value

    @field_validator("keywords")
    @classmethod
    def normalize_keywords(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            if value is None:
                continue
            text = value.strip()
            if text and text not in cleaned:
                cleaned.append(text[:100])
            if len(cleaned) >= 20:
                break
        return cleaned


class RunResumeRequest(BaseModel):
    outline: str | None = Field(default=None, max_length=8000)


class RunResponse(BaseModel):
    run_id: str
    task_id: str
    status: str


class RunStatusResponse(BaseModel):
    schema_version: int
    run_id: str
    task_id: str
    status: str
    error: str | None
    progress: int
    artifacts: list[dict[str, Any]]
    created_at: str
    updated_at: str

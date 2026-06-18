from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


def parse_measured_at(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            pass
    raise ValueError("Use date/time like 2026-04-21 12:27")


class ReadingCreate(BaseModel):
    measured_at: str
    sys: int = Field(ge=40, le=260)
    dia: int = Field(ge=30, le=180)
    pulse: int = Field(ge=25, le=220)
    afib: bool = False
    arrhythmia: bool = False
    notes: str = ""
    image_data: str | None = None

    @field_validator("measured_at")
    @classmethod
    def valid_measured_at(cls, value: str) -> str:
        return parse_measured_at(value)

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str) -> str:
        return value.strip()

    @field_validator("image_data")
    @classmethod
    def valid_image_data(cls, value: str | None) -> str | None:
        if value and not value.startswith("data:image/"):
            raise ValueError("Attached image must be a pasted or uploaded image")
        return value or None

    @model_validator(mode="after")
    def valid_pressure_pair(self) -> "ReadingCreate":
        if self.dia >= self.sys:
            raise ValueError("DIA should be lower than SYS")
        return self


class Metrics(BaseModel):
    count: int
    avg_sys: float | None
    avg_dia: float | None
    avg_pulse: float | None
    afib: int
    arrhythmia: int
    max_sys: int | None
    max_dia: int | None
    max_pulse: int | None


class State(BaseModel):
    readings: list[dict[str, Any]]
    metrics: Metrics
    imported: int | None = None

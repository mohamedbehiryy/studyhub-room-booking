"""Shared data formats for Team 1 (Room, User, Booking, BlockedTime).

All times are Berlin local time without a timezone, for example "2026-11-16T10:00:00".
Tell the team before changing a format here, because the fake data, the data layer
and every feature use these fields.
"""

from datetime import datetime
from typing import List, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class Room(BaseModel):
    id: str  # e.g. "r-1"
    name: str  # e.g. "A 008"
    building: str  # e.g. "A"
    capacity: int = Field(gt=0)
    equipment: List[str] = []  # e.g. ["projector", "whiteboard"]
    bookable: bool = True


class User(BaseModel):
    id: str  # e.g. "u-1"
    name: str
    role: Literal["student", "admin"]


class TimeRange(BaseModel):
    """Start and end time, shared by Booking and BlockedTime."""

    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def no_timezone(cls, value: datetime):
        # Times with a timezone (e.g. "+01:00") can't be compared with Berlin
        # local times, so the conflict check would crash on them.
        if value.tzinfo is not None:
            raise ValueError("time must be Berlin local time without a timezone")
        return value

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class Booking(TimeRange):
    id: str  # e.g. "b-1"
    room_id: str
    user_id: str
    status: Literal["active", "cancelled"] = "active"
    title: str = ""


class BlockedTime(TimeRange):
    room_id: str
    reason: str  # e.g. "maintenance" or "exam"

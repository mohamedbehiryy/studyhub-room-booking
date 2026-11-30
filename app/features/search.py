"""Bookable-room search (R7) and free-room search (R8)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError
from pydantic import BeforeValidator, ValidationError

from app.data import DataLayer, get_data_layer
from app.features.conflicts import find_conflicts
from app.features.filters import filter_rooms
from app.models import Room, TimeRange

router = APIRouter(prefix="/rooms", tags=["Room search"])


def search_rooms(data: DataLayer, q: str = "") -> list[Room]:
    """Return bookable rooms whose name or building contains q (case-insensitive),
    sorted by name then ID, without mutating the source list.
    """
    query = q.strip().casefold()
    return sorted(
        (
            room for room in data.list_rooms()
            if room.bookable
            and (query in room.name.casefold() or query in room.building.casefold())
        ),
        key=lambda room: (room.name.casefold(), room.id),
    )


def find_free_rooms(
    data: DataLayer, interval: TimeRange, q: str = ""
) -> list[Room]:
    """Use a validated interval and the shared R1/R2 conflict checker."""
    return [
        room for room in search_rooms(data, q)
        if not find_conflicts(data, room.id, interval.start, interval.end)
    ]


def _parse_min_capacity(value: str) -> int | None:
    """Treat blank query values as omitted; require a non-negative integer."""
    value = value.strip()
    if not value:
        return None
    if not value.isascii() or not value.isdecimal():
        raise ValueError("min_capacity must be a non-negative integer")
    return int(value)


@router.get("", response_model=list[Room])
def list_rooms(
    data: Annotated[DataLayer, Depends(get_data_layer)],
    q: Annotated[str, Query(description="Substring of room name or building; ignores case.")] = "",
    min_capacity: Annotated[
        int | None,
        BeforeValidator(_parse_min_capacity),
        Query(description="Non-negative minimum capacity; omitted, empty or zero means no minimum."),
    ] = None,
    building: Annotated[str, Query(description="Exact building match; ignores case and surrounding spaces.")] = "",
    equipment: Annotated[str, Query(description="Comma-separated equipment; all items must match, ignoring case.")] = "",
) -> list[Room]:
    """List bookable rooms matching all search and filter criteria.

    Results sort by name and then ID. Login is not required.
    """
    return filter_rooms(search_rooms(data, q), min_capacity, building, equipment)


@router.get("/free", response_model=list[Room])
def list_free_rooms(
    data: Annotated[DataLayer, Depends(get_data_layer)],
    start: Annotated[datetime, Query(description="Berlin local start, e.g. 2026-11-16T10:00:00; no timezone.")],
    end: Annotated[datetime, Query(description="Berlin local end, strictly after start; no timezone.")],
    q: Annotated[str, Query(description="Optional name/building substring; ignores case.")] = "",
) -> list[Room]:
    """Find rooms free for the entire interval, including historical intervals."""
    try:
        interval = TimeRange(start=start, end=end)
    except ValidationError as exc:
        # Use FastAPI's standard validation-error list for TimeRange errors too.
        raise RequestValidationError(exc.errors(include_url=False, include_context=False)) from exc
    return find_free_rooms(data, interval, q)

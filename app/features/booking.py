"""Create a booking (R4) after the booking checks (R5) and the conflict check (R1/R2).

The endpoint takes the current time once with Depends(now) and passes it in,
so every check in one request uses the same instant.
"""

from datetime import datetime
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth import get_current_user
from app.clock import now
from app.data import DataLayer, get_data_layer
from app.features.conflicts import find_conflicts
from app.models import Booking, Room, User
from app.rules import MAX_BOOKING_DURATION, MAX_BOOKING_HOURS

router = APIRouter(prefix="/bookings", tags=["Booking"])

# FastAPI runs sync endpoints in a thread pool. Without this lock two requests
# could both pass the conflict check (or get the same new ID) before either saves.
_booking_lock = Lock()


class BookingRequest(BaseModel):
    """What the client sends. The user comes from the login, never from the body."""

    room_id: str
    start: datetime
    end: datetime
    title: str = ""


def validate_booking(
    data: DataLayer,
    room_id: str,
    start: datetime,
    end: datetime,
    current_time: datetime,
) -> Room:
    """Return the room if a booking from start to end may be made, else raise.

    Order follows docs/requirements.md: request values first (422), then the
    room exists (404), then it is bookable (403), then the booking rules (422).
    """
    if start.tzinfo is not None or end.tzinfo is not None:
        raise HTTPException(
            status_code=422, detail="Times must be Berlin local time without a timezone"
        )
    if end <= start:
        raise HTTPException(status_code=422, detail="End must be after start")

    room = data.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if not room.bookable:
        raise HTTPException(status_code=403, detail="Room is not bookable")

    if start < current_time:
        raise HTTPException(status_code=422, detail="Start is in the past")
    if end - start > MAX_BOOKING_DURATION:
        raise HTTPException(
            status_code=422,
            detail=f"A booking can be at most {MAX_BOOKING_HOURS} hours long",
        )
    return room


def _new_booking_id(data: DataLayer) -> str:
    """Next free ID in the "b-<number>" style of the fake data."""
    numbers = [
        int(booking.id[2:])
        for booking in data.list_bookings()
        if booking.id.startswith("b-") and booking.id[2:].isdigit()
    ]
    return f"b-{max(numbers, default=0) + 1}"


def create_booking(
    data: DataLayer,
    user_id: str,
    request: BookingRequest,
    current_time: datetime,
) -> Booking:
    """Check the request, then save and return the new active booking."""
    with _booking_lock:
        validate_booking(data, request.room_id, request.start, request.end, current_time)
        if find_conflicts(data, request.room_id, request.start, request.end):
            raise HTTPException(
                status_code=409, detail="Room is already booked or blocked at this time"
            )
        booking = Booking(
            id=_new_booking_id(data),
            room_id=request.room_id,
            user_id=user_id,
            start=request.start,
            end=request.end,
            status="active",
            title=request.title,
        )
        return data.save_booking(booking)


@router.post("", response_model=Booking, status_code=201)
def book_room(
    request: BookingRequest,
    user: Annotated[User, Depends(get_current_user)],
    current_time: Annotated[datetime, Depends(now)],
    data: Annotated[DataLayer, Depends(get_data_layer)],
) -> Booking:
    """Book a room for the logged-in user (header X-User-Id).

    Times are Berlin local time without a timezone, e.g. 2026-11-16T10:00:00.
    """
    return create_booking(data, user.id, request, current_time)

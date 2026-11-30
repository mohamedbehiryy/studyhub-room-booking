from datetime import datetime

from app.data import DataLayer
from app.models import BlockedTime, Booking


def overlaps(start1: datetime, end1: datetime, start2: datetime, end2: datetime) -> bool:
    """Return True if time range 1 and time range 2 share any time.

    Back-to-back ranges (one ends exactly when the other starts) do NOT overlap.
    """
    return start1 < end2 and start2 < end1


def find_booking_conflicts(
    data: DataLayer,
    room_id: str,
    start: datetime,
    end: datetime,
    exclude_booking_id: str | None = None,
) -> list[Booking]:
    """Return the active bookings in this room that clash with start-end (R1).

    An empty list means no booking is in the way. Blocked times are checked
    by find_blocked_conflicts(); find_conflicts() runs both.
    """
    conflicts = []
    for booking in data.list_bookings(room_id=room_id):
        if booking.status != "active":
            continue  # cancelled bookings don't block the room
        if booking.id == exclude_booking_id:
            continue  # a booking never clashes with itself
        if overlaps(booking.start, booking.end, start, end):
            conflicts.append(booking)
    return conflicts


def find_blocked_conflicts(
    data: DataLayer,
    room_id: str,
    start: datetime,
    end: datetime,
) -> list[BlockedTime]:
    """Return the blocked times (maintenance, exams) in this room that clash
    with start-end (R2). Same overlap rule as bookings.
    """
    return [
        blocked
        for blocked in data.list_blocked_times(room_id=room_id)
        if overlaps(blocked.start, blocked.end, start, end)
    ]


def find_conflicts(
    data: DataLayer,
    room_id: str,
    start: datetime,
    end: datetime,
    exclude_booking_id: str | None = None,
) -> list[Booking | BlockedTime]:
    """The one check booking (R4) and free-room search (R8) should call.

    Returns every active booking and blocked time in this room that clashes
    with start-end. An empty list means the room is free.
    """
    return find_booking_conflicts(
        data, room_id, start, end, exclude_booking_id
    ) + find_blocked_conflicts(data, room_id, start, end)

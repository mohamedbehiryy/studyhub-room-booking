"""R1/R2 conflict check: the one overlap check for the bookings app.

Moved from the Team 1 prototype (app/features/conflicts.py). The data layer
is passed in, so this module never reads the database or JSON itself.
bookings.dependencies.get_conflict_checker() returns find_conflicts, and the
free-room search (R8) calls it as find_conflicts(data, room_id, start, end).

The data layer keeps the prototype's names (requirements.md, R0):
    list_bookings(room_id=None, user_id=None)
        -> objects with id, room_id, start, end, status
    list_blocked_times()
        -> objects with room_id, start, end
Both bookings and blocked times are filtered by room here, so the answer is
right whether or not the data layer filters by room_id. list_blocked_times()
is called without arguments, so it may have a room_id parameter or not.
"""

from django.utils import timezone

ACTIVE = "active"


def overlaps(start1, end1, start2, end2):
    """Return True if time range 1 and time range 2 share any time.

    Ranges are half-open [start, end): back-to-back ranges (one ends exactly
    when the other starts) do NOT overlap.
    """
    return start1 < end2 and start2 < end1


def _check_times(start, end):
    if timezone.is_naive(start) or timezone.is_naive(end):
        raise ValueError("start and end must be timezone-aware.")
    if end <= start:
        raise ValueError("end must be after start.")


def find_booking_conflicts(data, room_id, start, end, exclude_booking_id=None):
    """Return the active bookings in this room that clash with start-end (R1).

    An empty list means no booking is in the way. Blocked times are checked
    by find_blocked_conflicts(); find_conflicts() runs both.
    """
    _check_times(start, end)
    conflicts = []
    for booking in data.list_bookings(room_id=room_id):
        if str(booking.room_id) != str(room_id):
            continue  # bookings in other rooms never clash
        if booking.status != ACTIVE:
            continue  # cancelled bookings don't block the room
        if exclude_booking_id is not None and str(booking.id) == str(exclude_booking_id):
            continue  # a booking never clashes with itself
        if overlaps(booking.start, booking.end, start, end):
            conflicts.append(booking)
    return conflicts


def find_blocked_conflicts(data, room_id, start, end):
    """Return the blocked times (maintenance, exams) in this room that clash
    with start-end (R2). Same overlap rule as bookings.
    """
    _check_times(start, end)
    return [
        blocked
        for blocked in data.list_blocked_times()
        if str(blocked.room_id) == str(room_id)
        and overlaps(blocked.start, blocked.end, start, end)
    ]


def find_conflicts(data, room_id, start, end, exclude_booking_id=None):
    """The one check that booking (R4) and free-room search (R8) call.

    Returns every active booking and blocked time in this room that clashes
    with start-end. An empty list means the room is free, so the result is
    truthy exactly when there is a conflict. start and end must be
    timezone-aware with end after start, otherwise ValueError is raised.
    """
    return find_booking_conflicts(
        data, room_id, start, end, exclude_booking_id
    ) + find_blocked_conflicts(data, room_id, start, end)

"""Team 1 bookings interface for other StudyHub modules (S1-12).

The signatures, return values and errors below are the interface written in
docs/interfaces.md, section "Bookings". Other teams import only from here.

Bookings are stored with the Booking model (S1-02), with Booking.room
pointing to Team 4's rooms.Room (S2-02). Reads for the conflict check go
through the data layer (S1-04 / S2-01), which reads rooms and blocked times
from Team 4's models. Booking events go to Team 3 after commit (S2-04).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rooms.models import Room

from .data import get_data_layer
from .features import conflicts as conflict_check
from .models import Booking
from .notifications import notify_booking_event

logger = logging.getLogger(__name__)

# Booking policy approved by Hawary, 29 Oct 2026.
MAX_BOOKING_DURATION = timedelta(hours=2)
MAX_ACTIVE_BOOKINGS = 3

ACTIVE = Booking.Status.ACTIVE
CANCELLED = Booking.Status.CANCELLED

ROOM_ADMIN_PERMISSION = "accounts.access_room_administration"

class BookingError(Exception):
    """Base class: every refusal from this module is a BookingError."""

    code = "booking_error"
    default_message = "The booking was refused."

    def __init__(self, message=None):
        super().__init__(message or self.default_message)


class NotAllowed(BookingError):
    code = "not_allowed"
    default_message = "This user is not allowed to do this."


class InvalidTimes(BookingError):
    code = "invalid_times"
    default_message = "Start and end must be timezone-aware and end must be after start."


class RoomNotFound(BookingError):
    code = "room_not_found"
    default_message = "Room not found."


class RoomNotBookable(BookingError):
    code = "room_not_bookable"
    default_message = "This room can't be booked."


class StartInPast(BookingError):
    code = "start_in_past"
    default_message = "The start is in the past."


class BookingTooLong(BookingError):
    code = "too_long"
    default_message = "A booking can be at most 2 hours long."


class BookingConflict(BookingError):
    code = "conflict"
    default_message = "The room is already booked or blocked at this time."


class TooManyActiveBookings(BookingError):
    code = "too_many_bookings"
    default_message = f"This user already has {MAX_ACTIVE_BOOKINGS} active upcoming bookings."


@dataclass(frozen=True)
class BookingRecord:
    """Read-only copy of a booking. Callers never get the model itself."""

    id: uuid.UUID
    room_id: str
    user_id: uuid.UUID
    start: datetime
    end: datetime
    status: str
    title: str
    created_at: datetime
    cancelled_at: datetime | None


@dataclass(frozen=True)
class Conflict:
    """Something that is in the way. kind is "booking" or "blocked"."""

    kind: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class BookingStatistic:
    """One booking for Team 6. No user, no title, no names or emails."""

    id: uuid.UUID
    room_id: str
    start: datetime
    end: datetime
    status: str
    created_at: datetime
    cancelled_at: datetime | None



def _record(booking):
    return BookingRecord(
        id=booking.id,
        room_id=booking.room_id,
        user_id=booking.user_id,
        start=booking.start,
        end=booking.end,
        status=str(booking.status),
        title=booking.title,
        created_at=booking.created_at,
        cancelled_at=booking.cancelled_at,
    )


def _check_times(start, end):
    if timezone.is_naive(start) or timezone.is_naive(end) or end <= start:
        raise InvalidTimes()


def _get_room(room_id, lock=False):
    rooms = Room.objects.select_for_update() if lock else Room.objects
    try:
        return rooms.get(pk=room_id)
    except Room.DoesNotExist:
        raise RoomNotFound() from None


def _check_user(user):
    if not getattr(user, "is_authenticated", False):
        raise NotAllowed("A logged-in user is required.")


def _check_rules(user, room_id, start, end, now, lock=False):
    _check_user(user)
    _check_times(start, end)
    # Locking the room, then the user, makes concurrent bookings of the same
    # room (overlap) or by the same user (limit) wait for each other.
    room = _get_room(room_id, lock)
    if lock:
        list(get_user_model().objects.select_for_update().filter(pk=user.pk).values_list("pk"))
    if not room.bookable:
        raise RoomNotBookable()
    if start < now:
        raise StartInPast()
    if end - start > MAX_BOOKING_DURATION:
        raise BookingTooLong()
    if conflict_check.find_conflicts(get_data_layer(), room_id, start, end):
        raise BookingConflict()
    active = Booking.objects.filter(user_id=user.pk, status=ACTIVE, end__gt=now).count()
    if active >= MAX_ACTIVE_BOOKINGS:
        raise TooManyActiveBookings()
    return room


def find_conflicts(room_id, start, end, exclude_booking_id=None):
    """Return the active bookings and blocked times that overlap [start, end).

    An empty list means the room is free. Booking rules are not applied here;
    check_booking() applies them.
    """
    _check_times(start, end)
    _get_room(room_id)
    return [
        Conflict(
            kind="booking" if isinstance(item, Booking) else "blocked",
            start=item.start,
            end=item.end,
        )
        for item in conflict_check.find_conflicts(
            get_data_layer(), room_id, start, end, exclude_booking_id
        )
    ]


def check_booking(user, room_id, start, end):
    """Is the room free for this user? Return None if create_booking() would
    succeed right now, otherwise raise the BookingError it would raise."""
    _check_rules(user, room_id, start, end, timezone.now())


def create_booking(user, room_id, start, end, title=""):
    """Check every booking rule and save an active booking for user.

    The check and the save run in one transaction with the room locked, so
    two callers can't both get the same slot.
    """
    with transaction.atomic():
        now = timezone.now()
        room = _check_rules(user, room_id, start, end, now, lock=True)
        booking = Booking.objects.create(room=room, user=user, start=start, end=end, title=title)
        notify_booking_event(booking, room=room)
    logger.info("Booking %s created in %s", booking.id, room_id)
    return _record(booking)


def _affected(room_id, start, end, now):
    return Booking.objects.filter(
        room_id=room_id, status=ACTIVE, start__gt=now, start__lt=end, end__gt=start
    ).order_by("start", "id")


def list_bookings_in_window(room_id, start, end):
    """Proposed for Team 4: the future active bookings a new block would cancel."""
    _check_times(start, end)
    _get_room(room_id)
    return [_record(booking) for booking in _affected(room_id, start, end, timezone.now())]


def cancel_bookings_in_window(room_id, start, end, reason, cancelled_by):
    """Proposed for Team 4: cancel the bookings list_bookings_in_window() returns.

    Returns the cancelled bookings. Past, started and cancelled bookings are
    never changed.
    """
    _check_user(cancelled_by)
    if not cancelled_by.has_perm(ROOM_ADMIN_PERMISSION):
        raise NotAllowed("Only room administrators can cancel bookings for a block.")
    _check_times(start, end)
    with transaction.atomic():
        room = _get_room(room_id, lock=True)
        cancelled = list(_affected(room_id, start, end, timezone.now()).select_for_update())
        for booking in cancelled:
            booking.cancel()
            notify_booking_event(booking, room=room, reason=reason)
    logger.info("Cancelled %d booking(s) in %s (%s)", len(cancelled), room_id, reason)
    return [_record(booking) for booking in cancelled]


def list_bookings_for_statistics(start, end):
    """For Team 6: every booking, active or cancelled, that overlaps [start, end)."""
    _check_times(start, end)
    bookings = Booking.objects.filter(start__lt=end, end__gt=start).order_by("start", "id")
    return [
        BookingStatistic(
            id=booking.id,
            room_id=booking.room_id,
            start=booking.start,
            end=booking.end,
            status=str(booking.status),
            created_at=booking.created_at,
            cancelled_at=booking.cancelled_at,
        )
        for booking in bookings
    ]

"""Upcoming bookings listing (R12) and booking cancellation (R13) for Team 1."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from bookings.models import Booking
from bookings.notifications import notify_booking_event

BERLIN = ZoneInfo("Europe/Berlin")
ROOM_ADMIN_PERMISSION = "accounts.access_room_administration"


class BookingNotFoundError(Exception):
    """Raised when the target booking does not exist."""


class BookingCancellationForbiddenError(Exception):
    """Raised when a non-owner student tries to cancel another user's booking."""


class BookingCancellationConflictError(Exception):
    """Raised when a booking has already started or is already cancelled."""


def is_room_admin(user) -> bool:
    """Return True if the user has the room administration permission."""
    if not getattr(user, "is_authenticated", False):
        return False
    return bool(user.has_perm(ROOM_ADMIN_PERMISSION))


def list_upcoming_bookings(
    data_layer,
    user,
    now: Optional[datetime] = None,
) -> list[Booking]:
    """Return the logged-in user's active bookings strictly after ``now``, ordered by (start, id)."""
    current_time = now if now is not None else timezone.now()
    bookings = data_layer.list_bookings(user_id=user.pk)
    upcoming = [
        booking
        for booking in bookings
        if booking.user_id == user.pk
        and booking.status == Booking.Status.ACTIVE
        and booking.start > current_time
    ]
    upcoming.sort(key=lambda booking: (booking.start, str(booking.id)))
    return upcoming


def cancel_booking_for_user(
    data_layer,
    user,
    booking_id,
    now: Optional[datetime] = None,
) -> Booking:
    """Cancel an eligible future booking for its owner or a Room Administrator."""
    current_time = now if now is not None else timezone.now()
    booking = data_layer.get_booking(booking_id)
    if booking is None:
        raise BookingNotFoundError("Booking not found.")

    if booking.user_id != user.pk and not is_room_admin(user):
        raise BookingCancellationForbiddenError(
            "You do not have permission to cancel this booking."
        )

    if (
        booking.status == Booking.Status.CANCELLED
        or getattr(booking, "cancelled_at", None) is not None
    ):
        raise BookingCancellationConflictError("This booking is already cancelled.")

    if booking.start <= current_time:
        raise BookingCancellationConflictError(
            "Bookings that have already started cannot be cancelled."
        )

    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = current_time
    with transaction.atomic():
        saved = data_layer.save_booking(booking)
        notify_booking_event(saved)
    return saved

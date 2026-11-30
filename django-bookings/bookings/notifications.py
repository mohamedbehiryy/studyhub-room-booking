"""Team 1 -> Team 3 booking event notifications (S2-04).

Calls calendar_notifications.services.record_booking_after_commit() when Team 3's
app is installed, or falls back to a logging stub after the transaction commits.
Follows docs/interfaces.md ("Notifications: Team 3 <-> Teams 1 and 2").
"""

import logging

from django.apps import apps
from django.db import transaction

logger = logging.getLogger(__name__)


def _log_stub_event(payload):
    logger.info(
        "Team 3 not installed; booking event %s (%s) logged",
        payload.get("booking_id"),
        payload.get("status"),
    )


def notify_team3(**kwargs):
    """Send a booking event to Team 3 after commit, or log via stub if not installed.

    Never raises: any error in Team 3 is logged so the booking still succeeds.
    """
    payload = dict(kwargs)
    if apps.is_installed("calendar_notifications"):
        try:
            from calendar_notifications.services import record_booking_after_commit

            record_booking_after_commit(**payload)
        except Exception:
            # Never break a booking save or cancel; keep personal data out of logs.
            logger.exception(
                "Team 3 notification failed for booking %s",
                payload.get("booking_id"),
            )
    else:
        transaction.on_commit(lambda: _log_stub_event(payload))


def notify_booking_event(booking, *, room=None, reason=""):
    """Build the Team 3 payload from a saved Booking and dispatch it after commit."""
    resolved_room = room if room is not None else getattr(booking, "room", None)
    room_name = str(getattr(resolved_room, "room_name", "") or "")
    raw_building = getattr(resolved_room, "building", "")
    building = str(raw_building) if raw_building else ""
    notify_team3(
        booking_id=booking.pk,
        user=booking.user,
        start=booking.start,
        end=booking.end,
        room_name=room_name,
        building=building,
        status=str(booking.status),
        reason=reason,
    )

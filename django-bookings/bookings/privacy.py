"""Bookings privacy handler for Team 5's privacy centre (S2-06).

Register with Team 5 as:
    PRIVACY_ADAPTERS=bookings.privacy.BookingsPrivacyAdapter
"""

from privacy.adapters import PrivacyAdapter

from .models import Booking


def _iso(value):
    return value.isoformat() if value else None


class BookingsPrivacyAdapter(PrivacyAdapter):
    key = "bookings"
    label = "Room Booking"
    app_labels = ("bookings",)

    def export_data(self, user):
        bookings = Booking.objects.filter(user=user).order_by("start", "id")
        return {
            "bookings": [
                {
                    "id": str(booking.id),
                    "room_id": booking.room_id,
                    "start": _iso(booking.start),
                    "end": _iso(booking.end),
                    "status": str(booking.status),
                    "title": booking.title,
                    "created_at": _iso(booking.created_at),
                    "updated_at": _iso(booking.updated_at),
                    "cancelled_at": _iso(booking.cancelled_at),
                }
                for booking in bookings
            ]
        }

    def validate_delete(self, user):
        return None

    def delete_data(self, user):
        Booking.objects.filter(user=user).delete()

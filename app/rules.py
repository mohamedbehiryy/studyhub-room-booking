"""Booking policy approved by Hawary (product manager), 29 October 2026.

Berlin local naive datetimes follow app.models.TimeRange.
R5 is Must; R6 is Should; R14 is Could. Defining a value does not
activate optional enforcement before all Must requirements work.
"""
from datetime import timedelta

MAX_BOOKING_HOURS = 2
MAX_ACTIVE_BOOKINGS_PER_USER = 3
CANCEL_DEADLINE_MINUTES = 30
MAX_BOOKING_DURATION = timedelta(hours=MAX_BOOKING_HOURS)
CANCEL_DEADLINE = timedelta(minutes=CANCEL_DEADLINE_MINUTES)

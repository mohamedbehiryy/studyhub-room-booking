"""Integration seam until the assigned owners deliver the Django services.

These import paths preserve the Team 1 data/features layout; confirm them at
integration. Missing services fail explicitly, never fabricate available rooms.
"""


class SearchIntegrationPending(Exception):
    pass


def get_data_layer():
    try:
        from bookings.data import get_data_layer as get_shared_data_layer
    except ModuleNotFoundError as exc:
        if exc.name != "bookings.data":
            raise
        raise SearchIntegrationPending(
            "The room data service is not connected yet."
        ) from exc
    return get_shared_data_layer()


def get_conflict_checker():
    try:
        from bookings.features.conflicts import find_conflicts
    except ModuleNotFoundError as exc:
        if exc.name != "bookings.features.conflicts":
            raise
        raise SearchIntegrationPending(
            "The availability service is not connected yet."
        ) from exc
    return find_conflicts


def get_booking_service():
    """The bookings interface (S1-12): create_booking() and BookingError."""
    try:
        from bookings import services
    except ModuleNotFoundError as exc:
        if exc.name != "bookings.services":
            raise
        raise SearchIntegrationPending(
            "The booking service is not connected yet."
        ) from exc
    return services

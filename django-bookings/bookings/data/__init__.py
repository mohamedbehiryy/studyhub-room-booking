"""Django ORM data layer package for Team 1 bookings (R0 / S1-04)."""

from typing import Any

__all__ = [
    "DataLayer",
    "RoomRecord",
    "get_data_layer",
]


def get_data_layer():
    from .layer import get_data_layer as _get_data_layer

    return _get_data_layer()


def __getattr__(name: str) -> Any:
    if name in {"DataLayer", "RoomRecord"}:
        from . import layer

        return getattr(layer, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

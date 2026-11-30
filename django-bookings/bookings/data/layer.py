"""Django ORM data layer for Team 1 bookings (S1-04 / S2-01 / S2-02).

Reads rooms and blocked times from Team 4's real Django models (`rooms.Room`
and `rooms.BlockedTime`) while preserving the Team 1 data-layer contract
(`list_rooms`, `get_room`, `list_users`, `get_user`, `list_bookings`,
`get_booking`, `save_booking`, `list_blocked_times`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Optional

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from bookings.models import Booking
from rooms.models import BlockedTime, Room


@dataclass(frozen=True)
class RoomRecord:
    """Read-only room representation matching the Team 1 data-layer contract."""

    id: str
    name: str
    building: str
    capacity: int
    bookable: bool

    @property
    def room_id(self) -> str:
        return self.id

    @property
    def room_name(self) -> str:
        return self.name


def _to_room_record(room: Room) -> RoomRecord:
    building_code = (
        room.building.code if hasattr(room.building, "code") else str(room.building)
    )
    return RoomRecord(
        id=room.room_id,
        name=room.room_name,
        building=building_code,
        capacity=room.capacity,
        bookable=bool(room.bookable),
    )


class DataLayer:
    """Database-backed data layer for rooms, users, bookings, and blocked times."""

    def list_rooms(self) -> list[RoomRecord]:
        rooms = (
            Room.objects.select_related("building")
            .all()
            .order_by("room_name", "room_id")
        )
        return [_to_room_record(room) for room in rooms]

    def get_room(self, room_id: str) -> Optional[RoomRecord]:
        room = (
            Room.objects.select_related("building")
            .filter(pk=room_id)
            .first()
        )
        return _to_room_record(room) if room is not None else None

    def list_users(self) -> list:
        User = get_user_model()
        return list(User.objects.all().order_by("pk"))

    def get_user(self, user_id) -> Optional[object]:
        User = get_user_model()
        try:
            return User.objects.filter(pk=user_id).first()
        except (ValueError, TypeError, ValidationError):
            return None

    def list_blocked_times(self, room_id: Optional[str] = None) -> list:
        qs = BlockedTime.objects.all()
        if room_id is not None:
            qs = qs.filter(room_id=room_id)
        return list(qs.order_by("start", "block_id"))

    def save_booking(self, booking: Booking) -> Booking:
        booking.clean()
        booking.save()
        return booking

    def list_bookings(
        self,
        room_id: Optional[str] = None,
        user_id: Optional[uuid.UUID | str] = None,
    ) -> list[Booking]:
        qs = Booking.objects.select_related("room", "user").all()
        if room_id is not None:
            qs = qs.filter(room_id=room_id)
        if user_id is not None:
            try:
                qs = qs.filter(user_id=user_id)
            except (ValueError, TypeError, ValidationError):
                return []
        return list(qs.order_by("start", "id"))

    def get_booking(self, booking_id: uuid.UUID | str) -> Optional[Booking]:
        try:
            return (
                Booking.objects.select_related("room", "user")
                .filter(pk=booking_id)
                .first()
            )
        except (ValueError, TypeError, ValidationError):
            return None


_data_layer = DataLayer()


def get_data_layer() -> DataLayer:
    return _data_layer

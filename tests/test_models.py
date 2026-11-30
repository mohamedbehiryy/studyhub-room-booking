from datetime import datetime

import pytest
from pydantic import ValidationError

from app.models import BlockedTime, Booking, Room, User


def test_room_from_json_dict():
    room = Room(
        id="r-1",
        name="A 008",
        building="A",
        capacity=30,
        equipment=["projector", "whiteboard"],
        bookable=True,
    )
    assert room.capacity == 30
    assert "projector" in room.equipment


def test_room_defaults():
    room = Room(id="r-2", name="B 101", building="B", capacity=8)
    assert room.equipment == []
    assert room.bookable is True


def test_user_roles():
    assert User(id="u-1", name="Anna", role="student").role == "student"
    assert User(id="u-3", name="Admin", role="admin").role == "admin"
    with pytest.raises(ValidationError):
        User(id="u-4", name="Bob", role="teacher")


def test_booking_reads_time_strings():
    booking = Booking(
        id="b-1",
        room_id="r-1",
        user_id="u-1",
        start="2026-11-16T10:00:00",
        end="2026-11-16T12:00:00",
        title="Group work",
    )
    assert booking.start == datetime(2026, 11, 16, 10, 0)
    assert booking.status == "active"


def test_booking_status_must_be_active_or_cancelled():
    with pytest.raises(ValidationError):
        Booking(
            id="b-2",
            room_id="r-1",
            user_id="u-1",
            start="2026-11-16T10:00:00",
            end="2026-11-16T12:00:00",
            status="deleted",
        )


def test_booking_end_must_be_after_start():
    with pytest.raises(ValidationError):
        Booking(
            id="b-3",
            room_id="r-1",
            user_id="u-1",
            start="2026-11-16T12:00:00",
            end="2026-11-16T12:00:00",
        )


def test_blocked_time():
    blocked = BlockedTime(
        room_id="r-1",
        start="2026-11-20T08:00:00",
        end="2026-11-20T12:00:00",
        reason="exam",
    )
    assert blocked.reason == "exam"
    with pytest.raises(ValidationError):
        BlockedTime(
            room_id="r-1",
            start="2026-11-20T12:00:00",
            end="2026-11-20T08:00:00",
            reason="maintenance",
        )


def test_model_dump_gives_json_ready_dict():
    booking = Booking(
        id="b-1",
        room_id="r-1",
        user_id="u-1",
        start="2026-11-16T10:00:00",
        end="2026-11-16T12:00:00",
    )
    data = booking.model_dump(mode="json")
    assert data["start"] == "2026-11-16T10:00:00"
    assert data["status"] == "active"


def test_room_capacity_must_be_positive():
    with pytest.raises(ValidationError):
        Room(id="r-3", name="C 001", building="C", capacity=0)


@pytest.mark.parametrize(
    "start, end",
    [
        ("2026-11-16T10:00:00+01:00", "2026-11-16T12:00:00"),
        ("2026-11-16T10:00:00", "2026-11-16T12:00:00Z"),
    ],
)
def test_times_with_timezone_are_rejected(start, end):
    with pytest.raises(ValidationError):
        Booking(id="b-4", room_id="r-1", user_id="u-1", start=start, end=end)
    with pytest.raises(ValidationError):
        BlockedTime(room_id="r-1", start=start, end=end, reason="exam")

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.clock import now
from app.data import DataLayer, get_data_layer
from app.features.booking import validate_booking
from app.main import app

NOW = datetime(2026, 11, 10, 12, 0)


def t(hour, minute=0, second=0):
    """Helper: a time on Mon 16 Nov 2026, after NOW."""
    return datetime(2026, 11, 16, hour, minute, second)


@pytest.fixture
def data(tmp_path):
    """A DataLayer that reads only these records (not data/fake/)."""
    rooms = [
        {"id": "r-1", "name": "A 008", "building": "A", "capacity": 30, "bookable": True},
        {"id": "r-2", "name": "D 022", "building": "D", "capacity": 6, "bookable": False},
    ]
    (tmp_path / "rooms.json").write_text(json.dumps(rooms))
    (tmp_path / "bookings.json").write_text("[]")
    (tmp_path / "blocked_times.json").write_text("[]")
    return DataLayer(source="fake", data_dir=tmp_path)


def rejected(data, room_id, start, end, current_time=NOW):
    """Run the check, expect a rejection and return its HTTP status."""
    with pytest.raises(HTTPException) as error:
        validate_booking(data, room_id, start, end, current_time)
    return error.value.status_code


def test_valid_booking_returns_the_room(data):
    room = validate_booking(data, "r-1", t(10), t(11), NOW)
    assert room.id == "r-1"


def test_end_before_start_is_rejected(data):
    assert rejected(data, "r-1", t(12), t(10)) == 422


def test_end_equal_to_start_is_rejected(data):
    assert rejected(data, "r-1", t(10), t(10)) == 422


def test_start_in_the_past_is_rejected(data):
    assert rejected(data, "r-1", NOW - timedelta(minutes=1), NOW + timedelta(hours=1)) == 422


def test_start_exactly_now_is_allowed(data):
    assert validate_booking(data, "r-1", NOW, NOW + timedelta(hours=1), NOW).id == "r-1"


def test_timezone_in_start_is_rejected(data):
    start = t(10).replace(tzinfo=timezone.utc)
    assert rejected(data, "r-1", start, t(11)) == 422


def test_timezone_in_end_is_rejected(data):
    end = t(11).replace(tzinfo=timezone.utc)
    assert rejected(data, "r-1", t(10), end) == 422


def test_unknown_room_is_rejected(data):
    assert rejected(data, "r-99", t(10), t(11)) == 404


def test_room_that_is_not_bookable_is_rejected(data):
    assert rejected(data, "r-2", t(10), t(11)) == 403


def test_exactly_two_hours_is_allowed(data):
    assert validate_booking(data, "r-1", t(10), t(12), NOW).id == "r-1"


def test_just_over_two_hours_is_rejected(data):
    assert rejected(data, "r-1", t(10), t(12, 0, 1)) == 422


def test_check_does_not_save_anything(data):
    validate_booking(data, "r-1", t(10), t(11), NOW)
    rejected(data, "r-1", t(12), t(10))
    assert data.list_bookings() == []


# --- POST /bookings (R4) ---

FIXED_NOW = datetime(2026, 11, 10, 12, 0)


@pytest.fixture
def api(tmp_path):
    """Test client on isolated data with the clock fixed at FIXED_NOW."""
    rooms = [
        {"id": "r-1", "name": "A 008", "building": "A", "capacity": 30, "bookable": True},
        {"id": "r-2", "name": "D 022", "building": "D", "capacity": 6, "bookable": False},
    ]
    users = [
        {"id": "u-1", "name": "Student One", "role": "student"},
        {"id": "u-2", "name": "Student Two", "role": "student"},
    ]
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-2", "start": "2026-11-16T10:00:00",
         "end": "2026-11-16T12:00:00", "status": "active", "title": "Taken"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-2", "start": "2026-11-16T14:00:00",
         "end": "2026-11-16T16:00:00", "status": "cancelled", "title": "Cancelled"},
    ]
    blocked_times = [
        {"room_id": "r-1", "start": "2026-11-17T08:00:00", "end": "2026-11-17T10:00:00", "reason": "exam"},
    ]
    for name, records in [("rooms", rooms), ("users", users), ("bookings", bookings),
                          ("blocked_times", blocked_times)]:
        (tmp_path / f"{name}.json").write_text(json.dumps(records))
    layer = DataLayer(source="fake", data_dir=tmp_path)
    app.dependency_overrides[get_data_layer] = lambda: layer
    app.dependency_overrides[now] = lambda: FIXED_NOW
    yield TestClient(app), layer
    app.dependency_overrides.clear()


def post(client, body, user_id="u-1"):
    headers = {"X-User-Id": user_id} if user_id is not None else {}
    return client.post("/bookings", json=body, headers=headers)


def body(start="2026-11-16T12:00:00", end="2026-11-16T13:00:00", room_id="r-1", **extra):
    return {"room_id": room_id, "start": start, "end": end, **extra}


def test_booking_is_created_and_saved(api):
    client, layer = api
    response = post(client, body(title="Study group"))
    assert response.status_code == 201
    created = response.json()
    assert created == {
        "id": "b-3", "room_id": "r-1", "user_id": "u-1",
        "start": "2026-11-16T12:00:00", "end": "2026-11-16T13:00:00",
        "status": "active", "title": "Study group",
    }
    assert layer.get_booking("b-3").user_id == "u-1"


def test_title_is_optional(api):
    client, _ = api
    response = post(client, body())
    assert response.status_code == 201
    assert response.json()["title"] == ""


def test_new_booking_shows_in_my_bookings(api):
    client, _ = api
    booking_id = post(client, body()).json()["id"]
    mine = client.get("/bookings/me", headers={"X-User-Id": "u-1"}).json()
    assert [b["id"] for b in mine] == [booking_id]


def test_each_booking_gets_its_own_id(api):
    client, _ = api
    first = post(client, body(start="2026-11-18T10:00:00", end="2026-11-18T11:00:00")).json()["id"]
    second = post(client, body(start="2026-11-18T11:00:00", end="2026-11-18T12:00:00")).json()["id"]
    assert first != second


def test_user_comes_from_login_not_from_body(api):
    client, _ = api
    response = post(client, body(user_id="u-2"))
    assert response.status_code == 201
    assert response.json()["user_id"] == "u-1"


@pytest.mark.parametrize("user_id", [None, "", "u-99"])
def test_missing_or_unknown_user_gets_401(api, user_id):
    client, layer = api
    assert post(client, body(), user_id=user_id).status_code == 401
    assert len(layer.list_bookings()) == 2


def test_overlap_with_active_booking_gets_409(api):
    client, layer = api
    assert post(client, body(start="2026-11-16T11:00:00", end="2026-11-16T12:00:00")).status_code == 409
    assert len(layer.list_bookings()) == 2


def test_overlap_with_blocked_time_gets_409(api):
    client, layer = api
    assert post(client, body(start="2026-11-17T09:00:00", end="2026-11-17T10:00:00")).status_code == 409
    assert len(layer.list_bookings()) == 2


def test_back_to_back_and_cancelled_slot_are_allowed(api):
    client, _ = api
    # starts when b-1 ends; b-2 at 14-16 is cancelled
    assert post(client, body(start="2026-11-16T12:00:00", end="2026-11-16T13:00:00")).status_code == 201
    assert post(client, body(start="2026-11-16T14:00:00", end="2026-11-16T16:00:00")).status_code == 201


def test_same_slot_twice_gets_409(api):
    client, _ = api
    assert post(client, body()).status_code == 201
    assert post(client, body(), user_id="u-2").status_code == 409


@pytest.mark.parametrize("request_body, status", [
    (body(start="2026-11-16T13:00:00", end="2026-11-16T12:00:00"), 422),  # end before start
    (body(start="2026-11-10T11:00:00", end="2026-11-10T12:30:00"), 422),  # start in the past
    (body(start="2026-11-16T12:00:00+01:00", end="2026-11-16T13:00:00+01:00"), 422),  # timezone
    (body(start="2026-11-18T10:00:00", end="2026-11-18T12:00:01"), 422),  # over 2 hours
    (body(room_id="r-99"), 404),
    (body(room_id="r-2"), 403),
    ({"room_id": "r-1", "start": "2026-11-16T12:00:00"}, 422),  # end missing
])
def test_rejected_request_saves_nothing(api, request_body, status):
    client, layer = api
    assert post(client, request_body).status_code == status
    assert len(layer.list_bookings()) == 2

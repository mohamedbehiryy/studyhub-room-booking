import json
import pytest
from datetime import datetime
from fastapi.testclient import TestClient

from app.main import app
from app.clock import now
from app.data.layer import DataLayer, get_data_layer
from app.features.cancellation import upcoming_bookings, cancel_booking
from app.models import User

client = TestClient(app)


@pytest.fixture
def isolate_data(tmp_path):
    """Overrides data layer to use isolated tmp_path files per test."""
    rooms = [{"id": "r-1", "name": "Room", "building": "A", "capacity": 10, "equipment": [], "bookable": True}]
    users = [
        {"id": "u-1", "name": "Mohamed", "role": "student"},
        {"id": "u-2", "name": "Robin", "role": "student"},
        {"id": "u-admin", "name": "Behiry", "role": "admin"}
    ]
    (tmp_path / "rooms.json").write_text(json.dumps(rooms), encoding="utf-8")
    (tmp_path / "users.json").write_text(json.dumps(users), encoding="utf-8")
    (tmp_path / "blocked_times.json").write_text("[]", encoding="utf-8")

    layer = DataLayer(source="fake", data_dir=tmp_path)
    app.dependency_overrides[get_data_layer] = lambda: layer

    yield tmp_path

    app.dependency_overrides.clear()


@pytest.fixture
def fixed_time():
    """Overrides current time to a fixed known instant."""
    fixed = datetime(2026, 11, 10, 12, 0, 0)
    app.dependency_overrides[now] = lambda: fixed

    yield fixed

    if now in app.dependency_overrides:
        del app.dependency_overrides[now]


# --- R12 Endpoint Tests ---

def test_get_my_bookings_unauthorized_no_header(isolate_data):
    response = client.get("/bookings/me")
    assert response.status_code == 401
    assert response.json()["detail"] == "Missing X-User-Id header"


def test_my_bookings_excludes_other_users_and_cancelled(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B1"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-12T10:00:00", "end": "2026-11-12T11:00:00", "status": "cancelled", "title": "B2"},
        {"id": "b-3", "room_id": "r-1", "user_id": "u-2", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B3"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.get("/bookings/me", headers={"X-User-Id": "u-1"})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == "b-1"


def test_my_bookings_excludes_past_and_exactly_now(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-09T10:00:00", "end": "2026-11-09T11:00:00", "status": "active", "title": "Past"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-10T12:00:00", "end": "2026-11-10T13:00:00", "status": "active", "title": "Exactly Now"},
        {"id": "b-3", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-10T12:00:01", "end": "2026-11-10T13:00:00", "status": "active", "title": "Future"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.get("/bookings/me", headers={"X-User-Id": "u-1"})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == "b-3"


def test_my_bookings_ordering(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-3", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-12T10:00:00", "end": "2026-11-12T11:00:00", "status": "active", "title": "C"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B"},
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "A"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.get("/bookings/me", headers={"X-User-Id": "u-1"})
    assert response.status_code == 200
    data = response.json()
    assert [b["id"] for b in data] == ["b-1", "b-2", "b-3"]


def test_my_bookings_returns_empty_list_if_none(isolate_data, fixed_time):
    tmp_path = isolate_data
    (tmp_path / "bookings.json").write_text("[]", encoding="utf-8")

    response = client.get("/bookings/me", headers={"X-User-Id": "u-1"})
    assert response.status_code == 200
    assert response.json() == []


# --- R12 Unit Tests ---

@pytest.fixture
def setup_datalayer(tmp_path):
    """Prepares a DataLayer directly backed by tmp_path JSON files for unit tests."""
    rooms = [{"id": "r-1", "name": "Room", "building": "A", "capacity": 10, "equipment": [], "bookable": True}]
    users = [
        {"id": "u-1", "name": "Mohamed", "role": "student"},
        {"id": "u-2", "name": "Robin", "role": "student"},
        {"id": "u-admin", "name": "Behiry", "role": "admin"}
    ]
    (tmp_path / "rooms.json").write_text(json.dumps(rooms), encoding="utf-8")
    (tmp_path / "users.json").write_text(json.dumps(users), encoding="utf-8")
    (tmp_path / "blocked_times.json").write_text("[]", encoding="utf-8")

    return tmp_path, DataLayer(source="fake", data_dir=tmp_path)


def test_upcoming_bookings_excludes_other_users_and_cancelled(setup_datalayer):
    tmp_path, data_layer = setup_datalayer
    current_time = datetime(2026, 11, 10, 12, 0, 0)

    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B1"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-12T10:00:00", "end": "2026-11-12T11:00:00", "status": "cancelled", "title": "B2"},
        {"id": "b-3", "room_id": "r-1", "user_id": "u-2", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B3"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    result = upcoming_bookings(data_layer, "u-1", current_time)
    assert len(result) == 1
    assert result[0].id == "b-1"


def test_upcoming_bookings_excludes_past_and_exactly_now(setup_datalayer):
    tmp_path, data_layer = setup_datalayer
    current_time = datetime(2026, 11, 10, 12, 0, 0)

    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-09T10:00:00", "end": "2026-11-09T11:00:00", "status": "active", "title": "Past"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-10T12:00:00", "end": "2026-11-10T13:00:00", "status": "active", "title": "Exactly Now"},
        {"id": "b-3", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-10T12:00:01", "end": "2026-11-10T13:00:00", "status": "active", "title": "Future"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    result = upcoming_bookings(data_layer, "u-1", current_time)
    assert len(result) == 1
    assert result[0].id == "b-3"


def test_upcoming_bookings_ordering(setup_datalayer):
    tmp_path, data_layer = setup_datalayer
    current_time = datetime(2026, 11, 10, 12, 0, 0)

    bookings = [
        {"id": "b-3", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-12T10:00:00", "end": "2026-11-12T11:00:00", "status": "active", "title": "C"},
        {"id": "b-2", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B"},
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "A"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    result = upcoming_bookings(data_layer, "u-1", current_time)
    assert [b.id for b in result] == ["b-1", "b-2", "b-3"]


def test_upcoming_bookings_returns_empty_list_if_none(setup_datalayer):
    tmp_path, data_layer = setup_datalayer
    current_time = datetime(2026, 11, 10, 12, 0, 0)

    (tmp_path / "bookings.json").write_text("[]", encoding="utf-8")

    result = upcoming_bookings(data_layer, "u-1", current_time)
    assert result == []


# --- R13 Endpoint Tests ---

def test_cancel_booking_unauthorized(isolate_data):
    response = client.post("/bookings/b-1/cancel")
    assert response.status_code == 401
    assert response.json()["detail"] == "Missing X-User-Id header"


def test_cancel_booking_success_owner(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "To Cancel"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.post("/bookings/b-1/cancel", headers={"X-User-Id": "u-1"})
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "b-1"
    assert data["status"] == "cancelled"

    # Verify it no longer appears in GET /bookings/me
    res_me = client.get("/bookings/me", headers={"X-User-Id": "u-1"})
    assert res_me.status_code == 200
    assert res_me.json() == []


def test_cancel_booking_success_admin(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "Student Booking"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.post("/bookings/b-1/cancel", headers={"X-User-Id": "u-admin"})
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_cancel_booking_forbidden_for_other_student(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "Owner u-1"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.post("/bookings/b-1/cancel", headers={"X-User-Id": "u-2"})
    assert response.status_code == 403
    assert response.json()["detail"] == "Not allowed to cancel another user's booking"


def test_cancel_booking_not_found(isolate_data, fixed_time):
    tmp_path = isolate_data
    (tmp_path / "bookings.json").write_text("[]", encoding="utf-8")

    response = client.post("/bookings/b-999/cancel", headers={"X-User-Id": "u-1"})
    assert response.status_code == 404
    assert response.json()["detail"] == "Booking not found"


def test_cancel_booking_already_cancelled(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "cancelled", "title": "Cancelled"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    response = client.post("/bookings/b-1/cancel", headers={"X-User-Id": "u-1"})
    assert response.status_code == 409
    assert response.json()["detail"] == "Booking is already cancelled"


def test_cancel_booking_already_started_or_past(isolate_data, fixed_time):
    tmp_path = isolate_data
    bookings = [
        {"id": "b-past", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-09T10:00:00", "end": "2026-11-09T11:00:00", "status": "active", "title": "Past"},
        {"id": "b-now", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-10T12:00:00", "end": "2026-11-10T13:00:00", "status": "active", "title": "Started Now"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    # Student trying past booking
    res1 = client.post("/bookings/b-past/cancel", headers={"X-User-Id": "u-1"})
    assert res1.status_code == 409
    assert res1.json()["detail"] == "Cannot cancel an already started or past booking"

    # Admin trying started booking
    res2 = client.post("/bookings/b-now/cancel", headers={"X-User-Id": "u-admin"})
    assert res2.status_code == 409
    assert res2.json()["detail"] == "Cannot cancel an already started or past booking"


# --- R13 Unit Tests ---

def test_cancel_booking_unit_logic(setup_datalayer):
    tmp_path, data_layer = setup_datalayer
    current_time = datetime(2026, 11, 10, 12, 0, 0)
    user_student = User(id="u-1", name="Mohamed", role="student")

    bookings = [
        {"id": "b-1", "room_id": "r-1", "user_id": "u-1", "start": "2026-11-11T10:00:00", "end": "2026-11-11T11:00:00", "status": "active", "title": "B1"}
    ]
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")

    updated = cancel_booking(data_layer, user_student, "b-1", current_time)
    assert updated.status == "cancelled"

    record = data_layer.get_booking("b-1")
    assert record is not None
    assert record.status == "cancelled"
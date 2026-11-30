import json
from datetime import datetime
import pytest
from app.data.layer import DataLayer, get_data_layer
from app.models import Booking


@pytest.fixture
def temp_data_dir(tmp_path):
    rooms = [{"id": "r-1", "name": "Room A", "building": "A", "capacity": 10, "equipment": [], "bookable": True}]
    users = [{"id": "u-1", "name": "Mohamed", "role": "student"}]
    bookings = [{
        "id": "b-1",
        "room_id": "r-1",
        "user_id": "u-1",
        "start": "2026-11-16T10:00:00",
        "end": "2026-11-16T12:00:00",
        "status": "active",
        "title": "Initial Booking"
    }]
    blocked = [
        {"room_id": "r-1", "start": "2026-11-17T10:00:00", "end": "2026-11-17T12:00:00", "reason": "Exam"},
        {"room_id": "r-2", "start": "2026-11-18T10:00:00", "end": "2026-11-18T12:00:00", "reason": "Maintenance"}
    ]

    (tmp_path / "rooms.json").write_text(json.dumps(rooms), encoding="utf-8")
    (tmp_path / "users.json").write_text(json.dumps(users), encoding="utf-8")
    (tmp_path / "bookings.json").write_text(json.dumps(bookings), encoding="utf-8")
    (tmp_path / "blocked_times.json").write_text(json.dumps(blocked), encoding="utf-8")

    return tmp_path


def test_invalid_source_raises_value_error():
    with pytest.raises(ValueError):
        DataLayer(source="invalid_source")


def test_real_source_raises_not_implemented_error():
    layer = DataLayer(source="real")
    with pytest.raises(NotImplementedError):
        layer.list_rooms()


def test_unknown_ids_return_none(temp_data_dir):
    layer = DataLayer(data_dir=temp_data_dir)
    assert layer.get_room("unknown") is None
    assert layer.get_user("unknown") is None
    assert layer.get_booking("unknown") is None


def test_filters_and_combination(temp_data_dir):
    layer = DataLayer(data_dir=temp_data_dir)
    # Match both
    assert len(layer.list_bookings(room_id="r-1", user_id="u-1")) == 1
    # One filter mismatches
    assert len(layer.list_bookings(room_id="r-1", user_id="unknown")) == 0
    assert len(layer.list_bookings(room_id="unknown", user_id="u-1")) == 0


def test_saving_same_id_twice_replaces_and_no_duplicates(temp_data_dir):
    layer = DataLayer(data_dir=temp_data_dir)
    now = datetime(2026, 11, 16, 10, 0)
    later = datetime(2026, 11, 16, 12, 0)

    b = Booking(id="b-2", room_id="r-1", user_id="u-1", start=now, end=later, status="active", title="V1")
    layer.save_booking(b)

    b_updated = Booking(id="b-2", room_id="r-1", user_id="u-1", start=now, end=later, status="active", title="V2")
    layer.save_booking(b_updated)

    bookings = layer.list_bookings(user_id="u-1")
    matching = [item for item in bookings if item.id == "b-2"]
    assert len(matching) == 1
    assert matching[0].title == "V2"


def test_update_fixture_booking_replaces_it(temp_data_dir):
    layer = DataLayer(data_dir=temp_data_dir)
    now = datetime(2026, 11, 16, 10, 0)
    later = datetime(2026, 11, 16, 12, 0)

    # b-1 exists in fixture as "active"
    b_cancelled = Booking(id="b-1", room_id="r-1", user_id="u-1", start=now, end=later, status="cancelled", title="Cancelled")
    layer.save_booking(b_cancelled)

    fetched = layer.get_booking("b-1")
    assert fetched is not None
    assert fetched.status == "cancelled"

    all_b1 = [item for item in layer.list_bookings() if item.id == "b-1"]
    assert len(all_b1) == 1


def test_state_isolation_between_instances(temp_data_dir):
    layer1 = DataLayer(data_dir=temp_data_dir)
    layer2 = DataLayer(data_dir=temp_data_dir)

    now = datetime(2026, 11, 16, 10, 0)
    later = datetime(2026, 11, 16, 12, 0)
    b = Booking(id="b-temp", room_id="r-1", user_id="u-1", start=now, end=later, status="active", title="Temp")
    
    layer1.save_booking(b)
    assert layer1.get_booking("b-temp") is not None
    assert layer2.get_booking("b-temp") is None


def test_get_data_layer_dependency():
    dl1 = get_data_layer()
    dl2 = get_data_layer()
    assert dl1 is dl2


def test_data_source_env_unset_defaults_to_fake(monkeypatch):
    monkeypatch.delenv("DATA_SOURCE", raising=False)
    layer = DataLayer()
    assert layer.source == "fake"


def test_data_source_env_set_to_real(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "real")
    layer = DataLayer()
    assert layer.source == "real"


def test_explicit_source_overrides_env_variable(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "real")
    layer = DataLayer(source="fake")
    assert layer.source == "fake"


def test_invalid_data_source_env_raises_value_error(monkeypatch):
    monkeypatch.setenv("DATA_SOURCE", "wrong")
    with pytest.raises(ValueError):
        DataLayer()


def test_default_data_dir_is_absolute():
    layer = DataLayer()
    assert layer.data_dir.is_absolute()
    assert layer.data_dir.parts[-2:] == ("data", "fake")


def test_list_blocked_times_filtering(temp_data_dir):
    layer = DataLayer(data_dir=temp_data_dir)
    unfiltered = layer.list_blocked_times()
    assert len(unfiltered) == 2

    filtered_r1 = layer.list_blocked_times(room_id="r-1")
    assert len(filtered_r1) == 1
    assert filtered_r1[0].room_id == "r-1"
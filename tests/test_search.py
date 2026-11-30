import json

import pytest
from fastapi.testclient import TestClient

from app.data import DataLayer, get_data_layer
from app.features.search import find_free_rooms, search_rooms
from app.main import app
from app.models import Booking, Room, TimeRange

START = "2026-11-16T10:00:00"
END = "2026-11-16T12:00:00"


@pytest.fixture
def data(tmp_path):
    rooms = [
        {"id": "r-z", "name": "Zulu", "building": "South", "capacity": 20},
        {"id": "r-b", "name": "alpha", "building": "North", "capacity": 8},
        {"id": "r-a", "name": "ALPHA", "building": "South", "capacity": 6},
        {"id": "r-c", "name": "Straße", "building": "East", "capacity": 12},
        {"id": "r-x", "name": "Closed", "building": "North", "capacity": 40, "bookable": False},
    ]
    bookings = [
        {"id": "b-active", "room_id": "r-a", "user_id": "u-1", "start": START, "end": END},
        {"id": "b-cancelled", "room_id": "r-c", "user_id": "u-1", "start": START, "end": END, "status": "cancelled"},
    ]
    blocks = [{"room_id": "r-b", "start": START, "end": END, "reason": "Exam"}]
    for filename, values in [("rooms.json", rooms), ("bookings.json", bookings), ("blocked_times.json", blocks)]:
        (tmp_path / filename).write_text(json.dumps(values), encoding="utf-8")
    return DataLayer(source="fake", data_dir=tmp_path)


@pytest.fixture
def client(data):
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_data_layer] = lambda: data
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous)


def ids(rooms):
    return [room.id for room in rooms]


@pytest.mark.parametrize("q,expected", [
    ("", ["r-a", "r-b", "r-c", "r-z"]),
    ("   ", ["r-a", "r-b", "r-c", "r-z"]),
    (" AlP ", ["r-a", "r-b"]),
    (" oRt ", ["r-b"]),
    ("south", ["r-a", "r-z"]),
    ("STRASSE", ["r-c"]),
    ("closed", []),
    ("missing", []),
])
def test_search_matching_and_order(data, client, q, expected):
    assert ids(search_rooms(data, q)) == expected
    response = client.get("/rooms", params={"q": q})
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == expected


def test_default_search_without_login(client):
    response = client.get("/rooms")
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == ["r-a", "r-b", "r-c", "r-z"]
    assert response.json()[0] == {
        "id": "r-a", "name": "ALPHA", "building": "South", "capacity": 6,
        "equipment": [], "bookable": True,
    }


def test_search_does_not_mutate_source(data, monkeypatch):
    rooms = data.list_rooms()
    before = [room.model_dump() for room in rooms]
    monkeypatch.setattr(data, "list_rooms", lambda: rooms)
    search_rooms(data, "alpha")
    assert [room.model_dump() for room in rooms] == before


@pytest.mark.parametrize("start,end,expected", [
    (START, END, ["r-c", "r-z"]),  # identical
    ("2026-11-16T09:00:00", "2026-11-16T11:00:00", ["r-c", "r-z"]),
    ("2026-11-16T11:00:00", "2026-11-16T13:00:00", ["r-c", "r-z"]),
    ("2026-11-16T10:30:00", "2026-11-16T11:00:00", ["r-c", "r-z"]),
    ("2026-11-16T09:00:00", "2026-11-16T13:00:00", ["r-c", "r-z"]),
    ("2026-11-16T08:00:00", START, ["r-a", "r-b", "r-c", "r-z"]),
    (END, "2026-11-16T13:00:00", ["r-a", "r-b", "r-c", "r-z"]),
    ("2020-01-01T00:00:00", "2020-01-02T00:00:00", ["r-a", "r-b", "r-c", "r-z"]),
])
def test_free_room_conflicts_and_boundaries(data, client, start, end, expected):
    assert ids(find_free_rooms(data, TimeRange(start=start, end=end))) == expected
    response = client.get("/rooms/free", params={"start": start, "end": end})
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == expected


@pytest.mark.parametrize("q,expected", [(" SouTh ", ["r-z"]), ("strasse", ["r-c"]), ("alpha", []), ("missing", [])])
def test_free_rooms_combine_query_and_availability(client, q, expected):
    response = client.get("/rooms/free", params={"start": START, "end": END, "q": q})
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == expected


@pytest.mark.parametrize("params", [
    {}, {"start": START}, {"end": END},
    {"start": "invalid", "end": END},
    {"start": START, "end": "invalid"},
    {"start": "", "end": END},
    {"start": START, "end": START},
    {"start": END, "end": START},
    {"start": START + "+01:00", "end": END},
    {"start": START, "end": END + "+01:00"},
    {"start": START + "Z", "end": END + "Z"},
])
def test_invalid_intervals_return_422(client, params):
    response = client.get("/rooms/free", params=params)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, list)
    assert detail
    assert all("loc" in item and "msg" in item for item in detail)


def test_new_and_cancelled_bookings_visible_across_requests(data, client):
    params = {"start": START, "end": END, "q": "Zulu"}
    assert len(client.get("/rooms/free", params=params).json()) == 1
    booking = Booking(id="b-new", room_id="r-z", user_id="u-1", start=START, end=END)
    data.save_booking(booking)
    assert client.get("/rooms/free", params=params).json() == []
    data.save_booking(booking.model_copy(update={"status": "cancelled"}))
    assert len(client.get("/rooms/free", params=params).json()) == 1
    assert data.get_booking("b-new").status == "cancelled"


def test_empty_data_returns_empty_lists(client, data, monkeypatch):
    monkeypatch.setattr(data, "list_rooms", lambda: [])
    assert client.get("/rooms").json() == []
    assert client.get("/rooms/free", params={"start": START, "end": END}).json() == []


def test_docs_expose_both_search_endpoints(client):
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert "/rooms" in schema["paths"]
    params = {p["name"]: p for p in schema["paths"]["/rooms/free"]["get"]["parameters"]}
    assert params["start"]["required"] is True
    assert params["end"]["required"] is True
    assert params["q"]["required"] is False


@pytest.mark.parametrize("path,params,expected", [
    ("/rooms", {}, ["r-1", "r-2", "r-3", "r-4", "r-5", "r-6", "r-7", "r-8", "r-9"]),
    ("/rooms", {"q": " a "}, ["r-1", "r-2", "r-3"]),
    ("/rooms/free", {"start": START, "end": END}, ["r-2", "r-3", "r-4", "r-5", "r-6", "r-7", "r-8", "r-9"]),
    # r-1 has back-to-back active bookings from 10:00 to 14:00.
    ("/rooms/free", {"start": "2026-11-16T14:00:00", "end": "2026-11-16T15:00:00", "q": "A 008"}, ["r-1"]),
    # r-3 has a maintenance block, while r-4's booking is cancelled.
    ("/rooms/free", {"start": "2026-11-20T10:00:00", "end": "2026-11-20T12:00:00", "q": "A 215"}, []),
    ("/rooms/free", {"start": "2026-11-18T14:00:00", "end": "2026-11-18T16:00:00", "q": "B 003"}, ["r-4"]),
])
def test_search_with_delivered_fake_data(monkeypatch, path, params, expected):
    # Exercise Nada's committed fixtures through the shared data layer.
    data = DataLayer(source="fake")
    monkeypatch.setitem(app.dependency_overrides, get_data_layer, lambda: data)
    with TestClient(app) as client:
        response = client.get(path, params=params)
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == expected


@pytest.fixture
def filter_source(data, monkeypatch):
    rooms = [
        Room(id="r-z", name="Zulu", building="North", capacity=30, equipment=["Projector", "Whiteboard"]),
        Room(id="r-b", name="alpha", building="North", capacity=20, equipment=["whiteboard"]),
        Room(id="r-a", name="ALPHA", building="North", capacity=30, equipment=["projector", "whiteboard"]),
        Room(id="r-c", name="Beta", building="South", capacity=40, equipment=["projector"]),
        Room(id="r-d", name="Gamma", building="North Annex", capacity=10, equipment=[]),
        Room(id="r-x", name="Closed", building="North", capacity=100, equipment=["projector", "whiteboard"], bookable=False),
    ]
    monkeypatch.setattr(data, "list_rooms", lambda: rooms)
    return rooms


@pytest.mark.parametrize("params,expected", [
    ({}, ["r-a", "r-b", "r-c", "r-d", "r-z"]),
    ({"min_capacity": ""}, ["r-a", "r-b", "r-c", "r-d", "r-z"]),
    ({"min_capacity": "  "}, ["r-a", "r-b", "r-c", "r-d", "r-z"]),
    ({"min_capacity": "0"}, ["r-a", "r-b", "r-c", "r-d", "r-z"]),
    ({"min_capacity": "30"}, ["r-a", "r-c", "r-z"]),
    ({"min_capacity": " 30 "}, ["r-a", "r-c", "r-z"]),
    ({"min_capacity": "31"}, ["r-c"]),
    ({"min_capacity": "1000"}, []),
    ({"building": " nOrTh "}, ["r-a", "r-b", "r-z"]),
    ({"building": "nor"}, []),
    ({"building": " "}, ["r-a", "r-b", "r-c", "r-d", "r-z"]),
    ({"equipment": "PROJECTOR, whiteboard"}, ["r-a", "r-z"]),
    ({"equipment": " , PROJECTOR, projector, ,"}, ["r-a", "r-c", "r-z"]),
    ({"equipment": " , , "}, ["r-a", "r-b", "r-c", "r-d", "r-z"]),
    ({"equipment": "sauna"}, []),
    ({"q": " ALP ", "min_capacity": "20", "building": " north ", "equipment": " Whiteboard, "}, ["r-a", "r-b"]),
    ({"q": " ALP ", "min_capacity": "30", "building": " north ", "equipment": " projector, Whiteboard "}, ["r-a"]),
    ({"q": "ALP", "building": "South"}, []),
    ({"q": "nor", "min_capacity": "30", "equipment": "projector"}, ["r-a", "r-z"]),
    ({"q": "ALP", "min_capacity": "", "building": "", "equipment": ""}, ["r-a", "r-b"]),
])
def test_search_and_filters_combine_without_mutation(client, filter_source, params, expected):
    before = [room.model_dump() for room in filter_source]
    response = client.get("/rooms", params=params)
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == expected
    assert [room.model_dump() for room in filter_source] == before


@pytest.mark.parametrize("capacity", ["-1", "abc", "1.5", "1.0", "1e2", "true", "1_000"])
def test_invalid_capacity_returns_422(client, capacity):
    response = client.get("/rooms", params={"min_capacity": capacity})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, list) and detail
    assert detail[0]["loc"] == ["query", "min_capacity"]
    assert "msg" in detail[0]


def test_combined_filters_with_delivered_fake_data(monkeypatch):
    data = DataLayer(source="fake")
    monkeypatch.setitem(app.dependency_overrides, get_data_layer, lambda: data)
    with TestClient(app) as client:
        response = client.get("/rooms", params={
            "q": " A ", "min_capacity": "30", "building": " a ",
            "equipment": " Projector, whiteboard,projector, ",
        })
    assert response.status_code == 200
    assert [room["id"] for room in response.json()] == ["r-1", "r-3"]


def test_docs_expose_search_filters(client):
    schema = client.get("/openapi.json").json()
    params = {p["name"]: p for p in schema["paths"]["/rooms"]["get"]["parameters"]}
    assert set(params) == {"q", "min_capacity", "building", "equipment"}
    assert all(not p["required"] for p in params.values())

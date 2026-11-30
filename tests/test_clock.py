from datetime import datetime, timezone

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.clock import now, to_berlin_naive

app = FastAPI()


@app.get("/time")
def current_time(current: datetime = Depends(now)):
    return {"now": current.isoformat()}


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_winter_is_utc_plus_one():
    moment = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
    assert to_berlin_naive(moment) == datetime(2026, 1, 15, 13, 0)


def test_summer_is_utc_plus_two():
    moment = datetime(2026, 7, 15, 12, 0, tzinfo=timezone.utc)
    assert to_berlin_naive(moment) == datetime(2026, 7, 15, 14, 0)


def test_naive_input_is_rejected():
    with pytest.raises(ValueError):
        to_berlin_naive(datetime(2026, 1, 15, 12, 0))


def test_now_has_no_timezone():
    assert now().tzinfo is None


def test_now_can_be_overridden(client):
    fixed = datetime(2026, 11, 16, 9, 30)
    app.dependency_overrides[now] = lambda: fixed

    response = client.get("/time")

    assert response.status_code == 200
    assert response.json() == {"now": "2026-11-16T09:30:00"}

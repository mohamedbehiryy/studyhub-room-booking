import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

# get_data_layer comes from R0 (Mohamed). Until it is merged these tests are skipped.
pytest.importorskip("app.data.layer", reason="R0 data layer (app/data/layer.py) not merged yet")

from app.auth import get_current_user  # noqa: E402
from app.data.layer import get_data_layer  # noqa: E402
from app.models import User  # noqa: E402

USERS = {
    "u-1": {"id": "u-1", "name": "Sara Student", "role": "student"},
    "u-2": {"id": "u-2", "name": "Adam Admin", "role": "admin"},
}


class FakeDataLayer:
    def get_user(self, user_id):
        return USERS.get(user_id)


app = FastAPI()


@app.get("/whoami")
def whoami(user: User = Depends(get_current_user)):
    return user


@pytest.fixture
def client():
    app.dependency_overrides[get_data_layer] = FakeDataLayer
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_known_student(client):
    response = client.get("/whoami", headers={"X-User-Id": "u-1"})
    assert response.status_code == 200
    assert response.json() == USERS["u-1"]


def test_known_admin(client):
    response = client.get("/whoami", headers={"X-User-Id": "u-2"})
    assert response.status_code == 200
    assert response.json()["role"] == "admin"


def test_header_is_stripped(client):
    response = client.get("/whoami", headers={"X-User-Id": "  u-1  "})
    assert response.status_code == 200
    assert response.json()["id"] == "u-1"


def test_missing_header(client):
    assert client.get("/whoami").status_code == 401


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_or_whitespace_header(client, value):
    response = client.get("/whoami", headers={"X-User-Id": value})
    assert response.status_code == 401


def test_unknown_user(client):
    response = client.get("/whoami", headers={"X-User-Id": "u-999"})
    assert response.status_code == 401


def test_data_layer_returning_user_model(client):
    class ModelDataLayer:
        def get_user(self, user_id):
            return User(**USERS[user_id]) if user_id in USERS else None

    app.dependency_overrides[get_data_layer] = ModelDataLayer
    response = client.get("/whoami", headers={"X-User-Id": "u-2"})
    assert response.status_code == 200
    assert response.json() == USERS["u-2"]

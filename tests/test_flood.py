"""Run with: python -m pytest. Uses a fake database: nothing touches Firebase."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import db as config  # noqa: E402
import hakathon  # noqa: E402
import weather  # noqa: E402
from app import create_app  # noqa: E402

USER = {"name": "Test", "username": "tester", "password": "longpassword", "email": "a@b.co", "area": "Kathmandu"}


@pytest.fixture
def client(monkeypatch):
    db = {}

    class Ref:
        def __init__(self, path):
            self.path = path

        def get(self):
            return db.get(self.path)

        def set(self, value):
            db[self.path] = dict(value)

        def update(self, value):
            db[self.path].update(value)

        def delete(self):
            db.pop(self.path, None)

    monkeypatch.setattr(config, "db_ref", Ref)
    monkeypatch.setattr(config, "CLEAR_ALERTS_PIN", "test-pin-123")
    monkeypatch.setattr(weather, "find_place", lambda name: {"lat": 1, "lon": 1, "label": name})
    return create_app(hakathon.monitor_state, hakathon.state_lock).test_client()


def test_login_is_compulsory(client):
    for page in ("/", "/account"):
        assert client.get(page).headers["Location"] == "/login"
    assert client.post("/api/signup", json=USER).status_code == 200
    assert client.get("/").status_code == 200


def test_admin_needs_the_pin(client):
    assert client.get("/admin").headers["Location"] == "/admin/login"
    assert client.get("/api/admin/data").status_code == 401
    assert client.post("/api/admin/login", json={"pin": "wrong"}).status_code == 401
    assert client.post("/api/admin/login", json={"pin": "test-pin-123"}).status_code == 200


def test_warning_starts_above_30_percent(monkeypatch):
    monkeypatch.setattr(config, "FLOOD_WARNING_PERCENT", 30)
    status = lambda percent: hakathon.validate_reading(
        {"water_level": percent, "flood_status": "NORMAL"})["flood_status"]
    assert (status(30), status(31)) == ("NORMAL", "WARNING")


@pytest.mark.parametrize("rain, level", [(1, "LOW"), (30, "MODERATE"), (70, "HIGH")])
def test_rain_outlook(rain, level):
    assert weather.rain_outlook([{"rain": rain}] * 3)["level"] == level


def test_push_test_needs_a_signed_up_phone(client):
    client.post("/api/signup", json=USER)
    assert client.post("/api/push/test", json={"endpoint": "https://fcm.googleapis.com/x"}).status_code == 404

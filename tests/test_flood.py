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
    monkeypatch.setattr(config, "fake_db", db, raising=False)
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


def admin(client):
    client.post("/api/admin/login", json={"pin": "test-pin-123"})
    return client


def laptop(client, running=True, arduino=True):
    import time
    config.fake_db["system_status"] = {"backend_running": running, "arduino_connected": arduino,
                                       "backend_last_seen_ms": int(time.time() * 1000)}


def test_gate_close_goes_through_firebase(client):
    admin(client)
    laptop(client)
    assert client.post("/api/admin/gate", json={"action": "close"}).status_code == 200
    command = config.fake_db["commands/gate"]
    assert command["command"] == "C" and command["action"] == "close"


def test_gate_refused_when_laptop_or_arduino_is_off(client):
    admin(client)
    assert client.post("/api/admin/gate", json={"action": "close"}).status_code == 409   # nothing reported yet
    laptop(client, arduino=False)
    reply = client.post("/api/admin/gate", json={"action": "close"})
    assert reply.status_code == 409 and "Arduino" in reply.get_json()["error"]
    assert "commands/gate" not in config.fake_db


def test_admin_status_reads_firebase_not_local_memory(client):
    admin(client)
    laptop(client)
    status = client.get("/api/admin/status").get_json()
    assert status["connected"] and status["backend_online"]


def test_listener_hands_command_to_the_monitor(monkeypatch, client):
    import threading
    import time
    admin(client)
    laptop(client)
    client.post("/api/admin/gate", json={"action": "close"})
    stop = threading.Event()
    monkeypatch.setattr(hakathon, "db_ref", config.db_ref)
    monkeypatch.setattr(hakathon, "GATE_POLL_SECONDS", 0.05)
    monkeypatch.setattr(hakathon, "firebase_write", lambda action, path, data=None: (
        config.fake_db.pop(path, None) if action == "delete" else config.fake_db.setdefault(path, data)))
    thread = threading.Thread(target=hakathon.run_gate_listener, args=(stop,), daemon=True)
    thread.start()
    time.sleep(0.4)
    stop.set()
    assert hakathon.monitor_state["pending_command"] == "C"
    assert "commands/gate" not in config.fake_db
    hakathon.monitor_state["pending_command"] = None


@pytest.mark.parametrize("level, severity, words", [
    (0, "NORMAL", "Normal"),
    (35, "DANGER", "Danger ahead, keep to high ground"),
    (None, "DANGER", "Danger ahead, keep to high ground"),
])
def test_alarm_wording_follows_water_level(client, level, severity, words):
    if level is not None:
        config.fake_db["sensor_data/latest"] = {"water_level": level}
    notify = __import__("notify")
    title, body, kind = notify.current_message()
    assert kind == severity and words in body

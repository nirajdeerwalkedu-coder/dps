"""
notify.py  -  browser notifications sent by this website (Web Push)

A visitor presses "Turn on notifications" on the dashboard. Their browser gives
us an address at its own push service, which we keep in Firebase under
push_subscriptions/ (browsers are not allowed to read that path). When there
is an alert we send it there, and it pops up even if the website is closed.

Browsers only allow this on http://127.0.0.1 or on an https:// address.
"""

import base64
import hashlib
import json
import threading
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from flask import jsonify, request, send_from_directory
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush

import db as config

# Our signing key is made on first use. secrets/ is never uploaded to git.
KEY_FILE = config.PROJECT_FOLDER / "secrets" / "vapid_private.pem"
CONTACT = "mailto:admin@floodalerthub.org"   # push services ask for a contact

# We only ever send to the real browser push services, never to any other address
PUSH_HOSTS = ("fcm.googleapis.com", ".push.services.mozilla.com",
              ".notify.windows.com", ".push.apple.com")


_key_is_shared = False


def _vapid():
    """The laptop and the online copy must sign with the SAME key, or phones reject the alert.
    So the key is kept in Firebase (server_secrets/, which browsers cannot read)."""
    global _key_is_shared
    if not _key_is_shared:
        ref = config.db_ref("server_secrets/vapid")
        saved = ref.get()
        KEY_FILE.parent.mkdir(exist_ok=True)
        if saved:
            KEY_FILE.write_text(saved["pem"])
        else:
            if not KEY_FILE.exists():
                key = Vapid02()
                key.generate_keys()
                key.save_key(str(KEY_FILE))
            ref.set({"pem": KEY_FILE.read_text()})
        _key_is_shared = True
    return Vapid02.from_file(str(KEY_FILE))


def public_key():
    raw = _vapid().public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def allowed(endpoint):
    url = urlparse(str(endpoint))
    host = url.hostname or ""
    return url.scheme == "https" and any(
        host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


def _key_for(endpoint):
    return "push_subscriptions/" + hashlib.sha256(endpoint.encode()).hexdigest()


def _send_all(title, message, only=None):
    try:
        if only:
            subscriptions = {only.split("/")[1]: config.db_ref(only).get()}
        else:
            subscriptions = config.db_ref("push_subscriptions").get() or {}
        _vapid()   # make sure the key file exists
    except Exception as error:   # no internet must never stop the flood monitor
        print(f"[notify] WARN    Notifications not sent: {error}", flush=True)
        return
    data = json.dumps({"title": title, "body": message})
    for key, subscription in subscriptions.items():
        try:
            webpush(subscription, data, vapid_private_key=str(KEY_FILE),
                    vapid_claims={"sub": CONTACT}, ttl=3600, timeout=10,
                    headers={"Urgency": "high"})
        except WebPushException as error:
            status = getattr(error.response, "status_code", None)
            if status in (404, 410):   # that browser unsubscribed
                config.db_ref("push_subscriptions/" + key).delete()
            else:
                print(f"[notify] WARN    One notification failed: {error}", flush=True)
        except Exception as error:
            print(f"[notify] WARN    One notification failed: {error}", flush=True)


DANGER_TEXT = "Danger ahead, keep to high ground."
NORMAL_TEXT = "Normal."


def current_message():
    """The words for a test alarm, based on the latest water level.

    Returns (title, body, severity). At 0% the water is normal, so say so.
    Anything above 0% (or no reading at all) is treated as the real alarm text.
    """
    try:
        reading = config.db_ref("sensor_data/latest").get() or {}
        level = reading.get("water_level")
    except Exception:   # no internet must never break the admin panel
        level = None
    if level is not None and float(level) <= 0:
        return "Flood status: Normal", f"Water level is 0%. {NORMAL_TEXT}", "NORMAL"
    suffix = f" Water level {int(float(level))}%." if level is not None else ""
    return "DANGER: flood alert", DANGER_TEXT + suffix, "DANGER"


def send(title, message):
    """Send in the background so a slow network never delays the sensor readings."""
    threading.Thread(target=_send_all, args=(title, message), daemon=True).start()


def register_push(app):
    @app.route("/sw.js")
    def service_worker():
        # served from the top level so it covers the whole website
        return send_from_directory(app.static_folder, "sw.js", max_age=0)

    @app.route("/api/push/key")
    def push_key():
        return jsonify(ok=True, key=public_key())

    @app.route("/api/push/subscribe", methods=["POST"])
    def push_subscribe():
        body = request.get_json(silent=True) or {}
        endpoint = str(body.get("endpoint", ""))
        keys = body.get("keys") or {}
        if not allowed(endpoint) or len(endpoint) > 1000 or not isinstance(keys, dict):
            return jsonify(ok=False, error="That is not a browser push address."), 400
        p256dh, auth = str(keys.get("p256dh", "")), str(keys.get("auth", ""))
        if not (0 < len(p256dh) <= 200 and 0 < len(auth) <= 100):
            return jsonify(ok=False, error="The browser keys are missing."), 400
        config.db_ref(_key_for(endpoint)).set(
            {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}})
        return jsonify(ok=True)

    @app.route("/api/push/test", methods=["POST"])
    def push_test():
        path = _key_for(str((request.get_json(silent=True) or {}).get("endpoint", "")))
        if not config.db_ref(path).get():
            return jsonify(ok=False, error="This phone is not signed up yet."), 404
        # a short wait so there is time to lock the phone; only this phone gets it
        title, body, _ = current_message()
        threading.Timer(10, _send_all, (title, body, path)).start()
        return jsonify(ok=True)

    @app.route("/api/push/subscribe", methods=["DELETE"])
    def push_unsubscribe():
        endpoint = str((request.get_json(silent=True) or {}).get("endpoint", ""))
        config.db_ref(_key_for(endpoint)).delete()
        return jsonify(ok=True)

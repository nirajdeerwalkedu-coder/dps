"""
admin.py  -  the PIN-protected admin panel (http://127.0.0.1:5000/admin)

The PIN is CLEAR_ALERTS_PIN from .env. It is checked here on the Python
server, never in the browser.

Website text is saved in Firebase at system_status/site_content, which the
dashboard can already read, so changes show up live on every device.
"""

import csv
import hmac
import io
import re
import time
from functools import wraps

from flask import Response, jsonify, redirect, render_template, request, session

import firebase_config as config
import notify
from accounts import public_profile

CONTENT_PATH = "system_status/site_content"
# field name -> longest text allowed
CONTENT_FIELDS = {"title": 60, "tagline": 120, "announcement": 300}

# What the Arduino sketch understands: close the gate, open it, or go back to automatic
GATE_COMMANDS = {"close": "C", "open": "O", "auto": "A"}

MAX_WRONG_PINS = 5
LOCK_SECONDS = 300
failed_logins = {}   # visitor address -> (wrong tries, time of the last one)


def check_pin(typed_pin):
    """Return None if the PIN is right, otherwise (message, HTTP status)."""
    if not config.CLEAR_ALERTS_PIN:
        return "CLEAR_ALERTS_PIN is not set in .env, so admin actions are turned off.", 403

    address = request.remote_addr
    tries, last = failed_logins.get(address, (0, 0))
    if time.time() - last > LOCK_SECONDS:
        tries = 0
    if tries >= MAX_WRONG_PINS:
        return "Too many wrong PINs. Wait 5 minutes and try again.", 429

    if not hmac.compare_digest(str(typed_pin).encode(), config.CLEAR_ALERTS_PIN.encode()):
        failed_logins[address] = (tries + 1, time.time())
        return "Wrong PIN.", 401

    failed_logins.pop(address, None)
    return None


def fail(message, status):
    return jsonify(ok=False, error=message), status


def admin_only(view):
    """Only let logged-in admins through, and report Firebase problems."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return fail("Please log in again.", 401)
        try:
            return view(*args, **kwargs)
        except Exception as error:
            return fail(f"Firebase error: {error}", 500)
    return wrapper


def register_admin(app, monitor_state, state_lock):
    @app.route("/admin")
    def admin_page():
        if not session.get("admin"):
            return redirect("/admin/login")
        return render_template("admin.html", fields=CONTENT_FIELDS)

    @app.route("/admin/login")
    def admin_login_page():
        return redirect("/admin") if session.get("admin") else render_template("admin_login.html")

    @app.route("/api/admin/login", methods=["POST"])
    def admin_login():
        body = request.get_json(silent=True) or {}
        problem = check_pin(body.get("pin", ""))
        if problem:
            return fail(*problem)
        session["admin"] = True
        return jsonify(ok=True)

    @app.route("/api/admin/logout", methods=["POST"])
    def admin_logout():
        session.pop("admin", None)
        return jsonify(ok=True)

    @app.route("/api/admin/data")
    @admin_only
    def admin_data():
        alerts = config.db_ref("alerts").get() or {}
        rows = [dict(value, id=key) for key, value in alerts.items()]
        rows.sort(key=lambda a: a.get("timestamp_ms", 0), reverse=True)
        return jsonify(ok=True, content=config.db_ref(CONTENT_PATH).get() or {}, alerts=rows)

    @app.route("/api/admin/content", methods=["POST"])
    @admin_only
    def admin_save_content():
        body = request.get_json(silent=True) or {}
        content = {}
        for name, limit in CONTENT_FIELDS.items():
            text = str(body.get(name, "")).strip()
            if len(text) > limit:
                return fail(f"'{name}' is longer than {limit} characters.", 400)
            if text:
                content[name] = text   # empty = use the original website text
        ref = config.db_ref(CONTENT_PATH)
        if content:
            ref.set(content)
        else:
            ref.delete()
        return jsonify(ok=True)

    @app.route("/api/admin/alerts/<alert_id>", methods=["DELETE"])
    @admin_only
    def admin_delete_alert(alert_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", alert_id):
            return fail("Unknown alert.", 400)
        config.db_ref(f"alerts/{alert_id}").delete()
        return jsonify(ok=True)

    @app.route("/api/admin/alerts", methods=["DELETE"])
    @admin_only
    def admin_delete_all_alerts():
        config.db_ref("alerts").delete()
        return jsonify(ok=True)

    @app.route("/api/admin/banner", methods=["DELETE"])
    @admin_only
    def admin_remove_banner():
        config.db_ref("active_alerts").delete()
        return jsonify(ok=True)

    @app.route("/api/admin/status")
    @admin_only
    def admin_status():
        with state_lock:
            reading = monitor_state.get("last_reading") or {}
            connected = bool(monitor_state.get("arduino_connected"))
            firebase_ok = bool(monitor_state.get("firebase_ok"))
            last_error = monitor_state.get("last_error")
        return jsonify(ok=True, connected=connected, firebase_ok=firebase_ok, last_error=last_error,
                       water_level=reading.get("water_level"),
                       flood_status=reading.get("flood_status"),
                       updated=reading.get("last_updated"))

    @app.route("/api/admin/gate", methods=["POST"])
    @admin_only
    def admin_gate():
        action = (request.get_json(silent=True) or {}).get("action")
        if action not in GATE_COMMANDS:
            return fail("Unknown gate command.", 400)
        with state_lock:
            if not monitor_state.get("arduino_connected"):
                return fail("The Arduino is not connected.", 409)
            # hakathon.py sends it to the Arduino on its next loop
            monitor_state["pending_command"] = GATE_COMMANDS[action]
        return jsonify(ok=True)

    @app.route("/api/admin/test-alert", methods=["POST"])
    @admin_only
    def admin_start_test_alert():
        # Only the live banner: a drill never goes into the alert history
        config.db_ref("active_alerts/test").set({
            "test": True,
            "severity": "DANGER",
            "message": "This is only a test of the alarm. There is no real flooding.",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "timestamp_ms": int(time.time() * 1000),
        })
        notify.send("TEST: not a real flood", "This is only a test of the alarm.")
        return jsonify(ok=True)

    @app.route("/api/admin/test-alert", methods=["DELETE"])
    @admin_only
    def admin_stop_test_alert():
        config.db_ref("active_alerts/test").delete()
        return jsonify(ok=True)

    @app.route("/api/admin/alerts.csv")
    @admin_only
    def admin_download_alerts():
        alerts = (config.db_ref("alerts").get() or {}).values()
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Date and time", "Severity", "Water level %", "Message"])
        for alert in sorted(alerts, key=lambda item: item.get("timestamp_ms", 0)):
            writer.writerow([alert.get(k, "") for k in ("timestamp", "severity", "water_level", "message")])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=flood-alerts.csv"})

    @app.route("/api/admin/users")
    @admin_only
    def admin_users():
        users = config.db_ref("users").get() or {}
        return jsonify(ok=True, users=[public_profile(name, user) for name, user in sorted(users.items())])

    @app.route("/api/admin/users/<username>", methods=["DELETE"])
    @admin_only
    def admin_delete_user(username):
        if not re.fullmatch(r"[a-z0-9_]{3,20}", username):
            return fail("Unknown user.", 400)
        config.db_ref(f"users/{username}").delete()
        return jsonify(ok=True)

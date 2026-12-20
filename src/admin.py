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

import db as config
import notify
from accounts import public_profile

CONTENT_PATH = "system_status/site_content"
# field name -> longest text allowed
CONTENT_FIELDS = {"title": 60, "tagline": 120, "announcement": 300}

# What the Arduino sketch understands: close the gate, open it, or go back to automatic
GATE_COMMANDS = {"close": "C", "open": "O", "auto": "A"}

# The website (Fly.io) and the Arduino (your laptop) are different computers, so the
# gate command is passed through Firebase. hakathon.py on the laptop picks it up.
GATE_COMMAND_PATH = "commands/gate"
LAPTOP_ONLINE_WITHIN_MS = 30000   # the laptop program is "running" if it checked in this recently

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

    def laptop_state():
        """Read what the laptop program reported to Firebase (works from any server)."""
        status = config.db_ref("system_status").get() or {}
        seen = status.get("backend_last_seen_ms") or 0
        online = bool(status.get("backend_running")) and (time.time() * 1000 - seen) < LAPTOP_ONLINE_WITHIN_MS
        return status, online, online and bool(status.get("arduino_connected"))

    @app.route("/api/admin/status")
    @admin_only
    def admin_status():
        status, laptop_online, connected = laptop_state()
        reading = config.db_ref("sensor_data/latest").get() or {}
        with state_lock:
            last_error = monitor_state.get("last_error")
        last_gate = status.get("last_gate_command") or {}
        return jsonify(ok=True, connected=connected, backend_online=laptop_online,
                       firebase_ok=True, last_error=last_error,
                       water_level=reading.get("water_level"),
                       flood_status=reading.get("flood_status"),
                       updated=reading.get("last_updated"),
                       gate_action=last_gate.get("action"), gate_time=last_gate.get("time"))

    @app.route("/api/admin/gate", methods=["POST"])
    @admin_only
    def admin_gate():
        action = (request.get_json(silent=True) or {}).get("action")
        if action not in GATE_COMMANDS:
            return fail("Unknown gate command.", 400)
        _, laptop_online, connected = laptop_state()
        if not laptop_online:
            return fail("The laptop program is not running. Start it with: python src/hakathon.py", 409)
        if not connected:
            return fail("The Arduino is not connected to the laptop. Check the USB cable.", 409)
        # hakathon.py (on the laptop) reads this within a second and sends it to the Arduino
        config.db_ref(GATE_COMMAND_PATH).set({
            "action": action,
            "command": GATE_COMMANDS[action],
            "timestamp_ms": int(time.time() * 1000),
        })
        return jsonify(ok=True)

    @app.route("/api/admin/test-alert", methods=["POST"])
    @admin_only
    def admin_start_test_alert():
        # Only the live banner: a drill never goes into the alert history
        title, body, severity = notify.current_message()
        config.db_ref("active_alerts/test").set({
            "test": True,
            "severity": severity,
            "message": body,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "timestamp_ms": int(time.time() * 1000),
        })
        notify.send(title, body)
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

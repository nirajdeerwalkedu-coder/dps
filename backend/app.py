"""
app.py  -  the website part (Flask)
====================================

This file only serves the dashboard and two small API routes.
The live sensor data does NOT go through here: the browser reads it
straight from Firebase using live listeners.

Routes:
  GET  /                   -> the dashboard (templates/index.html)
  GET  /api/status         -> backend status as JSON (used by the System Status card)
  POST /api/alerts/clear   -> clears the alert history (needs the PIN from .env)
  GET  /admin              -> the admin panel (see admin.py)

Start the whole project with:   python hakathon.py
(Running "python app.py" also works - it just starts hakathon.py for you.)
"""

import threading

from flask import Flask, jsonify, render_template, request

import firebase_config as config
from accounts import register_accounts
from admin import check_pin, register_admin
from notify import register_push


def create_app(monitor_state, state_lock=None):
    """Build the Flask app. monitor_state is shared with hakathon.py."""
    if state_lock is None:
        state_lock = threading.Lock()

    # templates/ and static/ are in the main project folder, not in backend/
    app = Flask(
        __name__,
        template_folder=str(config.PROJECT_FOLDER / "templates"),
        static_folder=str(config.PROJECT_FOLDER / "static"),
    )

    @app.route("/")
    def dashboard():
        web_config = config.WEB_FIREBASE_CONFIG
        missing = [key for key in ("apiKey", "databaseURL", "projectId") if not web_config.get(key)]
        return render_template(
            "index.html",
            firebase_web_config=web_config,
            missing_web_settings=missing,
        )

    @app.route("/api/status")
    def api_status():
        with state_lock:
            status = {
                "backend_running": monitor_state["backend_running"],
                "arduino_connected": monitor_state["arduino_connected"],
                "serial_port": monitor_state["serial_port"],
                "firebase_ok": monitor_state["firebase_ok"],
                "last_reading_time": monitor_state["last_reading_time"],
                "readings_received": monitor_state["readings_received"],
                "alerts_created": monitor_state["alerts_created"],
                "last_error": monitor_state["last_error"],
            }
        return jsonify(status)

    @app.route("/api/alerts/clear", methods=["POST"])
    def api_clear_alerts():
        # The website is not allowed to delete data in Firebase (see the
        # security rules), so clearing goes through the Python server,
        # which checks a PIN first.
        body = request.get_json(silent=True) or {}
        problem = check_pin(body.get("pin", ""))   # same PIN and lock-out as /admin
        if problem:
            return jsonify(ok=False, error=problem[0]), problem[1]

        try:
            config.db_ref("alerts").delete()
        except Exception as error:
            return jsonify(ok=False, error=f"Firebase error: {error}"), 500

        print("[web]    INFO    Alert history cleared from the dashboard.", flush=True)
        return jsonify(ok=True)

    register_admin(app, monitor_state, state_lock)
    register_accounts(app)
    register_push(app)
    return app


if __name__ == "__main__":
    # Lets you start the project with "python app.py" as well.
    import hakathon
    hakathon.main()

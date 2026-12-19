"""
app.py  -  the website (Flask)

  /login          users sign in or create an account (compulsory)
  /               home: am I safe, alarm setup, weather, check-in
  /monitor        the flood monitor: tank, chart and alert history
  /admin/login    separate sign-in for the admin
  /admin          the admin panel (see admin.py)

Start the whole project with:   python hakathon.py
"""

import secrets
import threading
from datetime import timedelta

from flask import Flask, redirect, render_template, request, session

import firebase_config as config
from accounts import register_accounts
from admin import register_admin
from notify import register_push

USER_PAGES = ("/", "/monitor", "/account")


def secret_key():
    """Kept in secrets/ so people stay signed in when the server restarts."""
    path = config.PROJECT_FOLDER / "secrets" / "session_key"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


def create_app(monitor_state, state_lock=None):
    """Build the Flask app. monitor_state is shared with hakathon.py."""
    if state_lock is None:
        state_lock = threading.Lock()

    # PROJECT_FOLDER is the folder above src/
    app = Flask(
        __name__,
        template_folder=str(config.PROJECT_FOLDER / "src" / "templates"),
        static_folder=str(config.PROJECT_FOLDER / "src" / "static"),
    )
    app.secret_key = secret_key()
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=30))

    @app.before_request
    def require_login():
        if request.path in USER_PAGES and not session.get("user"):
            return redirect("/login")
        if request.path.startswith("/api/push/") and not session.get("user"):
            return {"ok": False, "error": "Please sign in."}, 401

    @app.route("/login")
    def login_page():
        return redirect("/") if session.get("user") else render_template("login.html")

    @app.route("/")
    def home():
        return render_template("home.html", firebase_web_config=config.WEB_FIREBASE_CONFIG)

    @app.route("/monitor")
    def monitor():
        return render_template("monitor.html", firebase_web_config=config.WEB_FIREBASE_CONFIG)

    register_admin(app, monitor_state, state_lock)
    register_accounts(app)
    register_push(app)
    return app


if __name__ == "__main__":
    # Lets you start the project with "python app.py" as well.
    import hakathon
    hakathon.main()

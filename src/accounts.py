"""
accounts.py  -  user accounts (http://127.0.0.1:5000/account)

Users are saved in Firebase under users/<username>. The security rules do not
let browsers read that path, so only this Python server can see it.
Passwords are never stored, only a salted hash of them.
"""

import re
import time

from flask import jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

import firebase_config as config
import weather

USERNAME_RULE = re.compile(r"[a-z0-9_]{3,20}")
MIN_PASSWORD = 8
PROFILE_FIELDS = {"name": 60, "email": 100, "area": 80}   # name -> longest allowed

MAX_WRONG = 5
LOCK_SECONDS = 300
failed = {}   # (visitor address, username) -> (wrong tries, time of the last one)


def fail(message, status=400):
    return jsonify(ok=False, error=message), status


def public_profile(username, user):
    """Everything about a user except the password hash."""
    keys = ("name", "email", "area", "created", "last_login", "safety", "safety_note", "safety_time")
    return dict({key: user.get(key, "") for key in keys}, username=username)


def read_profile(body):
    """Return (profile, None) or (None, error message)."""
    profile = {key: str(body.get(key, "")).strip() for key in PROFILE_FIELDS}
    for key, limit in PROFILE_FIELDS.items():
        if len(profile[key]) > limit:
            return None, f"'{key}' is longer than {limit} characters."
    missing = [key for key, value in profile.items() if not value]
    if missing:
        return None, "Please fill in: " + ", ".join("your " + key for key in missing) + "."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", profile["email"]):
        return None, "That email address does not look right."
    try:
        place = weather.find_place(profile["area"])
        if not place:
            return None, "We could not find that place. Enter a town or city name."
        profile["place"] = place
    except OSError:
        profile["place"] = None   # weather service unreachable: look it up later
    return profile, None


def now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def current_user():
    """(username, record) of the signed-in visitor, or (None, None)."""
    username = session.get("user")
    user = config.db_ref(f"users/{username}").get() if username else None
    if username and not user:
        session.pop("user", None)   # the account was deleted
    return (username, user) if user else (None, None)


def register_accounts(app):
    @app.errorhandler(500)
    def server_problem(error):
        return fail("Server or Firebase problem. Please try again.", 500)

    @app.route("/account")
    def account_page():
        return render_template("account.html")

    def signed_in_reply(username, user):
        session["user"] = username
        session.permanent = True
        return jsonify(ok=True, user=public_profile(username, user))

    @app.route("/api/me")
    def me():
        username, user = current_user()
        if not user:
            return jsonify(ok=True, user=None)
        return signed_in_reply(username, user)

    @app.route("/api/signup", methods=["POST"])
    def signup():
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip().lower()
        password = str(body.get("password", ""))
        if not USERNAME_RULE.fullmatch(username):
            return fail("Username: 3 to 20 letters, numbers or _.")
        if not MIN_PASSWORD <= len(password) <= 100:
            return fail(f"Password must be at least {MIN_PASSWORD} characters.")
        profile, error = read_profile(body)
        if error:
            return fail(error)

        ref = config.db_ref(f"users/{username}")
        if ref.get():
            return fail("That username is taken.", 409)
        user = dict(profile, password_hash=generate_password_hash(password),
                    created=now_text(), last_login=now_text())
        ref.set(user)
        return signed_in_reply(username, user)

    @app.route("/api/login", methods=["POST"])
    def login():
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip().lower()
        key = (request.remote_addr, username)
        tries, last = failed.get(key, (0, 0))
        if time.time() - last > LOCK_SECONDS:
            tries = 0
        if tries >= MAX_WRONG:
            return fail("Too many wrong passwords. Wait 5 minutes.", 429)

        user = config.db_ref(f"users/{username}").get() if USERNAME_RULE.fullmatch(username) else None
        if not user or not check_password_hash(user["password_hash"], str(body.get("password", ""))):
            failed[key] = (tries + 1, time.time())
            return fail("Wrong username or password.", 401)

        failed.pop(key, None)
        user["last_login"] = now_text()
        config.db_ref(f"users/{username}").update({"last_login": user["last_login"]})
        return signed_in_reply(username, user)

    @app.route("/api/logout", methods=["POST"])
    def logout():
        session.pop("user", None)
        return jsonify(ok=True)

    @app.route("/api/account", methods=["POST"])
    def update_account():
        username, user = current_user()
        if not user:
            return fail("Please sign in again.", 401)
        profile, error = read_profile(request.get_json(silent=True) or {})
        if error:
            return fail(error)
        config.db_ref(f"users/{username}").update(profile)
        return jsonify(ok=True)

    @app.route("/api/weather")
    def user_weather():
        username, user = current_user()
        if not user:
            return fail("Sign in to see the weather for your area.", 401)
        try:
            place = user.get("place")
            if not place:
                place = weather.find_place(user.get("area") or "") if user.get("area") else None
                if not place:
                    return fail("Add your town or city to your account.", 404)
                config.db_ref(f"users/{username}").update({"place": place})
            return jsonify(ok=True, **weather.forecast(place))
        except (OSError, KeyError, ValueError):
            return fail("The weather service is not available right now.", 502)

    @app.route("/api/safety", methods=["POST"])
    def safety_check_in():
        username, user = current_user()
        if not user:
            return fail("Sign in first, then send your status.", 401)
        body = request.get_json(silent=True) or {}
        if body.get("status") not in ("safe", "help"):
            return fail("Unknown status.")
        config.db_ref(f"users/{username}").update({
            "safety": body["status"], "safety_note": str(body.get("note", "")).strip()[:200],
            "safety_time": now_text()})
        return jsonify(ok=True)

    @app.route("/api/account", methods=["DELETE"])
    def delete_account():
        username, user = current_user()
        if not user:
            return fail("Please sign in again.", 401)
        body = request.get_json(silent=True) or {}
        if not check_password_hash(user["password_hash"], str(body.get("password", ""))):
            return fail("Wrong password.", 403)
        config.db_ref(f"users/{username}").delete()
        session.pop("user", None)
        return jsonify(ok=True)

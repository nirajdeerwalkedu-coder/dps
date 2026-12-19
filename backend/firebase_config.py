"""
firebase_config.py
------------------
Everything about settings and Firebase lives in this file.

- Settings are read from the .env file in the main project folder
  (copy .env.example to .env and fill it in).
- The Firebase service account JSON is a SECRET key. It is only used
  here, on the Python server. It is never sent to the website.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
import firebase_admin
from firebase_admin import credentials, db

# The main project folder (one level above this "backend" folder)
PROJECT_FOLDER = Path(__file__).resolve().parent.parent

# Load the .env file from the main project folder
load_dotenv(PROJECT_FOLDER / ".env")


def get_setting(name, default=None):
    """Read one setting from .env. Empty values count as missing."""
    value = os.getenv(name, "").strip()
    if value == "":
        return default
    return value


# ---------- Server-side settings (private) ----------
FIREBASE_CREDENTIALS_PATH = get_setting("FIREBASE_CREDENTIALS_PATH")
FIREBASE_DATABASE_URL = get_setting("FIREBASE_DATABASE_URL")

SERIAL_PORT = get_setting("SERIAL_PORT", "AUTO")        # e.g. COM3, or AUTO
SERIAL_BAUD_RATE = int(get_setting("SERIAL_BAUD_RATE", "9600"))
CLEAR_ALERTS_PIN = get_setting("CLEAR_ALERTS_PIN")       # needed to clear alert history
FLASK_PORT = int(get_setting("FLASK_PORT", "5000"))

# ---------- Flood settings (used when your Arduino only sends a number) ----------
WATER_RAW_DRY = float(get_setting("WATER_RAW_DRY", "0"))       # raw value with the sensor dry
WATER_RAW_FULL = float(get_setting("WATER_RAW_FULL", "600"))    # raw value fully dipped
FLOOD_WARNING_PERCENT = int(get_setting("FLOOD_WARNING_PERCENT", "40"))
FLOOD_DANGER_PERCENT = int(get_setting("FLOOD_DANGER_PERCENT", "70"))
FLOOD_HYSTERESIS_PERCENT = int(get_setting("FLOOD_HYSTERESIS_PERCENT", "5"))
CONFIRM_READINGS = int(get_setting("CONFIRM_READINGS", "3"))    # same level N readings in a row before it counts

# How many NORMAL readings in a row before a flood alert counts as "over"
RESET_AFTER_NORMAL_READINGS = int(get_setting("RESET_AFTER_NORMAL_READINGS", "5"))

# ---------- Website settings (public, safe to show in the browser) ----------
# These come from Firebase Console > Project settings > Your apps > Web app.
# They are NOT secret: they only say which Firebase project to talk to.
# The database security rules decide what the website is allowed to do.
WEB_FIREBASE_CONFIG = {
    "apiKey": get_setting("WEB_API_KEY", ""),
    "authDomain": get_setting("WEB_AUTH_DOMAIN", ""),
    "databaseURL": FIREBASE_DATABASE_URL or "",
    "projectId": get_setting("WEB_PROJECT_ID", ""),
    "appId": get_setting("WEB_APP_ID", ""),
}


class FirebaseSetupError(Exception):
    """Raised when Firebase settings are missing or wrong."""


def connect_to_firebase():
    """Start the Firebase Admin SDK. Call this once when the program starts."""
    if firebase_admin._apps:
        return  # already connected

    if not FIREBASE_DATABASE_URL:
        raise FirebaseSetupError(
            "FIREBASE_DATABASE_URL is missing in .env\n"
            "  Copy it from Firebase Console > Realtime Database (the link at the top)."
        )
    if not FIREBASE_CREDENTIALS_PATH:
        raise FirebaseSetupError(
            "FIREBASE_CREDENTIALS_PATH is missing in .env\n"
            "  It should point to your service account JSON file."
        )

    key_path = Path(FIREBASE_CREDENTIALS_PATH)
    if not key_path.is_absolute():
        key_path = PROJECT_FOLDER / key_path   # relative paths start at the project folder
    if not key_path.exists():
        raise FirebaseSetupError(
            f"Service account file not found: {key_path}\n"
            "  Download it from Firebase Console > Project settings > Service accounts."
        )

    try:
        cred = credentials.Certificate(str(key_path))
    except ValueError as error:
        raise FirebaseSetupError(f"The service account file is not valid: {error}")

    # httpTimeout: give up on a slow internet request after 10 seconds
    # instead of freezing the whole program.
    firebase_admin.initialize_app(cred, {
        "databaseURL": FIREBASE_DATABASE_URL,
        "httpTimeout": 10,
    })


def db_ref(path):
    """Shortcut: get a reference to a place in the Realtime Database."""
    return db.reference(path)

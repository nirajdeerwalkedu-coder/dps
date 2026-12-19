"""
web_only.py - starts ONLY the website (used on the Fly.io server).

The Arduino and the sensor loop stay on the laptop (python src/hakathon.py).
Both talk to the same Firebase project, so this site shows the live readings.
"""

import db as config
import hakathon  # only used for its shared state objects; nothing starts on import
from app import create_app

if __name__ == "__main__":
    config.connect_to_firebase()
    web_app = create_app(hakathon.monitor_state, hakathon.state_lock)
    web_app.run(host="0.0.0.0", port=config.FLASK_PORT, debug=False, use_reloader=False)

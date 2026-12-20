![Flood Alert](assets/logo.svg)

# Flood Monitoring and Early Warning System

**Team Deerwalk:** Shuprabh S. Bhanddari, Niraj Bhandari, Noble Kshetri, Prabesh Gurung

> A school hackathon prototype that measures water at one spot. It is **not** a certified flood warning system. In a real emergency, follow official warnings.

## Problem
Late flood warnings leave people little time to protect homes, roads, crops and lives.

## Solution
An Arduino UNO reads a water level sensor, sounds a buzzer and closes a gate. A Python server uploads each reading to Firebase, and a website warns signed-in users.

![Dashboard](docs/screenshots/dashboard.png)

## Features
- Warning above 30%, danger and gate closing at 50%
- Siren, vibration and browser notifications (lock screen notifications need `https://`; on iPhone, add the site to the Home Screen first)
- Water level on the home page: tank, trend, rise speed and alert history
- Weather forecast for each user's town, and an "I am safe / I need help" check-in
- PIN-protected admin panel: alerts, announcements, users, gate control, test alarm

## Project structure
| Path | What is in it |
|---|---|
| `src/` | `app.py` (web), `hakathon.py` (sensor reader), `web_only.py` (online copy), `classify.py`, `db.py` and `static/` |
| `hardware/` | Firmware, bill of materials and wiring diagram |
| `docs/` | Architecture, AI usage, sprint log and screenshots |
| `tests/` | Automated tests (no hardware or Firebase needed) |
| `tools/` | Sensor simulator |

## Quick start
Needs Python 3.10 or newer, a Firebase project with Realtime Database, and an Arduino UNO.

```powershell
git clone https://github.com/ItsSuprav/Deerwalk.git
cd Deerwalk
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
mkdir secrets
notepad .env   # paste the settings below
```

1. Publish `src/database.rules.json` in Firebase Console > Realtime Database > Rules.
2. Save your service account key as `secrets/serviceAccountKey.json`. Never commit it.
3. Set `CLEAR_ALERTS_PIN` (the admin PIN) in `.env` to at least 8 characters.
4. Upload `hardware/firmware/flood_alert.ino` with the Arduino IDE (let it create the sketch folder), then close the Serial Monitor.
5. Run `python src/hakathon.py` and open http://127.0.0.1:5000. Admin: `/admin`.

### Settings (`.env`)
Never commit this file.
```ini
FIREBASE_CREDENTIALS_PATH=secrets/serviceAccountKey.json
FIREBASE_DATABASE_URL=https://your-project-id-default-rtdb.firebaseio.com
SERIAL_PORT=AUTO
SERIAL_BAUD_RATE=9600
CLEAR_ALERTS_PIN=change-me
WATER_RAW_DRY=0
WATER_RAW_FULL=600
FLOOD_WARNING_PERCENT=30
FLOOD_DANGER_PERCENT=70
FLOOD_HYSTERESIS_PERCENT=5
CONFIRM_READINGS=3
RESET_AFTER_NORMAL_READINGS=5
FLASK_PORT=5000
WEB_API_KEY=
WEB_AUTH_DOMAIN=your-project-id.firebaseapp.com
WEB_PROJECT_ID=your-project-id
WEB_APP_ID=
```

## Online copy (Fly.io)
`Dockerfile` and `fly.toml` run the website only. The laptop with the Arduino still runs `python src/hakathon.py`; both use the same Firebase project. Set `FIREBASE_KEY_JSON`, `FIREBASE_DATABASE_URL`, `CLEAR_ALERTS_PIN` and the `WEB_` values as Fly secrets, then run `fly deploy`.

## Tests and simulator
```powershell
python -m pytest
python tools/simulate_sensor.py
```

## Limits
- Exposed sensor strips corrode in water. Dry the sensor after use.
- The laptop must stay on, with power and internet.
- Pages use plain `http` on the local network, so do not reuse important passwords.

## Gate control and alert wording (how it works now)

The website on Fly.io and the Arduino on your laptop are different computers, so the admin
buttons (Close gate / Open gate / Automatic) leave a command in Firebase at `commands/gate`.
`python src/hakathon.py` on the laptop reads it within a second and sends it to the Arduino.
Commands older than 15 seconds are ignored, and the admin page says so if the laptop program
is not running or the Arduino is not plugged in.

Alarm wording: "Danger ahead, keep to high ground." when there is a flood risk, and "Normal."
when the water level is 0%. The admin "Send test alert" uses the current water level.

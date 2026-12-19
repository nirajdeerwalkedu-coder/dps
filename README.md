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
- Siren, vibration and browser notifications (closed-page notifications need `https://`)
- Flood monitor with water tank, trend, rise speed and alert history
- Weather forecast for each user's town, and an "I am safe / I need help" check-in
- PIN-protected admin panel: alerts, announcements, users, gate control, test alarm

## Project structure
| Path | What is in it |
|---|---|
| `src/` | Python server, web pages (`templates/`) and assets (`static/`) |
| `hardware/` | Firmware, bill of materials and wiring diagram |
| `docs/` | Architecture, AI usage, sprint log, brief and screenshots |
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
Copy-Item .env.example .env   # then fill it in
```

1. Publish `database.rules.json` in Firebase Console > Realtime Database > Rules.
2. Save your service account key as `secrets/serviceAccountKey.json`. Never commit it.
3. Set `CLEAR_ALERTS_PIN` (the admin PIN) in `.env` to at least 8 characters.
4. Upload `hardware/firmware/flood_sensor/flood_sensor.ino` with the Arduino IDE, then close the Serial Monitor.
5. Run `python src/hakathon.py` and open http://127.0.0.1:5000. Admin: `/admin`.

## Tests and simulator
```powershell
python -m pytest
python tools/simulate_sensor.py
```

## Limits
- Exposed sensor strips corrode in water. Dry the sensor after use.
- The laptop must stay on, with power and internet.
- Pages use plain `http` on the local network, so do not reuse important passwords.

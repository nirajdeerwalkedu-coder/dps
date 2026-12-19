Title: **Flood Monitoring and Early Warning System with Live Web Dashboard**

Team Name: Deerwalk
Team Members:
1.Shuprabh S. Bhanddari
2.Niraj Bhandari
3.Noble Kshetri
4.Prabesh Gurung

Problem:
Floods are one of the major natural disasters that can cause damage to homes, roads, agriculture, and human lives. In many areas, people do not receive warnings early enough to take safety precautions.

Solution:
This system helps people become aware of possible flooding and take safety precautions earlier.

Tech Devices used in this Project:
1.Arduino Uno
2.LED
3.Servo Motor
4.Water Level Sensor 
5.Buzzer
6.Jumper Wires
7.Breadboard
8.USB cable

Hardware: All components listed above, jumper wires, a breadboard, and a USB cable to connect the Arduino Uno to your computer.
Software:
1.Arduino IDE
2.A modern web browser (for viewing the Live Web Dashboard)


---

# Flood Alert Hub: website + database
## For your own Arduino flood sensor code

A Grade 9 hackathon project. Your Arduino UNO reads a water level sensor, a Python program on the laptop uploads the readings to Firebase Realtime Database, and a website shows the live water level and flood alerts.

```
 Water sensor ──► Arduino UNO ──(JSON, 9600 baud)──► hakathon.py ──► Firebase ──► Website
                  (decides NORMAL /   USB cable     (checks data,   internet   (live listeners,
                   WARNING / DANGER)                  makes alerts)              red alert banner)
```

> **Note:** this is a school prototype that measures water at one spot. It is not a certified flood warning system. In a real emergency, follow official warnings.

---

## What is in each file

| File | What it does |
|---|---|
| `backend/hakathon.py` | **Main program.** Reads the Arduino over USB, checks each reading, uploads it to Firebase, makes flood alerts (no duplicates), handles unplugging and reconnecting, and starts the website. |
| `backend/app.py` | The Flask web server: serves the dashboard, `/api/status`, and `/api/alerts/clear`. |
| `backend/firebase_config.py` | Loads settings from `.env` and connects the Firebase Admin SDK. |
| `backend/requirements.txt` | Python libraries to install. |
| `templates/index.html` | The dashboard page. |
| `static/css/style.css` | Dashboard design (white and blue). |
| `static/js/dashboard.js` | Connects the page to Firebase and updates everything live. |
| `static/sounds/alert.wav` | Alarm sound (plays only after you turn sound on). |
| `database.rules.json` | Firebase security rules (paste into the Firebase console). |
| `.env.example` | Settings template. Copy it to `.env` and fill it in. |
| `secrets/` | Put your Firebase service account JSON here. Ignored by git. |
| `.gitignore` | Stops `.env`, keys and `.venv` from going to GitHub. |

---

## Part 1: What your Arduino must send

You keep your own Arduino code. It only needs to send the water sensor value over USB with `Serial.begin(9600)`, **one reading per line**. Any of these work:

| Your sketch prints | What the Python program does |
|---|---|
| `350` (e.g. `Serial.println(analogRead(A0));`) | Treats it as the raw value (0-1023), turns it into a percent, decides NORMAL / WARNING / DANGER. |
| `Water level: 350` | Same. It takes the last number on the line. |
| `{"water_raw":350}` | Same. |
| `{"water_level":52}` | Uses 52 % directly. |
| `{"water_level":52,"flood_status":"WARNING"}` | Uses your Arduino's own status. |

Text-only lines like `Starting...` are ignored.

**If your JSON uses other names** (for example `{"wl":350}`), open `backend/hakathon.py` and add the name to `RAW_FIELD_NAMES` (raw value) or `PERCENT_FIELD_NAMES` (percent). That's the only place to change.

**Calibrate:** in the Arduino IDE Serial Monitor, note the number with the sensor dry and when fully dipped. Put them in `.env` as `WATER_RAW_DRY` and `WATER_RAW_FULL`. The warning and danger lines are `FLOOD_WARNING_PERCENT` (40) and `FLOOD_DANGER_PERCENT` (70) in `.env`.

**False alarms:** a new level must repeat `CONFIRM_READINGS` (3) readings in a row before it counts, and the water must drop 5 % below a line before the level goes down.

**Speed:** about one reading per second is ideal (`delay(1000);` in your `loop()`). Much faster just fills Firebase with writes.

---

## Part 2: Python backend

- `hakathon.py` is the program you run. It starts a background thread that reads the USB port, and it starts the website from `app.py`.
- **Alerts are only made when the flood status gets worse** (NORMAL to WARNING, WARNING to DANGER, or NORMAL straight to DANGER). Staying at the same level makes no new alert. Going down from DANGER to WARNING makes no new alert either. An alert only resets after **5 NORMAL readings in a row** (`RESET_AFTER_NORMAL_READINGS` in `.env`). This is how it avoids hundreds of duplicate alerts.
- If the backend restarts while a flood alert is still active, it reads `active_alerts` back from Firebase, so it doesn't repeat the same alert.
- **Arduino unplugged:** it prints a clear error, sets `arduino_connected: false` in Firebase, and tries again every 3 seconds. It **never sends made-up readings**. The website shows the last real reading with a note that it is old.
- If no data arrives for 15 seconds, it treats the Arduino as disconnected and reconnects (this catches a wrong sketch or wrong baud rate).
- Firebase or internet problems are printed as errors but don't crash the program.

### Database layout
```json
{
  "sensor_data": {
    "latest": {
      "water_level": 52, "water_raw": 310, "flood_status": "WARNING",
      "last_updated": "2026-12-19 11:12:05", "last_updated_ms": 1797657125000
    }
  },
  "alerts": {
    "-Nx...pushId": {
      "hazard": "FLOOD", "severity": "DANGER",
      "message": "Water level reached 76% (danger line is 70%). Possible flooding...",
      "timestamp": "2026-12-19 11:11:58", "timestamp_ms": 1797657118000,
      "water_level": 76
    }
  },
  "active_alerts": {
    "flood": { "...same fields as the alert...": "", "alert_id": "-Nx...pushId" }
  },
  "system_status": {
    "arduino_connected": true, "last_connection": "2026-12-19 11:02:40", "serial_port": "COM4",
    "backend_running": true, "backend_last_seen": "2026-12-19 11:12:06", "backend_last_seen_ms": 1797657126000,
    "arduino_config": { "flood_warning": 40, "flood_danger": 70 }
  }
}
```
- `alerts` is the permanent history. It stays until you clear it with the button on the website (needs the PIN) or delete it in the Firebase console.
- `active_alerts` is what is happening right now. The red banner on the website comes from here.

---

## Part 3: Firebase setup (step by step)

### 3.1 Create the project
1. Go to <https://console.firebase.google.com> and sign in with a Google account.
2. Click **Create a project** (or **Add project**). Name it, for example, `flood-alert-hub`.
3. Google Analytics is not needed. You can turn it off. Click **Create project**.

### 3.2 Create the Realtime Database
1. In the left menu open **Build > Realtime Database** (if you can't see it, check **All products**).
2. Click **Create Database**, pick the location closest to you, and choose **Start in locked mode**.
3. Copy the database link shown at the top (it looks like `https://flood-alert-hub-default-rtdb.firebaseio.com` or `https://...firebasedatabase.app`). This is your `FIREBASE_DATABASE_URL`.

### 3.3 Add the security rules
1. Open the **Rules** tab of the Realtime Database.
2. Delete what is there and paste the contents of `database.rules.json`.
3. Click **Publish**.

What the rules do: anyone with the website can **read** the sensor data, status and alerts, but **nobody can write** from a browser. Only the Python server writes, because the Admin SDK uses the private service account key, which is allowed past the rules. That's also why clearing history goes through the Python server with a PIN.

### 3.4 Get the private service account key (for Python)
1. Click the gear icon > **Project settings** > **Service accounts**.
2. Click **Generate new private key** > **Generate key**. A JSON file downloads.
3. Rename it to `serviceAccountKey.json` and move it into the project's `secrets` folder.

> **This file is like a password to your whole database.** Never put it on GitHub, never send it to anyone, never put it in the website files. `.gitignore` already blocks the `secrets` folder.

### 3.5 Register a web app (for the website)
1. **Project settings > General**, scroll to **Your apps**, click the **`</>`** (Web) icon.
2. Give it a nickname such as `dashboard`. You don't need Firebase Hosting. Click **Register app**.
3. You'll see a `firebaseConfig` block. Copy these values into `.env`:
   - `apiKey` → `WEB_API_KEY`
   - `authDomain` → `WEB_AUTH_DOMAIN`
   - `projectId` → `WEB_PROJECT_ID`
   - `appId` → `WEB_APP_ID`

These web values are **not secret**. They only tell the browser which project to read. The security rules are what protect the database.

### 3.6 Fill in `.env`
```powershell
Copy-Item .env.example .env
notepad .env
```
Fill in `FIREBASE_DATABASE_URL`, the four `WEB_...` values, and change `CLEAR_ALERTS_PIN` to your own PIN.

---

## Part 4: The dashboard

Open it at **http://127.0.0.1:5000** while `hakathon.py` is running.

| Section | What you'll see |
|---|---|
| **A. Header** | Logo and name, **LIVE** indicator (green when a reading arrived in the last 10 s), Arduino status, Firebase status. |
| **C. Alert banner** | Red box when the flood level is DANGER (orange for WARNING): level, date and time, and what was detected. **Hide this message** hides it until a new alert arrives. |
| Sound buttons | **Turn on alarm sound** (browsers block sound until you click something), **Test sound**. |
| **B. Live monitoring** | Flood card: water %, progress bar with warning and danger lines, raw value, warning and danger lines. Last update time. If the data is old, a yellow note says so. |
| **D. Alert history** | All past flood alerts, newest first, with **All / Warning / Danger** filters and counts. **Clear alert history** asks for the PIN from `.env`. |
| **E. System status** | Arduino, Firebase, Python backend (heartbeat every 5 s), last data received, and the latest error message if there is one. |
| **F. About** | What the project does and how it works. |

Everything updates by itself through Firebase listeners. You never need to refresh the page.

---

## Part 5: Installation on Windows 11 (PowerShell)

### 5.1 Install the software
1. **Python 3.10 or newer** from <https://www.python.org/downloads/>. In the installer, tick **"Add python.exe to PATH"**.
2. **Arduino IDE 2** from <https://www.arduino.cc/en/software>.
3. Check Python works (open a new PowerShell window):
   ```powershell
   python --version
   ```

### 5.2 Set up the Python environment
Put the `FloodWebsite` folder somewhere simple, for example `C:\Projects\FloodWebsite`.
```powershell
cd C:\Projects\FloodWebsite

# create the virtual environment
python -m venv .venv

# allow PowerShell to run the activate script (only needed once)
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned

# activate it (you'll see (.venv) at the start of the line)
.\.venv\Scripts\Activate.ps1

# install the libraries
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

### 5.3 Firebase configuration
Do Part 3, then check:
```powershell
Test-Path .\secrets\serviceAccountKey.json   # should print True
Get-Content .env                              # check your values are filled in
```

### 5.4 Upload your Arduino code
Upload your own sketch as usual (make sure it uses `Serial.begin(9600)`). Check the numbers in **Tools > Serial Monitor**, then **close the Serial Monitor**. Only one program can use the COM port at a time.

### 5.5 Find the correct COM port
Any of these works:
- Arduino IDE: **Tools > Port** shows `COM4 (Arduino Uno)`.
- Device Manager: right-click Start > **Device Manager** > **Ports (COM & LPT)**.
- PowerShell (with `.venv` active):
  ```powershell
  python -m serial.tools.list_ports -v
  ```

`SERIAL_PORT=AUTO` in `.env` finds the Arduino automatically. If that doesn't work (some clone boards), write the port yourself, for example `SERIAL_PORT=COM4`.

### 5.6 Calibrate the water sensor
Write the Serial Monitor number with the sensor dry in `WATER_RAW_DRY` and fully dipped in `WATER_RAW_FULL` in `.env`. Restart `hakathon.py` after changing `.env`.

### 5.7 Run the backend
```powershell
cd C:\Projects\FloodWebsite
.\.venv\Scripts\Activate.ps1
cd backend
python hakathon.py
```
You should see:
```
[11:02:38] INFO    Firebase Admin SDK started.
[11:02:38] INFO    Dashboard: open http://127.0.0.1:5000 in your browser
[11:02:38] INFO    Opened COM4 at 9600 baud. Waiting for data...
[11:02:40] INFO    Arduino connected and sending data.
```
Stop it with **Ctrl + C**.

### 5.8 Open the website
```powershell
Start-Process http://127.0.0.1:5000
```
Or type `http://127.0.0.1:5000` into Chrome or Edge.

---

## Part 6: Testing

Do these in order and tick them off. Keep the dashboard open during the tests.

| # | Test | What should happen |
|---|---|---|
| 1 | Upload your sketch and open Serial Monitor (9600) | One water value per line. |
| 2 | Close Serial Monitor, start `hakathon.py`, open the dashboard | Header: LIVE green, Arduino connected, Firebase connected. The water % updates every second. |
| 3 | Check Firebase | In the Firebase console you can watch `sensor_data/latest` change. |
| 4 | Dip the water sensor to about half | After about 1 s: WARNING, **one** WARNING alert in history, orange banner. |
| 5 | Keep it there for 30 seconds | **No** new alerts (no duplicates). |
| 6 | Dip it deeper (past the danger line) | DANGER, red banner, **one** DANGER alert. With sound on, the alarm plays. |
| 7 | Lift it a little so it's just under the danger line | Status stays DANGER until the water is 5 % below the line, then WARNING. No new alert. |
| 8 | Take it out and dry it | Back to NORMAL after a few seconds. The banner disappears. |
| 9 | Dip it again | A new WARNING alert is created (the old one was reset). |
| 10 | Unplug the USB cable | Terminal shows "Arduino disconnected". Dashboard: Arduino disconnected, LIVE turns grey "Not live", yellow note that the numbers are old. **No new readings appear.** |
| 11 | Plug it back in | It reconnects by itself within a few seconds. |
| 12 | Click **Clear alert history**, type a wrong PIN | "Wrong PIN". Nothing is deleted. |
| 13 | Type the correct PIN | History is empty on every open dashboard. |
| 14 | Stop `hakathon.py` with Ctrl + C | Within 15 s the dashboard shows Backend offline and Arduino unknown. |
| 15 | Open the dashboard on a phone (same Wi-Fi, see Troubleshooting) | Layout fits the narrow screen. |

**Tuning:** change `FLOOD_WARNING_PERCENT` and `FLOOD_DANGER_PERCENT` in `.env` and restart `hakathon.py`. The website picks up the new lines automatically.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognized | Reinstall Python and tick **Add python.exe to PATH**, then open a new PowerShell window. |
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, answer `Y`. |
| `ModuleNotFoundError: No module named 'flask'` (or serial, firebase_admin) | The `.venv` is not active. Run `.\.venv\Scripts\Activate.ps1`, then `pip install -r backend\requirements.txt`. |
| `FIREBASE SETUP PROBLEM: ... missing in .env` | You didn't create `.env`, or a value is empty. See Part 3.6. |
| `Service account file not found` | Check the file is at `secrets\serviceAccountKey.json`, or fix `FIREBASE_CREDENTIALS_PATH`. |
| `COM4 is busy. Close the Arduino IDE Serial Monitor` | Close Serial Monitor/Plotter (or the whole IDE) and wait. Python tries again by itself. |
| `No Arduino found` | Check the cable (some cables only charge and don't carry data). Try another USB port. Set `SERIAL_PORT=COM4` (your number) in `.env`. |
| Clone board doesn't show a COM port | It probably uses a CH340 chip. Install the CH340 driver from the board seller, then replug. |
| Upload fails: `avrdude: ser_open(): can't open device` | Python or Serial Monitor is using the port. Stop `hakathon.py` (Ctrl + C) while uploading. |
| `Arduino disconnected: no data for 15 seconds` | Your sketch prints nothing, or uses a baud rate that is not 9600. Use `Serial.begin(9600)`. |
| Dashboard says **Firebase: blocked / permission denied** | Rules are not published. Paste `database.rules.json` into the Rules tab and click **Publish**. |
| Dashboard says **Setup needed** | One of the `WEB_...` values is empty in `.env`. Restart `hakathon.py` after editing `.env`. |
| `Could not write to Firebase ... 401` or `404` | Wrong `FIREBASE_DATABASE_URL`, or the key belongs to another project. |
| Water level stuck at 0 % or 100 % | Calibrate `WATER_RAW_DRY` / `WATER_RAW_FULL` in `.env` (Part 5.6). |
| No sound | Click **Turn on alarm sound** first. Check the laptop volume. Click **Test sound**. |
| Port 5000 already in use | Change `FLASK_PORT=5001` in `.env` and open `http://127.0.0.1:5001`. |
| Want to see it on a phone | The server only listens on the laptop by default (safer). For a demo, change `host="127.0.0.1"` to `host="0.0.0.0"` in `hakathon.py`, allow Python through Windows Firewall, and open `http://<laptop IP>:5000` on the phone (find the IP with `ipconfig`). |

---

## Limits (honest list)
- The water sensor's metal strips slowly corrode in water. Dry it after each test.
- It measures water at one spot only. A real flood warning system uses many sensors along a river plus rain forecasts.
- The laptop has to stay on and connected to the internet for the website to get new data.

"""
hakathon.py  -  MAIN PROGRAM of the Flood Monitoring & Alert Hub
=======================================================================

Run it from the "src" folder with:
    python hakathon.py

What it does:
  1. Connects to Firebase (settings come from the .env file).
  2. Finds the Arduino on a USB (COM) port and reads its JSON lines.
  3. Checks every reading, then uploads it to Firebase.
  4. Creates an alert ONLY when the flood status gets worse
     (NORMAL -> WARNING, or -> DANGER). No duplicate alerts.
  5. Resets the alert only after the readings are back to NORMAL.
  6. If the Arduino is unplugged it says so clearly, keeps trying to
     reconnect, and NEVER makes up fake readings.
  7. Starts the website (app.py) at http://127.0.0.1:5000
"""

import json
import re
import sys
import threading
import time
from datetime import datetime

import serial
from serial.tools import list_ports

import db as config
from classify import FloodClassifier, raw_to_percent
import notify
from db import db_ref, FirebaseSetupError


# ----------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------
VALID_STATUSES = ("NORMAL", "WARNING", "DANGER")
STATUS_RANK = {"NORMAL": 0, "WARNING": 1, "DANGER": 2}

HEARTBEAT_SECONDS = 5          # how often we tell Firebase "backend is alive"
RECONNECT_WAIT_SECONDS = 3     # wait between reconnect tries
NO_DATA_TIMEOUT_SECONDS = 15   # no data for this long = treat Arduino as disconnected
GATE_POLL_SECONDS = 1          # how often we look for a gate command from the website
GATE_COMMAND_MAX_AGE_MS = 15000  # ignore a command older than this (never close a gate "late")

# Known USB chip IDs of Arduino UNO boards and common clones
ARDUINO_USB_VENDOR_IDS = (0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4)  # Arduino, Arduino.org, CH340, FTDI, CP210x


# ----------------------------------------------------------------------
# Shared information about the backend.
# app.py reads this to show "backend status" on the website.
# ----------------------------------------------------------------------
monitor_state = {
    "backend_running": False,
    "arduino_connected": False,
    "serial_port": None,
    "firebase_ok": False,
    "last_reading": None,
    "last_reading_time": None,
    "pending_command": None,    # gate command waiting to be sent to the Arduino
    "readings_received": 0,
    "alerts_created": 0,
    "last_error": None,
    "arduino_config": {},
}
state_lock = threading.Lock()


def update_state(**changes):
    with state_lock:
        monitor_state.update(changes)


def now_text():
    """Current date and time as easy-to-read text."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_ms():
    """Current time in milliseconds (the website uses this to sort/compare)."""
    return int(time.time() * 1000)


def log(message, level="INFO"):
    """Print a message with the time in front. Errors are also saved for the website."""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {level:7} {message}", flush=True)
    if level == "ERROR":
        update_state(last_error=f"{now_text()}  {message}")


# ----------------------------------------------------------------------
# Firebase helpers - an internet problem should never crash the program
# ----------------------------------------------------------------------
def firebase_write(action, path, data=None):
    """
    action: "set", "update", "push" or "delete"
    Returns True (or the new key for push) if it worked, None if it failed.
    """
    try:
        ref = db_ref(path)
        result = True
        if action == "set":
            ref.set(data)
        elif action == "update":
            ref.update(data)
        elif action == "push":
            result = ref.push(data).key
        elif action == "delete":
            ref.delete()
        if not monitor_state["firebase_ok"]:
            log("Firebase is working.")
        update_state(firebase_ok=True)
        return result
    except Exception as error:   # network down, wrong URL, wrong key, ...
        update_state(firebase_ok=False)
        log(f"Could not write to Firebase at '{path}': {error}", "ERROR")
        return None


def firebase_read(path):
    try:
        value = db_ref(path).get()
        update_state(firebase_ok=True)
        return value
    except Exception as error:
        update_state(firebase_ok=False)
        log(f"Could not read Firebase at '{path}': {error}", "ERROR")
        return None


# ----------------------------------------------------------------------
# Alert logic
# ----------------------------------------------------------------------
class FloodAlertTracker:
    """
    Remembers the highest level we already sent an alert for.

    Example for FLOOD:
      NORMAL -> WARNING   : 1 alert (WARNING)
      WARNING -> WARNING  : nothing (no duplicates)
      WARNING -> DANGER   : 1 alert (DANGER)
      DANGER -> WARNING   : nothing (still not safe)
      -> NORMAL x5 in a row : flood is over, ready for a new alert next time
    """

    def __init__(self, hazard):
        self.hazard = hazard            # "FLOOD"
        self.alerted_level = "NORMAL"   # highest level already alerted
        self.normal_count = 0

    def check(self, status, reading):
        if status == "NORMAL":
            if self.alerted_level != "NORMAL":
                self.normal_count += 1
                if self.normal_count >= config.RESET_AFTER_NORMAL_READINGS:
                    log(f"{self.hazard} is back to NORMAL. Alert reset.")
                    self.alerted_level = "NORMAL"
                    self.normal_count = 0
                    firebase_write("delete", f"active_alerts/{self.hazard.lower()}")
            return

        self.normal_count = 0
        if STATUS_RANK[status] > STATUS_RANK[self.alerted_level]:
            create_alert(self.hazard, status, reading)
            self.alerted_level = status


def make_alert_message(severity, reading):
    """Write a short explanation that a person can understand."""
    limits = monitor_state["arduino_config"]
    water = reading["water_level"]

    if severity == "DANGER":
        line = limits.get("flood_danger")
        text = f"{notify.DANGER_TEXT} Water level reached {water}%"
        text += f" (danger line is {line}%)." if line is not None else "."
        return text + " Switch off electricity near water."

    line = limits.get("flood_warning")
    text = f"Water level reached {water}%"
    text += f" (warning line is {line}%)." if line is not None else "."
    return text + " Water is rising. Keep watching and get ready to move."


def create_alert(hazard, severity, reading):
    message = make_alert_message(severity, reading)
    alert = {
        "hazard": hazard,
        "severity": severity,
        "message": message,
        "timestamp": now_text(),
        "timestamp_ms": now_ms(),
        "water_level": reading["water_level"],
    }
    log(f"ALERT  {hazard} {severity}: {message}", "ALERT")
    notify.send(f"{severity}: {hazard.lower()} alert", message)

    # alerts/ = permanent history (stays until someone clears it)
    alert_id = firebase_write("push", "alerts", alert)
    # active_alerts/ = what is happening right now (the red banner on the website)
    firebase_write("set", f"active_alerts/{hazard.lower()}", dict(alert, alert_id=alert_id or ""))

    with state_lock:
        monitor_state["alerts_created"] += 1


def restore_tracker(flood_tracker):
    """
    If the backend restarts while a flood alert is still active, read it back
    from Firebase so we don't send the same alert again.
    """
    active = firebase_read("active_alerts") or {}
    saved = active.get("flood")
    if isinstance(saved, dict) and saved.get("severity") in STATUS_RANK:
        flood_tracker.alerted_level = saved["severity"]
        log(f"Restored active FLOOD alert ({flood_tracker.alerted_level}) from Firebase.")


# ----------------------------------------------------------------------
# Reading and checking Arduino data
# ----------------------------------------------------------------------
# ======================================================================
#  YOUR ARDUINO'S OUTPUT FORMAT
#  This program understands BOTH of these, so most Arduino sketches work
#  without changes:
#
#   1. Plain numbers, one per line (e.g. Serial.println(analogRead(A0));)
#         350
#         Water level: 350
#      -> the number is treated as the RAW sensor value (0-1023) and turned
#         into a percent with WATER_RAW_DRY / WATER_RAW_FULL from .env.
#
#   2. JSON, one object per line, e.g.
#         {"water_raw":350}  or  {"water_level":52}  or
#         {"water_raw":310,"water_level":52,"flood_status":"WARNING"}
#
#  If your sketch uses different names in its JSON, add them to the
#  lists below. That's the ONLY place you need to change.
# ======================================================================
RAW_FIELD_NAMES = ["water_raw", "raw", "value", "sensor", "sensorValue", "water"]
PERCENT_FIELD_NAMES = ["water_level", "level", "percent", "water_percent"]
STATUS_FIELD_NAMES = ["flood_status", "status"]


def parse_line(raw_bytes):
    """Turn one line from the Arduino into a Python dictionary (or None)."""
    text = raw_bytes.decode("utf-8", errors="ignore").strip()
    if text == "":
        return None

    if text.startswith("{"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            log(f"Ignored a broken line from Arduino: {text[:80]}", "WARN")
            return None

    # Plain text: take the LAST number on the line ("Water level: 350" -> 350)
    numbers = re.findall(r"-?\d+(?:\.\d+)?", text)
    if not numbers:
        return None   # a text-only line like "Starting..."
    return {"water_raw": float(numbers[-1])}


def first_field(data, names):
    for name in names:
        if name in data:
            return data[name]
    return None


flood_classifier = FloodClassifier()


def validate_reading(data):
    """
    Pull the water level out of one Arduino message and check it.
    Returns a clean dictionary, or raises ValueError with the reason.
    """
    raw = first_field(data, RAW_FIELD_NAMES)
    percent = first_field(data, PERCENT_FIELD_NAMES)
    status = first_field(data, STATUS_FIELD_NAMES)

    if raw is None and percent is None:
        raise ValueError("no water level value found (see RAW_FIELD_NAMES in hakathon.py)")

    if raw is not None:
        raw = int(float(raw))
        if not 0 <= raw <= 1023:
            raise ValueError(f"raw value out of range 0-1023: {raw}")

    if percent is not None:
        percent = int(float(percent))
        if not 0 <= percent <= 100:
            raise ValueError(f"water level percent out of range: {percent}")
    else:
        percent = raw_to_percent(raw)

    if status is not None and str(status).upper() in VALID_STATUSES:
        status = str(status).upper()          # the Arduino already decided
    else:
        status = flood_classifier.update(percent)   # we decide here

    # The website warns as soon as water is above its warning line, even if the
    # Arduino sketch uses a higher one.
    if status == "NORMAL" and percent > config.FLOOD_WARNING_PERCENT:
        status = "WARNING"

    return {
        "water_raw": raw,
        "water_level": percent,
        "flood_status": status,
        "uptime_ms": int(data.get("uptime_ms", 0) or 0),
    }


def process_reading(reading, flood_tracker):
    """Upload one good reading and check it for alerts."""
    latest = {
        "water_level": reading["water_level"],
        "water_raw": reading["water_raw"],
        "flood_status": reading["flood_status"],
        "arduino_uptime_ms": reading["uptime_ms"],
        "last_updated": now_text(),
        "last_updated_ms": now_ms(),
    }
    firebase_write("set", "sensor_data/latest", latest)

    with state_lock:
        monitor_state["readings_received"] += 1
        monitor_state["last_reading"] = latest
        monitor_state["last_reading_time"] = latest["last_updated"]

    flood_tracker.check(reading["flood_status"], reading)


# ----------------------------------------------------------------------
# Serial port (USB) helpers
# ----------------------------------------------------------------------
def find_arduino_port():
    """Use SERIAL_PORT from .env, or look for an Arduino if it is AUTO."""
    if config.SERIAL_PORT.upper() != "AUTO":
        return config.SERIAL_PORT

    for port in list_ports.comports():
        description = f"{port.description} {port.manufacturer or ''}".lower()
        if port.vid in ARDUINO_USB_VENDOR_IDS or "arduino" in description or "ch340" in description:
            return port.device
    return None


def open_serial():
    """Try to open the Arduino port. Returns a Serial object or None."""
    port_name = find_arduino_port()
    if port_name is None:
        log("No Arduino found. Plug in the USB cable (or set SERIAL_PORT in .env).", "WARN")
        return None
    try:
        connection = serial.Serial(port_name, config.SERIAL_BAUD_RATE, timeout=1)
    except serial.SerialException as error:
        text = str(error)
        if "PermissionError" in text or "Access is denied" in text or "busy" in text.lower():
            log(f"{port_name} is busy. Close the Arduino IDE Serial Monitor/Plotter and try again.", "ERROR")
        elif "FileNotFoundError" in text or "could not open port" in text:
            log(f"{port_name} not found. Check the COM port number in .env and the USB cable.", "ERROR")
        else:
            log(f"Could not open {port_name}: {error}", "ERROR")
        return None

    log(f"Opened {port_name} at {config.SERIAL_BAUD_RATE} baud. Waiting for data...")
    time.sleep(2)                      # opening the port restarts the UNO; give it time
    connection.reset_input_buffer()    # throw away half-finished old lines
    update_state(serial_port=port_name)
    return connection


def mark_arduino_connected():
    update_state(arduino_connected=True, last_error=None)
    log("Arduino connected and sending data.")
    firebase_write("update", "system_status", {
        "arduino_connected": True,
        "last_connection": now_text(),
        "serial_port": monitor_state["serial_port"],
    })


def mark_arduino_disconnected(reason):
    was_connected = monitor_state["arduino_connected"]
    update_state(arduino_connected=False)
    if was_connected:
        log(f"Arduino disconnected: {reason}", "ERROR")
        log("No new readings will be uploaded until it is back. (No fake data is sent.)", "WARN")
    firebase_write("update", "system_status", {
        "arduino_connected": False,
        "last_disconnect": now_text(),
    })


def send_heartbeat():
    firebase_write("update", "system_status", {
        "backend_running": True,
        "backend_last_seen": now_text(),
        "backend_last_seen_ms": now_ms(),
        "arduino_connected": monitor_state["arduino_connected"],
    })


# ----------------------------------------------------------------------
# Gate commands from the website
# The website runs on another computer (Fly.io), so it leaves the command in
# Firebase. This loop picks it up and hands it to the monitor loop below,
# which owns the USB port.
# ----------------------------------------------------------------------
def run_gate_listener(stop_event):
    last_handled = 0
    while not stop_event.is_set():
        command = firebase_read("commands/gate")
        if isinstance(command, dict):
            stamp = int(command.get("timestamp_ms", 0) or 0)
            letter = command.get("command")
            if stamp > last_handled and letter in ("C", "O", "A"):
                last_handled = stamp
                if now_ms() - stamp > GATE_COMMAND_MAX_AGE_MS:
                    log(f"Ignored an old gate command '{letter}'.", "WARN")
                else:
                    with state_lock:
                        monitor_state["pending_command"] = letter
                    firebase_write("update", "system_status", {
                        "last_gate_command": {"action": command.get("action"), "time": now_text()},
                    })
                firebase_write("delete", "commands/gate")
        stop_event.wait(GATE_POLL_SECONDS)


# ----------------------------------------------------------------------
# The monitoring loop (runs in the background while the website runs)
# ----------------------------------------------------------------------
def run_monitor(stop_event):
    update_state(backend_running=True)
    flood_tracker = FloodAlertTracker("FLOOD")
    restore_tracker(flood_tracker)

    # Thresholds for the website's warning/danger lines (from .env).
    # If the Arduino sends its own "config" message, that replaces these.
    default_limits = {"flood_warning": config.FLOOD_WARNING_PERCENT,
                      "flood_danger": config.FLOOD_DANGER_PERCENT}
    update_state(arduino_config=default_limits)
    firebase_write("set", "system_status/arduino_config", default_limits)

    connection = None
    last_heartbeat = 0
    last_data_time = 0

    while not stop_event.is_set():
        # "I'm alive" message for the website every few seconds
        if time.time() - last_heartbeat >= HEARTBEAT_SECONDS:
            send_heartbeat()
            last_heartbeat = time.time()

        # Not connected? Try to connect, then wait a bit if it failed.
        if connection is None:
            connection = open_serial()
            if connection is None:
                update_state(pending_command=None)   # never send an old command later
                mark_arduino_disconnected("not found")
                stop_event.wait(RECONNECT_WAIT_SECONDS)
            else:
                last_data_time = time.time()
            continue

        # Read one line (waits up to 1 second)
        try:
            with state_lock:
                command = monitor_state["pending_command"]
                monitor_state["pending_command"] = None
            if command:
                connection.write(command.encode())
                log(f"Sent gate command '{command}' to the Arduino.")
            raw_line = connection.readline()
        except (serial.SerialException, OSError) as error:
            mark_arduino_disconnected(f"USB connection lost ({error})")
            connection = close_serial(connection)
            continue

        if not raw_line:
            if time.time() - last_data_time > NO_DATA_TIMEOUT_SECONDS:
                mark_arduino_disconnected(
                    f"no data for {NO_DATA_TIMEOUT_SECONDS} seconds "
                    "(check the sketch is uploaded and baud rate is 9600)")
                connection = close_serial(connection)
            continue

        data = parse_line(raw_line)
        if data is None:
            continue

        last_data_time = time.time()
        if not monitor_state["arduino_connected"]:
            mark_arduino_connected()

        message_type = data.get("type", "reading")

        if message_type == "config":
            # Thresholds sent by the Arduino when it starts
            arduino_config = {key: value for key, value in data.items() if key != "type"}
            arduino_config["flood_warning"] = config.FLOOD_WARNING_PERCENT
            update_state(arduino_config=arduino_config)
            firebase_write("set", "system_status/arduino_config", arduino_config)
            log(f"Arduino settings: {arduino_config}")
            continue

        if message_type != "reading":
            continue

        try:
            reading = validate_reading(data)
        except (ValueError, TypeError) as error:
            log(f"Ignored a bad reading ({error})", "WARN")
            continue

        process_reading(reading, flood_tracker)

    # Loop ended (program is closing)
    close_serial(connection)


def close_serial(connection):
    if connection is not None:
        try:
            connection.close()
        except Exception:
            pass
    return None


# ----------------------------------------------------------------------
# Start everything
# ----------------------------------------------------------------------
def main():
    print("=" * 60)
    print(" Flood Sensor - Flood Monitoring & Alert Hub")
    print("=" * 60)

    try:
        config.connect_to_firebase()
    except FirebaseSetupError as error:
        print(f"\nFIREBASE SETUP PROBLEM:\n  {error}\n")
        print("Fix the .env file (see README.md, Quick start) and run again.")
        sys.exit(1)
    log("Firebase Admin SDK started.")

    stop_event = threading.Event()
    monitor_thread = threading.Thread(target=run_monitor, args=(stop_event,), daemon=True)
    monitor_thread.start()
    threading.Thread(target=run_gate_listener, args=(stop_event,), daemon=True).start()

    # The website lives in app.py. We pass it our shared state.
    from app import create_app
    web_app = create_app(monitor_state, state_lock)

    log(f"Dashboard: open http://127.0.0.1:{config.FLASK_PORT} in your browser")
    log("Press Ctrl+C to stop.")
    try:
        web_app.run(host="0.0.0.0", port=config.FLASK_PORT, debug=False, use_reloader=False)
    except KeyboardInterrupt:
        pass
    finally:
        log("Stopping...")
        stop_event.set()
        monitor_thread.join(timeout=5)
        firebase_write("update", "system_status", {
            "backend_running": False,
            "arduino_connected": False,
            "backend_last_seen": now_text(),
            "backend_last_seen_ms": now_ms(),
        })
        update_state(backend_running=False, arduino_connected=False)
        log("Backend stopped. Goodbye!")


if __name__ == "__main__":
    main()

/* =========================================================
   Flood Alert Hub - dashboard.js
   Reads LIVE data from Firebase Realtime Database.
   There is no fake or demo data in this file.
   ========================================================= */

import { initializeApp } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js";
import {
  getDatabase,
  ref,
  onValue,
  query,
  limitToLast,
} from "https://www.gstatic.com/firebasejs/13.4.0/firebase-database.js";

// ---------- Settings ----------
const DATA_OLD_AFTER_SECONDS = 10;     // reading older than this = "not live"
const BACKEND_OLD_AFTER_SECONDS = 15;  // backend sends a heartbeat every 5 s
const HISTORY_LIMIT = 100;             // how many alerts to show

// ---------- What we know right now ----------
let latestReading = null;
let systemStatus = null;
let activeAlerts = {};
let allAlerts = [];
let firebaseConnected = false;
let currentFilter = "ALL";
let soundOn = false;
let firstActiveAlertsLoad = true;
let knownActiveAlertIds = new Set();
let dismissedAlertIds = new Set();
let backendApiInfo = null;   // extra details from /api/status
let firebaseError = "";      // problems in the browser

// Short helper to find elements
const $ = (id) => document.getElementById(id);


// =========================================================
// 1. Connect to Firebase
// =========================================================
const firebaseConfig = window.FIREBASE_WEB_CONFIG || {};
let database = null;

if (!firebaseConfig.databaseURL || !firebaseConfig.apiKey) {
  setPill("pill-firebase", "bad", "Firebase: not set up");
  showSystemError("Firebase web settings are missing in .env, so live data can't load.");
} else {
  try {
    const app = initializeApp(firebaseConfig);
    database = getDatabase(app);
    startListeners();
  } catch (error) {
    setPill("pill-firebase", "bad", "Firebase: error");
    showSystemError("Could not start Firebase: " + error.message);
  }
}

function startListeners() {
  // Is the browser connected to Firebase right now?
  onValue(ref(database, ".info/connected"), (snapshot) => {
    firebaseConnected = snapshot.val() === true;
    refreshStatusArea();
  });

  // Latest sensor reading
  onValue(
    ref(database, "sensor_data/latest"),
    (snapshot) => {
      latestReading = snapshot.val();
      renderLiveMonitoring();
      addToChart(latestReading);
      window.dispatchEvent(new CustomEvent("flood:reading", { detail: latestReading }));
      refreshStatusArea();
    },
    handleReadError
  );

  // Arduino / backend status (+ thresholds the Arduino reported)
  onValue(
    ref(database, "system_status"),
    (snapshot) => {
      systemStatus = snapshot.val();
      renderThresholds();
      renderSiteContent();
      refreshStatusArea();
    },
    handleReadError
  );

  // Flood alert happening right now -> red banner
  onValue(
    ref(database, "active_alerts"),
    (snapshot) => {
      activeAlerts = snapshot.val() || {};
      renderAlertBanner();
    },
    handleReadError
  );

  // Alert history (newest last in Firebase, we flip it for the table)
  onValue(
    query(ref(database, "alerts"), limitToLast(HISTORY_LIMIT)),
    (snapshot) => {
      allAlerts = [];
      snapshot.forEach((child) => {
        allAlerts.push({ id: child.key, ...child.val() });
      });
      allAlerts.sort((a, b) => (b.timestamp_ms || 0) - (a.timestamp_ms || 0));
      renderHistory();
      window.dispatchEvent(new CustomEvent("flood:alerts", { detail: allAlerts }));
    },
    handleReadError
  );
}

function handleReadError(error) {
  setPill("pill-firebase", "bad", "Firebase: blocked");
  showSystemError(
    "Firebase refused to send data (" + error.message + "). " +
    "Check the database security rules (README, Part 4)."
  );
}


// =========================================================
// 2. Live monitoring cards
// =========================================================
function renderLiveMonitoring() {
  if (!latestReading) {
    $("last-update").textContent = "no data yet";
    $("flood-explain").textContent = "No readings in the database yet. Start the backend and plug in the Arduino.";
    return;
  }

  const r = latestReading;
  $("last-update").textContent = r.last_updated || "--";

  // ----- Flood -----
  const water = Number(r.water_level);
  $("water-level").textContent = isNaN(water) ? "--" : water;
  $("water-raw").textContent = r.water_raw ?? "--";
  $("water-fill").style.width = clampPercent(water) + "%";
  setLevelClass($("water-fill"), r.flood_status);
  setBadge($("flood-badge"), r.flood_status);
  setCardBorder($("card-flood"), r.flood_status);

  const floodText = {
    NORMAL: "Water level is below the warning line. No flood risk right now.",
    WARNING: "Water has reached the warning line. Keep an eye on it.",
    DANGER: "Water has reached the danger line. Possible flooding!",
  };
  $("flood-explain").textContent = floodText[r.flood_status] || "Unknown status.";
}

// Text changed from the admin panel. An empty field keeps the original text.
const originalText = {};

function renderSiteContent() {
  const content = (systemStatus && systemStatus.site_content) || {};
  const places = { title: "site-title", tagline: "site-tagline", about: "site-about",
                   footer: "site-footer-text", announcement: "site-announcement" };
  for (const [name, id] of Object.entries(places)) {
    originalText[name] ??= $(id).textContent;
    $(id).textContent = content[name] || originalText[name];
  }
  $("site-announcement").classList.toggle("hidden", !content.announcement);
}

// Show the warning/danger lines from the Arduino settings on the meter
function renderThresholds() {
  const cfg = (systemStatus && systemStatus.arduino_config) || null;
  if (!cfg) return;

  placeMark("water-mark-warn", cfg.flood_warning, "warn " + cfg.flood_warning + "%");
  placeMark("water-mark-danger", cfg.flood_danger, "danger " + cfg.flood_danger + "%");

  $("flood-warn-line").textContent = cfg.flood_warning != null ? cfg.flood_warning + "%" : "--";
  $("flood-danger-line").textContent = cfg.flood_danger != null ? cfg.flood_danger + "%" : "--";
}

function placeMark(id, value, label) {
  const mark = $(id);
  if (value == null || isNaN(Number(value))) {
    mark.classList.add("hidden");
    return;
  }
  mark.style.left = clampPercent(Number(value)) + "%";
  mark.querySelector("span").textContent = label;
  mark.classList.remove("hidden");
}


// =========================================================
// 3. Alert banner + sound
// =========================================================
function renderAlertBanner() {
  const alerts = Object.values(activeAlerts).filter((a) => a && a.severity);

  // Play the sound when a NEW alert shows up (not for old ones on page load)
  const ids = new Set(alerts.map((a) => a.alert_id || a.timestamp_ms));
  if (!firstActiveAlertsLoad) {
    for (const id of ids) {
      if (!knownActiveAlertIds.has(id)) {
        playAlarm();
        window.dispatchEvent(new CustomEvent("flood:newalert",
          { detail: alerts.find((a) => (a.alert_id || a.timestamp_ms) === id) }));
        break;
      }
    }
  }
  firstActiveAlertsLoad = false;
  knownActiveAlertIds = ids;

  const visible = alerts.filter((a) => !dismissedAlertIds.has(a.alert_id || a.timestamp_ms));
  const banner = $("alert-banner");
  if (visible.length === 0) {
    banner.classList.add("hidden");
    return;
  }

  // Most serious first
  visible.sort((a, b) => (a.severity === "DANGER" ? -1 : 1) - (b.severity === "DANGER" ? -1 : 1));
  const hasDanger = visible.some((a) => a.severity === "DANGER");

  $("alert-title").textContent = hasDanger ? "DANGER: flood risk" : "WARNING: water is rising";
  if (visible.every((a) => a.test)) $("alert-title").textContent = "TEST ALERT (not a real flood)";
  banner.classList.toggle("warning-only", !hasDanger);

  const list = $("alert-list");
  list.innerHTML = "";
  for (const alert of visible) {
    const box = document.createElement("div");
    box.className = "alert-item";

    const heading = document.createElement("strong");
    heading.textContent = alert.test ? "Alarm test" : "Flood - " + alert.severity;

    const time = document.createElement("p");
    time.className = "alert-time";
    time.textContent = "Detected at " + (alert.timestamp || "unknown time");

    const message = document.createElement("p");
    message.textContent = alert.message || "";

    box.append(heading, time, message);
    list.appendChild(box);
  }
  banner.classList.remove("hidden");
}

$("btn-dismiss").addEventListener("click", () => {
  for (const alert of Object.values(activeAlerts)) {
    if (alert) dismissedAlertIds.add(alert.alert_id || alert.timestamp_ms);
  }
  $("alert-banner").classList.add("hidden");
});

const alarmSound = $("alarm-sound");

function playAlarm() {
  if (!soundOn) return;
  alarmSound.currentTime = 0;
  alarmSound.play().catch(() => {
    $("sound-note").textContent = "The browser blocked the sound. Click 'Turn on alarm sound' again.";
  });
}

$("btn-sound").addEventListener("click", () => {
  soundOn = !soundOn;
  const button = $("btn-sound");
  button.textContent = soundOn ? "Alarm sound: ON" : "Turn on alarm sound";
  button.classList.toggle("on", soundOn);
  $("sound-note").textContent = soundOn
    ? "The alarm will play when a new alert arrives."
    : "Sound is off.";
  if (soundOn) {
    // A tiny silent play "unlocks" audio in the browser after a click
    alarmSound.muted = true;
    alarmSound.play().then(() => {
      alarmSound.pause();
      alarmSound.currentTime = 0;
      alarmSound.muted = false;
    }).catch(() => { alarmSound.muted = false; });
  }
});

$("btn-test-sound").addEventListener("click", () => {
  alarmSound.currentTime = 0;
  alarmSound.muted = false;
  alarmSound.play().catch((error) => {
    $("sound-note").textContent = "Could not play sound: " + error.message;
  });
});


// =========================================================
// 4. Alert history
// =========================================================
function renderHistory() {
  $("count-all").textContent = allAlerts.length;
  $("count-warning").textContent = allAlerts.filter((a) => a.severity === "WARNING").length;
  $("count-danger").textContent = allAlerts.filter((a) => a.severity === "DANGER").length;

  const rows = allAlerts.filter((a) => currentFilter === "ALL" || a.severity === currentFilter);
  const body = $("history-body");
  body.innerHTML = "";

  if (rows.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 3;
    td.className = "muted";
    td.textContent = allAlerts.length === 0
      ? "No alerts yet. That's good news!"
      : "No alerts at this level.";
    tr.appendChild(td);
    body.appendChild(tr);
    return;
  }

  for (const alert of rows) {
    const tr = document.createElement("tr");

    const timeCell = document.createElement("td");
    timeCell.textContent = alert.timestamp || "--";

    const severityCell = document.createElement("td");
    const badge = document.createElement("span");
    setBadge(badge, alert.severity);
    severityCell.appendChild(badge);

    const messageCell = document.createElement("td");
    messageCell.textContent = alert.message || "";

    tr.append(timeCell, severityCell, messageCell);
    body.appendChild(tr);
  }
}

document.querySelectorAll(".filter-btn").forEach((button) => {
  button.addEventListener("click", () => {
    currentFilter = button.dataset.filter;
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
    button.classList.add("active");
    renderHistory();
  });
});

// ----- Clear history (goes through the Python server, needs the PIN) -----
$("btn-clear-open").addEventListener("click", () => {
  $("clear-form").classList.remove("hidden");
  $("btn-clear-open").classList.add("hidden");
  $("clear-message").textContent = "";
  $("clear-pin").focus();
});

$("btn-clear-cancel").addEventListener("click", closeClearForm);

function closeClearForm() {
  $("clear-form").classList.add("hidden");
  $("btn-clear-open").classList.remove("hidden");
  $("clear-pin").value = "";
}

$("clear-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const pin = $("clear-pin").value;
  $("clear-message").textContent = "Clearing...";
  try {
    const response = await fetch("/api/alerts/clear", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin: pin }),
    });
    const result = await response.json();
    if (result.ok) {
      $("clear-message").textContent = "Alert history cleared.";
      closeClearForm();
    } else {
      $("clear-message").textContent = "Not cleared: " + result.error;
    }
  } catch (error) {
    $("clear-message").textContent = "Could not reach the Python server. Is hakathon.py running?";
  }
});


// =========================================================
// 5. Header pills + System status
// =========================================================
function refreshStatusArea() {
  const now = Date.now();

  // ----- Firebase -----
  if (database) {
    setPill("pill-firebase", firebaseConnected ? "ok" : "bad",
      firebaseConnected ? "Firebase: connected" : "Firebase: offline");
    setStatusItem("sys-firebase", firebaseConnected ? "ok" : "bad",
      firebaseConnected ? "Connected" : "Not connected",
      firebaseConnected ? "Live listeners are running" : "Check your internet connection");
  }

  // ----- Backend (heartbeat every 5 s) -----
  const beat = systemStatus && systemStatus.backend_last_seen_ms;
  const backendAge = beat ? (now - beat) / 1000 : null;
  const backendAlive = !!(systemStatus && systemStatus.backend_running && backendAge !== null && backendAge < BACKEND_OLD_AFTER_SECONDS);

  if (!systemStatus) {
    setStatusItem("sys-backend", "", "Unknown", "Backend has never connected to Firebase");
  } else if (backendAlive) {
    let extra = "Last heartbeat " + secondsText(backendAge) + " ago";
    if (backendApiInfo) {
      extra += " | readings this session: " + backendApiInfo.readings_received +
               ", alerts: " + backendApiInfo.alerts_created;
    }
    setStatusItem("sys-backend", "ok", "Running", extra);
  } else {
    setStatusItem("sys-backend", "bad", "Offline",
      "Last seen " + (systemStatus.backend_last_seen || "never") + ". Run: python hakathon.py");
  }

  // ----- Arduino -----
  if (!backendAlive) {
    setPill("pill-arduino", "", "Arduino: unknown");
    setStatusItem("sys-arduino", "", "Unknown", "The backend is offline, so we can't tell");
  } else if (systemStatus.arduino_connected) {
    setPill("pill-arduino", "ok", "Arduino: connected");
    setStatusItem("sys-arduino", "ok", "Connected",
      (systemStatus.serial_port ? systemStatus.serial_port + " - " : "") +
      "since " + (systemStatus.last_connection || "--"));
  } else {
    setPill("pill-arduino", "bad", "Arduino: disconnected");
    setStatusItem("sys-arduino", "bad", "Disconnected",
      "Check the USB cable. Backend is retrying every few seconds.");
  }

  // ----- Live data -----
  const dataTime = latestReading && latestReading.last_updated_ms;
  const dataAge = dataTime ? (now - dataTime) / 1000 : null;
  const dataIsLive = dataAge !== null && dataAge < DATA_OLD_AFTER_SECONDS;

  if (dataAge === null) {
    setPill("pill-live", "", "No data yet");
    setStatusItem("sys-last-data", "", "Never", "No reading in the database yet");
    $("last-update-age").textContent = "";
    $("stale-note").classList.add("hidden");
  } else {
    setPill("pill-live", dataIsLive ? "ok" : "warn", dataIsLive ? "LIVE" : "Not live");
    setStatusItem("sys-last-data", dataIsLive ? "ok" : "warn",
      secondsText(dataAge) + " ago", latestReading.last_updated || "");
    $("last-update-age").textContent = "(" + secondsText(dataAge) + " ago)";
    $("stale-note").classList.toggle("hidden", dataIsLive);
  }
}

// Ask the Python server for extra details (only works when the page is
// opened from http://127.0.0.1:5000, which is the normal way)
async function checkBackendApi() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    backendApiInfo = response.ok ? await response.json() : null;
  } catch (error) {
    backendApiInfo = null;   // web server not reachable; the heartbeat check shows this
  }
  updateErrorLine();
}

// Update the "x seconds ago" texts every second, ask the server every 5 s
setInterval(refreshStatusArea, 1000);
setInterval(checkBackendApi, 5000);
refreshStatusArea();
checkBackendApi();


// =========================================================
// Small helpers
// =========================================================
function setPill(id, state, text) {
  const pill = $(id);
  pill.classList.remove("ok", "warn", "bad");
  if (state) pill.classList.add(state);
  pill.querySelector(".pill-text").textContent = text;
}

function setStatusItem(id, state, value, extra) {
  const valueEl = $(id);
  const box = valueEl.parentElement;
  box.classList.remove("ok", "warn", "bad");
  if (state) box.classList.add(state);
  valueEl.textContent = value;
  $(id + "-extra").textContent = extra || "";
}

function setBadge(element, status) {
  element.classList.add("badge");
  element.classList.remove("normal", "warning", "danger");
  if (status) element.classList.add(status.toLowerCase());
  element.textContent = status || "--";
}

function setLevelClass(element, status) {
  element.classList.remove("warning", "danger");
  if (status === "WARNING") element.classList.add("warning");
  if (status === "DANGER") element.classList.add("danger");
}

function setCardBorder(card, status) {
  card.classList.remove("is-warning", "is-danger");
  if (status === "WARNING") card.classList.add("is-warning");
  if (status === "DANGER") card.classList.add("is-danger");
}

function clampPercent(value) {
  if (isNaN(value)) return 0;
  return Math.max(0, Math.min(100, value));
}

function secondsText(seconds) {
  seconds = Math.max(0, Math.round(seconds));
  if (seconds < 60) return seconds + " s";
  if (seconds < 3600) return Math.round(seconds / 60) + " min";
  return Math.round(seconds / 3600) + " h";
}

function showSystemError(text) {
  firebaseError = text;
  updateErrorLine();
}

// One line under System Status that shows the latest problem (if any)
function updateErrorLine() {
  const messages = [];
  if (firebaseError) messages.push(firebaseError);
  if (backendApiInfo && backendApiInfo.last_error) {
    messages.push("Backend says: " + backendApiInfo.last_error);
  }
  const line = $("sys-error");
  line.textContent = messages.join("  |  ");
  line.classList.toggle("hidden", messages.length === 0);
}


// =========================================================
// Trend chart, notifications and the account link
// =========================================================
const trend = [];
let lastCharted = null;

function addToChart(reading) {
  if (!reading || reading.last_updated_ms === lastCharted) return;
  lastCharted = reading.last_updated_ms;
  trend.push(clampPercent(Number(reading.water_level)));
  if (trend.length > 120) trend.shift();
  $("chart-line").setAttribute("points",
    trend.map((v, i) => (300 - (trend.length - 1 - i) * (300 / 119)) + "," + (100 - v)).join(" "));
  $("chart-stats").textContent = "Highest " + Math.max(...trend) + "% · lowest " + Math.min(...trend) + "%";
}

// Notifications sent by the server, shown even when this page is closed.
// Browsers only allow them on localhost or https.
async function setUpNotifications() {
  const button = $("btn-notify");
  const note = $("sound-note");
  if (!window.isSecureContext) {
    note.textContent += " Notifications need an https:// address.";
    return;
  }
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;

  const registration = await navigator.serviceWorker.register("/sw.js");
  let subscription = await registration.pushManager.getSubscription();
  const label = () => {
    button.textContent = subscription ? "Notifications: ON" : "Turn on notifications";
    button.classList.toggle("on", !!subscription);
  };
  const send = async (method, data) => {
    const response = await fetch("/api/push/subscribe", {
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
    });
    if (!response.ok) throw new Error("the server refused");
  };
  label();
  button.classList.remove("hidden");

  button.addEventListener("click", async () => {
    try {
      if (subscription) {
        await send("DELETE", { endpoint: subscription.endpoint });
        await subscription.unsubscribe();
        subscription = null;
      } else {
        if ((await Notification.requestPermission()) !== "granted") {
          note.textContent = "Notifications are blocked. Allow them in the browser's site settings.";
          return;
        }
        const { key } = await (await fetch("/api/push/key")).json();
        const bytes = atob(key.replace(/-/g, "+").replace(/_/g, "/"));
        const created = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: Uint8Array.from(bytes, (c) => c.charCodeAt(0)),
        });
        await send("POST", created.toJSON());
        subscription = created;
      }
      label();
    } catch (error) {
      note.textContent = "Could not change notifications: " + error.message;
    }
  });
}
setUpNotifications().catch(() => {});

fetch("/api/me", { cache: "no-store" })
  .then((response) => response.json())
  .then((me) => { if (me.user) $("nav-account").textContent = me.user.name.split(" ")[0]; })
  .catch(() => {});

/* Home page. Live data comes from Firebase. */
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js";
import { getDatabase, ref, onValue, query, limitToLast } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-database.js";

const $ = (id) => document.getElementById(id);
const set = (id, text) => { if ($(id)) $(id).textContent = text; };
const OLD_AFTER_MS = 15000;

let reading = null;
let alerts = [];          // alerts happening right now
let dangerLine = 50;
let knownIds = new Set();
let armed = localStorage.getItem("alarm") === "on";
let unlocked = false;     // phones only play sound after the person has tapped the page

// ---------- what the screen says ----------
function show() {
  const fresh = reading && Date.now() - reading.last_updated_ms < OLD_AFTER_MS;
  const level = reading ? Math.max(0, Math.min(100, Number(reading.water_level) || 0)) : null;
  // a real alert wins; otherwise never say "safe" unless the reading is live
  const active = alerts.filter((a) => a.severity !== "NORMAL");   // a "Normal" test is not a warning
  const worst = active.some((a) => a.severity === "DANGER") ? "danger"
    : active.length ? "warning" : fresh ? reading.flood_status.toLowerCase() : "unknown";

  const words = {
    normal: ["✅", "Water level is normal", "Nothing to do right now."],
    warning: ["⚠️", "Water is rising", "Get your go-bag ready and keep watching."],
    danger: ["🚨", "Danger: move to higher ground", "Switch off electricity and leave low areas now."],
    unknown: ["📡", "Sensor offline", "We cannot tell the water level right now."],
  }[worst];
  if ($("status-hero")) {
    $("status-hero").dataset.state = worst;
    set("status-emoji", words[0]);
    set("status-title", words[1]);
    set("status-text", words[2] + (fresh ? " Water level: " + level + "%." : ""));
  }

  if ($("tank") && reading) {
    $("tank-water").style.height = level + "%";
    $("tank").dataset.status = reading.flood_status;
    set("water-level", level);
    set("flood-badge", reading.flood_status);
    $("flood-badge").className = "badge " + reading.flood_status.toLowerCase();
    set("last-update", reading.last_updated);
    $("stale-note").classList.toggle("hidden", fresh);
  }
}

// ---------- trend, rise speed, time to danger  ----------
const trend = [];
function track() {
  if (!$("chart-line") || !reading || Date.now() - reading.last_updated_ms > OLD_AFTER_MS) return;
  const level = Number(reading.water_level) || 0;
  trend.push([reading.last_updated_ms, level]);
  if (trend.length > 120) trend.shift();
  $("chart-line").setAttribute("points",
    trend.map(([, v], i) => (300 - (trend.length - 1 - i) * (300 / 119)) + "," + (100 - v)).join(" "));
  set("chart-stats", "Highest " + Math.max(...trend.map((p) => p[1])) + "%");

  const past = trend.find(([time]) => reading.last_updated_ms - time <= 60000);
  const seconds = (reading.last_updated_ms - past[0]) / 1000;
  if (seconds < 20) return;   // too soon to give a sensible speed
  const perMinute = ((level - past[1]) / seconds) * 60;
  set("stat-rate", (perMinute > 0 ? "+" : "") + perMinute.toFixed(0) + "%/min");
  set("stat-eta", level >= dangerLine ? "reached" : perMinute > 1
    ? "about " + Math.max(1, Math.round((dangerLine - level) / perMinute)) + " min" : "not rising");
}

// ---------- alarm ----------
const siren = $("alarm-sound");

function ring(alert) {
  set("alarm-title", alert.severity === "NORMAL" ? "Normal" : alert.severity === "DANGER" ? "DANGER: flood risk" : "Water is rising");
  set("alarm-text", alert.message || "");
  $("alarm").classList.remove("hidden");
  navigator.vibrate?.([600, 200, 600, 200, 600]);
  siren.currentTime = 0;
  siren.play().catch(() => set("alarm-text", (alert.message || "") + " Tap anywhere to hear the siren."));
}

function stopRinging() {
  siren.pause();
  navigator.vibrate?.(0);
  $("alarm").classList.add("hidden");
}
$("btn-stop-alarm").addEventListener("click", (event) => { event.stopPropagation(); stopRinging(); });

document.addEventListener("click", () => {
  if (unlocked) return;
  unlocked = true;
  if (!$("alarm").classList.contains("hidden")) return void siren.play().catch(() => {});
  siren.muted = true;   // a silent play unlocks sound for later
  siren.play().then(() => { siren.pause(); siren.muted = false; }).catch(() => { siren.muted = false; });
});

function onAlerts(value) {
  alerts = Object.values(value || {}).filter((a) => a && a.severity);
  alerts.sort((a) => (a.severity === "DANGER" ? -1 : 1));
  const ids = new Set(alerts.map((a) => (a.alert_id || a.timestamp_ms) + a.severity));
  const isNew = [...ids].some((id) => !knownIds.has(id));
  knownIds = ids;
  if (!alerts.length) stopRinging();
  else if (armed && isNew) ring(alerts[0]);
  show();
}

// ---------- Firebase ----------
const database = getDatabase(initializeApp(window.FIREBASE_WEB_CONFIG));
onValue(ref(database, "sensor_data/latest"), (s) => { reading = s.val(); show(); track(); });
onValue(ref(database, "active_alerts"), (s) => onAlerts(s.val()));
onValue(ref(database, "system_status"), (s) => {
  const status = s.val() || {};
  const limits = status.arduino_config || {};
  if (limits.flood_danger) { dangerLine = limits.flood_danger; set("flood-danger-line", dangerLine + "%"); }
  if (limits.flood_warning) set("flood-warn-line", limits.flood_warning + "%");
  const content = status.site_content || {};
  if (content.title) set("site-title", content.title);
  if ($("site-announcement")) {
    for (const [name, id] of [["tagline", "site-tagline"], ["announcement", "site-announcement"]]) {
      set(id, content[name] || "");
      $(id).classList.toggle("hidden", !content[name]);
    }
  }
});
if ($("history-body")) {
  onValue(query(ref(database, "alerts"), limitToLast(50)), (snapshot) => {
    const rows = [];
    snapshot.forEach((child) => { rows.unshift(child.val()); });
    const body = $("history-body");
    body.innerHTML = "";
    if (!rows.length) body.insertRow().append(Object.assign(document.createElement("td"), { colSpan: 3, textContent: "No alerts yet." }));
    for (const alert of rows) {
      const row = body.insertRow();
      for (const value of [alert.timestamp, alert.severity, alert.message]) row.insertCell().textContent = value || "";
    }
  });
}
setInterval(show, 3000);

// ---------- one tap: siren + notifications ----------
if ($("btn-protect")) {
  const note = $("protect-note");
  const label = () => {
    $("btn-protect").textContent = armed ? "Alarm is ON (tap to turn off)" : "Turn on alarm";
    $("btn-protect").classList.toggle("on", armed);
  };
  label();

  async function notifications(on) {
    if (!window.isSecureContext || !("serviceWorker" in navigator) || !("PushManager" in window)) {
      return "The siren works while this page is open. Alerts with the page closed need a secure https:// link (on iPhone, also Add to Home Screen).";
    }
    const registration = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    let subscription = await registration.pushManager.getSubscription();
    const send = (method, data) => fetch("/api/push/subscribe", {
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    if (!on) {
      if (subscription) { await send("DELETE", { endpoint: subscription.endpoint }); await subscription.unsubscribe(); }
      return "Alarm and notifications are off on this device.";
    }
    if ((await Notification.requestPermission()) !== "granted") return "Notifications are blocked. Allow them in your browser settings.";
    const { key } = await (await fetch("/api/push/key")).json();
    const bytes = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
    if (subscription && String(new Uint8Array(subscription.options.applicationServerKey)) !== String(bytes)) {
      await subscription.unsubscribe();
      subscription = null;
    }
    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: bytes });
    }
    if (!(await send("POST", subscription.toJSON())).ok) throw new Error("the server refused");
    return "All set. You will get a notification even when this page is closed.";
  }

  $("btn-protect").addEventListener("click", async () => {
    armed = !armed;
    localStorage.setItem("alarm", armed ? "on" : "off");
    label();
    if (!armed) stopRinging();
    else if (alerts.length) { unlocked = true; ring(alerts[0]); }
    try { note.textContent = await notifications(armed); }
    catch (error) { note.textContent = "The siren is on, but notifications failed: " + error.message; }
  });
  // ask once; the browser only shows its permission box after a tap
  if (!armed && !sessionStorage.getItem("asked")) $("ask").classList.remove("hidden");
  const closeAsk = () => { sessionStorage.setItem("asked", "1"); $("ask").classList.add("hidden"); };
  $("ask-no").addEventListener("click", closeAsk);
  $("ask-yes").addEventListener("click", () => { closeAsk(); $("btn-protect").click(); });

  $("btn-test-push").addEventListener("click", async () => {
    try {
      const registration = await navigator.serviceWorker?.getRegistration();
      const subscription = await registration?.pushManager.getSubscription();
      if (!subscription) { note.textContent = "Turn on the alarm and allow notifications first."; return; }
      const response = await fetch("/api/push/test", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ endpoint: subscription.endpoint }) });
      note.textContent = response.ok ? "Lock your phone now. A test alert arrives in 10 seconds."
        : "Turn the alarm off and on again, then retry.";
    } catch (error) {
      note.textContent = "Could not start the test. Check your internet connection.";
    }
  });
  $("btn-test-sound").addEventListener("click", () => {
    unlocked = true;
    ring({ test: true, severity: "DANGER", message: "Danger ahead, keep to high ground." });
  });
}

// ---------- weather, check-in, go-bag (home page) ----------
if ($("weather-note")) {
  const sky = (c) => c === 0 ? ["☀️", "Clear"] : c <= 3 ? ["⛅", "Cloudy"] : c <= 48 ? ["🌫️", "Fog"]
    : c <= 67 ? ["🌧️", "Rain"] : c <= 77 ? ["❄️", "Snow"] : c <= 82 ? ["🌦️", "Showers"] : c <= 86 ? ["❄️", "Snow"] : ["⛈️", "Thunderstorm"];
  const element = (tag, className, text) => Object.assign(document.createElement(tag), { className, textContent: text });

  async function loadWeather() {
    let problem = "Weather is not available right now.";
    try {
      const w = await (await fetch("/api/weather", { cache: "no-store" })).json();
      if (w.ok) {
        const [icon, words] = sky(w.now.code);
        set("weather-place", w.place);
        set("weather-icon", icon);
        set("weather-temp", Math.round(w.now.temp) + "°C");
        set("weather-words", words + " · humidity " + w.now.humidity + "%");
        set("outlook", "Rain outlook: " + w.outlook.level);
        $("outlook").dataset.level = w.outlook.level;
        set("outlook-text", w.outlook.text);
        $("forecast").replaceChildren(...w.days.map((day) => {
          const box = element("div", "day", "");
          box.append(element("strong", "", new Date(day.date + "T12:00:00").toLocaleDateString("en", { weekday: "short" })),
            element("span", "day-icon", sky(day.code)[0]),
            element("span", "", Math.round(day.max) + "° / " + Math.round(day.min) + "°"),
            element("span", "small-note", day.rain + " mm · " + day.chance + "%"));
          return box;
        }));
        $("weather-body").classList.remove("hidden");
        $("weather-note").classList.add("hidden");
        return;
      }
      problem = w.error;
    } catch (error) {
      // keep the general message
    }
    set("weather-note", problem);
  }
  loadWeather();
  setInterval(loadWeather, 600000);

  for (const button of document.querySelectorAll("[data-safety]")) {
    button.addEventListener("click", async () => {
      let message = "Could not send. Call an emergency number if you need help.";
      try {
        const result = await (await fetch("/api/safety", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: button.dataset.safety, note: $("safety-note").value }) })).json();
        message = result.ok ? "Sent to the site admin. In real danger, call the numbers beside this." : result.error;
      } catch (error) {
        // keep the message above
      }
      set("safety-result", message);
    });
  }

  const boxes = [...document.querySelectorAll("#gobag input")];
  const packed = JSON.parse(localStorage.getItem("gobag") || "[]");
  const count = () => {
    const done = boxes.filter((b) => b.checked).length;
    set("gobag-count", done + " of " + boxes.length + " packed");
    $("gobag-bar").style.width = (done / boxes.length) * 100 + "%";
  };
  boxes.forEach((box, i) => {
    box.checked = !!packed[i];
    box.addEventListener("change", () => { localStorage.setItem("gobag", JSON.stringify(boxes.map((b) => b.checked))); count(); });
  });
  count();
}

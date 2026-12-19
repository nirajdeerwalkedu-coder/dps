/* Admin panel. The PIN is checked by the Python server, not here. */
const $ = (id) => document.getElementById(id);

function say(text) {
  $("message").textContent = text;
  $("message").classList.toggle("hidden", !text);
}

function showPanel(loggedIn) {
  $("panel").classList.toggle("hidden", !loggedIn);
  $("login-form").classList.toggle("hidden", loggedIn);
}

// Returns the server's answer, or null after showing what went wrong
async function call(url, method = "GET", body) {
  try {
    const response = await fetch(url, {
      method,
      cache: "no-store",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const result = await response.json();
    if (result.ok) return result;
    if (response.status === 401) showPanel(false);
    say(result.error);
  } catch (error) {
    say("Could not reach the Python server. Is hakathon.py running?");
  }
  return null;
}

async function load() {
  const data = await call("/api/admin/data");
  if (!data) return;
  showPanel(true);
  say("");
  for (const box of $("content-form").querySelectorAll("textarea")) {
    box.value = data.content[box.name] || "";
  }
  renderAlerts(data.alerts);
  refreshStatus();
  loadUsers();
}

async function refreshStatus() {
  if ($("panel").classList.contains("hidden")) return;
  const s = await call("/api/admin/status");
  if (!s) return;
  $("live-status").textContent = !s.connected
    ? "Arduino not connected."
    : "Arduino connected. Water level " + (s.water_level ?? "--") + "% (" + (s.flood_status || "--") + "), updated " + (s.updated || "--");
}
setInterval(refreshStatus, 3000);

for (const button of document.querySelectorAll("[data-gate]")) {
  button.addEventListener("click", async () => {
    if (await call("/api/admin/gate", "POST", { action: button.dataset.gate })) say("Gate command sent.");
  });
}
$("btn-test-start").addEventListener("click", async () => {
  if (!confirm("Send a test alert to everyone viewing the website?")) return;
  if (await call("/api/admin/test-alert", "POST")) say("Test alert sent. Press End test when you finish.");
});
$("btn-test-stop").addEventListener("click", async () => {
  if (await call("/api/admin/test-alert", "DELETE")) say("Test ended.");
});

function renderSummary(alerts) {
  $("sum-alerts").textContent = alerts.length;
  $("sum-danger").textContent = alerts.filter((a) => a.severity === "DANGER").length;
  const days = [...Array(7)].map((_, i) => new Date(Date.now() - (6 - i) * 86400000).toLocaleDateString("en-CA"));
  const counts = days.map((day) => alerts.filter((a) => (a.timestamp || "").startsWith(day)).length);
  const most = Math.max(1, ...counts);
  $("alert-chart").replaceChildren(...days.map((day, i) => {
    const column = document.createElement("div");
    const number = document.createElement("strong");
    const bar = document.createElement("span");
    const label = document.createElement("small");
    number.textContent = counts[i];
    bar.style.height = (counts[i] / most) * 90 + "px";
    label.textContent = day.slice(5);
    column.append(number, bar, label);
    return column;
  }));
}

function renderAlerts(alerts) {
  renderSummary(alerts);
  const rows = $("alert-rows");
  rows.innerHTML = "";
  if (alerts.length === 0) {
    rows.insertRow().insertCell().textContent = "No alerts.";
    return;
  }
  for (const alert of alerts) {
    const row = rows.insertRow();
    row.insertCell().textContent = alert.timestamp || "--";
    row.insertCell().textContent = alert.severity || "--";
    row.insertCell().textContent = alert.message || "";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline btn-danger-text";
    button.textContent = "Delete";
    button.addEventListener("click", () =>
      act("/api/admin/alerts/" + encodeURIComponent(alert.id), "Delete this alert?", "Alert deleted."));
    row.insertCell().appendChild(button);
  }
}

// Ask first, delete, then show the new list (without touching unsaved text)
async function act(url, question, done) {
  if (!confirm(question)) return;
  if (!(await call(url, "DELETE"))) return;
  const data = await call("/api/admin/data");
  if (data) renderAlerts(data.alerts);
  say(done);
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const ok = await call("/api/admin/login", "POST", { pin: $("pin").value });
  $("pin").value = "";
  if (ok) load();
});

$("content-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = Object.fromEntries(new FormData($("content-form")));
  if (await call("/api/admin/content", "POST", content)) say("Saved. The website updates by itself.");
});

$("btn-delete-all").addEventListener("click", () =>
  act("/api/admin/alerts", "Delete ALL alerts? This cannot be undone.", "All alerts deleted."));
$("btn-banner").addEventListener("click", () =>
  act("/api/admin/banner", "Remove the live alert banner for everyone?", "Banner removed."));
$("btn-logout").addEventListener("click", async () => {
  await call("/api/admin/logout", "POST");
  showPanel(false);
  say("");
});

// Already logged in? (stays quiet if not)
fetch("/api/admin/data", { cache: "no-store" }).then((response) => { if (response.ok) load(); });

async function loadUsers() {
  const data = await call("/api/admin/users");
  if (!data) return;
  const help = data.users.filter((u) => u.safety === "help").length;
  $("user-count").textContent = "(" + data.users.length + ")";
  $("sum-users").textContent = data.users.length;
  $("sum-help").textContent = help;
  const rows = $("user-rows");
  rows.innerHTML = "";
  if (data.users.length === 0) rows.insertRow().insertCell().textContent = "No accounts yet.";
  data.users.sort((a, b) => (b.safety === "help") - (a.safety === "help"));
  for (const user of data.users) {
    const row = rows.insertRow();
    if (user.safety === "help") row.className = "needs-help";
    const status = user.safety
      ? (user.safety === "help" ? "NEEDS HELP" : "Safe") + " · " + user.safety_time + (user.safety_note ? " · " + user.safety_note : "")
      : "No check-in";
    for (const value of [user.name, "@" + user.username, user.email, user.area, status]) {
      row.insertCell().textContent = value;
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline btn-danger-text";
    button.textContent = "Delete";
    button.addEventListener("click", async () => {
      if (!confirm("Delete the account @" + user.username + "?")) return;
      if (await call("/api/admin/users/" + encodeURIComponent(user.username), "DELETE")) loadUsers();
    });
    row.insertCell().appendChild(button);
  }
}

// ---------- tabs, search, fresh check-ins ----------
for (const link of document.querySelectorAll("[data-tab]")) {
  link.addEventListener("click", () => {
    document.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("active", b === link));
    document.querySelectorAll("[data-panel]").forEach((p) => p.classList.toggle("hidden", p.dataset.panel !== link.dataset.tab));
    say("");
  });
}
for (const box of document.querySelectorAll("[data-filter-rows]")) {
  box.addEventListener("input", () => {
    const wanted = box.value.toLowerCase();
    for (const row of $(box.dataset.filterRows).rows) {
      row.classList.toggle("hidden", !row.textContent.toLowerCase().includes(wanted));
    }
  });
}
setInterval(() => { if (!$("panel").classList.contains("hidden")) loadUsers(); }, 15000);

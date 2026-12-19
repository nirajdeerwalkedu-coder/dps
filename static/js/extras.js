/* Dashboard extras: water tank, rise speed, voice alert, weather, safety check-in, go-bag. */
(() => {
  const $ = (id) => document.getElementById(id);
  const post = (url, body) => fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });

  // ---------- water tank, rise speed and time to danger ----------
  const recent = [];   // [time in ms, level] from the last minute

  window.addEventListener("flood:reading", ({ detail }) => {
    if (!detail) return;
    const level = Math.max(0, Math.min(100, Number(detail.water_level) || 0));
    $("tank-water").style.height = level + "%";
    $("tank").dataset.status = detail.flood_status || "";
    $("stat-level").textContent = level + "%";
    $("stat-status").textContent = detail.flood_status || "--";

    const time = detail.last_updated_ms;
    const fresh = Date.now() - time < 10000;
    if (!fresh) recent.length = 0;
    else recent.push([time, level]);
    while (recent.length && time - recent[0][0] > 60000) recent.shift();

    const seconds = recent.length > 1 ? (time - recent[0][0]) / 1000 : 0;
    if (seconds < 5) {
      $("stat-rate").textContent = "--";
      $("stat-eta").textContent = fresh ? "Measuring..." : "No live data";
      return;
    }
    const perMinute = ((level - recent[0][1]) / seconds) * 60;
    $("stat-rate").textContent = (perMinute > 0 ? "+" : "") + perMinute.toFixed(0) + "% / min";

    const danger = parseInt($("flood-danger-line").textContent, 10);
    if (level >= danger) $("stat-eta").textContent = "Reached";
    else if (perMinute > 1 && danger) {
      const minutes = (danger - level) / perMinute;
      $("stat-eta").textContent = minutes < 1 ? "Under 1 min" : "About " + Math.round(minutes) + " min";
    } else $("stat-eta").textContent = "Not rising";
  });

  window.addEventListener("flood:alerts", ({ detail }) => {
    const today = new Date().toLocaleDateString("en-CA");   // YYYY-MM-DD
    $("stat-today").textContent = detail.filter((a) => (a.timestamp || "").startsWith(today)).length;
  });

  // ---------- spoken alert ----------
  let voice = false;
  if ("speechSynthesis" in window) {
    $("btn-voice").addEventListener("click", () => {
      voice = !voice;
      $("btn-voice").textContent = voice ? "Voice alert: ON" : "Voice alert";
      $("btn-voice").classList.toggle("on", voice);
      if (voice) speechSynthesis.speak(new SpeechSynthesisUtterance("Voice alerts are on."));
    });
    window.addEventListener("flood:newalert", ({ detail }) => {
      if (voice && detail) {
        const start = detail.test ? "This is a test. " : "Flood " + detail.severity + ". ";
        speechSynthesis.speak(new SpeechSynthesisUtterance(start + (detail.message || "")));
      }
    });
  } else {
    $("btn-voice").classList.add("hidden");
  }

  // ---------- weather for the user's area ----------
  const sky = (code) =>
    code === 0 ? ["☀️", "Clear"] : code <= 3 ? ["⛅", "Cloudy"] : code <= 48 ? ["🌫️", "Fog"]
    : code <= 67 ? ["🌧️", "Rain"] : code <= 77 ? ["❄️", "Snow"] : code <= 82 ? ["🌦️", "Showers"]
    : code <= 86 ? ["❄️", "Snow"] : ["⛈️", "Thunderstorm"];

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  }

  async function loadWeather() {
    const note = $("weather-note");
    try {
      const response = await fetch("/api/weather", { cache: "no-store" });
      const result = await response.json();
      $("weather-body").classList.toggle("hidden", !result.ok);
      note.classList.toggle("hidden", result.ok);
      if (!result.ok) {
        note.textContent = result.error + " ";
        const link = element("a", "", response.status === 401 ? "Sign in or create an account" : "Open my account");
        link.href = "/account";
        note.appendChild(link);
        return;
      }
      const [icon, words] = sky(result.now.code);
      $("weather-place").textContent = result.place;
      $("weather-icon").textContent = icon;
      $("weather-temp").textContent = Math.round(result.now.temp) + "°C";
      $("weather-words").textContent = words + " · humidity " + result.now.humidity + "% · rain now " + result.now.rain + " mm";
      $("outlook").textContent = "Rain outlook: " + result.outlook.level;
      $("outlook").dataset.level = result.outlook.level;
      $("outlook-text").textContent = result.outlook.text;
      $("forecast").replaceChildren(...result.days.map((day) => {
        const box = element("div", "day", "");
        const name = new Date(day.date + "T12:00:00").toLocaleDateString("en", { weekday: "short" });
        box.append(
          element("strong", "", name),
          element("span", "day-icon", sky(day.code)[0]),
          element("span", "", Math.round(day.max) + "° / " + Math.round(day.min) + "°"),
          element("span", "small-note", day.rain + " mm · " + day.chance + "%"));
        return box;
      }));
    } catch (error) {
      note.textContent = "Weather is not available right now.";
      note.classList.remove("hidden");
    }
  }
  loadWeather();
  setInterval(loadWeather, 600000);

  // ---------- "I am safe" check-in ----------
  for (const button of document.querySelectorAll("[data-safety]")) {
    button.addEventListener("click", async () => {
      const response = await post("/api/safety", { status: button.dataset.safety, note: $("safety-note").value });
      const result = await response.json().catch(() => ({ error: "Server problem." }));
      $("safety-result").textContent = result.ok
        ? "Sent to the site admin. In real danger, call the numbers above."
        : result.error;
    });
  }

  // ---------- go-bag checklist, remembered on this device ----------
  const packed = JSON.parse(localStorage.getItem("gobag") || "[]");
  const boxes = [...document.querySelectorAll("#gobag input")];
  const count = () => {
    const done = boxes.filter((b) => b.checked).length;
    $("gobag-count").textContent = done + " of " + boxes.length + " packed";
    $("gobag-bar").style.width = (done / boxes.length) * 100 + "%";
  };
  boxes.forEach((box, i) => {
    box.checked = !!packed[i];
    box.addEventListener("change", () => {
      localStorage.setItem("gobag", JSON.stringify(boxes.map((b) => b.checked)));
      count();
    });
  });
  count();

  // ---------- share and full screen ----------
  $("btn-share").addEventListener("click", async () => {
    const data = { title: "Flood Alert Hub", url: location.origin };
    try {
      if (navigator.share) await navigator.share(data);
      else {
        await navigator.clipboard.writeText(data.url);
        $("sound-note").textContent = "Link copied: " + data.url;
      }
    } catch (error) {
      $("sound-note").textContent = "Share this address: " + data.url;
    }
  });
  $("btn-full").addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen();
  });
})();

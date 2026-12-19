"""
weather.py  -  weather forecast for the signed-in user's area

Uses the free Open-Meteo service (https://open-meteo.com, no key needed).
Only the place name and its coordinates are sent there, never who the user is.
"""

import json
import time
import urllib.parse
import urllib.request

CACHE_SECONDS = 600
_cache = {}   # url -> (time fetched, data)


def _get(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    saved = _cache.get(full)
    if saved and time.time() - saved[0] < CACHE_SECONDS:
        return saved[1]
    with urllib.request.urlopen(full, timeout=8) as response:
        data = json.load(response)
    if len(_cache) > 200:
        _cache.clear()
    _cache[full] = (time.time(), data)
    return data


def find_place(name):
    """Return {lat, lon, label}, or None if there is no such place.
    Raises OSError if the service cannot be reached."""
    # "Baneshwor, Kathmandu": try the whole text, then each part
    for part in [name] + [p.strip() for p in name.split(",")[::-1]]:
        results = _get("https://geocoding-api.open-meteo.com/v1/search",
                       {"name": part, "count": 1}).get("results")
        if results:
            r = results[0]
            label = ", ".join(x for x in (r.get("name"), r.get("country")) if x)
            return {"lat": r["latitude"], "lon": r["longitude"], "label": label}
    return None


def forecast(place):
    data = _get("https://api.open-meteo.com/v1/forecast", {
        "latitude": place["lat"], "longitude": place["lon"], "timezone": "auto", "forecast_days": 5,
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max",
    })
    daily = data["daily"]
    days = [{"date": daily["time"][i], "code": daily["weather_code"][i],
             "max": daily["temperature_2m_max"][i], "min": daily["temperature_2m_min"][i],
             "rain": daily["precipitation_sum"][i] or 0,
             "chance": daily["precipitation_probability_max"][i] or 0}
            for i in range(len(daily["time"]))]
    now = data["current"]
    return {"place": place["label"], "days": days, "outlook": rain_outlook(days),
            "now": {"temp": now["temperature_2m"], "humidity": now["relative_humidity_2m"],
                    "rain": now["precipitation"], "code": now["weather_code"]}}


def rain_outlook(days):
    """A simple rule of thumb from forecast rain. NOT an official flood warning."""
    next_days = days[:3]
    wettest = max((d["rain"] for d in next_days), default=0)
    total = sum(d["rain"] for d in next_days)
    if wettest >= 60 or total >= 120:
        return {"level": "HIGH", "text": "Very heavy rain is forecast. Stay alert and keep your go-bag ready."}
    if wettest >= 25 or total >= 50:
        return {"level": "MODERATE", "text": "Significant rain is forecast. Watch the water level."}
    return {"level": "LOW", "text": "No heavy rain forecast for the next 3 days."}

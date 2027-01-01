"""Current weather from Open-Meteo. No API key.

Indian states, Union Territories, major cities, and country capitals resolve from
a local catalog. Any other city in the world is geocoded. Asking for India or the
world speaks a temperature snapshot. Replies are written to be read aloud.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Literal
from urllib.parse import quote

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.http import get_json
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.tools.places import (
    INDIA_CITIES_SNAPSHOT,
    INDIA_SNAPSHOT,
    WORLD_SNAPSHOT,
    Place,
    cities_snapshot_requested,
    india_snapshot_requested,
    resolve_catalog,
    world_snapshot_requested,
)

_BATCH = 80

Fetcher = Callable[[str], Any]

_CODES = {
    0: "clear skies",
    1: "mainly clear skies",
    2: "partly cloudy skies",
    3: "overcast skies",
    45: "fog",
    48: "freezing fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    81: "rain showers",
    82: "violent rain showers",
    95: "a thunderstorm",
    96: "a thunderstorm with hail",
    99: "a thunderstorm with hail",
}


class WeatherArgs(ToolArgs):
    place: str = Field(default="", max_length=80)
    focus: Literal["full", "temperature"] = "full"


class GetWeather(Tool[WeatherArgs]):
    """Read the current weather for a city, state, country, India, or the world."""

    name = "get_weather"
    risk = Risk.SAFE
    timeout_s = 30.0
    Args = WeatherArgs

    def __init__(self, home_place: str = "", fetch: Fetcher | None = None) -> None:
        self._home = home_place.strip()
        self._fetch = fetch or get_json

    def run(self, args: WeatherArgs) -> ToolResult:
        place = args.place.strip() or self._home
        if not place:
            return ToolResult.failed("Say weather in, then a city, state, or country.")
        try:
            if cities_snapshot_requested(place):
                return self._snapshot(INDIA_CITIES_SNAPSHOT, "Cities across India")
            if india_snapshot_requested(place):
                return self._snapshot(INDIA_SNAPSHOT, "Across India")
            if world_snapshot_requested(place):
                return self._snapshot(WORLD_SNAPSHOT, "Around the world")
            label, lat, lon = self._locate(place)
            current = self._currents(((label, lat, lon),))[0]
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        except (KeyError, TypeError, ValueError):
            return ToolResult.failed("Weather lookup failed.")
        return ToolResult.done(_speak_one(label, current, args.focus))

    def _locate(self, place: str) -> Place:
        known = resolve_catalog(place)
        if known is not None:
            return known
        geo = self._fetch(
            "https://geocoding-api.open-meteo.com/v1/search"
            f"?name={quote(place)}&count=5&language=en&format=json"
        )
        results = geo.get("results") if isinstance(geo, dict) else None
        if not results:
            raise ToolError(f"I could not find a place called {place}.")
        here = results[0]
        label = ", ".join(
            part for part in (here.get("name"), here.get("admin1"), here.get("country")) if part
        )
        return (label, float(here["latitude"]), float(here["longitude"]))

    def _forecast(self, spots: Sequence[Place]) -> Any:
        lats = ",".join(f"{spot[1]:.4f}" for spot in spots)
        lons = ",".join(f"{spot[2]:.4f}" for spot in spots)
        return self._fetch(
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lats}&longitude={lons}"
            "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m"
            "&temperature_unit=celsius&wind_speed_unit=kmh"
        )

    def _currents(self, spots: Sequence[Place]) -> list[dict[str, Any]]:
        currents: list[dict[str, Any]] = []
        for start in range(0, len(spots), _BATCH):
            chunk = spots[start : start + _BATCH]
            payload = self._forecast(chunk)
            blocks = payload if isinstance(payload, list) else [payload]
            for block in blocks:
                current = block.get("current") if isinstance(block, dict) else None
                if not isinstance(current, dict):
                    raise ToolError("The weather service did not return a reading.")
                currents.append(current)
        if len(currents) != len(spots):
            raise ToolError("The weather service did not return a reading.")
        return currents

    def _snapshot(self, spots: Sequence[Place], title: str) -> ToolResult:
        currents = self._currents(spots)
        bits = [
            f"{spot[0]} {_temp(current)}" for spot, current in zip(spots, currents, strict=True)
        ]
        return ToolResult.done(f"{title}, in Celsius. " + ". ".join(bits) + ".")


def _temp(current: dict[str, Any]) -> str:
    raw = current.get("temperature_2m")
    if raw is None:
        raise ToolError("The weather service did not return a reading.")
    value = float(raw)
    rounded = round(value)
    return str(rounded) if abs(value - rounded) < 0.05 else f"{value:.1f}"


def _speak_one(label: str, current: dict[str, Any], focus: str) -> str:
    temp = current.get("temperature_2m")
    if focus == "temperature":
        return f"In {label} it is {temp} degrees Celsius."
    code = int(current.get("weather_code") or 0)
    sky = _CODES.get(code, "unusual conditions")
    humidity = current.get("relative_humidity_2m")
    wind = current.get("wind_speed_10m")
    return (
        f"In {label} it is {temp} degrees Celsius with {sky}, "
        f"humidity {humidity} percent, wind {wind} kilometres an hour."
    )

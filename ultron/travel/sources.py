"""Official lookups for a trip briefing. No scrapes, no MCP process."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import atan2, cos, radians, sin, sqrt
from typing import Any
from urllib.parse import quote, urlencode

from ultron.errors import ToolError
from ultron.integrations.http import get_json
from ultron.research.sources import wikipedia_hits
from ultron.tools.places import resolve_catalog
from ultron.tools.weather import GetWeather, WeatherArgs

JsonFetcher = Callable[[str], object]
PostFn = Callable[[str, dict[str, Any]], object]

TAVILY_URL = "https://api.tavily.com/search"
AVIATIONSTACK_AIRPORTS = "https://api.aviationstack.com/v1/airports"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

_EARTH_KM = 6371.0


@dataclass(frozen=True, slots=True)
class GeoSpot:
    label: str
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class Airport:
    name: str
    code: str

    def spoken(self) -> str:
        return f"{self.name} ({self.code})" if self.code else self.name


@dataclass(frozen=True, slots=True)
class Stay:
    name: str
    area: str
    stars: str

    def spoken(self) -> str:
        extra = " · ".join(part for part in (self.area, self.stars) if part)
        return f"{self.name} ({extra})" if extra else self.name


def place_notes(destination: str, fetch_json: JsonFetcher) -> str:
    hits = wikipedia_hits(destination, fetch_json, limit=1)
    if not hits:
        return ""
    hit = hits[0]
    line = hit.snippet.strip()
    if hit.url:
        line += f" Source: {hit.url}."
    return line


def place_weather(destination: str, fetch_json: JsonFetcher) -> str:
    result = GetWeather(fetch=fetch_json).run(WeatherArgs(place=destination))
    return result.message


_AIRPORTS: dict[str, tuple[Airport, ...]] = {
    "delhi": (Airport("Indira Gandhi International Airport", "DEL"),),
    "new delhi": (Airport("Indira Gandhi International Airport", "DEL"),),
    "ncr": (Airport("Indira Gandhi International Airport", "DEL"),),
    "mumbai": (Airport("Chhatrapati Shivaji Maharaj International Airport", "BOM"),),
    "bombay": (Airport("Chhatrapati Shivaji Maharaj International Airport", "BOM"),),
    "navi mumbai": (Airport("Chhatrapati Shivaji Maharaj International Airport", "BOM"),),
    "bengaluru": (Airport("Kempegowda International Airport", "BLR"),),
    "bangalore": (Airport("Kempegowda International Airport", "BLR"),),
    "chennai": (Airport("Chennai International Airport", "MAA"),),
    "madras": (Airport("Chennai International Airport", "MAA"),),
    "kolkata": (Airport("Netaji Subhas Chandra Bose International Airport", "CCU"),),
    "calcutta": (Airport("Netaji Subhas Chandra Bose International Airport", "CCU"),),
    "hyderabad": (Airport("Rajiv Gandhi International Airport", "HYD"),),
    "jaipur": (Airport("Jaipur International Airport", "JAI"),),
    "rajasthan": (Airport("Jaipur International Airport", "JAI"),),
    "pune": (Airport("Pune Airport", "PNQ"),),
    "poona": (Airport("Pune Airport", "PNQ"),),
    "ahmedabad": (Airport("Sardar Vallabhbhai Patel International Airport", "AMD"),),
    "goa": (
        Airport("Manohar International Airport", "GOX"),
        Airport("Dabolim Airport", "GOI"),
    ),
    "kochi": (Airport("Cochin International Airport", "COK"),),
    "cochin": (Airport("Cochin International Airport", "COK"),),
    "kerala": (
        Airport("Cochin International Airport", "COK"),
        Airport("Thiruvananthapuram International Airport", "TRV"),
    ),
    "thiruvananthapuram": (Airport("Thiruvananthapuram International Airport", "TRV"),),
    "trivandrum": (Airport("Thiruvananthapuram International Airport", "TRV"),),
    "lucknow": (Airport("Chaudhary Charan Singh International Airport", "LKO"),),
    "varanasi": (Airport("Lal Bahadur Shastri Airport", "VNS"),),
    "amritsar": (Airport("Sri Guru Ram Dass Jee International Airport", "ATQ"),),
    "guwahati": (Airport("Lokpriya Gopinath Bordoloi International Airport", "GAU"),),
    "patna": (Airport("Jay Prakash Narayan Airport", "PAT"),),
    "indore": (Airport("Devi Ahilya Bai Holkar Airport", "IDR"),),
    "nagpur": (Airport("Dr. Babasaheb Ambedkar International Airport", "NAG"),),
    "bhopal": (Airport("Raja Bhoj Airport", "BHO"),),
    "coimbatore": (Airport("Coimbatore International Airport", "CJB"),),
    "visakhapatnam": (Airport("Visakhapatnam Airport", "VTZ"),),
}

_STAYS: dict[str, tuple[Stay, ...]] = {
    "mumbai": (
        Stay("The Taj Mahal Palace", "Colaba", "5 star"),
        Stay("The Oberoi Mumbai", "Nariman Point", "5 star"),
        Stay("Trident Nariman Point", "Nariman Point", "5 star"),
    ),
    "bombay": (
        Stay("The Taj Mahal Palace", "Colaba", "5 star"),
        Stay("The Oberoi Mumbai", "Nariman Point", "5 star"),
        Stay("Trident Nariman Point", "Nariman Point", "5 star"),
    ),
    "delhi": (
        Stay("The Imperial", "Janpath", "5 star"),
        Stay("The Lodhi", "Lodhi Road", "5 star"),
        Stay("The Claridges", "Aurangzeb Road", "5 star"),
    ),
    "new delhi": (
        Stay("The Imperial", "Janpath", "5 star"),
        Stay("The Lodhi", "Lodhi Road", "5 star"),
        Stay("The Claridges", "Aurangzeb Road", "5 star"),
    ),
    "jaipur": (
        Stay("Rambagh Palace", "Bani Park", "5 star"),
        Stay("Hotel Pearl Palace", "Hathroi Fort", ""),
        Stay("Samode Haveli", "Gangapole", ""),
    ),
    "bengaluru": (
        Stay("The Oberoi Bengaluru", "MG Road", "5 star"),
        Stay("Taj West End", "Race Course Road", "5 star"),
        Stay("The Leela Palace Bengaluru", "Old Airport Road", "5 star"),
    ),
    "bangalore": (
        Stay("The Oberoi Bengaluru", "MG Road", "5 star"),
        Stay("Taj West End", "Race Course Road", "5 star"),
        Stay("The Leela Palace Bengaluru", "Old Airport Road", "5 star"),
    ),
    "goa": (
        Stay("Taj Fort Aguada Resort", "Candolim", "5 star"),
        Stay("The Leela Goa", "Mobor", "5 star"),
        Stay("Alila Diwa Goa", "Majorda", "5 star"),
    ),
}


def _place_key(name: str) -> str:
    return " ".join(name.lower().split())


def known_airports(place: str) -> list[Airport]:
    key = _place_key(place)
    return list(_AIRPORTS.get(key) or _AIRPORTS.get(key.split(" ")[0], ()))


def known_stays(place: str) -> list[Stay]:
    key = _place_key(place)
    return list(_STAYS.get(key) or _STAYS.get(key.split(" ")[0], ()))


def locate_place(name: str, fetch_json: JsonFetcher) -> GeoSpot | None:
    text = " ".join(name.split())
    if not text:
        return None
    known = resolve_catalog(text)
    if known is not None:
        return GeoSpot(known[0], known[1], known[2])
    try:
        raw = _json(
            fetch_json,
            f"{GEOCODE_URL}?name={quote(text)}&count=5&language=en&format=json",
        )
    except ToolError:
        return None
    rows = raw.get("results") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        return None
    here = rows[0]
    if not isinstance(here, dict):
        return None
    try:
        lat = float(here["latitude"])
        lon = float(here["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    label = ", ".join(
        part for part in (here.get("name"), here.get("admin1"), here.get("country")) if part
    )
    return GeoSpot(label or text, lat, lon)


def flight_briefing(
    destination: str,
    origin: str,
    fetch_json: JsonFetcher,
    *,
    aviationstack_api_key: str = "",
) -> str:
    """Route + nearby airports from OSM / Wikipedia. Optional AviationStack extra."""
    dest_spot = locate_place(destination, fetch_json)
    origin_spot = locate_place(origin, fetch_json) if origin.strip() else None
    dest_air = known_airports(destination) or _airports_for(destination, dest_spot, fetch_json)
    origin_air = known_airports(origin) or (
        _airports_for(origin, origin_spot, fetch_json) if origin_spot else []
    )
    if aviationstack_api_key.strip():
        try:
            extra = aviation_airports(destination, aviationstack_api_key, fetch_json)
        except ToolError as exc:
            extra = f"AviationStack unavailable ({exc})."
        if extra:
            dest_air = _merge_airports(dest_air, extra)

    parts: list[str] = ["Flight plan (advice only — not a ticket, fare, or reservation)."]
    if origin_spot and dest_spot and _same_city(origin_spot, dest_spot):
        parts.append(f"{dest_spot.label} is already your origin. No intercity flight is required.")
    elif origin_spot and dest_spot and (origin_air or dest_air):
        km = _km(origin_spot, dest_spot)
        parts.append(
            _route_line(
                origin,
                destination,
                origin_air[0] if origin_air else None,
                dest_air[0] if dest_air else None,
                km,
            )
        )
        parts.append(_flight_advice(km))
    elif dest_air:
        names = "; ".join(item.spoken() for item in dest_air[:3])
        parts.append(f"Route: fly into {names}.")
    else:
        parts.append(
            f"I could not pin an airport for {destination}. "
            "Check the official airport or airline site for that city."
        )
    if origin_air:
        parts.append("From: " + "; ".join(item.spoken() for item in origin_air[:3]) + ".")
    if dest_air:
        parts.append("To: " + "; ".join(item.spoken() for item in dest_air[:3]) + ".")
    parts.append("Confirm times and fares on the airline's official site before you pay.")
    return "\n".join(parts)


def hotel_briefing(
    destination: str,
    fetch_json: JsonFetcher,
    *,
    tavily_api_key: str = "",
    post: PostFn | None = None,
) -> str:
    """Named stays from OpenStreetMap, then Wikipedia. Optional Tavily extra."""
    spot = locate_place(destination, fetch_json)
    stays = known_stays(destination)
    if not stays:
        stays = nearby_stays(spot, fetch_json) if spot is not None else []
    if not stays:
        stays = nominatim_stays(destination, fetch_json)
    wiki = ""
    if not stays:
        wiki = _wiki_line(f"{destination} hotel", fetch_json)
    live = ""
    if tavily_api_key.strip() and post is not None:
        try:
            live = tavily_hotels(destination, tavily_api_key, post)
        except ToolError as exc:
            live = f"Live hotel search unavailable ({exc})."

    parts: list[str] = [f"Hotel plan for {destination} (advice only — nothing is reserved)."]
    if stays:
        parts.append(f"{len(stays)} places to consider in the city:")
        for index, stay in enumerate(stays[:8], start=1):
            parts.append(f"{index}. {stay.spoken()}")
        parts.append("Use these as a shortlist. Book on the hotel's official site.")
    elif wiki:
        parts.append(wiki)
    else:
        parts.append(
            f"I could not list hotels in {destination} from the map. "
            "Search the city's official tourism site."
        )
    if live:
        parts.append(live)
    return "\n".join(parts)


def nearby_airports(spot: GeoSpot, fetch_json: JsonFetcher) -> list[Airport]:
    query = (
        "[out:json][timeout:6];"
        f'(nwr["aeroway"="aerodrome"](around:80000,{spot.lat:.4f},{spot.lon:.4f}););'
        "out tags center 8;"
    )
    elements = _overpass(query, fetch_json)
    found: list[Airport] = []
    seen: set[str] = set()
    for tags in elements:
        kind = str(tags.get("aerodrome:type") or tags.get("aerodrome") or "").lower()
        if kind in {"heliport", "helipad"}:
            continue
        name = _tag_name(tags)
        if not name:
            continue
        code = str(tags.get("iata") or tags.get("icao") or "").strip().upper()
        key = code or name.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(Airport(name=name, code=code))
    return found[:5]


def nearby_stays(spot: GeoSpot, fetch_json: JsonFetcher) -> list[Stay]:
    query = (
        "[out:json][timeout:6];("
        f'nwr["tourism"="hotel"](around:5000,{spot.lat:.4f},{spot.lon:.4f});'
        f'nwr["tourism"="guest_house"](around:5000,{spot.lat:.4f},{spot.lon:.4f});'
        f'nwr["tourism"="hostel"](around:5000,{spot.lat:.4f},{spot.lon:.4f});'
        ");out tags center 12;"
    )
    found: list[Stay] = []
    seen: set[str] = set()
    for tags in _overpass(query, fetch_json):
        name = _tag_name(tags)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        area = str(
            tags.get("addr:suburb")
            or tags.get("addr:district")
            or tags.get("addr:neighbourhood")
            or tags.get("addr:city")
            or ""
        ).strip()
        stars = str(tags.get("stars") or "").strip()
        if stars and "star" not in stars.lower():
            stars = f"{stars} star"
        found.append(Stay(name=name, area=area, stars=stars))
    return found[:8]


def nominatim_stays(destination: str, fetch_json: JsonFetcher) -> list[Stay]:
    url = (
        f"{NOMINATIM_URL}?{urlencode({'q': f'hotel {destination}', 'format': 'json', 'limit': 8})}"
    )
    try:
        raw = _json(fetch_json, url, timeout=6.0)
    except ToolError:
        return []
    rows = raw if isinstance(raw, list) else []
    found: list[Stay] = []
    seen: set[str] = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        display = str(item.get("display_name") or "").strip()
        if not name:
            name = display.split(",")[0].strip()
        if not name or name.lower() in seen:
            continue
        kind = f"{item.get('class', '')} {item.get('type', '')} {display}".lower()
        if not any(word in kind for word in ("hotel", "guest", "hostel", "tourism")):
            continue
        seen.add(name.lower())
        area = ", ".join(part.strip() for part in display.split(",")[1:3] if part.strip())
        found.append(Stay(name=name, area=area, stars=""))
    return found[:8]


def tavily_hotels(destination: str, api_key: str, post: PostFn) -> str:
    """Official Tavily search. Off when no key is set."""
    key = api_key.strip()
    if not key:
        return ""
    payload = {
        "api_key": key,
        "query": f"hotels in {destination} official tourism",
        "max_results": 3,
        "search_depth": "basic",
    }
    raw = post(TAVILY_URL, payload)
    rows = raw.get("results") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ToolError("Tavily returned no hotel results.")
    lines: list[str] = []
    for item in rows[:3]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        snippet = str(item.get("content") or "").strip()
        if title and url:
            lines.append(f"{title} ({url}) {snippet}"[:400])
    if not lines:
        raise ToolError("Tavily returned no hotel results.")
    return "Live hotel search (Tavily):\n" + "\n".join(lines)


def aviation_airports(destination: str, api_key: str, fetch_json: JsonFetcher) -> str:
    """Official AviationStack airport list. Off when no key is set."""
    key = api_key.strip()
    if not key:
        return ""
    query = urlencode({"access_key": key, "search": destination, "limit": 5})
    raw = fetch_json(f"{AVIATIONSTACK_AIRPORTS}?{query}")
    rows = raw.get("data") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ToolError("AviationStack returned no airports.")
    names: list[str] = []
    for item in rows[:5]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("airport_name") or item.get("airport") or "").strip()
        iata = str(item.get("iata_code") or "").strip()
        if name and iata:
            names.append(f"{name} ({iata})")
        elif name:
            names.append(name)
    if not names:
        raise ToolError("AviationStack returned no airports.")
    return "Live airports (AviationStack): " + "; ".join(names)


def _airports_for(place: str, spot: GeoSpot | None, fetch_json: JsonFetcher) -> list[Airport]:
    found = nearby_airports(spot, fetch_json) if spot is not None else []
    if found:
        return found
    found = nominatim_airports(place, fetch_json)
    if found:
        return found
    wiki = _wiki_line(f"{place} airport", fetch_json)
    if wiki:
        return [Airport(name=wiki.split(".")[0][:80], code="")]
    return []


def nominatim_airports(place: str, fetch_json: JsonFetcher) -> list[Airport]:
    url = f"{NOMINATIM_URL}?{urlencode({'q': f'{place} airport', 'format': 'json', 'limit': 5})}"
    try:
        raw = _json(fetch_json, url, timeout=6.0)
    except ToolError:
        return []
    found: list[Airport] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        display = str(item.get("display_name") or "").strip()
        name = str(item.get("name") or display.split(",")[0]).strip()
        kind = f"{item.get('type', '')} {display}".lower()
        if "airport" not in kind and "aerodrome" not in kind:
            continue
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        found.append(Airport(name=name, code=""))
    return found[:5]


def _merge_airports(found: list[Airport], live: str) -> list[Airport]:
    extra: list[Airport] = []
    for chunk in live.split(":", 1)[-1].split(";"):
        chunk = chunk.strip(" .")
        if not chunk:
            continue
        if chunk.endswith(")") and "(" in chunk:
            name, code = chunk.rsplit("(", 1)
            extra.append(Airport(name=name.strip(), code=code.strip(") ")))
        else:
            extra.append(Airport(name=chunk, code=""))
    merged = list(found)
    seen = {item.code or item.name.lower() for item in merged}
    for item in extra:
        key = item.code or item.name.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged[:5]


def _route_line(
    origin: str,
    destination: str,
    leave: Airport | None,
    arrive: Airport | None,
    km: float | None,
) -> str:
    left = leave.spoken() if leave else origin
    right = arrive.spoken() if arrive else destination
    distance = f", about {int(round(km))} km" if km is not None else ""
    air = ""
    if km is not None:
        minutes = max(40, int(km / 13) + 35)
        if minutes < 90:
            air = f", about {minutes} minutes in the air"
        else:
            hours = minutes / 60
            air = f", about {hours:.1f} hours in the air"
    return f"Route: {left} → {right}{distance}{air}."


def _flight_advice(km: float | None) -> str:
    if km is None:
        return "Typical scheduled flights; confirm the official timetable."
    if km < 180:
        return "This is a short hop — train or road may be simpler than flying."
    if km < 900:
        return "A direct domestic flight is the usual choice; allow extra time at the airport."
    return "Plan a full travel day. Long-haul times vary by airline and stops."


def _wiki_line(query: str, fetch_json: JsonFetcher) -> str:
    try:
        hits = wikipedia_hits(query, fetch_json, limit=1)
    except ToolError:
        return ""
    if not hits:
        return ""
    hit = hits[0]
    line = hit.snippet.strip()
    if hit.url:
        line += f" Source: {hit.url}."
    return line


def _overpass(query: str, fetch_json: JsonFetcher) -> list[dict[str, str]]:
    url = f"{OVERPASS_URL}?data={quote(query)}"
    try:
        raw = _json(fetch_json, url, timeout=8.0)
    except ToolError:
        return []
    rows = raw.get("elements") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return []
    tags_list: list[dict[str, str]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        tags = item.get("tags")
        if isinstance(tags, dict):
            tags_list.append({str(key): str(value) for key, value in tags.items()})
    return tags_list


def _tag_name(tags: dict[str, str]) -> str:
    return (tags.get("name:en") or tags.get("name") or "").strip()


def _json(fetch_json: JsonFetcher, url: str, timeout: float = 8.0) -> object:
    if fetch_json is get_json:
        return get_json(url, timeout=timeout)
    return fetch_json(url)


def _km(start: GeoSpot, end: GeoSpot) -> float:
    dlat = radians(end.lat - start.lat)
    dlon = radians(end.lon - start.lon)
    angle = (
        sin(dlat / 2) ** 2 + cos(radians(start.lat)) * cos(radians(end.lat)) * sin(dlon / 2) ** 2
    )
    return 2 * _EARTH_KM * atan2(sqrt(angle), sqrt(1 - angle))


def _same_city(left: GeoSpot, right: GeoSpot) -> bool:
    return _km(left, right) < 35

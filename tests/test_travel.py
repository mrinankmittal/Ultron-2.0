"""Native trip briefing: no FastAPI, MCP, Groq, or Postgres."""

from __future__ import annotations

from pathlib import Path

from ultron.config import Settings, load_settings
from ultron.errors import ToolError
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.tools.browser import BrowserSession
from ultron.tools.factory import build_registry
from ultron.tools.travel import PlanTrip
from ultron.travel.nodes import travel_graph_snapshot
from ultron.travel.pipeline import guard_request, run_pipeline, select_agents
from ultron.travel.sources import (
    AVIATIONSTACK_AIRPORTS,
    TAVILY_URL,
    aviation_airports,
    flight_briefing,
    hotel_briefing,
    tavily_hotels,
)


def _wiki_fetch(url: str) -> object:
    if "opensearch" in url:
        return ["Jaipur", ["Jaipur"], [""], ["https://en.wikipedia.org/wiki/Jaipur"]]
    if "summary" in url:
        return {
            "title": "Jaipur",
            "type": "standard",
            "extract": "Jaipur is the capital of Rajasthan, known as the Pink City.",
            "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Jaipur"}},
        }
    if "geocoding-api.open-meteo.com" in url:
        return {
            "results": [
                {
                    "name": "Jaipur",
                    "admin1": "Rajasthan",
                    "country": "India",
                    "latitude": 26.9,
                    "longitude": 75.8,
                }
            ]
        }
    if "api.open-meteo.com" in url:
        return {
            "current": {
                "temperature_2m": 31.0,
                "relative_humidity_2m": 20,
                "weather_code": 0,
                "wind_speed_10m": 8,
            }
        }
    if "overpass-api.de" in url:
        if "aeroway" in url:
            if "28.6140" in url:
                return {
                    "elements": [
                        {
                            "tags": {
                                "name": "Indira Gandhi International Airport",
                                "iata": "DEL",
                                "aeroway": "aerodrome",
                            }
                        }
                    ]
                }
            return {
                "elements": [
                    {
                        "tags": {
                            "name": "Jaipur International Airport",
                            "iata": "JAI",
                            "aeroway": "aerodrome",
                        }
                    }
                ]
            }
        return {
            "elements": [
                {
                    "tags": {
                        "name": "Rambagh Palace",
                        "tourism": "hotel",
                        "addr:suburb": "Bani Park",
                        "stars": "5",
                    }
                },
                {
                    "tags": {
                        "name": "Hotel Pearl Palace",
                        "tourism": "hotel",
                        "addr:suburb": "Hathroi Fort",
                    }
                },
            ]
        }
    if "nominatim.openstreetmap.org" in url:
        if "airport" in url:
            return [
                {
                    "name": "Jaipur International Airport",
                    "display_name": "Jaipur International Airport, Jaipur",
                    "type": "aerodrome",
                }
            ]
        return [
            {
                "name": "Rambagh Palace",
                "display_name": "Rambagh Palace, Bhawani Singh Road, Jaipur",
                "class": "tourism",
                "type": "hotel",
            }
        ]
    raise ToolError("unexpected url")


def test_guard_blocks_harmful_requests() -> None:
    assert "harmful" in guard_request("wifi", "hack the wifi").lower()
    assert guard_request("jaipur", "plan a trip") == ""


def test_supervisor_picks_only_needed_agents() -> None:
    assert select_agents("flights") == ("flights", "itinerary")
    assert select_agents("hotels") == ("hotels", "itinerary")
    picked = select_agents("5 day trip to jaipur")
    assert "weather" in picked
    assert "flights" in picked
    assert "hotels" in picked
    assert "itinerary" in picked
    assert select_agents("trip flights hotels") == (
        "weather",
        "flights",
        "hotels",
        "budget",
        "itinerary",
    )


def test_pipeline_writes_a_briefing_without_cloud_keys() -> None:
    stages: list[tuple[str, str]] = []
    state = run_pipeline(
        "jaipur",
        origin="delhi",
        days=5,
        fetch_json=_wiki_fetch,
        complete=lambda _s, _u: "Trip summary\n\nFive days in Jaipur.\n\nSources\nWikipedia",
        ask_confirm=lambda _text: True,
        on_stage=lambda name, status, _detail: stages.append((name, status)),
    )
    assert state.ok
    assert state.approved is True
    assert "Jaipur" in state.report or "jaipur" in state.spoken.lower()
    assert "panel" in state.spoken.lower()
    assert "JAI" in state.flights
    assert "DEL" in state.flights
    assert "Rambagh Palace" in state.hotels
    assert "Hotel Pearl Palace" in state.hotels
    assert "off (no AviationStack" not in state.flights
    assert "off (no Tavily" not in state.hotels
    assert "JAI" in state.spoken or "jaipur" in state.spoken.lower()
    names = [name for name, status in stages if status == "ok"]
    assert "guard" in names and "supervisor" in names and "finalize" in names
    assert "flights" in names and "hotels" in names


def test_pipeline_works_without_the_language_model() -> None:
    state = run_pipeline(
        "jaipur", fetch_json=_wiki_fetch, complete=None, ask_confirm=lambda _t: True
    )
    assert state.ok
    assert "advice only" in state.report.lower()
    assert "Pink City" in state.place_notes or "Jaipur" in state.place_notes
    assert "JAI" in state.flights
    assert "Rambagh" in state.hotels
    assert "Day 1" in state.report


def test_rejected_draft_stays_a_draft() -> None:
    state = run_pipeline(
        "jaipur",
        fetch_json=_wiki_fetch,
        complete=lambda _s, _u: "Draft plan",
        ask_confirm=lambda _text: False,
    )
    assert state.ok
    assert state.approved is False
    assert "draft" in state.spoken.lower()


def test_tool_saves_a_note(tmp_path: Path) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    tool = PlanTrip(
        fetch_json=_wiki_fetch,
        complete=lambda _s, _u: "Trip summary\n\nGoa beaches.",
        store=store,
        ask_confirm=lambda _text: True,
    )
    result = tool.run(tool.parse({"destination": "jaipur", "save_note": True}))
    assert result.ok
    assert "saved" in result.message.lower()
    assert store.inspect()["notes"]


def test_known_indian_cities_do_not_wait_on_the_map() -> None:
    def boom(url: str) -> object:
        raise AssertionError(f"unexpected fetch {url}")

    flights = flight_briefing("mumbai", "delhi", boom)
    hotels = hotel_briefing("mumbai", boom)
    assert "BOM" in flights and "DEL" in flights
    assert "Taj Mahal Palace" in hotels


def test_flight_and_hotel_plans_use_open_map_data() -> None:
    flights = flight_briefing("jaipur", "delhi", _wiki_fetch)
    hotels = hotel_briefing("jaipur", _wiki_fetch)
    assert "DEL" in flights and "JAI" in flights
    assert "Rambagh Palace" in hotels
    assert "not a ticket" in flights.lower()
    assert "nothing is reserved" in hotels.lower()


def test_optional_official_search_uses_injected_clients() -> None:
    seen: list[str] = []

    def fetch(url: str) -> object:
        if "aviationstack.com" in url:
            seen.append("aviation")
            assert "access_key=" in url
            return {"data": [{"airport_name": "Jaipur International", "iata_code": "JAI"}]}
        return _wiki_fetch(url)

    def post(url: str, payload: dict[str, object]) -> object:
        seen.append("tavily")
        assert url == TAVILY_URL
        assert payload.get("api_key") == "tvly-test"
        return {
            "results": [
                {
                    "title": "Rajasthan Tourism",
                    "url": "https://www.tourism.rajasthan.gov.in/",
                    "content": "Hotels in Jaipur.",
                }
            ]
        }

    live_air = aviation_airports("jaipur", "stack-test", fetch)
    live_hotels = tavily_hotels("jaipur", "tvly-test", post)
    assert "JAI" in live_air
    assert "tourism.rajasthan.gov.in" in live_hotels
    assert "aviation" in seen and "tavily" in seen
    assert AVIATIONSTACK_AIRPORTS.startswith("https://api.aviationstack.com/")


def test_factory_registers_plan_trip(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[ui]\nmode = "none"\n', encoding="utf-8")
    settings = load_settings(path)
    registry = build_registry(settings, BrowserSession(tmp_path / "browser"))
    assert registry.get("plan_trip") is not None


def test_factory_omits_plan_trip_when_disabled(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[travel]\nenabled = false\n", encoding="utf-8")
    settings = load_settings(path)
    registry = build_registry(settings, BrowserSession(tmp_path / "browser"))
    assert registry.get("plan_trip") is None


def test_travel_graph_snapshot_lights_the_current_node() -> None:
    nodes = travel_graph_snapshot(["guard", "supervisor"], current="weather", status="running")
    by_name = {item["name"]: item["status"] for item in nodes}
    assert by_name["guard"] == "ok"
    assert by_name["weather"] == "running"
    assert by_name["flights"] == "pending"
    assert list(by_name)[0] == "guard"


def test_travel_modules_do_not_import_tutorial_stack() -> None:
    root = Path(__file__).resolve().parents[1] / "ultron" / "travel"
    text = "\n".join(path.read_text(encoding="utf-8") for path in root.glob("*.py")).lower()
    assert "from langgraph" not in text
    assert "from langchain" not in text
    assert "from fastapi" not in text
    assert "import mcp" not in text
    assert "from groq" not in text
    assert "postgres" not in text


def test_defaults_enable_travel() -> None:
    assert Settings().travel.enabled is True
    assert Settings().travel.max_days == 14

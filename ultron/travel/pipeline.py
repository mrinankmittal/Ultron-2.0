"""Guard → supervisor → specialists → draft → optional approve. Advice only."""

from __future__ import annotations

import re
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

from ultron.errors import ProviderError, ToolError
from ultron.integrations.http import get_json, post_json
from ultron.travel.sources import flight_briefing, hotel_briefing, place_notes, place_weather

JsonFetcher = Callable[[str], object]
PostFn = Callable[[str, dict[str, object]], object]
CompleteFn = Callable[[str, str], str]
StageFn = Callable[[str, str, str], None]
AskFn = Callable[[str], bool]

AGENT_ORDER: tuple[str, ...] = ("weather", "flights", "hotels", "budget", "itinerary")

_BLOCK = re.compile(
    r"\b("
    r"hack|exploit|malware|ransomware|bomb|weapon|steal password|kill|"
    r"attack (?:the )?wifi|ddos|phishing"
    r")\b",
    re.IGNORECASE,
)

WRITER_SYSTEM = (
    "You write practical travel briefings, not bookings. "
    "Use only the research provided. Label prices and flight times as estimates. "
    "Do not claim a ticket or hotel was reserved."
)
WRITER_USER = """Write a trip briefing.

Origin: {origin}
Destination: {destination}
Days: {days}
Request: {query}
Agents to cover: {agents}

Place notes:
{place}

Weather:
{weather}

Flights:
{flights}

Hotels:
{hotels}

Budget:
{budget}

Use these sections (skip any agent that was not selected):
- Trip summary
- Weather
- Flights — name the route and airports from the research (estimates only)
- Hotels — name at least two stays from the research (not a reservation)
- Day-by-day outline — day 1 is arrival and hotel check-in
- Budget notes (approximate)
- Sources

Keep the whole briefing under 180 words."""


@dataclass(slots=True)
class TravelState:
    destination: str
    origin: str = ""
    days: int = 5
    query: str = ""
    selected: tuple[str, ...] = ()
    place_notes: str = ""
    weather: str = ""
    flights: str = ""
    hotels: str = ""
    budget: str = ""
    itinerary: str = ""
    report: str = ""
    spoken: str = ""
    error: str = ""
    approved: bool | None = None
    stages: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.report) and not self.error


def bound_days(days: int, default: int = 5, maximum: int = 14) -> int:
    if days < 1:
        return default
    return min(days, maximum)


def select_agents(query: str) -> tuple[str, ...]:
    text = query.lower()
    picked: list[str] = []
    whole_trip = any(word in text for word in ("trip", "itinerary", "yatra", "vacation", "holiday"))
    if whole_trip or any(
        word in text for word in ("flight", "fly", "airfare", "airport", "airline")
    ):
        picked.append("flights")
    if whole_trip or any(word in text for word in ("hotel", "stay", "hostel", "accommodation")):
        picked.append("hotels")
    if whole_trip or any(word in text for word in ("weather", "climate", "pack", "forecast")):
        picked.append("weather")
    if whole_trip or any(
        word in text for word in ("budget", "cheap", "afford", "rupee", "dollar", "under")
    ):
        picked.append("budget")
    if not picked:
        picked = ["weather", "flights", "hotels", "budget"]
    if "itinerary" not in picked:
        picked.append("itinerary")
    return tuple(name for name in AGENT_ORDER if name in picked)


def guard_request(destination: str, query: str) -> str:
    blob = f"{destination} {query}"
    if _BLOCK.search(blob):
        return "I will not plan a trip that asks for harmful or illegal help."
    if len(destination.strip()) < 2:
        return "I need a destination to plan a trip."
    return ""


def run_pipeline(
    destination: str,
    *,
    origin: str = "",
    days: int = 5,
    query: str = "",
    fetch_json: JsonFetcher | None = None,
    post: PostFn | None = None,
    complete: CompleteFn | None = None,
    ask_confirm: AskFn | None = None,
    tavily_api_key: str = "",
    aviationstack_api_key: str = "",
    max_days: int = 14,
    on_stage: StageFn | None = None,
) -> TravelState:
    state = TravelState(
        destination=" ".join(destination.split()),
        origin=" ".join(origin.split()),
        days=bound_days(days, maximum=max_days),
        query=" ".join((query or f"trip to {destination}").split()),
    )
    fetch = fetch_json or get_json
    poster = post or post_json

    reason = guard_request(state.destination, state.query)
    if reason:
        state.error = reason
        _emit(on_stage, "guard", "failed", reason)
        return state
    state.stages.append("guard")
    _emit(on_stage, "guard", "ok", "travel request")

    state.selected = select_agents(state.query)
    state.stages.append("supervisor")
    _emit(on_stage, "supervisor", "ok", ", ".join(state.selected))

    if "weather" in state.selected:
        _emit(on_stage, "weather", "running", state.destination)
    if "flights" in state.selected:
        _emit(on_stage, "flights", "running", state.destination)
    if "hotels" in state.selected:
        _emit(on_stage, "hotels", "running", state.destination)

    def _notes() -> str:
        return place_notes(state.destination, fetch)

    def _weather() -> str:
        return place_weather(state.destination, fetch)

    def _flights() -> str:
        return flight_briefing(
            state.destination,
            state.origin,
            fetch,
            aviationstack_api_key=aviationstack_api_key,
        )

    def _hotels() -> str:
        return hotel_briefing(
            state.destination,
            fetch,
            tavily_api_key=tavily_api_key,
            post=poster,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        notes_f = pool.submit(_notes)
        weather_f = pool.submit(_weather) if "weather" in state.selected else None
        flights_f = pool.submit(_flights) if "flights" in state.selected else None
        hotels_f = pool.submit(_hotels) if "hotels" in state.selected else None

    try:
        state.place_notes = notes_f.result()
    except ToolError as exc:
        state.place_notes = str(exc)
    if weather_f is not None:
        _take(state, "weather", weather_f, on_stage)
    if flights_f is not None:
        _take(state, "flights", flights_f, on_stage)
    if hotels_f is not None:
        _take(state, "hotels", hotels_f, on_stage)

    if "budget" in state.selected:
        state.budget = _budget_notes(state)
        state.stages.append("budget")
        _emit(on_stage, "budget", "ok", "approximate")

    _emit(on_stage, "itinerary", "running", f"{state.days} days")
    if complete is None:
        state.report = _fallback_report(state)
        state.stages.append("itinerary")
        _emit(on_stage, "itinerary", "ok", "facts only")
    else:
        try:
            state.report = complete(WRITER_SYSTEM, _writer_user(state))
        except (ProviderError, ToolError) as exc:
            state.report = _fallback_report(state) + f"\n\nDraft unavailable ({exc})."
            _emit(on_stage, "itinerary", "failed", str(exc))
        else:
            if not state.report.strip():
                state.report = _fallback_report(state)
            state.stages.append("itinerary")
            _emit(on_stage, "itinerary", "ok", "draft ready")

    _emit(on_stage, "approve", "running", "review the draft")
    if ask_confirm is None:
        state.approved = True
    else:
        preview = (state.report or state.destination)[:360]
        state.approved = ask_confirm(
            f"Use this as the final trip briefing for {state.destination}? "
            f"This is advice only — I will not book anything.\n\n{preview}"
        )
    state.stages.append("approve")
    _emit(
        on_stage,
        "approve",
        "ok" if state.approved else "failed",
        "approved" if state.approved else "draft only",
    )

    state.spoken = _spoken(state)
    state.stages.append("finalize")
    _emit(on_stage, "finalize", "ok" if state.ok else "failed", "briefing ready")
    return state


def _writer_user(state: TravelState) -> str:
    return WRITER_USER.format(
        origin=state.origin or "not set",
        destination=state.destination,
        days=state.days,
        query=state.query,
        agents=", ".join(state.selected),
        place=state.place_notes or "None",
        weather=state.weather or "None",
        flights=state.flights or "None",
        hotels=state.hotels or "None",
        budget=state.budget or "None",
    )


def _fallback_report(state: TravelState) -> str:
    parts = [
        f"Trip briefing for {state.destination} ({state.days} days).",
        "This is advice only. I have not booked flights or hotels.",
    ]
    if state.place_notes:
        parts.append(state.place_notes)
    if state.weather:
        parts.append(state.weather)
    if state.flights:
        parts.append(state.flights)
    if state.hotels:
        parts.append(state.hotels)
    if state.budget:
        parts.append(state.budget)
    outline = _day_outline(state)
    if outline:
        parts.append(outline)
    return "\n\n".join(parts)


def _spoken(state: TravelState) -> str:
    if state.error:
        return state.error
    if state.origin:
        lead = f"I planned a {state.days}-day trip from {state.origin} to {state.destination}"
    else:
        lead = f"I planned a {state.days}-day trip to {state.destination}"
    bits = [lead]
    route = _first_route(state.flights)
    if route:
        bits.append(route)
    hotels = _hotel_count(state.hotels)
    if hotels:
        bits.append(f"{hotels} hotels on the list")
    if state.approved:
        bits.append("The full briefing is on the panel. This is advice, not a booking")
    else:
        bits.append("I left it as a draft on the panel. Nothing was booked")
    return ". ".join(bit.rstrip(" .") for bit in bits) + "."


def _budget_notes(state: TravelState) -> str:
    nights = max(1, state.days - 1) if state.days > 1 else 1
    return (
        f"Budget notes (rough, not a quote): one return flight, a mid-range hotel "
        f"for {nights} night(s), plus food and local travel. "
        "Confirm prices on official airline and hotel sites before you pay."
    )


def _day_outline(state: TravelState) -> str:
    hotel = _first_hotel(state.hotels)
    arrive = _first_route(state.flights) or f"arrive in {state.destination}"
    base = hotel or f"your hotel in {state.destination}"
    lines = ["Day-by-day outline:"]
    lines.append(f"Day 1: {arrive}; check in at {base} and keep the evening light.")
    if state.days >= 3:
        lines.append(f"Days 2–{state.days - 1}: city sights around {state.destination}.")
    if state.days >= 2:
        lines.append(f"Day {state.days}: check out and fly or travel home.")
    return "\n".join(lines)


def _first_route(flights: str) -> str:
    for line in flights.splitlines():
        if line.startswith("Route:"):
            return line.removeprefix("Route:").strip().rstrip(".")
    return ""


def _first_hotel(hotels: str) -> str:
    for line in hotels.splitlines():
        stripped = line.strip()
        if stripped[:2].rstrip(".").isdigit() or stripped[:3].endswith("."):
            name = stripped.split(".", 1)[-1].strip()
            if name:
                return name.split("(")[0].strip()
    return ""


def _hotel_count(hotels: str) -> int:
    return sum(1 for line in hotels.splitlines() if line.strip()[:1].isdigit())


def _take(state: TravelState, name: str, future: Future[str], on_stage: StageFn | None) -> None:
    try:
        text = future.result()
    except ToolError as exc:
        text = str(exc)
        setattr(state, name, text)
        _emit(on_stage, name, "failed", text[:160])
        return
    setattr(state, name, text)
    state.stages.append(name)
    preview = text.split("\n", 1)[-1][:160] if name != "weather" else text[:160]
    _emit(on_stage, name, "ok", preview)


def _emit(on_stage: StageFn | None, name: str, status: str, detail: str) -> None:
    if on_stage is not None:
        on_stage(name, status, detail)

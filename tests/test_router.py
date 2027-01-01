"""Phrase routing is pure: these tests pin the acceptance phrases."""

import pytest

from ultron.config import BUILTIN_APPS, BUILTIN_SITES
from ultron.router import Intent, normalize, route


def _route(text: str) -> Intent | None:
    return route(text, apps=BUILTIN_APPS, sites=BUILTIN_SITES, assistant_name="Ultron")


@pytest.mark.parametrize(
    ("text", "tool", "args"),
    [
        ("open youtube", "open_website", {"site": "youtube"}),
        ("open nykaa", "open_website", {"site": "nykaa"}),
        ("open nytimes.com", "open_website", {"site": "nytimes.com"}),
        (
            "open website https://example.com/news",
            "open_website",
            {"site": "https://example.com/news"},
        ),
        ("naya tab kholo", "browser_navigate", {"action": "new_tab"}),
        ("volume up", "set_volume", {"delta": 10}),
        ("10 second aage badhao", "media_control", {"action": "seek", "seconds": 10}),
        ("aage badhao", "media_control", {"action": "seek", "seconds": 5}),
        ("15 seconds back", "media_control", {"action": "seek", "seconds": -15}),
        ("open notepad", "open_application", {"name": "notepad"}),
        ("notepad kholo", "open_application", {"name": "notepad"}),
        ("open the calculator", "open_application", {"name": "calculator"}),
        ("battery status", "system_status", {"focus": "battery"}),
        ("volume 40", "set_volume", {"level": 40}),
        ("mute", "set_volume", {"mute": "on"}),
        ("brightness down", "set_brightness", {"delta": -10}),
        (
            "go to https://example.com/a?b=1",
            "browser_navigate",
            {"action": "goto", "url": "https://example.com/a?b=1"},
        ),
        ("shutdown", "power_action", {"action": "shutdown"}),
        ("cancel shutdown", "power_action", {"action": "abort"}),
        ("computer band karo", "power_action", {"action": "shutdown"}),
        ("search for weather in delhi", "search_web", {"query": "weather in delhi"}),
        ("search for shoes on nykaa", "search_web", {"query": "shoes", "site": "nykaa"}),
        ("search shoes on nytimes.com", "search_web", {"query": "shoes", "site": "nytimes.com"}),
        (
            "search youtube for lofi beats",
            "search_web",
            {"query": "lofi beats", "site": "youtube"},
        ),
        (
            "search flipkart for wireless buds",
            "search_web",
            {"query": "wireless buds", "site": "flipkart"},
        ),
        ("search cats on amazon", "search_web", {"query": "cats", "site": "amazon"}),
        ("search ultron in chrome", "search_web", {"query": "ultron", "site": "chrome"}),
        (
            "amazon pe headphones search karo",
            "search_web",
            {"query": "headphones", "site": "amazon"},
        ),
        (
            "look up photosynthesis on wikipedia",
            "search_web",
            {"query": "photosynthesis", "site": "wikipedia"},
        ),
        ("list search sites", "search_web", {"query": "sites", "site": "__catalog__"}),
        ("weather in delhi", "get_weather", {"place": "delhi"}),
        ("tell me the weather in delhi", "get_weather", {"place": "delhi"}),
        ("whats the weather like", "get_weather", {}),
        ("whats the weather in mumbai", "get_weather", {"place": "mumbai"}),
        ("what's the weather in Bangalore", "get_weather", {"place": "bangalore"}),
        ("what is the weather in Bangalore", "get_weather", {"place": "bangalore"}),
        ("what's the weather like", "get_weather", {}),
        ("delhi ka mausam", "get_weather", {"place": "delhi"}),
        ("temperature in kerala", "get_weather", {"place": "kerala", "focus": "temperature"}),
        ("pune ka tapman", "get_weather", {"place": "pune", "focus": "temperature"}),
        ("weather around the world", "get_weather", {"place": "world"}),
        ("weather across india", "get_weather", {"place": "india"}),
        ("weather of all cities", "get_weather", {"place": "all cities"}),
        ("tell me the weather of all cities", "get_weather", {"place": "all cities"}),
        ("saare shehron ka mausam", "get_weather", {"place": "all cities"}),
        ("mausam kaisa hai", "get_weather", {}),
        ("latest news", "get_news", {}),
        ("india news", "get_news", {"region": "india"}),
        ("world news", "get_news", {"region": "world"}),
        ("aaj ki khabar", "get_news", {}),
        ("news in india", "get_news", {"region": "india"}),
        ("ndtv news", "get_news", {"channel": "ndtv"}),
        ("bbc news", "get_news", {"channel": "bbc"}),
        ("times of india news", "get_news", {"channel": "times of india"}),
        ("list news channels", "get_news", {"channel": "list"}),
        ("news from all channels", "get_news", {"channel": "all"}),
        (
            "What is the latest news for today in India?",
            "get_news",
            {"place": "india"},
        ),
        ("latest news around the world", "get_news", {"place": "world"}),
        ("news in japan", "get_news", {"place": "japan"}),
        ("news in delhi", "get_news", {"place": "delhi"}),
        ("search for latest news", "search_web", {"query": "latest news"}),
        (
            "play sanam re on the spotify website",
            "play_media",
            {"query": "sanam re", "site": "spotify web"},
        ),
        ("play sanam re on spotify", "play_media", {"query": "sanam re", "site": "spotify"}),
        ("what time is it", "local_time", {}),
        ("What is the time for today?", "local_time", {}),
        ("what is the time right now", "local_time", {}),
        ("whats the time for today", "local_time", {}),
        ("research photosynthesis", "research_topic", {"query": "photosynthesis"}),
        ("look up photosynthesis", "research_topic", {"query": "photosynthesis"}),
        ("deep research fusion energy", "deep_research", {"query": "fusion energy"}),
        (
            "deep research fusion energy with 2 analysts",
            "deep_research",
            {"query": "fusion energy", "max_analysts": 2},
        ),
        (
            "full report on fusion energy with 3 analysts",
            "deep_research",
            {"query": "fusion energy", "max_analysts": 3},
        ),
        ("do a deep research on photosynthesis", "deep_research", {"query": "photosynthesis"}),
        (
            "i want you to do a deep research on nanotechnology",
            "deep_research",
            {"query": "nanotechnology"},
        ),
        ("full report on fusion energy", "deep_research", {"query": "fusion energy"}),
        ("research report on fusion energy", "deep_research", {"query": "fusion energy"}),
        ("gahri research fusion energy", "deep_research", {"query": "fusion energy"}),
        (
            "deep research fusion energy and note it",
            "deep_research",
            {"query": "fusion energy", "save_note": True},
        ),
        (
            "explain this file ultron/tools/weather.py",
            "code_assist",
            {"action": "explain", "path": "ultron/tools/weather.py"},
        ),
        (
            "review this file tests/test_coding.py",
            "code_assist",
            {"action": "review", "path": "tests/test_coding.py"},
        ),
        ("what is the system status", "system_status", {}),
        (
            "draft code for a fibonacci helper",
            "code_assist",
            {"action": "draft", "query": "a fibonacci helper"},
        ),
        (
            "write a file hello.py that adds two numbers",
            "code_assist",
            {"action": "write", "path": "hello.py", "query": "adds two numbers"},
        ),
        ("run tests", "code_assist", {"action": "test"}),
        ("run pytest", "code_assist", {"action": "test"}),
        ("plan a trip to jaipur", "plan_trip", {"destination": "jaipur"}),
        (
            "plan a 5 day trip to jaipur",
            "plan_trip",
            {"destination": "jaipur", "days": 5},
        ),
        (
            "plan a trip from delhi to jaipur",
            "plan_trip",
            {"destination": "jaipur", "origin": "delhi"},
        ),
        (
            "plan flights and hotels to goa",
            "plan_trip",
            {"destination": "goa", "query": "trip flights hotels"},
        ),
        (
            "plan a trip to jaipur with flights and hotels",
            "plan_trip",
            {"destination": "jaipur", "query": "trip flights hotels"},
        ),
        ("plan flights to goa", "plan_trip", {"destination": "goa", "query": "flights"}),
        ("itinerary for tokyo", "plan_trip", {"destination": "tokyo"}),
        (
            "plan a trip to jaipur and note it",
            "plan_trip",
            {"destination": "jaipur", "save_note": True},
        ),
        (
            "analyze this video https://youtu.be/dQw4w9WgXcQ",
            "analyze_media",
            {"source": "https://youtu.be/dQw4w9WgXcQ"},
        ),
        (
            "summarize this youtube https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "analyze_media",
            {"source": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        ),
        (
            "analyze this video https://youtu.be/dQw4w9WgXcQ and note it",
            "analyze_media",
            {"source": "https://youtu.be/dQw4w9WgXcQ", "save_note": True},
        ),
        (
            "analyze this file C:/meetings/standup.wav",
            "analyze_media",
            {"source": "c:/meetings/standup.wav"},
        ),
        ("what did they decide", "ask_meeting", {"query": "what did they decide"}),
        ("ask the meeting who owns the docs", "ask_meeting", {"query": "who owns the docs"}),
        (
            "analyze this hinglish video https://youtu.be/dQw4w9WgXcQ",
            "analyze_media",
            {"source": "https://youtu.be/dQw4w9WgXcQ", "language": "hinglish"},
        ),
        (
            "send a whatsapp to mom saying running late",
            "send_whatsapp",
            {"contact": "mom", "message": "running late"},
        ),
        (
            "send a whatsapp to 9891326111 saying on my way",
            "send_whatsapp",
            {"contact": "9891326111", "message": "on my way"},
        ),
        (
            "send a message to mummy how are you doing",
            "send_whatsapp",
            {"contact": "mummy", "message": "how are you doing"},
        ),
        (
            "and a message to mummy that how are you doing",
            "send_whatsapp",
            {"contact": "mummy", "message": "how are you doing"},
        ),
        (
            "send a message to mummy",
            "send_whatsapp",
            {"contact": "mummy", "message": "Hi"},
        ),
        (
            "video call mummy",
            "call_whatsapp",
            {"contact": "mummy", "kind": "video"},
        ),
        (
            "make a voice call to mummy",
            "call_whatsapp",
            {"contact": "mummy", "kind": "voice"},
        ),
        (
            "make a video call to mummy",
            "call_whatsapp",
            {"contact": "mummy", "kind": "video"},
        ),
        (
            "make a phone call to mummy",
            "call_whatsapp",
            {"contact": "mummy", "kind": "phone"},
        ),
        (
            "phone call mummy",
            "call_whatsapp",
            {"contact": "mummy", "kind": "phone"},
        ),
        (
            "i said make a phone call to mummy",
            "call_whatsapp",
            {"contact": "mummy", "kind": "phone"},
        ),
        (
            "make a phone call to mumbin",
            "call_whatsapp",
            {"contact": "mummy", "kind": "phone"},
        ),
        (
            "video call mummy how are you doing",
            "call_whatsapp",
            {"contact": "mummy", "kind": "video", "message": "how are you doing"},
        ),
        (
            "video call 9810765085",
            "call_whatsapp",
            {"contact": "9810765085", "kind": "video"},
        ),
        (
            "mummy ko video call karo",
            "call_whatsapp",
            {"contact": "mummy", "kind": "video"},
        ),
        (
            "voice call 9958184743",
            "call_whatsapp",
            {"contact": "9958184743", "kind": "voice"},
        ),
        ("list voices", "list_voices", {}),
        ("change voice to jenny", "set_voice", {"voice": "jenny"}),
        ("change the voice to jenny", "set_voice", {"voice": "jenny"}),
        ("turn the camera on", "camera_on", {}),
        ("turn on the camera", "camera_on", {}),
        ("what do you see", "describe_scene", {}),
        ("describe what you see", "describe_scene", {}),
        ("open youtube please", "open_website", {"site": "youtube"}),
        ("what is this", "describe_scene", {}),
        ("kya dikh raha hai", "describe_scene", {}),
        ("start listening", "start_listening", {}),
        ("stop listening", "stop_listening", {}),
        ("play lofi beats", "play_media", {"query": "lofi beats", "site": "youtube"}),
        (
            "play despacito on youtube",
            "play_media",
            {"query": "despacito", "site": "youtube"},
        ),
        (
            "play despacito on spotify",
            "play_media",
            {"query": "despacito", "site": "spotify"},
        ),
        (
            "i am good blue on spotify",
            "play_media",
            {"query": "i am good blue", "site": "spotify"},
        ),
        (
            "spotify pe kesariya bajao",
            "play_media",
            {"query": "kesariya", "site": "spotify"},
        ),
        ("नया टैब खोलो", "browser_navigate", {"action": "new_tab"}),
        ("यूट्यूब खोलो", "open_website", {"site": "youtube"}),
        ("आवाज बढ़ाओ", "set_volume", {"delta": 10}),
        ("remember that the gate code is 1234", "create_note", {"text": "the gate code is 1234"}),
        ("remind me to stretch in 8 seconds", "create_reminder", {"text": "stretch", "seconds": 8}),
        ("list my notes", "list_notes", {}),
        ("add a task call mom", "create_task", {"title": "call mom"}),
        ("set an alarm at 7:30 am", "create_reminder", {"kind": "alarm", "when": "7:30 am"}),
        ("wake me up at 7:30 am", "create_reminder", {"kind": "alarm", "when": "7:30 am"}),
        ("tell me to wake up at 6.00", "create_reminder", {"kind": "alarm", "when": "6.00"}),
        (
            "remind me to wake up at 10.13 am",
            "create_reminder",
            {"kind": "alarm", "when": "10.13 am"},
        ),
        (
            "Remind me to wake up at10.12.",
            "create_reminder",
            {"kind": "alarm", "when": "10.12"},
        ),
        (
            "remind me to stretch at 7:30 am",
            "create_reminder",
            {"text": "stretch", "when": "7:30 am"},
        ),
        ("yaad rakh buy milk", "create_note", {"text": "buy milk"}),
        ("index my documents", "index_documents", {}),
        ("upload a document", "upload_documents", {}),
        (
            "index this file D:\\docs\\reactor-manual.pdf",
            "upload_documents",
            {"path": "d:\\docs\\reactor-manual.pdf"},
        ),
        (
            "search my documents for reactor coolant",
            "search_documents",
            {"query": "reactor coolant"},
        ),
        ("I drank 250 ml", "log_water", {"amount": 250, "unit": "ml"}),
        ("I drank 350 ml of water", "log_water", {"amount": 350, "unit": "ml"}),
        ("i drank 350ml of water", "log_water", {"amount": 350, "unit": "ml"}),
        ("i drag 150 ml of water", "log_water", {"amount": 150, "unit": "ml"}),
        ("I drink 200 ml of water", "log_water", {"amount": 200, "unit": "ml"}),
        ("I drunk 250ml", "log_water", {"amount": 250, "unit": "ml"}),
        ("log 2 glasses of water", "log_water", {"amount": 2, "unit": "glass"}),
        ("I drank 1 litre of water", "log_water", {"amount": 1, "unit": "liter"}),
        ("I drank a glass of water", "log_water", {"amount": 1, "unit": "glass"}),
        ("maine 2 glass pani piya", "log_water", {"amount": 2, "unit": "glass"}),
        ("water status", "water_status", {}),
        ("tell me the water status", "water_status", {}),
        ("what is the water status", "water_status", {}),
        ("what's my water intake", "water_status", {}),
        ("how much water have I had", "water_status", {}),
        ("aaj kitna pani piya", "water_status", {}),
        (
            "remind me to drink water in 30 minutes",
            "create_reminder",
            {"text": "drink water", "minutes": 30},
        ),
    ],
)
def test_phrases_route_to_the_expected_tool(text: str, tool: str, args: dict) -> None:
    intent = _route(text)
    assert intent is not None, text
    assert (intent.tool, intent.args) == (tool, args)


def test_exact_phrases_beat_slotted_ones() -> None:
    pause = _route("play pause")
    assert pause is not None and pause.tool == "media_control"
    volume_up = _route("volume up")
    assert volume_up is not None and volume_up.args == {"delta": 10}


def test_longer_phrase_wins_over_its_suffix() -> None:
    assert _route("10 seconds aage badhao").args["seconds"] == 10  # type: ignore[union-attr]
    assert _route("aage badhao").args["seconds"] == 5  # type: ignore[union-attr]


def test_wake_word_and_punctuation_are_ignored() -> None:
    intent = _route("Hey Ultron, please open YouTube!")
    assert intent is not None
    assert (intent.tool, intent.args) == ("open_website", {"site": "youtube"})
    assert normalize("  OK   ultron,  VOLUME up. ") == "volume up"
    assert normalize("what's the weather in Bangalore") == "whats the weather in bangalore"


def test_unknown_app_still_routes_to_the_tool_that_refuses_it() -> None:
    """A phrase is not an app and not a website, so it is refused rather than launched."""
    for text in ("open visual studio", "open the kitchen cabinet"):
        intent = _route(text)
        assert intent is not None
        assert intent.tool == "open_application"
        assert intent.args["name"] not in {"chrome", "notepad", "paint", "edge"}, text
    site = _route("open foobar")
    assert site is not None and site.tool == "open_website"


def test_free_text_is_not_a_command() -> None:
    assert _route("what is the capital of france") is None
    assert _route("hello there") is None
    assert _route("") is None
    assert _route("ultron") is None


@pytest.mark.parametrize(
    ("heard", "tool", "args"),
    [
        # What Whisper `small` actually produced for "naya tab kholo" in live testing.
        ("Naya Ta Kulu", "browser_navigate", {"action": "new_tab"}),
        ("नाया ताब खोलूम", "browser_navigate", {"action": "new_tab"}),
        ("10 सेकंड आगे बढाओ", "media_control", {"action": "seek", "seconds": 10}),
        ("open a new tap", "browser_navigate", {"action": "new_tab"}),
        ("open crome", "open_application", {"name": "chrome"}),
        ("open notpad", "open_application", {"name": "notepad"}),
        ("yootube kholo", "open_website", {"site": "youtube"}),
    ],
)
def test_near_misses_are_fuzzy_matched(heard: str, tool: str, args: dict) -> None:
    intent = _route(heard)
    assert intent is not None, heard
    assert (intent.tool, intent.args) == (tool, args)


@pytest.mark.parametrize(
    "heard",
    [
        "shutdwn the computer",  # power actions are never fuzzy matched
        "restart the compuper",
        "volume down please now",  # must not drift to "volume up"
        "cute",  # too short for fuzzy
        "volume uk",  # also too short: 9 characters
        "tell me a joke",
    ],
)
def test_fuzzy_matching_stays_out_of_risky_or_unrelated_text(heard: str) -> None:
    intent = _route(heard)
    assert intent is None or intent.tool not in {"power_action", "set_volume"}, intent


def test_messy_spoken_search_still_opens_the_named_site() -> None:
    intent = _route("सर्ज यौट्टव फर्मन अद्कया")
    assert intent is not None
    assert intent.tool == "search_web"
    assert intent.args.get("site") == "youtube"
    assert intent.args.get("query")


def test_spoken_search_repair_reads_english_near_misses() -> None:
    intent = _route("sarj flipcart for wireless buds")
    assert intent is not None
    assert (intent.tool, intent.args) == (
        "search_web",
        {"query": "wireless buds", "site": "flipkart"},
    )


def test_transliteration_maps_devanagari_to_hinglish() -> None:
    from ultron.router.hindi import transliterate

    assert transliterate("नया टैब खोलो") == "naya taib kholo"
    assert transliterate("आवाज बढ़ाओ") == "avaj badhao"
    assert transliterate("plain ascii") == "plain ascii"


def test_a_time_question_is_not_read_as_news() -> None:
    """Live miss: fuzzy mapped 'what is the time for today' onto the news phrase."""
    intent = _route("What is the time for today?")
    assert intent is not None
    assert intent.tool == "local_time"
    drifted = _route("what is the time for today now")
    assert drifted is not None
    assert drifted.tool == "local_time"


def test_spoken_ml_of_water_stays_millilitres() -> None:
    """Live miss: fuzzy used to map '350 ml of water' onto the litre template."""
    intent = _route("i drank 350 ml of water")
    assert intent is not None
    assert intent.tool == "log_water"
    assert intent.args == {"amount": 350, "unit": "ml"}
    assert intent.phrase == "i drank {n} ml of water"


def test_phrase_templates_are_unique() -> None:
    from ultron.router.phrases import PHRASES

    templates = [phrase.template for phrase in PHRASES]
    assert len(templates) == len(set(templates))


def test_a_name_in_both_lists_opens_the_site() -> None:
    intent = route("open youtube", apps={"youtube": "x"}, sites={"youtube": "https://y"})
    assert intent is not None and intent.tool == "open_website"

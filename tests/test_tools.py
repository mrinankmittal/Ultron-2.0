"""Every tool, with the hardware behind it faked. No app, window, key, or browser."""

from __future__ import annotations

import builtins
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from ultron.config import BUILTIN_WHATSAPP_CONTACTS, Settings, merge_allowlist
from ultron.errors import ToolError
from ultron.integrations.windows import check_launch_target, launch_with_arg
from ultron.tools.apps import OpenApplication
from ultron.tools.base import ToolResult
from ultron.tools.brightness import BrightnessArgs, SetBrightness
from ultron.tools.browser import BrowserExtract, BrowserNavigate, BrowserSession, NavigateArgs
from ultron.tools.media import MediaArgs, MediaControl
from ultron.tools.power import PowerAction, PowerArgs
from ultron.tools.registry import Registry
from ultron.tools.runner import ToolRunner
from ultron.tools.system import SystemSnapshot, SystemStatus
from ultron.tools.volume import SetVolume, VolumeArgs
from ultron.tools.web import OpenWebsite, PlayMedia, SearchWeb
from ultron.tools.whatsapp import (
    CallWhatsApp,
    SendWhatsApp,
    international_digits,
    resolve_phone,
)

# ----- open_application ---------------------------------------------------------------


def test_unknown_app_is_refused_and_nothing_launches() -> None:
    launched: list[str] = []
    tool = OpenApplication({"notepad": "notepad"}, launcher=launched.append)
    result = tool.run(tool.parse({"name": "foobar"}))
    assert result.ok is False
    assert "not on my app list" in result.message
    assert launched == []


def test_allowlisted_app_launches_the_configured_target() -> None:
    launched: list[str] = []
    tool = OpenApplication({"chrome": r"C:\Apps\Chrome\chrome.exe"}, launcher=launched.append)
    result = tool.run(tool.parse({"name": "Chrome"}))
    assert result.ok is True
    assert launched == [r"C:\Apps\Chrome\chrome.exe"]


def test_launch_target_rejects_shell_metacharacters() -> None:
    with pytest.raises(ToolError):
        check_launch_target("notepad & calc")
    with pytest.raises(ToolError):
        check_launch_target("")
    assert check_launch_target(r"C:\Program Files\App\app.exe") == r"C:\Program Files\App\app.exe"


def test_launch_with_arg_rejects_unsafe_links() -> None:
    with pytest.raises(ToolError):
        launch_with_arg("chrome", "notepad")


def test_extra_args_are_rejected_before_running() -> None:
    tool = OpenApplication({"notepad": "notepad"}, launcher=lambda _: None)
    with pytest.raises(ValidationError):
        tool.parse({"name": "notepad", "shell": "rm -rf"})


def test_allowlist_merge_adds_and_removes() -> None:
    merged = merge_allowlist(
        {"chrome": "chrome", "paint": "mspaint"}, {"Chrome": "", "code": "code.exe"}
    )
    assert merged == {"paint": "mspaint", "code": "code.exe"}


def test_settings_expose_merged_allowlists(settings: Settings) -> None:
    assert settings.app_allowlist["notepad"] == "notepad"
    assert settings.site_catalogue["youtube"].startswith("https://")
    assert settings.whatsapp_book["9891326111"] == "919891326111"
    assert settings.whatsapp_book["9810765085"] == "919810765085"
    assert settings.whatsapp_book["9958184743"] == "919958184743"
    assert settings.whatsapp_book["mummy"] == "919891326111"
    assert BUILTIN_WHATSAPP_CONTACTS["9891326111"] == "919891326111"


# ----- web ----------------------------------------------------------------------------


def test_open_website_uses_catalogue_url_only() -> None:
    opened: list[str] = []
    tool = OpenWebsite({"youtube": "https://www.youtube.com"}, opener=opened.append)
    assert tool.run(tool.parse({"site": "YouTube"})).ok is True
    assert tool.run(tool.parse({"site": "nykaa"})).ok is True
    assert tool.run(tool.parse({"site": "nytimes.com"})).ok is True
    assert tool.run(tool.parse({"site": "https://example.com/news"})).ok is True
    assert tool.run(tool.parse({"site": "my documents"})).ok is False
    assert tool.run(tool.parse({"site": "javascript:alert(1)"})).ok is False
    assert opened == [
        "https://www.youtube.com",
        "https://www.nykaa.com",
        "https://nytimes.com",
        "https://example.com/news",
    ]


def test_whatsapp_sends_in_the_desktop_app() -> None:
    opened: list[str] = []
    sent: list[str] = []
    tool = SendWhatsApp(
        opener=opened.append,
        focus=lambda: True,
        send=lambda: sent.append("enter"),
        wait=lambda _s: None,
    )
    result = tool.run(tool.parse({"contact": "+91 9876543210", "message": "running late"}))
    assert result.ok is True
    assert opened == ["whatsapp://send?phone=919876543210&text=running%20late"]
    assert sent == ["enter", "enter"]
    assert "Sent on WhatsApp" in result.message
    assert tool.risk.name == "LOCAL_ACTION"


def test_whatsapp_mummy_uses_the_builtin_book() -> None:
    opened: list[str] = []
    tool = SendWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=opened.append,
        focus=lambda: True,
        send=lambda: None,
        wait=lambda _s: None,
    )
    result = tool.run(tool.parse({"contact": "mummy", "message": "how are you doing"}))
    assert result.ok is True
    assert opened[0].startswith("whatsapp://send?phone=919891326111")


def test_whatsapp_named_contact_uses_the_book() -> None:
    opened: list[str] = []
    tool = SendWhatsApp(
        contacts={"mom": "9876543210"},
        opener=opened.append,
        focus=lambda: True,
        send=lambda: None,
        wait=lambda _s: None,
    )
    result = tool.run(tool.parse({"contact": "mom", "message": "hello"}))
    assert result.ok is True
    assert opened[0].startswith("whatsapp://send?phone=919876543210")


def test_whatsapp_video_call_uses_the_call_uri() -> None:
    opened: list[str] = []
    clicked: list[str] = []
    tool = CallWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=opened.append,
        focus=lambda: True,
        click=lambda kind: clicked.append(kind) or True,
        wait=lambda _s: None,
    )
    result = tool.run(tool.parse({"contact": "mummy", "kind": "video"}))
    assert result.ok is True
    assert opened == ["whatsapp://send?phone=919891326111"]
    assert clicked == ["video"]
    assert "video call" in result.message.lower()


def test_whatsapp_voice_call_opens_the_chat_then_clicks() -> None:
    opened: list[str] = []
    clicked: list[str] = []
    tool = CallWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=opened.append,
        focus=lambda: True,
        click=lambda kind: clicked.append(kind) or True,
        wait=lambda _s: None,
    )
    result = tool.run(tool.parse({"contact": "mummy", "kind": "voice"}))
    assert result.ok is True
    assert opened == ["whatsapp://send?phone=919891326111"]
    assert clicked == ["voice"]
    assert "voice call" in result.message.lower()


def test_phone_call_clicks_the_whatsapp_voice_icon() -> None:
    opened: list[str] = []
    clicked: list[str] = []
    tool = CallWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=opened.append,
        focus=lambda: True,
        click=lambda kind: clicked.append(kind) or True,
        wait=lambda _s: None,
    )
    result = tool.run(tool.parse({"contact": "mummy", "kind": "phone"}))
    assert result.ok is True
    assert opened == ["whatsapp://send?phone=919891326111"]
    assert clicked == ["voice"]
    assert "voice call" in result.message.lower()


def test_whatsapp_offline_error_is_spoken() -> None:
    def click(_kind: str) -> bool:
        raise ToolError(
            "WhatsApp on this computer is not connected. "
            "Open WhatsApp on your phone, tap Reconnect, then try again."
        )

    result = CallWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=lambda _uri: None,
        focus=lambda: True,
        click=click,
        wait=lambda _s: None,
    ).run(CallWhatsApp.Args(contact="mummy", kind="video"))
    assert result.ok is False
    assert "not connected" in result.message


def test_whatsapp_call_fails_when_the_button_is_not_clicked() -> None:
    opened: list[str] = []
    result = CallWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=opened.append,
        focus=lambda: True,
        click=lambda _kind: False,
        wait=lambda _s: None,
    ).run(CallWhatsApp.Args(contact="mummy", kind="voice"))
    assert result.ok is False
    assert opened == ["whatsapp://send?phone=919891326111"]
    assert "could not start" in result.message.lower()


def test_whatsapp_video_call_can_send_a_message_first() -> None:
    opened: list[str] = []
    sent: list[str] = []
    tool = CallWhatsApp(
        contacts=BUILTIN_WHATSAPP_CONTACTS,
        opener=opened.append,
        focus=lambda: True,
        send=lambda: sent.append("enter"),
        click=lambda _kind: True,
        wait=lambda _s: None,
    )
    result = tool.run(
        tool.parse({"contact": "9810765085", "kind": "video", "message": "calling you"})
    )
    assert result.ok is True
    assert opened == ["whatsapp://send?phone=919810765085&text=calling%20you"]
    assert sent == ["enter", "enter"]
    assert "message" in result.message.lower()


def test_whatsapp_call_without_a_number_is_refused() -> None:
    opened: list[str] = []
    result = CallWhatsApp(opener=opened.append).run(
        CallWhatsApp.Args(contact="nobody", kind="video")
    )
    assert result.ok is False
    assert opened == []
    assert "phone number" in result.message


def test_whatsapp_without_a_number_is_refused() -> None:
    opened: list[str] = []
    result = SendWhatsApp(opener=opened.append).run(
        SendWhatsApp.Args(contact="mom", message="hello")
    )
    assert result.ok is False
    assert opened == []
    assert "phone number" in result.message


def test_indian_ten_digit_numbers_get_country_code() -> None:
    assert international_digits("9876543210") == "919876543210"
    assert international_digits("+91 98765 43210") == "919876543210"
    assert resolve_phone("Dad", {"dad": "09876543210"}) == "919876543210"
    assert resolve_phone("9891326111", BUILTIN_WHATSAPP_CONTACTS) == "919891326111"
    assert resolve_phone("326111", BUILTIN_WHATSAPP_CONTACTS) == "919891326111"
    assert resolve_phone("mummy", BUILTIN_WHATSAPP_CONTACTS) == "919891326111"
    assert resolve_phone("mom", BUILTIN_WHATSAPP_CONTACTS) == "919891326111"
    assert resolve_phone("mummy how are you doing", BUILTIN_WHATSAPP_CONTACTS) == "919891326111"
    assert resolve_phone("mummyhow", BUILTIN_WHATSAPP_CONTACTS) == "919891326111"


def test_search_and_play_build_encoded_https_urls() -> None:
    opened: list[str] = []
    SearchWeb(opener=opened.append).run(SearchWeb.Args(query="ultron 2 & co"))
    PlayMedia(opener=opened.append).run(PlayMedia.Args(query="lofi"))
    assert opened[0] == "https://www.google.com/search?q=ultron+2+%26+co"
    assert opened[1] == "https://www.youtube.com/results?search_query=lofi"


def test_play_spotify_opens_the_desktop_search() -> None:
    opened: list[str] = []
    result = PlayMedia(opener=opened.append, start_playback=lambda _query: False).run(
        PlayMedia.Args(query="kesariya", site="spotify")
    )
    assert result.ok
    assert opened == ["spotify:search:kesariya"]
    assert "first song" in result.message


def test_play_spotify_opens_the_track_so_the_app_starts_it() -> None:
    opened: list[str] = []
    result = PlayMedia(opener=opened.append, track_lookup=lambda _query: "a" * 22).run(
        PlayMedia.Args(query="i am good blue", site="spotify")
    )
    assert result.ok
    assert opened == ["spotify:track:" + ("a" * 22)]
    assert result.message == "Playing i am good blue in the Spotify app."
    assert all(not url.startswith("http") for url in opened)


def test_play_spotify_website_phrase_still_uses_the_app() -> None:
    opened: list[str] = []
    result = PlayMedia(opener=opened.append, track_lookup=lambda _query: "b" * 22).run(
        PlayMedia.Args(query="sanam re", site="spotify web")
    )
    assert result.ok
    assert opened == ["spotify:track:" + ("b" * 22)]
    assert result.message == "Playing sanam re in the Spotify app."


def test_play_spotify_starts_the_first_result() -> None:
    opened: list[str] = []
    started: list[str] = []
    result = PlayMedia(
        opener=opened.append,
        start_playback=lambda query: started.append(query) or True,
    ).run(PlayMedia.Args(query="i am good blue", site="spotify"))
    assert result.ok
    assert opened == ["spotify:search:i%20am%20good%20blue"]
    assert started == ["i am good blue"]
    assert result.message == "Playing i am good blue in the Spotify app."


class _BrokenBrowser:
    def call(self, fn: object, timeout: float) -> str:
        raise ToolError("The browser took too long to respond.")


def test_play_youtube_falls_back_to_search_when_click_fails() -> None:
    opened: list[str] = []
    result = PlayMedia(opener=opened.append, session=_BrokenBrowser()).run(
        PlayMedia.Args(query="despacito", site="youtube")
    )
    assert result.ok
    assert opened == ["https://www.youtube.com/results?search_query=despacito"]


def test_play_spotify_does_not_open_the_website_when_the_app_fails() -> None:
    opened: list[str] = []

    def opener(url: str) -> None:
        opened.append(url)
        if url.startswith("spotify:"):
            raise ToolError("no Spotify app")

    result = PlayMedia(opener=opener).run(PlayMedia.Args(query="kesariya", site="spotify"))
    assert result.ok is False
    assert opened == ["spotify:search:kesariya"]
    assert "no Spotify app" in result.message


def test_search_opens_the_named_site() -> None:
    opened: list[str] = []
    tool = SearchWeb(opener=opened.append)
    result = tool.run(SearchWeb.Args(query="wireless buds", site="flipkart"))
    assert result.ok is True
    assert opened == ["https://www.flipkart.com/search?q=wireless+buds"]
    assert "flipkart" in result.message


def test_search_in_chrome_launches_that_app() -> None:
    opened: list[str] = []
    launched: list[tuple[str, str]] = []
    tool = SearchWeb(
        apps={"chrome": "chrome"},
        opener=opened.append,
        launcher=lambda target, url: launched.append((target, url)),
    )
    result = tool.run(SearchWeb.Args(query="ultron", site="chrome"))
    assert result.ok is True
    assert opened == []
    assert launched == [("chrome", "https://www.google.com/search?q=ultron")]


def test_search_refuses_apps_with_no_search() -> None:
    opened: list[str] = []
    result = SearchWeb(opener=opened.append).run(SearchWeb.Args(query="notes", site="notepad"))
    assert result.ok is False
    assert opened == []
    assert "cannot search" in result.message


def test_search_on_an_unnamed_site_uses_google() -> None:
    opened: list[str] = []
    tool = SearchWeb(opener=opened.append)
    result = tool.run(SearchWeb.Args(query="shoes", site="nykaa"))
    assert result.ok is True
    assert opened[0].startswith("https://www.google.com/search?q=")
    assert "site%3Awww.nykaa.com" in opened[0]
    assert "shoes" in opened[0]
    assert "nykaa" in result.message


def test_extra_site_uses_a_google_site_search() -> None:
    opened: list[str] = []
    tool = SearchWeb(sites={"papers": "https://arxiv.org"}, opener=opened.append)
    result = tool.run(SearchWeb.Args(query="transformers", site="papers"))
    assert result.ok is True
    assert opened[0].startswith("https://www.google.com/search?q=")
    assert "site%3Aarxiv.org" in opened[0]


def test_list_search_sites_names_the_catalog() -> None:
    result = SearchWeb().run(SearchWeb.Args(query="sites", site="__catalog__"))
    assert result.ok is True
    assert "youtube" in result.message
    assert "flipkart" in result.message
    assert "chrome" in result.message


# ----- media --------------------------------------------------------------------------


def _media(front: str) -> tuple[MediaControl, list[int], list[str]]:
    keys: list[int] = []
    arrows: list[str] = []
    tool = MediaControl(
        ["youtube", "vlc"], media_key=keys.append, arrow=arrows.append, front_title=lambda: front
    )
    return tool, keys, arrows


def test_seek_presses_arrows_only_when_a_player_is_in_front() -> None:
    tool, keys, arrows = _media("Untitled - Notepad")
    result = tool.run(MediaArgs(action="seek", seconds=10))
    assert result.ok is False and "in front" in result.message
    assert arrows == [] and keys == []

    tool, keys, arrows = _media("Some video - YouTube - Google Chrome")
    assert tool.run(MediaArgs(action="seek", seconds=10)).ok is True
    assert arrows == ["right", "right"]
    assert tool.run(MediaArgs(action="seek", seconds=-5)).ok is True
    assert arrows[-1] == "left"


def test_media_keys_are_global_and_never_arrow_presses() -> None:
    tool, keys, arrows = _media("Untitled - Notepad")
    assert tool.run(MediaArgs(action="play_pause")).ok is True
    assert tool.run(MediaArgs(action="next")).ok is True
    assert len(keys) == 2 and arrows == []


# ----- system / volume / brightness ----------------------------------------------------


def test_system_status_describes_the_snapshot() -> None:
    snap = SystemSnapshot(cpu_percent=12, memory_percent=40, battery_percent=76, plugged_in=True)
    tool = SystemStatus(reader=lambda: snap)
    assert (
        tool.run(tool.parse({"focus": "battery"})).message
        == "Battery is at 76 percent and charging."
    )
    assert "CPU 12 percent" in tool.run(tool.parse({})).message


class _FakeVolume:
    def __init__(self) -> None:
        self.level, self.muted = 50, False

    def get_percent(self) -> int:
        return self.level

    def set_percent(self, percent: int) -> None:
        self.level = percent

    def is_muted(self) -> bool:
        return self.muted

    def set_muted(self, muted: bool) -> None:
        self.muted = muted


def test_volume_steps_clamps_and_mutes() -> None:
    device = _FakeVolume()
    tool = SetVolume(device)
    assert tool.run(VolumeArgs(delta=10)).message == "Volume 60 percent."
    assert tool.run(VolumeArgs(delta=-100)).message == "Volume 0 percent."
    assert tool.run(VolumeArgs(level=35)).message == "Volume 35 percent."
    assert tool.run(VolumeArgs(mute="toggle")).message == "Muted." and device.muted
    with pytest.raises(ValidationError):
        VolumeArgs(delta=10, level=20)
    with pytest.raises(ValidationError):
        VolumeArgs()


class _FakeBrightness:
    def __init__(self) -> None:
        self.level = 40

    def get_percent(self) -> int:
        return self.level

    def set_percent(self, percent: int) -> None:
        self.level = percent


def test_brightness_steps_and_clamps() -> None:
    device = _FakeBrightness()
    tool = SetBrightness(device)
    assert tool.run(BrightnessArgs(delta=10)).message == "Brightness 50 percent."
    assert tool.run(BrightnessArgs(delta=80)).message == "Brightness 100 percent."
    assert tool.run(BrightnessArgs(level=5)).message == "Brightness 5 percent."


def test_tool_runner_can_read_core_audio_on_its_own_thread() -> None:
    """Volume used to fail with 'CoInitialize has not been called' on the worker."""
    if os.name != "nt":
        pytest.skip("Windows COM")
    pytest.importorskip("pycaw")
    from ultron.tools.volume import CoreAudioVolume

    device = CoreAudioVolume()

    def read() -> ToolResult:
        return ToolResult.done(str(device.get_percent()))

    runner = ToolRunner()
    runner.start()
    try:
        result = runner.call(read, timeout=5)
    finally:
        runner.stop(2)
    assert result.ok, result.message
    assert 0 <= int(result.message) <= 100


def test_missing_backend_package_is_reported_not_faked(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):  # type: ignore[no-untyped-def]
        if name.split(".")[0] in {"pycaw", "wmi"}:
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    volume = SetVolume().run(VolumeArgs(delta=10))
    brightness = SetBrightness().run(BrightnessArgs(delta=10))
    assert volume.ok is False and "tools extra" in volume.message
    assert brightness.ok is False and "tools extra" in brightness.message


# ----- power --------------------------------------------------------------------------


def test_power_risk_depends_on_the_action() -> None:
    tool = PowerAction(
        delay_s=30, shutdown_exe=lambda argv: 0, lock=lambda: None, sleep=lambda: None
    )
    assert tool.risk_for(PowerArgs(action="shutdown")).value == "consequential"
    assert tool.risk_for(PowerArgs(action="restart")).value == "consequential"
    assert tool.risk_for(PowerArgs(action="sleep")).value == "consequential"
    assert tool.risk_for(PowerArgs(action="lock")).value == "local_action"
    assert tool.risk_for(PowerArgs(action="abort")).value == "safe"
    assert "30 seconds" in tool.summary(PowerArgs(action="shutdown"))


def test_shutdown_runs_the_delayed_command_and_abort_reports_nothing_pending() -> None:
    calls: list[list[str]] = []

    def fake_exe(argv):  # type: ignore[no-untyped-def]
        calls.append(list(argv))
        return 1116 if argv[1] == "/a" else 0

    tool = PowerAction(delay_s=45, shutdown_exe=fake_exe, lock=lambda: None, sleep=lambda: None)
    assert tool.run(PowerArgs(action="shutdown")).ok is True
    assert calls == [["shutdown", "/s", "/t", "45"]]
    aborted = tool.run(PowerArgs(action="abort"))
    assert aborted.ok is False and "no shutdown" in aborted.message


# ----- browser ------------------------------------------------------------------------


class _FakeSession:
    def __init__(self, reply: str = "ok") -> None:
        self.calls = 0
        self.reply = reply

    def call(self, fn, timeout):  # type: ignore[no-untyped-def]
        self.calls += 1
        return self.reply


def test_browser_navigate_refuses_non_http_without_touching_the_browser() -> None:
    session = _FakeSession()
    tool = BrowserNavigate(session)  # type: ignore[arg-type]
    result = tool.run(NavigateArgs(action="goto", url="javascript:alert(1)"))
    assert result.ok is False and session.calls == 0
    assert tool.run(NavigateArgs(action="new_tab")).ok is True
    assert session.calls == 1


def test_missing_playwright_is_reported_not_faked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):  # type: ignore[no-untyped-def]
        if name.startswith("playwright"):
            raise ImportError("blocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    session = BrowserSession(tmp_path / "browser")
    try:
        result = BrowserNavigate(session).run(NavigateArgs())
        extract = BrowserExtract(session).run(BrowserExtract.Args())
    finally:
        session.stop(timeout=3)
    assert result.ok is False and "playwright install chromium" in result.message
    assert extract.ok is False
    assert session.running is False


# ----- registry -------------------------------------------------------------------------


def test_registry_rejects_duplicates_and_exports_schemas() -> None:
    registry = Registry([SystemStatus(reader=lambda: SystemSnapshot(1, 2, None, None))])
    with pytest.raises(ValueError):
        registry.add(SystemStatus(reader=lambda: SystemSnapshot(1, 2, None, None)))
    assert registry.schemas()[0]["name"] == "system_status"
    assert registry.get("nope") is None


# ----- weather / news -------------------------------------------------------------------


def _weather_fetch(url: str) -> object:
    from urllib.parse import parse_qs, unquote, urlparse

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if "geocoding" in parsed.netloc or "geocoding" in url:
        name = unquote(query.get("name", ["Somewhere"])[0])
        if name.lower() == "nowhereville":
            return {"results": []}
        return {
            "results": [
                {
                    "name": name.title(),
                    "admin1": "Test",
                    "country": "World",
                    "latitude": 1.0,
                    "longitude": 2.0,
                }
            ]
        }
    lats = query.get("latitude", ["0"])[0].split(",")
    current = {
        "temperature_2m": 31,
        "relative_humidity_2m": 40,
        "weather_code": 0,
        "wind_speed_10m": 8,
    }
    if len(lats) == 1:
        return {"current": current}
    return [{"current": {**current, "temperature_2m": 20 + index}} for index, _ in enumerate(lats)]


def test_weather_uses_the_india_catalog_without_geocoding() -> None:
    from ultron.tools.weather import GetWeather

    urls: list[str] = []

    def fetch(url: str) -> object:
        urls.append(url)
        return _weather_fetch(url)

    tool = GetWeather(fetch=fetch)
    result = tool.run(tool.parse({"place": "kerala"}))
    assert result.ok is True
    assert "Thiruvananthapuram" in result.message
    assert "31" in result.message
    assert not any("geocoding" in url for url in urls)


def test_weather_keeps_indian_cities_on_their_own_coords() -> None:
    from ultron.tools.weather import GetWeather

    tool = GetWeather(fetch=_weather_fetch)
    result = tool.run(tool.parse({"place": "noida", "focus": "temperature"}))
    assert result.ok is True
    assert "Noida" in result.message
    assert "Lucknow" not in result.message
    assert "degrees Celsius" in result.message


def test_weather_geocodes_unknown_world_cities() -> None:
    from ultron.tools.weather import GetWeather

    tool = GetWeather(fetch=_weather_fetch)
    result = tool.run(tool.parse({"place": "springfield"}))
    assert result.ok is True
    assert "Springfield" in result.message
    missing = tool.run(tool.parse({"place": "nowhereville"}))
    assert missing.ok is False
    assert "nowhereville" in missing.message


def test_weather_speaks_india_and_world_snapshots() -> None:
    from ultron.tools.places import INDIA_SNAPSHOT
    from ultron.tools.weather import GetWeather

    tool = GetWeather(fetch=_weather_fetch)
    india = tool.run(tool.parse({"place": "india"}))
    assert india.ok is True
    assert india.message.startswith("Across India")
    assert "Kerala" in india.message
    assert "Uttar Pradesh" in india.message
    assert india.message.count(".") >= len(INDIA_SNAPSHOT)
    world = tool.run(tool.parse({"place": "world"}))
    assert world.ok is True
    assert world.message.startswith("Around the world")
    assert "Tokyo" in world.message and "Delhi" in world.message
    cities = tool.run(tool.parse({"place": "all cities"}))
    assert cities.ok is True
    assert cities.message.startswith("Cities across India")
    assert "Mumbai" in cities.message
    assert "Noida" in cities.message
    assert "Kochi" in cities.message
    assert cities.message.count(".") >= 80


def _rss(*titles: str) -> str:
    items = "".join(f"<item><title>{title}</title></item>" for title in titles)
    return f"<rss><channel>{items}</channel></rss>"


def test_news_mixes_briefing_channels_by_region() -> None:
    from ultron.tools.news import GetNews

    def fetch(url: str) -> str:
        table = {
            "thehindu.com/news/national": _rss("Hindu one &amp; two", "Hindu extra"),
            "ndtvnews-india": _rss("NDTV one"),
            "indianexpress.com": _rss("Express one"),
            "asia/india": _rss("BBC India one"),
            "aajtak": _rss("Aaj Tak one"),
            "news/world/rss": _rss("BBC World one"),
            "aljazeera": _rss("Jazeera one"),
            "theguardian.com": _rss("Guardian one"),
            "npr.org": _rss("NPR one"),
        }
        for token, xml in table.items():
            if token in url:
                return xml
        return _rss()

    tool = GetNews(fetch=fetch)
    both = tool.run(tool.parse({}))
    assert both.ok is True
    assert "India." in both.message and "World." in both.message
    assert "The Hindu: Hindu one & two." in both.message
    assert "NDTV: NDTV one." in both.message
    assert "Hindu extra" not in both.message
    assert "Al Jazeera: Jazeera one." in both.message
    india = tool.run(tool.parse({"region": "india"}))
    assert "India." in india.message and "World." not in india.message
    empty = GetNews(fetch=lambda _url: _rss()).run(tool.parse({}))
    assert empty.ok is False


def test_news_reads_one_named_channel() -> None:
    from ultron.tools.news import GetNews

    urls: list[str] = []

    def fetch(url: str) -> str:
        urls.append(url)
        return _rss("One", "Two", "Three")

    tool = GetNews(fetch=fetch)
    result = tool.run(tool.parse({"channel": "ndtv"}))
    assert result.ok is True
    assert result.message.startswith("From NDTV.")
    assert "One. Two. And Three." in result.message
    assert urls and all("ndtv" in url for url in urls)
    missing = tool.run(tool.parse({"channel": "foobar"}))
    assert missing.ok is False
    assert "don't have" in missing.message


def test_news_lists_catalogued_channels() -> None:
    from ultron.tools.news import GetNews

    result = GetNews(fetch=lambda _url: _rss("x")).run(GetNews.Args(channel="list"))
    assert result.ok is True
    assert "NDTV" in result.message
    assert "Times of India" in result.message
    assert "United States" in result.message
    assert "latest news" in result.message


def test_news_channel_aliases_are_unique() -> None:
    from ultron.tools.news import CHANNELS, extra_news_phrases, resolve_channels

    aliases = [_key for channel in CHANNELS for _key in (channel.key, *channel.aliases)]
    assert len(aliases) == len(set(aliases))
    assert [channel.key for channel in resolve_channels("bbc") or ()] == [
        "bbc india",
        "bbc world",
    ]
    assert resolve_channels("toi")[0].key == "times of india"  # type: ignore[index]
    templates = [template for template, _args in extra_news_phrases()]
    assert "india news" not in templates
    assert "world news" not in templates
    assert "latest news" not in templates
    assert "ndtv news" in templates
    assert "bbc news" in templates


def test_news_reads_india_and_country_places() -> None:
    from ultron.tools.news import GetNews

    def fetch(url: str) -> str:
        if "thehindu.com/news/national" in url:
            return _rss("Hindu India", "Hindu extra")
        if "ndtvnews-india" in url:
            return _rss("NDTV India")
        if "nhk.or.jp" in url:
            return _rss("Japan one", "Japan two", "Japan three")
        return _rss()

    tool = GetNews(fetch=fetch)
    india = tool.run(tool.parse({"place": "india"}))
    assert india.ok is True
    assert india.message.startswith("India.")
    assert "The Hindu: Hindu India." in india.message
    assert "NDTV: NDTV India." in india.message
    assert "World." not in india.message
    japan = tool.run(tool.parse({"place": "japan"}))
    assert japan.ok is True
    assert "Japan" in japan.message
    assert "Japan one" in japan.message
    from ultron.tools.news import resolve_news_place

    assert resolve_news_place("the united states") == "united states"
    assert resolve_news_place("delhi") == "india"


def test_place_catalog_covers_every_indian_state_and_ut() -> None:
    from ultron.tools.places import (
        INDIA_CITIES_SNAPSHOT,
        INDIA_SNAPSHOT,
        cities_snapshot_requested,
        india_snapshot_requested,
        resolve_catalog,
        world_snapshot_requested,
    )

    states = [
        "andhra pradesh",
        "arunachal pradesh",
        "assam",
        "bihar",
        "chhattisgarh",
        "goa",
        "gujarat",
        "haryana",
        "himachal pradesh",
        "jharkhand",
        "karnataka",
        "kerala",
        "madhya pradesh",
        "maharashtra",
        "manipur",
        "meghalaya",
        "mizoram",
        "nagaland",
        "odisha",
        "punjab",
        "rajasthan",
        "sikkim",
        "tamil nadu",
        "telangana",
        "tripura",
        "uttar pradesh",
        "up",
        "uttarakhand",
        "west bengal",
        "andaman and nicobar",
        "chandigarh",
        "delhi",
        "jammu and kashmir",
        "ladakh",
        "lakshadweep",
        "puducherry",
    ]
    for name in states:
        assert resolve_catalog(name) is not None, name
    assert resolve_catalog("pune") is not None
    assert resolve_catalog("germany") is not None
    assert resolve_catalog("tokyo") is not None
    assert len(INDIA_SNAPSHOT) == 36
    assert len(INDIA_CITIES_SNAPSHOT) >= 80
    assert india_snapshot_requested("bharat")
    assert world_snapshot_requested("duniya")
    assert cities_snapshot_requested("all cities")
    assert cities_snapshot_requested("saare shehron ka mausam")
    assert not cities_snapshot_requested("india")

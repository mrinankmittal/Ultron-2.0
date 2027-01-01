"""Thin Windows seams: foreground window title, media keys, allowlisted launch.

Nothing here accepts text the user spoke. ``launch`` receives an allowlist value
that config.py or config.toml supplied.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from ultron.errors import ToolError

log = logging.getLogger(__name__)


@contextmanager
def com_thread() -> Iterator[None]:
    """Enter a COM STA on this thread. No-op off Windows or when pythoncom is absent.

    pycaw (volume) and WMI (brightness) must be called from a thread that has called
    ``CoInitialize``. The tool runner is a fresh thread, so it has to do that itself.
    Nested uses are reference-counted and safe.
    """
    if os.name != "nt":
        yield
        return
    try:
        import pythoncom
    except ImportError:
        yield
        return
    pythoncom.CoInitialize()
    try:
        yield
    finally:
        pythoncom.CoUninitialize()


# Keyboard media keys (virtual-key codes). These are global and do not land in a window.
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_RETURN = 0x0D
VK_MENU = 0x12
_KEYEVENTF_KEYUP = 0x0002
_INPUT_KEYBOARD = 1
_INPUT_MOUSE = 0
_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_ABSOLUTE = 0x8000
_SW_RESTORE = 9
_SW_SHOW = 5
_UIA_NAME = 30005
_WHATSAPP_SKIP_CLASSES = (
    "gdi+ hook window class",
    "ime",
    "msctfime ui",
    ".net-broadcasteventwindow",
)
_PROCESS_QUERY_LIMITED = 0x1000
_ULONG_PTR = ctypes.c_size_t


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", _ULONG_PTR),
    )


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", _ULONG_PTR),
    )


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = (
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_ushort),
        ("wParamH", ctypes.c_ushort),
    )


class _INPUTUNION(ctypes.Union):
    _fields_ = (("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT))


class _INPUT(ctypes.Structure):
    _fields_ = (("type", ctypes.c_ulong), ("union", _INPUTUNION))


# Shell metacharacters that would change what `start` does. Paths with spaces are fine.
_FORBIDDEN = re.compile(r"[&|<>^\"\r\n%]")


def foreground_window_title() -> str:
    if os.name != "nt":
        return ""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def foreground_process_and_title() -> tuple[str, str]:
    """Process file name and title of the front window. No pixels and no keystrokes."""
    if os.name != "nt":
        return "", ""
    hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
    if not hwnd:
        return "", ""
    image = Path(_process_image(_hwnd_pid(hwnd))).name
    return image, _window_title(hwnd).strip()


def tap_media_key(vk: int) -> None:
    if os.name != "nt":
        raise ToolError("Media keys are only available on Windows.")
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)


def press_enter() -> None:
    """Press Enter in the foreground window (used to send a WhatsApp draft)."""
    if os.name != "nt":
        raise ToolError("Key presses are only available on Windows.")
    if not _send_vk(VK_RETURN):
        tap_media_key(VK_RETURN)


VK_CONTROL = 0x11
VK_DOWN = 0x28
VK_A = 0x41
VK_K = 0x4B
_KEYEVENTF_UNICODE = 0x0004


_SPOTIFY_URI = re.compile(r"^spotify:[A-Za-z0-9:%._~+\-/]+$")
_SPOTIFY_IDLE = {"spotify", "spotify free", "spotify premium"}


def open_spotify_uri(uri: str) -> None:
    """Play a spotify: link in the installed app, never in a browser.

    The Store app has to be open first. A track link passed to the launch alias starts
    a second copy that closes immediately. Once a Spotify window exists, the link is
    handed to that window.
    """
    if os.name != "nt":
        raise ToolError("Spotify links are only available on Windows.")
    if _SPOTIFY_URI.fullmatch(uri) is None:
        raise ToolError("That is not a Spotify link.")
    if not _spotify_executable() and not _spotify_cli():
        raise ToolError("Spotify is not installed.")
    if _image_running("SpotifyLauncher.exe") and _spotify_hwnd() == 0:
        _end_process("SpotifyLauncher.exe")
    if _spotify_hwnd() == 0:
        _ensure_spotify_app()
        if not _wait_for_spotify(12.0):
            raise ToolError("Spotify did not open.")
    try:
        os.startfile(uri)  # noqa: S606 - spotify: protocol, already validated
    except OSError as exc:
        raise ToolError(f"Windows could not open Spotify ({type(exc).__name__}).") from exc


def spotify_now_playing() -> str:
    """Window title of the Spotify app while a track is showing. Idle titles are empty.

    The Store app titles the window ``Artist - Song`` and does not keep the word
    Spotify in that title.
    """
    if os.name != "nt":
        return ""
    for hwnd in _all_hwnds():
        if not _is_spotify_hwnd(hwnd):
            continue
        title = _window_title(hwnd).strip()
        if title.lower() in _SPOTIFY_IDLE or " - " not in title:
            continue
        return title
    return ""


def spotify_track_from_app(query: str) -> str:
    """Ask the installed Spotify app for the first track id. No website is opened."""
    cli = _spotify_cli()
    text = " ".join(query.split())
    if not cli or not text:
        return ""
    _ensure_spotify_app()
    payload = ""
    error = ""
    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        try:
            done = subprocess.run(
                [cli, "search", text, "--type", "track", "--limit", "1", "--format", "json"],
                capture_output=True,
                timeout=8,
                check=False,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.info("spotify app search failed: %s", exc)
            return ""
        payload = (done.stdout or "").strip()
        error = (done.stderr or "").strip()
        if payload.startswith("{") and "spotify:track:" in payload:
            break
        payload = ""
        time.sleep(0.6)
    if not payload:
        log.info("spotify app search failed: %s", error[:180])
        return ""
    try:
        tracks = json.loads(payload).get("tracks") or []
    except json.JSONDecodeError:
        log.info("spotify app search returned %r", payload[:180])
        return ""
    if not tracks:
        return ""
    match = re.fullmatch(r"spotify:track:([A-Za-z0-9]{22})", str(tracks[0].get("uri") or ""))
    return match.group(1) if match else ""


def _ensure_spotify_app() -> None:
    if _image_running("Spotify.exe"):
        return
    command = [_spotify_cli(), "open"] if _spotify_cli() else [_spotify_executable()]
    if not command[0]:
        return
    try:
        subprocess.Popen(command)  # noqa: S603 - fixed executable, no shell
    except OSError as exc:
        log.info("spotify app did not start: %s", exc)


def _wait_for_spotify(timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if _spotify_hwnd():
            return True
        time.sleep(0.4)
    return False


def _spotify_cli() -> str:
    local = os.environ.get("LOCALAPPDATA", "")
    if not local:
        return ""
    path = Path(local) / "Microsoft" / "WindowsApps" / "spotify_cli.exe"
    return str(path) if path.is_file() else ""


def _spotify_executable() -> str:
    local = os.environ.get("LOCALAPPDATA", "")
    roaming = os.environ.get("APPDATA", "")
    candidates = []
    if local:
        candidates.append(Path(local) / "Microsoft" / "WindowsApps" / "Spotify.exe")
    if roaming:
        candidates.append(Path(roaming) / "Spotify" / "Spotify.exe")
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def _image_running(image: str) -> bool:
    try:
        done = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return image.lower() in done.stdout.lower()


def _end_process(image: str) -> None:
    try:
        subprocess.run(
            ["taskkill", "/IM", image, "/F"],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return


def start_spotify_playback(query: str, pause: Callable[[float], None] | None = None) -> bool:
    """Focus Spotify, search ``query``, and play the first result.

    Keys are sent only after Spotify is the foreground window. Returns False when
    the app never comes forward, so nothing is typed into another program.
    """
    if os.name != "nt":
        return False
    text = " ".join(query.split())
    if not text:
        return False
    nap = pause or time.sleep
    if not _focus_spotify(nap, timeout_s=8.0):
        return False
    nap(0.4)
    if not _send_chord(VK_CONTROL, VK_K):
        return False
    nap(0.25)
    _send_chord(VK_CONTROL, VK_A)
    nap(0.1)
    _send_unicode(text)
    nap(0.15)
    if not _tap_if_spotify(VK_RETURN):
        return False
    nap(1.4)
    if not _tap_if_spotify(VK_DOWN):
        return False
    nap(0.15)
    if not _tap_if_spotify(VK_RETURN):
        return False
    return _foreground_is_spotify()


def _tap_if_spotify(vk: int) -> bool:
    if not _foreground_is_spotify():
        return False
    return _send_vk(vk)


def _focus_spotify(pause: Callable[[float], None], timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        hwnd = _spotify_hwnd()
        if hwnd and show_window(hwnd) and _foreground_is_spotify():
            return True
        pause(0.3)
    return False


def _spotify_hwnd() -> int:
    best = 0
    best_area = -1
    for hwnd in _all_hwnds():
        if not _is_spotify_hwnd(hwnd):
            continue
        left, top, right, bottom = window_rect(hwnd)
        area = max(0, right - left) * max(0, bottom - top)
        if area >= best_area:
            best = hwnd
            best_area = area
    return best


def _is_spotify_hwnd(hwnd: int) -> bool:
    """True for the Spotify player window, including a title of ``Artist - Song``."""
    title = _window_title(hwnd).lower()
    if "launcher" in title:
        return False
    image = Path(_process_image(_hwnd_pid(hwnd))).name.lower()
    if image == "spotify.exe":
        return True
    return title.startswith("spotify")


def _foreground_is_spotify() -> bool:
    if os.name != "nt":
        return False
    hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
    return bool(hwnd) and _is_spotify_hwnd(hwnd)


def _hwnd_pid(hwnd: int) -> int:
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _send_chord(modifier: int, vk: int) -> bool:
    if not _foreground_is_spotify():
        return False
    seq = (
        _key_event(modifier, 0),
        _key_event(vk, 0),
        _key_event(vk, _KEYEVENTF_KEYUP),
        _key_event(modifier, _KEYEVENTF_KEYUP),
    )
    return _send_inputs(seq)


def _send_unicode(text: str) -> None:
    if not _foreground_is_spotify():
        return
    events: list[_INPUT] = []
    for char in text:
        scan = ord(char)
        events.append(_key_event(0, _KEYEVENTF_UNICODE, scan))
        events.append(_key_event(0, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, scan))
    _send_inputs(events)


def _key_event(vk: int, flags: int, scan: int = 0) -> _INPUT:
    return _INPUT(
        type=_INPUT_KEYBOARD,
        union=_INPUTUNION(ki=_KEYBDINPUT(vk, scan, flags, 0, 0)),
    )


def _send_inputs(events: Sequence[_INPUT]) -> bool:
    if not events:
        return False
    user32 = ctypes.windll.user32
    payload = (_INPUT * len(events))(*events)
    sent = user32.SendInput(len(events), ctypes.byref(payload), ctypes.sizeof(_INPUT))
    return int(sent) == len(events)


def _send_vk(vk: int) -> bool:
    """Send a virtual key with SendInput so it reaches the focused window."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    down = _INPUT(type=_INPUT_KEYBOARD, union=_INPUTUNION(ki=_KEYBDINPUT(vk, 0, 0, 0, 0)))
    up = _INPUT(
        type=_INPUT_KEYBOARD,
        union=_INPUTUNION(ki=_KEYBDINPUT(vk, 0, _KEYEVENTF_KEYUP, 0, 0)),
    )
    payload = (_INPUT * 2)(down, up)
    sent = user32.SendInput(2, ctypes.byref(payload), ctypes.sizeof(_INPUT))
    return int(sent) == 2


def _force_foreground(hwnd: int) -> bool:
    """Bring ``hwnd`` forward. Windows blocks a plain SetForegroundWindow from the background."""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.ShowWindow(hwnd, _SW_RESTORE)
    current = kernel32.GetCurrentThreadId()
    foreground = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(foreground, None)
    target_tid = user32.GetWindowThreadProcessId(hwnd, None)
    attached_fg = bool(
        fg_tid and fg_tid != current and user32.AttachThreadInput(current, fg_tid, True)
    )
    attached_target = bool(
        target_tid
        and target_tid != current
        and target_tid != fg_tid
        and user32.AttachThreadInput(current, target_tid, True)
    )
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    user32.keybd_event(VK_MENU, 0, _KEYEVENTF_KEYUP, 0)
    if attached_target:
        user32.AttachThreadInput(current, target_tid, False)
    if attached_fg:
        user32.AttachThreadInput(current, fg_tid, False)
    return True


def _visible_hwnds() -> list[int]:
    return [hwnd for hwnd in _all_hwnds() if ctypes.windll.user32.IsWindowVisible(hwnd)]


def _all_hwnds() -> list[int]:
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _each(hwnd: int, _lparam: int) -> bool:
        if user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        found.append(int(hwnd))
        return True

    user32.EnumWindows(_each, 0)
    return found


def _window_class(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def _window_title(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _process_image(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED, False, pid)
    if not handle:
        return ""
    try:
        size = ctypes.c_uint32(512)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def activate_window(fragment: str) -> bool:
    """Bring a visible window whose title contains ``fragment`` to the front."""
    if os.name != "nt" or not fragment.strip():
        return False
    wanted = fragment.lower()
    for hwnd in _visible_hwnds():
        if wanted in _window_title(hwnd).lower():
            return _force_foreground(hwnd)
    return False


def activate_process(fragment: str) -> bool:
    """Bring a visible window whose process name contains ``fragment`` to the front."""
    if os.name != "nt" or not fragment.strip():
        return False
    wanted = fragment.lower()
    user32 = ctypes.windll.user32
    for hwnd in _visible_hwnds():
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        image = Path(_process_image(pid.value)).name.lower()
        if wanted in image:
            return _force_foreground(hwnd)
    return False


def find_window_hwnd(*, title_fragment: str = "", process_fragment: str = "") -> int:
    """First visible window matching a title and/or process name fragment."""
    if os.name != "nt" or not (title_fragment or process_fragment):
        return 0
    title_wanted = title_fragment.lower()
    process_wanted = process_fragment.lower()
    user32 = ctypes.windll.user32
    for hwnd in _visible_hwnds():
        title = _window_title(hwnd).lower()
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        image = Path(_process_image(pid.value)).name.lower()
        if image in {"cursor.exe", "code.exe", "devenv.exe"}:
            continue
        if process_wanted and process_wanted in image:
            return hwnd
        if title_wanted and title_wanted in title:
            return hwnd
    return 0


def find_whatsapp_hwnd() -> int:
    """WhatsApp Desktop window, including the tray / hidden WinUI host."""
    if os.name != "nt":
        return 0
    user32 = ctypes.windll.user32
    best = 0
    best_area = 0
    for hwnd in _all_hwnds():
        title = _window_title(hwnd)
        klass = _window_class(hwnd).lower()
        if any(skip in klass for skip in _WHATSAPP_SKIP_CLASSES):
            continue
        if "notifyicon" in klass:
            continue
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        image = Path(_process_image(pid.value)).name.lower()
        if "whatsapp" not in image and title.strip().lower() != "whatsapp":
            continue
        if image in {"cursor.exe", "code.exe", "chrome.exe", "msedge.exe"}:
            continue
        left, top, right, bottom = window_rect(hwnd)
        width, height = right - left, bottom - top
        if width < 200 or height < 200:
            continue
        area = width * height
        if area > best_area:
            best = hwnd
            best_area = area
    return best


def show_window(hwnd: int) -> bool:
    """Restore a tray / hidden window and bring it forward."""
    if os.name != "nt" or not hwnd:
        return False
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, _SW_RESTORE)
    user32.ShowWindow(hwnd, _SW_SHOW)
    return _force_foreground(hwnd)


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    user32 = ctypes.windll.user32
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return (0, 0, 0, 0)
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def click_screen(x: int, y: int) -> bool:
    """Left-click at a screen pixel. Used when a WhatsApp call control has no name."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    width = int(user32.GetSystemMetrics(0))
    height = int(user32.GetSystemMetrics(1))
    if width <= 1 or height <= 1:
        return False
    ax = int(max(0, x) * 65535 / (width - 1))
    ay = int(max(0, y) * 65535 / (height - 1))
    flags = _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE
    move = _INPUT(
        type=_INPUT_MOUSE,
        union=_INPUTUNION(mi=_MOUSEINPUT(ax, ay, 0, flags, 0, 0)),
    )
    down = _INPUT(
        type=_INPUT_MOUSE,
        union=_INPUTUNION(mi=_MOUSEINPUT(ax, ay, 0, flags | _MOUSEEVENTF_LEFTDOWN, 0, 0)),
    )
    up = _INPUT(
        type=_INPUT_MOUSE,
        union=_INPUTUNION(mi=_MOUSEINPUT(ax, ay, 0, flags | _MOUSEEVENTF_LEFTUP, 0, 0)),
    )
    payload = (_INPUT * 3)(move, down, up)
    return int(user32.SendInput(3, ctypes.byref(payload), ctypes.sizeof(_INPUT))) == 3


def click_control_by_name(
    names: Sequence[str],
    hwnd: int = 0,
    *,
    max_width: int = 0,
    max_height: int = 0,
) -> bool:
    """Find a control by its visible name and click it. Faster than walking every node."""
    if os.name != "nt":
        return False
    labels = _display_names(names)
    hwnd = hwnd or find_whatsapp_hwnd()
    if not hwnd or not labels:
        return False
    with com_thread():
        try:
            import comtypes.client

            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen.UIAutomationClient import (
                CUIAutomation,
                IUIAutomation,
                TreeScope_Descendants,
                UIA_InvokePatternId,
                UIA_LegacyIAccessiblePatternId,
            )

            uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
            root = uia.ElementFromHandle(hwnd)
            for label in labels:
                condition = uia.CreatePropertyCondition(_UIA_NAME, label)
                element = root.FindFirst(TreeScope_Descendants, condition)
                if element is None:
                    continue
                if _invoke_element(element, UIA_InvokePatternId, UIA_LegacyIAccessiblePatternId):
                    log.info("invoked WhatsApp control %r", label)
                    return True
                if _click_element_rect(element, max_width=max_width, max_height=max_height):
                    log.info("clicked WhatsApp control %r", label)
                    return True
        except Exception:
            log.exception("named control click failed")
            return False
    return False


def _display_names(names: Sequence[str]) -> tuple[str, ...]:
    labels: list[str] = []
    seen: set[str] = set()
    for raw in names:
        text = raw.strip()
        if not text:
            continue
        variants = (text, text.title())
        if text.lower() == "video call":
            variants = ("Video call", "video call")
        elif text.lower() == "voice call":
            variants = ("Voice call", "voice call")
        for label in variants:
            if label not in seen:
                seen.add(label)
                labels.append(label)
    return tuple(labels)


def _rect_box(element: object) -> tuple[int, int, int, int] | None:
    try:
        rect = element.CurrentBoundingRectangle  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return None
    if hasattr(rect, "left") and hasattr(rect, "top"):
        left, top = int(rect.left), int(rect.top)
        if hasattr(rect, "right") and hasattr(rect, "bottom"):
            right, bottom = int(rect.right), int(rect.bottom)
            if right > left and bottom > top:
                return left, top, right, bottom
        width = int(getattr(rect, "width", 0) or 0)
        height = int(getattr(rect, "height", 0) or 0)
        if width > 0 and height > 0:
            return left, top, left + width, top + height
    if isinstance(rect, (tuple, list)) and len(rect) >= 4:
        left, top, a, b = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        if a > left and b > top:
            return left, top, a, b
        return left, top, left + a, top + b
    return None


def _click_element_rect(element: object, *, max_width: int = 0, max_height: int = 0) -> bool:
    box = _rect_box(element)
    if box is None:
        return False
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    if width < 8 or height < 8:
        return False
    if max_width and width > max_width:
        return False
    if max_height and height > max_height:
        return False
    x = left + width // 2
    y = top + height // 2
    log.info("clicking control at %s,%s (%sx%s)", x, y, width, height)
    return click_screen(x, y)


def click_whatsapp_header_call(kind: str, hwnd: int = 0) -> bool:
    """Click the voice/video icon in the chat header when UI Automation cannot see it."""
    hwnd = hwnd or find_whatsapp_hwnd()
    if not hwnd:
        return False
    show_window(hwnd)
    _left, top, right, _bottom = window_rect(hwnd)
    if right - _left < 200:
        return False
    y = top + 48
    x = right - (80 if kind == "video" else 124)
    log.info("clicking WhatsApp %s control at %s,%s", kind, x, y)
    return click_screen(x, y)


def invoke_named_button(
    names: Sequence[str],
    *,
    process_fragment: str = "whatsapp",
    exclude: Sequence[str] = (),
    hwnd: int = 0,
    exact: bool = False,
) -> bool:
    """Click the first matching control in a window (UI Automation). Used to start a call."""
    if os.name != "nt":
        return False
    wanted = tuple(name.strip().lower() for name in names if name.strip())
    blocked = tuple(word.strip().lower() for word in exclude if word.strip())
    if not wanted:
        return False
    with com_thread():
        return _invoke_named_button(wanted, process_fragment.lower(), blocked, hwnd, exact)


def window_has_text(hwnd: int, needles: Sequence[str]) -> bool:
    """True if a UI Automation name in ``hwnd`` contains one of ``needles``."""
    if os.name != "nt" or not hwnd or not needles:
        return False
    wanted = tuple(n.lower() for n in needles)
    with com_thread():
        try:
            import comtypes.client

            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen.UIAutomationClient import (
                CUIAutomation,
                IUIAutomation,
                TreeScope_Descendants,
            )

            uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
            root = uia.ElementFromHandle(hwnd)
            matches = root.FindAll(TreeScope_Descendants, uia.CreateTrueCondition())
            for index in range(int(matches.Length)):
                name = _control_name(matches.GetElement(index))
                if any(needle in name for needle in wanted):
                    return True
        except Exception:
            log.debug("window_has_text failed", exc_info=True)
            return False
    return False


def _invoke_named_button(
    wanted: tuple[str, ...],
    process_fragment: str,
    blocked: tuple[str, ...],
    hwnd: int,
    exact: bool,
) -> bool:
    try:
        import comtypes.client
    except ImportError:
        return False
    try:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import (
            CUIAutomation,
            IUIAutomation,
            TreeScope_Descendants,
            UIA_InvokePatternId,
            UIA_LegacyIAccessiblePatternId,
        )

        uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
        roots: list[object] = []
        if hwnd:
            try:
                roots.append(uia.ElementFromHandle(hwnd))
            except Exception:  # noqa: BLE001
                roots = []
        if not roots:
            desktop = uia.GetRootElement()
            walker = uia.ControlViewWalker
            child = walker.GetFirstChildElement(desktop)
            while child:
                try:
                    pid = int(child.CurrentProcessId)
                    title = (child.CurrentName or "").lower()
                except Exception:  # noqa: BLE001 - COM property reads can fail
                    child = walker.GetNextSiblingElement(child)
                    continue
                image = Path(_process_image(pid)).name.lower()
                if (
                    process_fragment
                    and process_fragment not in image
                    and process_fragment not in title
                ):
                    child = walker.GetNextSiblingElement(child)
                    continue
                roots.append(child)
                child = walker.GetNextSiblingElement(child)
        condition = uia.CreateTrueCondition()
        for root in roots:
            if _invoke_best_control(
                root,
                condition,
                TreeScope_Descendants,
                UIA_InvokePatternId,
                UIA_LegacyIAccessiblePatternId,
                wanted,
                blocked,
                exact,
            ):
                return True
    except Exception:
        log.exception("UI Automation click failed")
        return False
    return False


def _control_name(element: object) -> str:
    try:
        return str(getattr(element, "CurrentName", "") or "").strip().lower()
    except Exception:  # noqa: BLE001
        return ""


def _control_text(element: object) -> str:
    parts: list[str] = []
    name = _control_name(element)
    if name:
        parts.append(name)
    for attr in ("CurrentHelpText", "CurrentAutomationId"):
        try:
            value = getattr(element, attr, None)
            if value:
                parts.append(str(value))
        except Exception:  # noqa: BLE001
            continue
    return " ".join(parts).lower()


def _rect_top(element: object) -> int:
    try:
        rect = element.CurrentBoundingRectangle  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return 10**9
    if hasattr(rect, "top"):
        return int(rect.top)
    if isinstance(rect, (tuple, list)) and len(rect) >= 2:
        return int(rect[1])
    return 10**9


def _invoke_best_control(
    root: object,
    kind: object,
    scope: int,
    invoke_id: int,
    legacy_id: int,
    wanted: tuple[str, ...],
    blocked: tuple[str, ...],
    exact: bool,
) -> bool:
    try:
        matches = root.FindAll(scope, kind)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return False
    try:
        count = int(matches.Length)
    except Exception:  # noqa: BLE001
        return False
    best = None
    best_key = (10**9, -1)
    for index in range(count):
        try:
            element = matches.GetElement(index)
            name = _control_name(element)
        except Exception:  # noqa: BLE001
            continue
        if not name or any(word in name for word in blocked):
            continue
        hit = 0
        for label in wanted:
            if name == label or (not exact and label in name):
                hit = max(hit, len(label))
        if hit == 0:
            continue
        top = _rect_top(element)
        key = (top, -hit)
        if key < best_key:
            best = element
            best_key = key
    if best is None:
        return False
    return _invoke_element(best, invoke_id, legacy_id)


def _invoke_element(element: object, invoke_id: int, legacy_id: int) -> bool:
    for pattern_id in (invoke_id, legacy_id):
        try:
            pattern = element.GetCurrentPattern(pattern_id)  # type: ignore[attr-defined]
            if pattern is None:
                continue
            if hasattr(pattern, "Invoke"):
                pattern.Invoke()
                return True
            if hasattr(pattern, "DoDefaultAction"):
                pattern.DoDefaultAction()
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def wait_for_window(
    fragment: str, timeout_s: float = 12.0, pause: Callable[[float], None] | None = None
) -> bool:
    """Poll until a matching window exists, then focus it."""
    nap = pause or time.sleep
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if activate_window(fragment):
            return True
        nap(0.2)
    return False


def check_launch_target(target: str) -> str:
    """Return the target if it is safe to hand to Windows; raise ToolError otherwise."""
    target = target.strip()
    if not target:
        raise ToolError("That allowlist entry is empty.")
    if _FORBIDDEN.search(target):
        raise ToolError("That allowlist entry has characters I will not launch.")
    return target


_OFN_EXPLORER = 0x00080000
_OFN_FILEMUSTEXIST = 0x00001000
_OFN_PATHMUSTEXIST = 0x00000800
_OFN_ALLOWMULTISELECT = 0x00000200
_OFN_NOCHANGEDIR = 0x00000008
_OFN_HIDEREADONLY = 0x00000004


class _OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", ctypes.c_uint32),
        ("hwndOwner", ctypes.c_void_p),
        ("hInstance", ctypes.c_void_p),
        ("lpstrFilter", ctypes.c_wchar_p),
        ("lpstrCustomFilter", ctypes.c_wchar_p),
        ("nMaxCustFilter", ctypes.c_uint32),
        ("nFilterIndex", ctypes.c_uint32),
        ("lpstrFile", ctypes.c_void_p),
        ("nMaxFile", ctypes.c_uint32),
        ("lpstrFileTitle", ctypes.c_wchar_p),
        ("nMaxFileTitle", ctypes.c_uint32),
        ("lpstrInitialDir", ctypes.c_wchar_p),
        ("lpstrTitle", ctypes.c_wchar_p),
        ("Flags", ctypes.c_uint32),
        ("nFileOffset", ctypes.c_uint16),
        ("nFileExtension", ctypes.c_uint16),
        ("lpstrDefExt", ctypes.c_wchar_p),
        ("lCustData", ctypes.c_void_p),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", ctypes.c_wchar_p),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", ctypes.c_uint32),
        ("FlagsEx", ctypes.c_uint32),
    ]


def pick_document_files() -> list[Path]:
    """Windows Open dialog for PDF / Word / text / markdown. Empty if cancelled."""
    if os.name != "nt":
        return []
    filt = (
        "Documents (PDF, Word, text, markdown)\0*.pdf;*.docx;*.txt;*.md;*.markdown\0"
        "PDF\0*.pdf\0"
        "Word\0*.docx\0"
        "Text\0*.txt;*.md;*.markdown\0"
        "All files\0*.*\0\0"
    )
    buf = ctypes.create_unicode_buffer(32768)
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    ofn.lpstrFilter = filt
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.addressof(buf)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = "Upload documents to ULTRON"
    ofn.Flags = (
        _OFN_EXPLORER
        | _OFN_FILEMUSTEXIST
        | _OFN_PATHMUSTEXIST
        | _OFN_ALLOWMULTISELECT
        | _OFN_NOCHANGEDIR
        | _OFN_HIDEREADONLY
    )
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return []
    chunks: list[str] = []
    current: list[str] = []
    for char in buf:
        if char == "\x00":
            if not current:
                break
            chunks.append("".join(current))
            current = []
        else:
            current.append(char)
    if not chunks:
        return []
    if len(chunks) == 1:
        return [Path(chunks[0])]
    folder = Path(chunks[0])
    return [folder / name for name in chunks[1:]]


def launch(target: str) -> None:
    """Start an allowlisted program, Start-menu name, or URL protocol."""
    target = check_launch_target(target)
    if os.name != "nt":
        raise ToolError("Launching apps is only available on Windows.")
    if Path(target).suffix.lower() == ".exe" or "\\" in target or "/" in target:
        os.startfile(target)  # a path: keeps spaces intact, no shell involved
    else:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=flags)
    log.info("launched %r", target)


_SAFE_ARGS = ("http://", "https://", "ms-windows-store:", "search-ms:")


def launch_with_arg(target: str, argument: str) -> None:
    """Start an allowlisted app and hand it one http(s) or Windows-search link."""
    target = check_launch_target(target)
    argument = argument.strip()
    if not argument.startswith(_SAFE_ARGS):
        raise ToolError("I only pass http, https, or Windows search links to an app.")
    if os.name != "nt":
        raise ToolError("Launching apps is only available on Windows.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(["cmd", "/c", "start", "", target, argument], creationflags=flags)
    log.info("launched %r with %r", target, argument)

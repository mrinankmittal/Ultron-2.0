"""Send a message or start a call in the WhatsApp Desktop app. No panel confirm."""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable, Mapping
from typing import Literal
from urllib.parse import quote

from pydantic import Field

from ultron.errors import ToolError
from ultron.integrations.windows import (
    click_control_by_name,
    click_whatsapp_header_call,
    find_whatsapp_hwnd,
    press_enter,
    show_window,
    window_has_text,
)
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

log = logging.getLogger(__name__)


class WhatsAppArgs(ToolArgs):
    contact: str = Field(min_length=2, max_length=80)
    message: str = Field(min_length=1, max_length=500)


class CallWhatsAppArgs(ToolArgs):
    contact: str = Field(min_length=2, max_length=80)
    kind: Literal["video", "voice", "phone"] = "video"
    message: str = Field(default="", max_length=500)


class SendWhatsApp(Tool[WhatsAppArgs]):
    """Send a WhatsApp in the desktop app right away. contact is a name or number."""

    name = "send_whatsapp"
    risk = Risk.LOCAL_ACTION
    timeout_s = 25.0
    Args = WhatsAppArgs

    def __init__(
        self,
        contacts: Mapping[str, str] | None = None,
        opener: Callable[[str], None] | None = None,
        focus: Callable[[], bool] | None = None,
        send: Callable[[], None] | None = None,
        wait: Callable[[float], None] | None = None,
        settle_s: float = 2.5,
    ) -> None:
        self._contacts = {key.lower(): value for key, value in (contacts or {}).items()}
        self._open = opener or open_whatsapp
        self._focus = focus or _focus_whatsapp
        self._send = send or press_enter
        self._wait = wait or time.sleep
        self._settle_s = settle_s

    def summary(self, args: WhatsAppArgs) -> str:
        return f"Send this WhatsApp to {args.contact} in the WhatsApp app: {args.message}"

    def run(self, args: WhatsAppArgs) -> ToolResult:
        phone = resolve_phone(args.contact, self._contacts)
        if not phone:
            return _need_number(args.contact)
        try:
            if not _deliver_chat(
                phone,
                args.message,
                opener=self._open,
                focus=self._focus,
                send=self._send,
                wait=self._wait,
                settle_s=self._settle_s,
            ):
                return _no_app()
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        log.info("sent WhatsApp to %s (%s)", args.contact, phone)
        return ToolResult.done(f"Sent on WhatsApp to {args.contact}: {args.message}")


class CallWhatsApp(Tool[CallWhatsAppArgs]):
    """Start a WhatsApp video or voice call. Optional message is sent first."""

    name = "call_whatsapp"
    risk = Risk.LOCAL_ACTION
    timeout_s = 30.0
    Args = CallWhatsAppArgs

    def __init__(
        self,
        contacts: Mapping[str, str] | None = None,
        opener: Callable[[str], None] | None = None,
        focus: Callable[[], bool] | None = None,
        send: Callable[[], None] | None = None,
        click: Callable[[str], bool] | None = None,
        wait: Callable[[float], None] | None = None,
        settle_s: float = 2.5,
    ) -> None:
        self._contacts = {key.lower(): value for key, value in (contacts or {}).items()}
        self._open = opener or open_whatsapp
        self._focus = focus or _focus_whatsapp
        self._send = send or press_enter
        self._click = click or start_call_button
        self._wait = wait or time.sleep
        self._settle_s = settle_s

    def summary(self, args: CallWhatsAppArgs) -> str:
        if args.kind == "phone":
            return f"Call {args.contact} on the phone"
        kind = "video" if args.kind == "video" else "voice"
        if args.message.strip():
            return f"{kind} call {args.contact} on WhatsApp and send: {args.message}"
        return f"Start a WhatsApp {kind} call with {args.contact}"

    def run(self, args: CallWhatsAppArgs) -> ToolResult:
        phone = resolve_phone(args.contact, self._contacts)
        if not phone:
            return _need_number(args.contact)
        kind = "voice" if args.kind in {"phone", "voice"} else args.kind
        try:
            if args.message.strip():
                if not _deliver_chat(
                    phone,
                    args.message.strip(),
                    opener=self._open,
                    focus=self._focus,
                    send=self._send,
                    wait=self._wait,
                    settle_s=self._settle_s,
                ):
                    return _no_app()
                self._wait(0.8)
            else:
                self._open(f"whatsapp://send?phone={phone}")
                if not self._focus():
                    return _no_app()
                self._wait(self._settle_s)
                self._focus()
            clicked = (
                start_call_button(kind, args.contact)
                if self._click is start_call_button
                else self._click(kind)
            )
            if not clicked:
                return ToolResult.failed(
                    f"I opened WhatsApp for {args.contact} but could not start the "
                    f"{kind} call. Tap the phone or camera icon in the chat header."
                )
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        log.info("WhatsApp %s call to %s (%s)", kind, args.contact, phone)
        if args.message.strip():
            return ToolResult.done(
                f"Sent a message and started a WhatsApp {kind} call to {args.contact}."
            )
        return ToolResult.done(f"Started a WhatsApp {kind} call to {args.contact}.")


def start_call_button(kind: str, contact: str = "") -> bool:
    icon = ("Video call",) if kind == "video" else ("Voice call",)
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        hwnd = find_whatsapp_hwnd()
        if hwnd:
            show_window(hwnd)
            if click_control_by_name(icon, hwnd, max_width=240, max_height=100):
                log.info("started WhatsApp %s call via %s", kind, icon[0])
                return True
            if contact and click_control_by_name((contact, contact.title()), hwnd):
                log.info("opened WhatsApp chat %s", contact)
        time.sleep(0.3)
    hwnd = find_whatsapp_hwnd()
    if hwnd and window_has_text(hwnd, ("computer not connected",)):
        raise ToolError(
            "WhatsApp on this computer is not connected. "
            "Open WhatsApp on your phone, tap Reconnect, then try again."
        )
    hwnd = find_whatsapp_hwnd()
    if hwnd:
        show_window(hwnd)
        if click_whatsapp_header_call(kind, hwnd):
            log.info("started WhatsApp %s call via header click", kind)
            return True
    log.warning("could not start WhatsApp %s call", kind)
    return False


def resolve_phone(contact: str, contacts: Mapping[str, str] | None = None) -> str:
    """Digits from the spoken contact, or a saved name / number in the contact book."""
    book = {key.lower(): value for key, value in (contacts or {}).items()}
    phone = international_digits(contact)
    if phone:
        return phone
    tokens = contact.strip().lower().split()
    for length in range(len(tokens), 0, -1):
        name = " ".join(tokens[:length])
        saved = book.get(name, "")
        if saved:
            return international_digits(saved)
    first = tokens[0] if tokens else contact.strip().lower()
    best = ""
    saved = ""
    for key, value in book.items():
        if len(key) < 4:
            continue
        if first.startswith(key) and len(key) > len(best):
            best = key
            saved = value
    if saved:
        return international_digits(saved)
    raw = re.sub(r"\D", "", contact)
    if len(raw) >= 6:
        for key, value in book.items():
            key_digits = re.sub(r"\D", "", key)
            value_digits = re.sub(r"\D", "", value)
            if raw in key_digits or raw in value_digits:
                return international_digits(value or key)
    return ""


def international_digits(contact: str) -> str:
    raw = re.sub(r"\D", "", contact)
    if len(raw) >= 12:
        return raw
    if len(raw) == 11 and raw.startswith("0"):
        return "91" + raw[1:]
    if len(raw) == 10:
        return "91" + raw
    if len(raw) >= 10:
        return raw
    return ""


def open_whatsapp(uri: str) -> None:
    if not uri.startswith("whatsapp://"):
        raise ToolError("I only open the WhatsApp app.")
    if os.name != "nt":
        raise ToolError("WhatsApp is only available on Windows.")
    try:
        os.startfile(uri)
    except OSError as exc:
        raise ToolError(
            "WhatsApp Desktop is not installed. Install it from the Microsoft Store "
            "or whatsapp.com."
        ) from exc


def _deliver_chat(
    phone: str,
    message: str,
    *,
    opener: Callable[[str], None],
    focus: Callable[[], bool],
    send: Callable[[], None],
    wait: Callable[[float], None],
    settle_s: float,
) -> bool:
    opener(f"whatsapp://send?phone={phone}&text={quote(message)}")
    if not focus():
        return False
    wait(settle_s)
    focus()
    send()
    wait(0.45)
    send()
    return True


def _focus_whatsapp() -> bool:
    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        hwnd = find_whatsapp_hwnd()
        if hwnd and show_window(hwnd):
            return True
        time.sleep(0.2)
    return False


def _need_number(contact: str) -> ToolResult:
    return ToolResult.failed(
        f"I need a phone number for {contact}. "
        "Say the full number, or add them under tools.whatsapp_contacts."
    )


def _no_app() -> ToolResult:
    return ToolResult.failed(
        "WhatsApp Desktop did not open. Install the WhatsApp app from "
        "the Microsoft Store or whatsapp.com and try again."
    )

"""browser_navigate / browser_extract: ULTRON's own Chromium via Playwright.

Playwright's sync API is bound to the thread that started it, so one `BrowserSession`
thread owns the browser for the whole run and tool calls are posted to it. The browser
launches on the first call and closes when the supervisor stops the session. If
Playwright or Chromium is missing, the tool reports that; it never claims success.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote_plus

from pydantic import Field

from ultron.errors import ServiceError, ToolError
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

log = logging.getLogger(__name__)

INSTALL_HINT = (
    "Browser automation is not available. Install the tools extra and run: "
    "playwright install chromium"
)
NAVIGATE_TIMEOUT_MS = 20_000
EXTRACT_LIMIT = 400  # characters read aloud; example.com's six languages took 27 s at 600


@dataclass(slots=True)
class _Job:
    fn: Callable[[Any], str]
    done: threading.Event = field(default_factory=threading.Event)
    result: str = ""
    error: BaseException | None = None


class BrowserSession:
    """Owns the Playwright thread. ``call`` runs ``fn(context)`` there and returns its text."""

    name = "browser"

    def __init__(self, profile_dir: Path, headless: bool = False) -> None:
        self._profile_dir = profile_dir
        self._headless = headless
        self._jobs: queue.Queue[_Job | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._last_thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ----- Service -------------------------------------------------------------------

    def start(self) -> None:
        return None  # lazy: the browser window appears on the first browser command

    def stop(self, timeout: float) -> None:
        with self._lock:
            thread = self._thread or self._last_thread
            self._thread = None
            self._jobs.put(None)
        if thread is None:
            return
        thread.join(timeout)
        if thread.is_alive():
            raise ServiceError("browser thread did not stop in time")

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ----- Calls ---------------------------------------------------------------------

    def call(self, fn: Callable[[Any], str], timeout: float) -> str:
        job = _Job(fn)
        with self._lock:
            # Start the browser thread on the first call, or again after a failed launch.
            # The job is queued under the same lock, so it always reaches a live thread.
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name="browser", daemon=True)
                self._last_thread = self._thread
                self._thread.start()
            self._jobs.put(job)
        if not job.done.wait(timeout):
            raise ToolError("The browser took too long to respond.")
        if job.error is not None:
            if isinstance(job.error, ToolError):
                raise job.error
            raise ToolError(f"The browser failed: {job.error}") from job.error
        return job.result

    def _loop(self) -> None:
        playwright = None
        context = None
        try:
            from playwright.sync_api import sync_playwright

            playwright = sync_playwright().start()
            context = self._launch(playwright)
        except Exception as exc:  # noqa: BLE001 - reported to the caller instead
            first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
            log.warning("browser automation unavailable: %s", exc)
            if playwright is not None:
                playwright.stop()
            # Answer the call that triggered the launch, hand the thread slot back so the
            # next call tries the launch again, and fail anything queued meanwhile.
            self._fail_pending(f"{INSTALL_HINT}. Detail: {first_line[:160]}", first=True)
            return
        try:
            while True:
                job = self._jobs.get()
                if job is None:
                    return
                try:
                    try:
                        job.result = job.fn(context)
                    except Exception as exc:
                        if not _browser_was_closed(exc):
                            raise
                        # The user closed ULTRON's window. Open a fresh one and retry once.
                        log.info("browser window was closed; relaunching")
                        context = self._launch(playwright)
                        job.result = job.fn(context)
                except Exception as exc:  # noqa: BLE001 - handed back to the caller
                    job.error = exc
                finally:
                    job.done.set()
        finally:
            try:
                context.close()
            except Exception:  # noqa: BLE001 - the window may already be gone
                log.debug("browser context was already closed")
            playwright.stop()
            log.info("browser closed")

    def _launch(self, playwright: Any) -> Any:
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        context = playwright.chromium.launch_persistent_context(
            str(self._profile_dir),
            headless=self._headless,
            viewport={"width": 1100, "height": 720},
        )
        log.info("browser ready (profile %s)", self._profile_dir)
        return context

    def _fail_pending(self, message: str, *, first: bool) -> None:
        if first:
            job = self._jobs.get()  # the call that started this thread
            if job is not None:
                job.error = ToolError(message)
                job.done.set()
        with self._lock:
            if self._thread is threading.current_thread():
                self._thread = None
            while True:
                try:
                    job = self._jobs.get_nowait()
                except queue.Empty:
                    return
                if job is not None:
                    job.error = ToolError(message)
                    job.done.set()


def _browser_was_closed(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "has been closed" in text or "target closed" in text or "browser closed" in text


# ----- Page operations (run on the browser thread) ---------------------------------


def _current_page(context: Any) -> Any:
    return context.pages[-1] if context.pages else context.new_page()


def new_tab(context: Any) -> str:
    page = context.new_page()
    page.bring_to_front()
    return "Opened a new tab."


def goto(url: str) -> Callable[[Any], str]:
    def _goto(context: Any) -> str:
        page = _current_page(context)
        page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATE_TIMEOUT_MS)
        page.bring_to_front()
        return f"Opened {page.title() or url}."

    return _goto


def play_youtube_first(query: str) -> Callable[[Any], str]:
    url = "https://www.youtube.com/results?search_query=" + quote_plus(query)

    def _play(context: Any) -> str:
        page = _current_page(context)
        page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATE_TIMEOUT_MS)
        page.bring_to_front()
        _click_named_button(page, ("Accept all", "I agree", "Accept"))
        page.locator(
            "ytd-video-renderer a#video-title, a#video-title-link, a[href*='/watch?v=']"
        ).first.click(timeout=8_000)
        return f"Playing {query} on YouTube."

    return _play


def _click_named_button(page: Any, names: tuple[str, ...]) -> None:
    for name in names:
        try:
            button = page.get_by_role("button", name=name)
            if button.count() > 0:
                button.first.click(timeout=2_000)
                return
        except Exception:  # noqa: BLE001 - consent dialogs are optional
            continue


def extract(context: Any) -> str:
    if not context.pages:
        raise ToolError("There is no page open. Ask me to open one first.")
    text = " ".join(str(context.pages[-1].inner_text("body", timeout=10_000)).split())
    if not text:
        return "The page has no readable text."
    if len(text) > EXTRACT_LIMIT:
        text = text[:EXTRACT_LIMIT].rstrip() + "…"
    return f"The page says: {text}"


# ----- Tools -----------------------------------------------------------------------


class NavigateArgs(ToolArgs):
    action: Literal["new_tab", "goto"] = "new_tab"
    url: str = Field(default="", max_length=2000)


class ExtractArgs(ToolArgs):
    pass


class BrowserNavigate(Tool[NavigateArgs]):
    """Open a URL or a new tab in ULTRON's own browser."""

    name = "browser_navigate"
    risk = Risk.LOCAL_ACTION
    timeout_s = 45.0
    Args = NavigateArgs

    def __init__(self, session: BrowserSession) -> None:
        self._session = session

    def run(self, args: NavigateArgs) -> ToolResult:
        try:
            if args.action == "new_tab":
                return ToolResult.done(self._session.call(new_tab, 40))
            if not args.url.startswith(("http://", "https://")):
                return ToolResult.failed("I only open http and https links.")
            return ToolResult.done(self._session.call(goto(args.url), 40))
        except ToolError as exc:
            return ToolResult.failed(str(exc))


class BrowserExtract(Tool[ExtractArgs]):
    """Read the visible text of the current page in ULTRON's browser."""

    name = "browser_extract"
    risk = Risk.SAFE
    timeout_s = 30.0
    Args = ExtractArgs

    def __init__(self, session: BrowserSession) -> None:
        self._session = session

    def run(self, args: ExtractArgs) -> ToolResult:
        try:
            return ToolResult.done(self._session.call(extract, 20))
        except ToolError as exc:
            return ToolResult.failed(str(exc))

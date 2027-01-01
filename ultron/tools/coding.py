"""Allowlisted coding help: explain, review, draft, write, or run pytest."""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field

from ultron.coding.workspace import read_text, resolve_read, resolve_tests, resolve_write
from ultron.errors import ProviderError, ToolError
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

CompleteFn = Callable[[str, str], str]
ReportFn = Callable[[str, str], None]
RunFn = Callable[[list[str], Path, float], str]

_FENCE = re.compile(r"```(?:[a-zA-Z0-9_+-]+)?\n(.*?)```", re.DOTALL)

EXPLAIN_SYS = (
    "You explain source code clearly for a voice assistant. "
    "Do not invent files or APIs that are not in the snippet."
)
REVIEW_SYS = (
    "You review source code. Name real issues only. "
    "Do not claim you ran the program unless test output is provided."
)
DRAFT_SYS = (
    "You write a short, complete code draft. Prefer one fenced block. "
    "No credentials, no destructive system commands."
)
WRITE_SYS = (
    "You write the full file contents only, inside one fenced code block. "
    "No credentials. No explanation outside the fence if you can avoid it."
)


class CodeAssistArgs(ToolArgs):
    action: Literal["explain", "review", "draft", "write", "test"] = "explain"
    path: str = ""
    query: str = Field(default="", max_length=500)
    language: str = Field(default="python", max_length=20)


class CodeAssist(Tool[CodeAssistArgs]):
    """Explain, review, draft, write, or pytest inside the coding workspace."""

    name = "code_assist"
    risk = Risk.SAFE
    timeout_s = 180.0
    Args = CodeAssistArgs

    def __init__(
        self,
        *,
        workspace: Path,
        roots: Sequence[Path],
        complete: CompleteFn | None = None,
        run: RunFn | None = None,
        on_report: ReportFn | None = None,
        max_bytes: int = 80_000,
        test_timeout_s: float = 60.0,
    ) -> None:
        self._workspace = workspace
        self._roots = tuple(Path(item) for item in roots)
        self._complete = complete
        self._run = run or _run_pytest
        self._on_report = on_report
        self._max_bytes = max_bytes
        self._test_timeout_s = test_timeout_s

    def risk_for(self, args: CodeAssistArgs) -> Risk:
        if args.action in {"write", "test"}:
            return Risk.CONSEQUENTIAL
        return Risk.SAFE

    def summary(self, args: CodeAssistArgs) -> str:
        if args.action == "write":
            return f"Write {args.path or 'a new file'} in the coding workspace?"
        if args.action == "test":
            return f"Run pytest on {args.path or 'the tests folder'}?"
        return super().summary(args)

    def run(self, args: CodeAssistArgs) -> ToolResult:
        try:
            if args.action == "test":
                return self._test(args)
            if args.action == "draft":
                return self._generate(args, write=False)
            if args.action == "write":
                return self._generate(args, write=True)
            return self._read_with_model(args)
        except ToolError as exc:
            return ToolResult.failed(str(exc))

    def _read_with_model(self, args: CodeAssistArgs) -> ToolResult:
        if not args.path.strip():
            return ToolResult.failed("Say the file path after explain or review.")
        path = resolve_read(args.path, self._roots, max_bytes=self._max_bytes)
        source = read_text(path, self._max_bytes)
        prompt = f"File: {path.name}\nTask: {args.query or args.action}\n\n```\n{source}\n```"
        system = EXPLAIN_SYS if args.action == "explain" else REVIEW_SYS
        text = self._model(system, prompt)
        self._publish(f"{args.action.title()} {path.name}", text)
        return ToolResult.done(_spoken(text, f"I {args.action}ed {path.name}"))

    def _generate(self, args: CodeAssistArgs, *, write: bool) -> ToolResult:
        request = args.query.strip() or args.path.strip()
        if not request:
            return ToolResult.failed("Say what the code should do.")
        name = args.path.strip() or "draft.py"
        prompt = (
            f"Language: {args.language}\nFile name: {name}\nRequest: {request}\n"
            "Return one complete file."
        )
        system = WRITE_SYS if write else DRAFT_SYS
        text = self._model(system, prompt)
        code = _extract_code(text)
        if write:
            target = resolve_write(name, self._workspace)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code if code.endswith("\n") else code + "\n", encoding="utf-8")
            body = f"Wrote {target}\n\n```\n{code}\n```"
            self._publish(target.name, body)
            return ToolResult.done(f"I wrote {target.name} in the coding workspace.")
        self._publish(f"Draft {name}", text)
        return ToolResult.done(_spoken(text, "I drafted the code. The full draft is on the panel"))

    def _test(self, args: CodeAssistArgs) -> ToolResult:
        target = resolve_tests(args.path, self._roots, self._workspace)
        cwd = self._roots[0] if self._roots else self._workspace
        output = self._run(
            [sys.executable, "-m", "pytest", str(target), "-q", "--tb=short"],
            cwd,
            self._test_timeout_s,
        )
        self._publish(f"pytest {target.name}", output)
        line = output.strip().splitlines()[-1] if output.strip() else "No pytest output."
        return ToolResult.done(f"Pytest finished. {line}")

    def _model(self, system: str, user: str) -> str:
        if self._complete is None:
            raise ToolError("The language model is not loaded, so I cannot help with code.")
        try:
            text = self._complete(system, user).strip()
        except (ProviderError, ToolError) as exc:
            raise ToolError(str(exc)) from exc
        if not text:
            raise ToolError("The model gave me nothing to use.")
        return text

    def _publish(self, title: str, body: str) -> None:
        if self._on_report is not None:
            self._on_report(title, body)


def _extract_code(text: str) -> str:
    match = _FENCE.search(text)
    if match:
        return match.group(1).strip()
    return text.strip()


def _spoken(full: str, lead: str) -> str:
    brief = " ".join(full.split())
    if len(brief) > 280:
        brief = brief[:277].rstrip() + "…"
    return f"{lead}. {brief} The full notes are on the panel."


def _run_pytest(command: list[str], cwd: Path, timeout: float) -> str:
    try:
        completed = subprocess.run(  # noqa: S603 - argv list, never shell
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolError("Pytest took too long, so I stopped it.") from exc
    except OSError as exc:
        raise ToolError(f"I could not start pytest ({type(exc).__name__}).") from exc
    blob = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()
    if not blob:
        blob = f"pytest exited {completed.returncode}."
    return blob[:4000]

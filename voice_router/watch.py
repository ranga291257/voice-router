"""Watch voxtype transcript file and route each new line."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .actions import dictate, notify, run_match
from .matcher import (
    Command,
    MatchResult,
    find_command_by_id,
    match_command,
    normalize,
    should_auto_run,
)

log = logging.getLogger(__name__)


def _pending_path() -> Path:
    return Path.home() / ".local/state/voice-router/pending-command.json"


def _label(result: MatchResult) -> str:
    return result.command.notify or result.phrase or result.command.action


def _handle_pending(text: str, commands: list[Command]) -> int | None:
    path = _pending_path()
    if not path.exists():
        return None

    answer = normalize(text)
    yes = {"yes", "yeah", "yep", "correct", "confirm", "run it", "do it", "okay", "ok"}
    no = {"no", "nope", "cancel", "stop", "never mind", "nevermind"}

    if answer in no:
        path.unlink(missing_ok=True)
        notify("Cancelled", voice=True)
        return 0

    try:
        pending = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pending = {}
    cmd_id = pending.get("id", "")
    label = pending.get("label", cmd_id or "the pending command")
    resolved_args = tuple(pending.get("resolved_args") or ())

    if answer not in yes:
        path.unlink(missing_ok=True)
        notify(f"Cancelled pending command: {label}")
        return None

    path.unlink(missing_ok=True)

    cmd = find_command_by_id(commands, cmd_id) if cmd_id else None
    if cmd is None:
        notify("Pending command was not found", voice=True)
        return 0
    return run_match(
        MatchResult(
            command=cmd,
            phrase=pending.get("phrase", ""),
            kind="confirmed",
            score=1.0,
            resolved_args=resolved_args,
        )
    )


def _ask_confirmation(result: MatchResult) -> int:
    path = _pending_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    label = _label(result)
    path.write_text(
        json.dumps(
            {
                "id": result.command.id,
                "phrase": result.phrase,
                "label": label,
                "resolved_args": list(result.resolved_args),
            }
        ),
        encoding="utf-8",
    )
    notify(f"Did you mean: {label}? Say yes to run it, or no to cancel", voice=True)
    return 0


def route_text(text: str, commands: list[Command], *, command_only: bool = False) -> int:
    text = text.strip()
    if not text:
        notify("Heard nothing — try again, speak a bit louder/closer")
        return 0

    notify(f"Heard: {text}")

    pending = _handle_pending(text, commands)
    if pending is not None:
        return pending

    matched = match_command(text, commands)
    if matched is None:
        if command_only:
            notify(
                "No command matched. Try open terminal, open browser, close window, workspace three, or lock screen",
                voice=True,
            )
            log.info("command-only unmatched: %r", text)
            return 0
        notify(f"Typing: {text}")
        return dictate(text)

    if matched.command.action == "type_prefix" and not matched.remainder:
        notify("Say type, then the words to type", voice=True)
        return 0

    if command_only and matched.command.action == "type_prefix":
        notify("F8 is command-only — not typing", voice=True)
        return 0

    label = matched.command.notify or matched.command.action
    if command_only and not should_auto_run(matched):
        log.info(
            "confirm %s kind=%s score=%.2f (%s)",
            matched.command.id or matched.command.action,
            matched.kind,
            matched.score,
            label,
        )
        return _ask_confirmation(matched)

    log.info(
        "matched %s kind=%s score=%.2f (%s)",
        matched.command.id or matched.command.action,
        matched.kind,
        matched.score,
        label,
    )
    return run_match(matched)


def process_line(line: str, commands: list[Command], *, command_only: bool = False) -> int:
    return route_text(line, commands, command_only=command_only)


def watch_file(path: Path, commands: list[Command], *, poll_s: float = 0.25) -> None:
    """Tail-follow path; process each newly appended non-empty line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch()
        log.info("created transcript file %s", path)

    offset = path.stat().st_size
    log.info("watching %s from offset %s", path, offset)

    while True:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            time.sleep(poll_s)
            continue

        if size < offset:
            offset = 0

        if size > offset:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                fh.seek(offset)
                chunk = fh.read()
                offset = fh.tell()
            command_marker = path.parent / "command-mode"
            for line in chunk.splitlines():
                line = line.strip()
                if line:
                    command_only = command_marker.exists()
                    try:
                        process_line(line, commands, command_only=command_only)
                    except Exception:
                        log.exception("failed routing line: %r", line)
                    finally:
                        if command_only:
                            command_marker.unlink(missing_ok=True)

        time.sleep(poll_s)

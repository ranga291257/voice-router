"""Matcher regression tests — adversarial cases from real transcripts + review."""

from __future__ import annotations

from pathlib import Path

import pytest

from voice_router.matcher import load_commands, match_command, should_auto_run

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = load_commands(ROOT / "commands.yaml")


def _id(text: str) -> str | None:
    m = match_command(text, COMMANDS)
    return None if m is None else m.command.id


def _match(text: str):
    return match_command(text, COMMANDS)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Open terminal.", "open_terminal"),
        ("New terminal, please.", "open_terminal"),
        ("Can you open a new terminal, please?", "open_terminal"),
        ("I want you to open a new browser.", "open_browser"),
        ("Close the browsers.", "close_window"),
        ("Close all the windows, please.", "close_window"),
        ("Lock screen base.", "lock_screen"),
        ("Workspace two.", "workspace_n"),
        ("Move to window space three.", "workspace_n"),
        ("Can you move to space four?", "workspace_n"),
        ("Can you open a new workspace?", "new_workspace"),
        ("Open file manager.", "open_files"),
        ("night light", "night_light"),
        ("bring up terminal", "open_terminal"),
        ("scroll up", "scroll_up"),
        ("never mind", "stop"),
    ],
)
def test_happy_paths(text: str, expected: str) -> None:
    m = _match(text)
    assert m is not None, text
    assert m.command.id == expected
    assert should_auto_run(m)


@pytest.mark.parametrize(
    "text",
    [
        "don't open terminal",
        "do not lock screen",
        "unlock screen",
        "dont open browser",
        "never open terminal",
    ],
)
def test_negation_refused(text: str) -> None:
    assert _match(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "close window and open terminal",
        "open terminal and browser",
        "Can you open a new window?",
        "Close workspace one.",
        "open web page about terminals",
        "I need to copy this to the browser",
        "web",
        "terminal",
        "gpt",
        "program",
        "status",
        "can you open the power",
    ],
)
def test_ambiguous_or_weak_is_miss(text: str) -> None:
    assert _match(text) is None


def test_workspace_resolves_number() -> None:
    m = _match("workspace three")
    assert m is not None
    assert m.command.id == "workspace_n"
    assert m.resolved_args == ("workspace", "3")


def test_copy_short_phrase() -> None:
    m = _match("copy that")
    assert m is not None
    assert m.command.id == "copy"


def test_open_shell_is_terminal() -> None:
    m = _match("open shell")
    assert m is not None
    assert m.command.id == "open_terminal"
    assert should_auto_run(m)

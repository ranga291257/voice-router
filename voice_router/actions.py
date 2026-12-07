"""Execute allowlisted voice actions (no free-form shell eval)."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

from .matcher import MatchResult

log = logging.getLogger(__name__)


def _run(argv: Sequence[str], *, timeout: float = 30.0, wait: bool = True) -> int:
    log.info("exec: %s", " ".join(argv))
    try:
        if not wait:
            subprocess.Popen(
                list(argv),
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return 0
        completed = subprocess.run(
            list(argv),
            check=False,
            timeout=timeout,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        log.error("command not found: %s", argv[0])
        return 127
    except subprocess.TimeoutExpired:
        log.error("timed out: %s", " ".join(argv))
        return 124
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "").strip()
        log.error("failed (%s): %s", completed.returncode, err)
    return completed.returncode


def speak(message: str) -> None:
    if not message:
        return
    text = " ".join(message.split())[:180]
    piper = shutil.which("voice-say-piper") or str(Path.home() / ".local/bin/voice-say-piper")
    if Path(piper).is_file():
        _run([piper, text], timeout=10.0, wait=False)
        return
    if shutil.which("espeak-ng"):
        _run(["espeak-ng", "-s", "165", "--", text], timeout=10.0, wait=False)


def notify(message: str, *, urgency: str = "low", voice: bool = False) -> None:
    if not message:
        return
    if voice:
        speak(message)
    if shutil.which("notify-send"):
        _run(
            ["notify-send", "-u", urgency, "-a", "voice-router", "Voice", message],
            timeout=5.0,
        )


def wtype_text(text: str) -> int:
    if not text:
        return 0
    return _run(["wtype", "--", text], timeout=10.0)


def wtype_keys(keys: Sequence[str]) -> int:
    # wtype chords: ctrl+c → -M ctrl -k c -m ctrl
    argv = ["wtype"]
    for key in keys:
        parts = key.lower().split("+")
        mods = parts[:-1]
        final = parts[-1]
        for mod in mods:
            argv.extend(["-M", mod])
        argv.extend(["-k", final])
        for mod in reversed(mods):
            argv.extend(["-m", mod])
    return _run(argv, timeout=5.0)


def hypr_dispatch(args: Sequence[str]) -> int:
    # Omarchy uses Hyprland's Lua dispatcher API. Old hyprctl forms like
    # `hyprctl dispatch killactive` fail on this system, so translate the
    # small allowlisted legacy actions used by commands.yaml.
    if not args:
        return 1

    action = args[0]
    if action == "killactive":
        return _run(["hyprctl", "dispatch", "hl.dsp.window.close()"], timeout=5.0)
    if action == "fullscreen":
        return _run(["hyprctl", "dispatch", "hl.dsp.window.fullscreen({ mode = 'fullscreen' })"], timeout=5.0)
    if action == "workspace" and len(args) >= 2:
        workspace = args[1]
        if not re.fullmatch(r"(empty|[1-9])", workspace):
            log.error("refusing non-allowlisted workspace: %r", workspace)
            return 1
        return _run(["hyprctl", "dispatch", f"hl.dsp.focus({{ workspace = '{workspace}' }})"], timeout=5.0)
    if action == "movewindow" and len(args) >= 2:
        direction = args[1]
        if direction not in {"l", "r", "u", "d"}:
            log.error("refusing non-allowlisted direction: %r", direction)
            return 1
        return _run(["hyprctl", "dispatch", f"hl.dsp.window.swap({{ direction = '{direction}' }})"], timeout=5.0)

    log.error("unsupported hypr action: %s", " ".join(args))
    return 1


def voice_status() -> int:
    voxtype = "unknown"
    router = "unknown"
    try:
        voxtype = subprocess.run(
            ["systemctl", "--user", "is-active", "voxtype.service"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5.0,
        ).stdout.strip() or "unknown"
        router = subprocess.run(
            ["systemctl", "--user", "is-active", "voice-router.service"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5.0,
        ).stdout.strip() or "unknown"
    except Exception:
        log.exception("status check failed")

    if voxtype == "active" and router == "active":
        msg = "Voice command system is working. Voxtype and voice router are active."
    else:
        msg = f"Voice command problem. Voxtype is {voxtype}. Voice router is {router}."
    notify(msg, voice=True)
    return 0


def ydotool(args: Sequence[str]) -> int:
    return _run(["ydotool", *args], timeout=5.0)


def exec_argv(args: Sequence[str], *, wait: bool = False) -> int:
    if not args:
        log.error("empty exec")
        return 1
    # Default: fire-and-forget for app launches. wait=True for toggles/locks.
    return _run(args, wait=wait)


def run_match(result: MatchResult) -> int:
    cmd = result.command
    args = result.resolved_args or cmd.args
    if cmd.notify:
        message = cmd.notify
        if cmd.number_slot and args and len(args) >= 2:
            message = f"{cmd.notify}: {args[1]}"
        notify(message, voice=True)

    if cmd.action == "hypr":
        return hypr_dispatch(args)
    if cmd.action == "exec":
        return exec_argv(args, wait=cmd.wait)
    if cmd.action == "ydotool":
        return ydotool(args)
    if cmd.action == "wtype":
        if cmd.keys:
            return wtype_keys(cmd.keys)
        return wtype_text(" ".join(args))
    if cmd.action == "type_prefix":
        return wtype_text(result.remainder)
    if cmd.action == "status":
        return voice_status()
    if cmd.action == "notify":
        return 0

    log.error("unknown action: %s", cmd.action)
    return 1


def dictate(text: str) -> int:
    """2A fallback: type unmatched speech into the focused window."""
    log.info("dictation: %r", text)
    return wtype_text(text)

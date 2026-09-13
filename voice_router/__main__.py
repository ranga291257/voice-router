"""CLI for the Omarchy voice command router."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from .matcher import load_commands
from .watch import route_text, watch_file

DEFAULT_STATE = Path(
    os.environ.get(
        "VOICE_ROUTER_STATE",
        str(Path.home() / ".local/state/voice-router"),
    )
)
DEFAULT_TRANSCRIPT = Path(
    os.environ.get(
        "VOICE_ROUTER_TRANSCRIPT",
        str(DEFAULT_STATE / "transcripts.log"),
    )
)
DEFAULT_COMMANDS = Path(
    os.environ.get(
        "VOICE_ROUTER_COMMANDS",
        str(Path(__file__).resolve().parent.parent / "commands.yaml"),
    )
)


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="voice-router",
        description="Route voxtype transcripts to Hyprland/shell/wtype actions.",
    )
    parser.add_argument(
        "-c",
        "--commands",
        type=Path,
        default=DEFAULT_COMMANDS,
        help="path to commands.yaml",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="debug logging",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_watch = sub.add_parser("watch", help="tail transcript file and route lines")
    p_watch.add_argument(
        "-f",
        "--file",
        type=Path,
        default=DEFAULT_TRANSCRIPT,
        help="voxtype transcript append file",
    )

    p_once = sub.add_parser("once", help="route one transcript (arg or stdin)")
    p_once.add_argument("text", nargs="?", help="transcript text")
    p_once.add_argument(
        "--command-only",
        action="store_true",
        help="F8 mode: do not fall back to dictation",
    )

    sub.add_parser("list", help="list allowlisted intents")
    sub.add_parser("status", help="check voxtype + voice-router services")

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)

    if args.cmd == "status":
        from .actions import voice_status

        return voice_status()

    if not args.commands.is_file():
        logging.error("commands file not found: %s", args.commands)
        return 1
    commands = load_commands(args.commands)

    if args.cmd == "list":
        for cmd in commands:
            label = cmd.id or (cmd.phrases[0] if cmd.phrases else cmd.action)
            verbs = ", ".join(cmd.verbs) or "-"
            objects = ", ".join(cmd.objects) or "-"
            slot = " number" if cmd.number_slot else ""
            print(f"{label:18} verbs=[{verbs}] objects=[{objects}]{slot} → {cmd.action}")
        return 0

    if args.cmd == "once":
        text = args.text if args.text is not None else sys.stdin.read()
        return route_text(text, commands, command_only=args.command_only)

    if args.cmd == "watch":
        watch_file(args.file, commands)
        return 0

    parser.error(f"unknown command {args.cmd}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

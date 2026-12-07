#!/usr/bin/env python3
"""Offline seed: import Omarchy command catalog into a reference YAML.

Never run on the F8 hot path. Review output and manually promote rows to
catalog/actions.yaml + lexicon.yaml with voice-safe wording.

Usage:
  python3 scripts/seed_catalog.py
  python3 scripts/seed_catalog.py --out catalog/omarchy_reference.yaml
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "catalog" / "omarchy_reference.yaml",
        help="write reference actions here (voice: false)",
    )
    args = parser.parse_args()

    try:
        raw = subprocess.check_output(
            ["omarchy", "commands", "--json"],
            text=True,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        print(f"failed to run omarchy commands --json: {exc}", file=sys.stderr)
        return 1

    data = json.loads(raw)
    commands = data.get("commands") or []
    rows = []
    for item in commands:
        if item.get("hidden"):
            continue
        route = item.get("route") or ""
        if not route:
            continue
        summary = (item.get("summary") or "").strip()
        words = sorted(
            {
                w.lower()
                for w in summary.replace("/", " ").replace("-", " ").split()
                if len(w) > 2 and w.isalpha()
            }
        )
        rows.append(
            {
                "id": route.replace(" ", "_"),
                "voice": False,
                "source": route,
                "kind": "exec",
                "args": route.split(),
                "summary": summary,
                "suggested_nouns": words[:12],
            }
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        yaml.safe_dump(
            {
                "note": "Reference only. Not loaded by the matcher. Promote curated rows into actions.yaml/lexicon.yaml.",
                "actions": rows,
            },
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    print(f"wrote {len(rows)} reference actions to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

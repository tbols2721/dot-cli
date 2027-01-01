#!/usr/bin/env python3
"""Inspect the registered desktop handler or construct a documented draft-only deep link."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from urllib.parse import urlencode, quote

MAX_PROMPT = 4096
MAX_URI = 8192


def launch_capabilities() -> dict:
    handler = None
    if platform.system() == "Linux" and shutil.which("xdg-mime"):
        try:
            raw = subprocess.run(
                ["xdg-mime", "query", "default", "x-scheme-handler/codex"],
                capture_output=True, text=True, check=True, timeout=3,
            ).stdout.strip()
            if re.fullmatch(r"[A-Za-z0-9_.+-]{1,120}\.desktop", raw):
                handler = raw
        except (OSError, subprocess.SubprocessError):
            pass
    return {
        "platform": platform.system(),
        "codex_scheme_handler": handler,
        "documented_draft_link": "codex://new?prompt=<encoded-text>",
        "actual_dot_send_receive": "not established",
        "application_opened": False,
    }


def make_draft(prompt: str, workspace: str | None = None) -> str:
    if not prompt.strip() or len(prompt.encode("utf-8")) > MAX_PROMPT:
        raise ValueError("draft empty or too long")
    if any(ord(c) < 32 and c not in "\n\t" for c in prompt) or "\x7f" in prompt:
        raise ValueError("control character in draft")
    query = {"prompt": prompt}
    if workspace is not None:
        path = Path(workspace)
        if not path.is_absolute() or not path.is_dir() or any(ord(c) < 32 for c in str(path)):
            raise ValueError("workspace must be an existing absolute directory")
        query["path"] = str(path)
    uri = "codex://new?" + urlencode(query, quote_via=quote, safe="")
    if len(uri) > MAX_URI:
        raise ValueError("encoded URI exceeds limit")
    return uri


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe", help="inspect registered handler without launching")
    draft = sub.add_parser("draft", help="generate a draft URI from stdin; never launches or sends")
    draft.add_argument("--workspace")
    draft.add_argument("--non-sensitive", action="store_true",
                       help="confirm that the draft contains no private data or secrets")
    args = parser.parse_args()
    if args.command == "probe":
        print(json.dumps(launch_capabilities(), indent=2))
        return 0
    if not args.non_sensitive:
        parser.error("explicit --non-sensitive confirmation required; URLs can appear in OS logs")
    try:
        prompt = sys.stdin.buffer.read(MAX_PROMPT + 1).decode("utf-8", "strict")
        print(make_draft(prompt, args.workspace))
    except (ValueError, OSError):
        parser.exit(1, "Draft rejected. No application launched and no message sent.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Inventory the documented Codex app-server schema; never connect to a live session."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

SCHEMAS = ("ClientRequest", "ClientNotification", "ServerRequest", "ServerNotification")
METHOD = re.compile(r"[A-Za-z][A-Za-z0-9_/.-]{0,159}\Z")
MAX_SCHEMA = 32 * 1024 * 1024
MAX_METHODS = 4096


def inventory(directory: Path) -> dict:
    """Read only the four documented schema files, not referenced external files."""
    methods: dict[str, list[str]] = {}
    hashes: dict[str, str] = {}
    for name in SCHEMAS:
        path = directory / f"{name}.json"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SCHEMA:
            raise ValueError(f"missing, unsafe or oversized schema: {name}")
        with path.open("rb") as f:
            raw = f.read(MAX_SCHEMA + 1)
        if len(raw) > MAX_SCHEMA:
            raise ValueError(f"oversized schema: {name}")
        doc = json.loads(raw)
        variants = doc.get("oneOf")
        if not isinstance(variants, list) or not 0 < len(variants) <= MAX_METHODS:
            raise ValueError(f"unsupported schema structure: {name}")
        items = []
        for variant in variants:
            values = variant["properties"]["method"]["enum"]
            if not isinstance(values, list) or len(values) != 1:
                raise ValueError(f"unsupported method declaration: {name}")
            method = values[0]
            if not isinstance(method, str) or not METHOD.fullmatch(method):
                raise ValueError(f"invalid method identifier: {name}")
            items.append(method)
        if len(set(items)) != len(items):
            raise ValueError(f"duplicate method identifier: {name}")
        methods[name] = sorted(items)
        hashes[name] = hashlib.sha256(raw).hexdigest()
    names = {method for group in methods.values() for method in group}
    return {
        "source": "documented Codex app-server schema",
        "schema_sha256": hashes,
        "counts": {name: len(values) for name, values in methods.items()},
        "methods": methods,
        "known_codex_capabilities": {
            "new_thread": "thread/start" in names,
            "start_turn": "turn/start" in names,
            "interrupt_turn": "turn/interrupt" in names,
            "command_approval": "item/commandExecution/requestApproval" in names,
        },
        "dot_name_matches": sorted(name for name in names if re.search(r"(^|[/_-])dots?($|[/_-])", name, re.I)),
        "personal_dot_messaging": "not established by this schema inventory",
        "live_session_connected": False,
    }


def generated_inventory(codex: str) -> dict:
    # Deliberately exclude API keys, OAuth tokens, proxy credentials and the user's config.
    with tempfile.TemporaryDirectory(prefix="dot-cli-protocol-") as tmp:
        root = Path(tmp)
        for sub in ("home", "config", "schema"):
            (root / sub).mkdir(mode=0o700)
        env = {"PATH": os.defpath, "HOME": str(root / "home"),
               "CODEX_HOME": str(root / "config"), "LANG": "C.UTF-8"}
        # Use absolute executable, supplied by the caller or resolved from PATH.
        if not Path(codex).is_absolute():
            raise ValueError("provide an absolute Codex CLI binary path")
        version = subprocess.run(
            [codex, "--version"], env=env, cwd=root, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15,
        ).stdout.decode("utf-8", "strict").strip()
        if not re.fullmatch(r"codex-cli [0-9A-Za-z.+-]{1,80}", version):
            raise ValueError("unexpected CLI version response")
        subprocess.run(
            [codex, "app-server", "generate-json-schema", "--out", str(root / "schema")],
            env=env, cwd=root, check=True, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=60,
        )
        result = inventory(root / "schema")
        result["codex_version"] = version
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--schema-dir", type=Path, help="inspect locally generated protocol schema")
    source.add_argument("--codex-bin", help="absolute path to trusted Codex CLI executable")
    args = parser.parse_args()
    try:
        result = inventory(args.schema_dir) if args.schema_dir else generated_inventory(args.codex_bin)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        parser.exit(1, "Protocol inventory failed; schema or CLI incompatible. No live session was requested.\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

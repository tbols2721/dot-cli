# Dot CLI

A terminal-first client for a personal AI assistant and a companion to Codex.

**Status: Phase 1 mock prototype.** This is an independent project, not an official OpenAI product. No working connection to a ChatGPT dot is implemented yet. It does not replace a Dot or clone its memory.

The goal is to reach the **same existing assistant** from the terminal through a supported contact method, while making local coding tasks available through the documented Codex interfaces.

## Intended experience

```text
dot-cli                         # interactive conversation and task inbox
dot-cli ask "What needs my attention today?"
dot-cli tasks                   # locally tracked requests and results
dot-cli follow <request-id>
dot-cli handoff --repo .        # prepare a bounded coding task; review first
dot-cli doctor                  # inspect configured adapters without revealing secrets
```

These commands are future design targets; the mock commands below are available now.

## Design

- [Architecture, delivery plan, and acceptance tests](docs/DESIGN.md)
- [Desktop integration feasibility](docs/DESKTOP.md)
- [Security model and disclosure guidance](SECURITY.md)

The configured contact and display name are user-specific. No particular dot name or account is built into the project. The executable is named `dot-cli` to avoid conflicting with other programs named `dot`.

Build the standalone client first. Add a Codex integration after proving that it reaches the intended assistant and preserves user control.

## Mock CLI (available; Linux, Python 3.11+)

No installation, network, account, email, or API key is required. From the checkout, use:

```sh
printf '%s' 'Synthetic request' | ./dot-cli --json draft
./dot-cli --json show REQUEST_ID
# Re-supply the exact reviewed bytes and explicitly confirm.
printf '%s' 'Synthetic request' | ./dot-cli --json send REQUEST_ID --confirm
./dot-cli --json tasks
./dot-cli --json status
# To decline an unsent draft:
./dot-cli deny REQUEST_ID
```

Every receipt is **mock only**, never a message to a real assistant. Creating a
draft displays an escaped preview. The prototype stores only request metadata,
a salted digest used to compare the re-supplied payload, and a durable mock
receipt; it does not store message bodies or identities. A digest is not
encryption and may expose guessable content to someone who gains local state
access. Do not draft sensitive text in this prototype. No body is recoverable
from `show`; re-supply the original bytes from your own safe source. Input is
limited to 64 KiB of UTF-8. A repeated mock send returns the same receipt;
denied drafts cannot be sent. There is no background process, telemetry or
real transport. `tasks` and `status` return the newest 100 records.

State is stored under `$XDG_STATE_HOME/dot-cli` (default
`~/.local/state/dot-cli`), outside Git checkouts. The private directory and
SQLite database require mode 0700 and 0600, respectively, and user ownership.
A custom state root must be absolute, user-owned, and not writable by others.
Every ancestor must be owned by root or the current user and must not be
writable by others (root-owned sticky directories such as /tmp are permitted).
Symlink ancestors and parent traversal are rejected.

The prototype uses Python's standard library and SQLite, rather than the
planned TypeScript SDK adapter, because repository probes already use Python
and SQLite is available without npm dependencies on Linux. The future Codex
adapter remains separate; this does not imply access to a real dot.

## Interoperability probes (available)

Python 3.11+; no third-party package installation required.

```sh
python3 tools/protocol_probe.py --codex-bin "$(command -v codex)"
python3 tools/desktop_probe.py probe
printf '%s' 'Review a synthetic change' | python3 tools/desktop_probe.py draft --non-sensitive
python3 -B -m unittest discover -s tests -v
```

The schema utility invokes only the documented schema generator in an isolated home and inventories method identifiers. It never starts a live app-server session or communicates with a dot. The desktop utility inspects a handler or returns a URI for a human-reviewed Codex draft only. It never opens a program or submits a message. Do not put sensitive information in URLs.

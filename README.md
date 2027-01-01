# Dot CLI

A terminal-first client for a personal AI assistant and a companion to Codex.

**Status: design phase.** This is an independent project, not an official OpenAI product. No working connection to a ChatGPT dot is implemented yet. It does not replace a Dot or clone its memory.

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

These commands are proposed interfaces, not available commands yet.

## Design

- [Architecture, delivery plan, and acceptance tests](docs/DESIGN.md)
- [Desktop integration feasibility](docs/DESKTOP.md)
- [Security model and disclosure guidance](SECURITY.md)

The configured contact and display name are user-specific. No particular dot name or account is built into the project. The executable is named `dot-cli` to avoid conflicting with other programs named `dot`.

Build the standalone client first. Add a Codex integration after proving that it reaches the intended assistant and preserves user control.

## Interoperability probes (available)

Python 3.11+; no third-party package installation required.

```sh
python3 tools/protocol_probe.py --codex-bin "$(command -v codex)"
python3 tools/desktop_probe.py probe
printf '%s' 'Review a synthetic change' | python3 tools/desktop_probe.py draft --non-sensitive
python3 -B -m unittest discover -s tests -v
```

The schema utility invokes only the documented schema generator in an isolated home and inventories method identifiers. It never starts a live app-server session or communicates with a dot. The desktop utility inspects a handler or returns a URI for a human-reviewed Codex draft only. It never opens a program or submits a message. Do not put sensitive information in URLs.

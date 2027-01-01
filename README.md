# Baldwin CLI

A terminal-first client for a personal AI assistant and a companion to Codex.

**Status: design phase.** This is an independent project, not an official OpenAI product. No working connection to a ChatGPT Dot is implemented yet. It does not replace a Dot or clone its memory.

The goal is to reach the **same existing assistant** from the terminal through a supported contact method, while making local coding tasks available through the documented Codex interfaces.

## Intended experience

```text
baldwin                         # interactive conversation and task inbox
baldwin ask "What needs my attention today?"
baldwin tasks                   # locally tracked requests and results
baldwin follow <request-id>
baldwin handoff --repo .        # prepare a bounded coding task; review first
baldwin doctor                  # inspect configured adapters without revealing secrets
```

These commands are proposed interfaces, not available commands yet.

## Design

- [Architecture, delivery plan, and acceptance tests](docs/DESIGN.md)
- [Security model and disclosure guidance](SECURITY.md)

Build the standalone client first. Add a Codex integration after proving that it reaches the intended assistant and preserves user control.

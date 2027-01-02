# Dot CLI development

## Scope
- This independent project supports a mock and local manual file handoff. Do not claim a direct Dot API, automatic wake, ChatGPT account/history or real email. An actual dot may read and reply only when the owner explicitly directs it through supported ChatGPT access.
- Use only documented official interfaces for any future integrations. A real transport or authentication flow requires a separately reviewed design and explicit owner authorization. Never scrape private endpoints, session tokens, browser databases or credentials.
- Preserve explicit draft review and send consent. Mock receipts are local records, never proof of remote delivery. Do not add auto-send, background execution, or a live-account test.
- Keep repository materials public-safe: synthetic fixtures only, no personal paths, identities, private messages, keys, real account configuration or logs.

## Implementation
- Python 3.11+ standard library and SQLite for the standalone CLI; keep the future Codex adapter separate. Avoid new dependencies unless justified and pinned.
- Bound and validate stdin, escape terminal control sequences, keep bodies out of mock persistent state and all diagnostics; local handoff stores reviewed request/reply content in explicit private files, and preserve durable request/receipt semantics.
- Keep state outside Git checkouts in user-owned private XDG directories. Reject symlink and untrusted writable ancestors. Do not weaken the permission, consent or transport gates.

## Verification
- Run `python3 -B -m unittest discover -s tests -v` for the offline CLI and probe suite.
- Cover restart/crash, concurrent duplicate delivery, denial, payload mismatch, input bounds and state path permission/ownership failures with synthetic fixtures. Add regression tests for every security fix.
- Run the checksum-pinned source secret scan in `.github/workflows/probes.yml` against the exact tracked snapshot. Keep CI permissions read-only and actions pinned.
- Update README, SECURITY.md and relevant design docs when behavior changes. Do not merge or publish releases until independent review and required checks pass.

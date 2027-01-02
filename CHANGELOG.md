# Changelog

## Unreleased

- Complete the bounded native C local-file mail lifecycle with explicit
  selected-reply inspection and confirmed import. Require exact prepared or
  bound thread, reverse addresses, strict plain/alternative MIME, raw digest,
  immutable replay and no additional recipients. Run full local contract
  and focused Python/C, Rust/C and sanitizer test gates on both native ISAs.
  No live transport, mailbox, provider authentication or package release.

- Add native C selected-Sent inspection and immutable confirmed binding.
  Enforce bounded plain RFC text, exact prepared body, actual Message-ID,
  raw source digest and replay/conflict rules. Selected reply parsing remains
  unsupported. Run actual Python/C, Rust/C and sanitized C fixtures.

- Add native C prepared-request review, consent, exact RFC export and
  validated local readback/follow. Selected Sent and reply intake remain
  unsupported in C; Python/Rust can create those explicit local records.
  Add normal and sanitized C preparation conformance on both architectures.

- Complete the bounded native Rust local mail-file lifecycle: reviewed draft,
  confirmed preparation, exact RFC export, compose, denial and local follow.
  Run the unchanged full cross-client local-mail contract and preparation
  regressions in both native jobs. No live mail transport or authentication.

- Add native Rust selected-reply inspection and confirmed import after explicit
  prepared request or provider-assigned Sent binding; retain exact Python
  canonical record interoperability, strict correlation and opaque HTML
  alternatives. No mailbox access, sending or authenticated provenance.

- Add native Rust selected-Sent inspection, binding and status interoperability
  with Python-prepared requests. No automatic mail access, sending, or provider
  authentication; draft/prepare/export/reply remain Python in this stage.

- Add a local manual file handoff POC: explicit reviewed request submission,
  one-request read, correlated reply, bounded follow and denial.
- Keep the offline mock distinct; report actual capabilities without opening
  local state. No automatic wake, network, credential access or account history.
- Add strict envelope, path, concurrency, duplicate and terminal-output
  tests. Clarify local body retention, recovery and official integration
  limits in the CLI and pipeline documentation.

## Existing baseline (54436ad)

- Metadata-only mock with review/confirmation and SQLite receipts.
- Read-only documented Codex protocol and desktop interoperability probes.
- Offline CI with pinned checkout and checksum-verified source secret scan.

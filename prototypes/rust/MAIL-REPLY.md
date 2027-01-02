# Native selected-reply stage

This records the earlier independently reviewed selected-reply milestone at
protected main `131f659`. Current preparation, capabilities and full local
contract are documented in [MAIL-PREPARE.md](MAIL-PREPARE.md). Historical
command limits below describe that earlier stage.

This is a bounded, locally executed native Rust implementation of the
selected-reply part of the Python mail protocol. It is not a mail transport,
mailbox client, provider identity verifier, universal RFC parser, installable
production release, or a direct Dot API. Build only in an isolated workspace
using the pinned crate dependencies. The [full Python protocol](../../docs/MAIL-ADAPTER.md)
remains normative; see [earlier Sent stage](MAIL-SENT.md) for exact draft,
preparation and local file validation inherited here.

## Supported actions and owner consent

| Native action | Effect |
|---|---|
| `mail capabilities` | `selected_sent_binding` and `selected_reply_import` true; `prepare_rfc5322`, delivery, authentication, mailbox access and automation false. |
| `mail --outbox ABS show ID` | Strict readback of canonical local state. |
| `inspect-sent ID` / `bind-sent ID --source-digest HEX --confirm` | Earlier explicit provider-assigned binding protocol. |
| `inspect-reply ID` | Inspect selected raw bytes from stdin, produce escaped preview and exact raw/body digest plus actual thread and reply ID; no writes. |
| `import-reply ID --source-digest HEX --confirm` | Independently revalidate state, selected message, raw digest and explicit confirmation; publish exact canonical local receipt once. |
| Mail init/draft/prepare/export/compose/deny/follow | Python only. |

An external mail client is never launched. There is no sending, mailbox
listing, polling, network, credential access, provider account discovery,
automatic wake, or live email test. The owner chooses exactly one file and
may reject it. Text is data, not instructions to execute. A local matching
From/To, thread or authentication-result header does not prove who authored
the text; the OS user can forge consistent envelopes and checksums.

```sh
# Run from explicit isolated source checkout; synthetic files only.
cargo test --locked --offline --manifest-path prototypes/rust/Cargo.toml
cargo build --release --locked --offline --manifest-path prototypes/rust/Cargo.toml
BIN="$(pwd)/prototypes/rust/target/release/dot-cli-rust"
"$BIN" --json mail capabilities
# OUTBOX / ID are from the existing Python reviewed/prepared workflow.
# As appropriate, explicitly inspect and bind the local selected Sent copy.
# SELECTED_REPLY is one deliberately selected synthetic RFC message.
"$BIN" --json mail --outbox "$OUTBOX" inspect-reply "$ID" < "$SELECTED_REPLY"
# Inspect request ID, actual thread/reply ID, text, raw digest, and decide.
# SOURCE_DIGEST is the exact inspected digest; do not guess or normalize.
"$BIN" --json mail --outbox "$OUTBOX" import-reply "$ID" \
  --source-digest "$SOURCE_DIGEST" --confirm < "$SELECTED_REPLY"
./dot-cli --json mail --outbox "$OUTBOX" show "$ID"
```

If using an explicit CARGO_TARGET_DIR, select its actual release binary.
No external delivery is inferred from any local result. Correlation
failure is not a reason to resend, rewrite the message or downgrade a
bound request. Use the existing [manual recovery](../../docs/MAIL-ADAPTER.md)
instructions for interruption or unsupported input.

## Data flow and constraints

```text
prepared draft (UUID, reviewed from/to/date/body and digest, exact RFC bytes)
 + optional confirmed selected Sent binding (actual Message-ID)
       │ explicit private directory, descriptor-relative read and lock
       ▼
bounded selected RFC reply bytes / strict wire, header and MIME checks
       │ exact reverse From/To, subject, In-Reply-To, distinct reply ID
       │ optional References exactly one matching ID
       │ compute raw and selected plain text SHA-256
       ├─ inspect → escaped read-only preview / local receipt fields
       └─ import → exact reviewed raw digest + explicit confirm
                   → exclusive immutable canonical mail-reply.json
                   → validated readback on either client
```

- Existing selected-Sent validation retained (refactored MIME handling
  shares stricter token grammar). Bound reply uses the precise confirmed provider-assigned
  ID. The generated ID is allowed only for an explicitly prepared local
  request with no binding, preserving Python's legacy protocol; no automatic
  fallback, no attempt to infer thread from subject or References.
- Require exact reverse canonical mailboxes, exact Re: subject and one
  In-Reply-To. A reply ID must not equal request IDs or belong to the reserved
  local generated-ID namespace. Optional References must be a singleton
  exactly equal to expected thread; longer chains, contradictory or multiple
  References refuse. Extra Cc/Bcc/Resent and wrong Sender/Reply-To are refused;
  these are deliberately stricter guards than Python's reply parser.
- Same raw 262,144-byte limit; consistent CRLF/LF, at most 16,384 header bytes
  per parsed header block, 128 lines, 998 bytes per line, 64 fields. Strict
  ASCII header names/values, singleton controls, conservative ASCII mailbox
  grammar and encoded-word/comments/address-group refusal. Routing trace
  fields (including Authentication-Results) are opaque, never authoritative.
- Decode one text/plain message, or one multipart/alternative container
  with exactly two parts: one text/plain, one text/html (either order).
  Boundary 1–70 restricted ASCII characters, exact delimiters, quoted when
  required by RFC token syntax. No nested MIME, attachments, duplicate parts,
  non-whitespace preamble/epilogue or unusual part headers. HTML data is
  deliberately neither decoded, interpreted, rendered nor persisted; even if
  it differs from plain text, only selected plain is examined. Raw forbidden
  controls in ignored HTML refuse, but encoded HTML is opaque, not validated.
  No URL retrieval or executable content. Supported plain encoding: canonical
  base64, strict uppercase quoted-printable, ASCII 7bit, UTF-8 8bit; declared
  charset UTF-8/US-ASCII only. Strict UTF-8, 65,536-byte decoded nonempty
  body cap, no bare CR/ASCII forbidden/C1/bidirectional control characters.
  Preserve exact decoded plain text, including whitespace and encoded valid
  CRLF; normalization is limited to wire line endings, not reply content.
- No raw .eml is written. Canonical ASCII JSON record stores exact selected
  text, request_digest, source_digest, body_digest and reply message_id,
  plus request_message_id only for bound state. Existing prior records
  are validated against their canonical Python shape and correlation.
  Reinspect/import same selected file is idempotent; other selected bytes
  after existing reply refuse, even if preview semantics match. Python
  may preview a conflicting selected message, but it also refuses overwrite.
- Existing descriptor-safe private outbox (0700, single-link 0600 files,
  no symlink, trusted ancestor/UID, no Git state path), flock and exclusive
  fsync/link-no-replace publication remain unchanged. Canonical JSON and
  checksums detect inconsistent state; an owner/current UID or root capable
  of replacing consistent files is trusted, not independently authenticated.
  Data is plaintext. No new dependencies, unsafe code, provider library or
  OS installation; Rust lock SHA and reviewed toolchain/cache remain unchanged.

Relevant standards (restricted subset, not universal compliance):
[RFC 5322](https://www.rfc-editor.org/rfc/rfc5322),
[RFC 2045](https://www.rfc-editor.org/rfc/rfc2045),
[RFC 2046](https://www.rfc-editor.org/rfc/rfc2046).

## Verification and acceptance

```sh
python3 -B conformance/mail_selected_reply.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_sent_binding.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_protocol.py --reference ./dot-cli --candidate ./dot-cli
python3 -B -m unittest discover -s tests -v
```

The new eight real process groups verify exact Python/Rust selected-reply
exchange in both directions, provider-rewritten Sent and explicit legacy
thread, plain transfer encodings and whitespace, bounded alternatives,
no HTML rendering, unsupported/malformed control fields, strict refusals,
explicit digest/confirmation, 40 finite seeded correlation mutations,
8 otherwise-valid changed raw digest cases, conflicting replay, concurrent
publication, exact canonical receipts, file kinds and tampered state, and
maximum body limits. The reference full self-comparison remains not native
full-mail parity. Existing all-ten-pair local-native, C-family hardening,
assembly, sanitizer and offline gates must remain. The existing native x86-64
and AArch64 required jobs additionally run this eight-group suite on the
exclusive byte-identical native staged executable and require eight Rust
units (six prior plus two new). No workflow permissions, contexts, toolchain
or dependency updates. Actual hosted results must be verified for this exact
candidate; earlier Sent-stage successes only establish that earlier stage.
A live provider exchange, production package, full native mail capability,
and Rust sanitizer evidence remain separate gates.

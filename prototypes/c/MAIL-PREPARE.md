# Native C prepared-request stage

Historical preparation-only milestone at protected main `3e1da4d`; for
current capabilities see [MAIL-SENT.md](MAIL-SENT.md) and
[MAIL-REPLY.md](MAIL-REPLY.md).
The command limits below describe the earlier review and test scope.

This independent C17 implementation supports only the prepared-request
and validated local readback part of the [version-one local mail-file
protocol](../../docs/MAIL-ADAPTER.md). No selected RFC Sent/reply parser,
mailbox, network, provider credential, client invocation, actual send,
direct Dot API, automatic wake or authenticated identity. It is not a
production package, universal MIME parser or full local mail parity.
Python and Rust remain the full local reference/implementation; C
can read their already-validated canonical envelopes but cannot ingest
a raw selected message.

## Commands, state and limits

| Action after `dot-cli-c mail --outbox ABS` | Effect |
|---|---|
| `init` | Create or validate explicit trusted private outbox, outside Git. |
| `draft --from ADDRESS --to ADDRESS` | Review exact bounded stdin text and canonical sender/recipient; UUIDv4, independent salt, metadata-only durable draft. |
| `prepare ID --request-digest HEX --confirm` | Confirm identical reviewed text; publish exact canonical body and RFC digest once. |
| `compose ID` | Read local prepared text/metadata; valid before binding or imported reply. |
| `export ID --confirm` | Exact prepared RFC bytes, explicit confirmation, nonterminal stdout without JSON. |
| `deny ID` | Immutable denial before preparation; cannot recall later state. |
| `show ID` | Validate the explicit existing envelope set; local result, not authentication. |
| `follow ID --seconds 0..60` | Bounded local wait (default 30s), exit 2 while prepared/bound at timeout; no automatic import or other I/O. |
| `inspect-sent`, `bind-sent`, `inspect-reply`, `import-reply` | Unsupported and refused. |

`mail capabilities` reports `prepare_rfc5322` true; both
`selected_sent_binding` and `selected_reply_import` false.
All remote delivery/automation/authentication/client/credential capabilities
remain false. Global local-manual behavior and capability report are
unchanged. Check actual help and capability output before using a native
client. A matching local record does not prove who wrote a message,
whether it was delivered, or authorize any further action.

## Build and operator workflow (synthetic only)

No host installation. Use reviewed existing GCC, Jansson 2.14 and
OpenSSL headers/runtime or the authenticated distribution tools in the
existing disposable CI. See [exact dependency inventory](PRODUCTION.md)
and [build instructions](README.md). No new library, ABI, package lock,
runtime subprocess or foreign client. Use an isolated checkout and the
documented compiler warning-as-error and hardened link flags.

```sh
make -C prototypes/c
BIN="$(pwd)/prototypes/c/dot-cli-c"
"$BIN" mail --help
"$BIN" --json mail capabilities
umask 077
OUTBOX="$(mktemp -d)/outbox"
"$BIN" --json mail --outbox "$OUTBOX" init
printf '%s' 'Add eight and thirteen.' | "$BIN" --json mail --outbox "$OUTBOX" draft --from sender@example.invalid --to recipient@example.invalid
# Set ID and DIGEST from the exact displayed review.
printf '%s' 'Add eight and thirteen.' | "$BIN" --json mail --outbox "$OUTBOX" prepare "$ID" --request-digest "$DIGEST" --confirm
"$BIN" --json mail --outbox "$OUTBOX" compose "$ID"
(set -C; "$BIN" mail --outbox "$OUTBOX" export "$ID" --confirm > "$OUTBOX/synthetic-draft.eml")
"$BIN" --json mail --outbox "$OUTBOX" show "$ID"
```

Use the existing [manual selected-message protocol](../../docs/MAIL-ADAPTER.md)
only through Python or Rust for selected-file intake; no live transfer is
part of these tests. C show/follow can read a valid receipt explicitly
created by one of those clients. Don't resend because state remains
pending. An eventual external exchange requires a separate owner decision,
the existing official connected Dot email channel and a manually reviewed
message through the owner's own authenticated mail client.

## Design, ownership and checks

```text
C entry point (mail branch only)
   └── parse strict argv and explicit consent before reading bounded stdin
       └── directory descriptor, flock and exact canonical local records
           ├── draft: OS RNG / UTC / exact salted review metadata
           ├── prepare: revalidate digest + count + body + RFC render hash
           ├── deny: only prior to preparation
           ├── compose/export: validated state, no binding/reply
           └── show/follow: exact one-ID local readback, no intake
```

- `dot_mail_prepare.inc` is a separate mail implementation included once
  by `dot_local.c`. The existing statically scoped descriptor and canonical
  JSON primitives remain single-source and retain private C ownership; no
  public FFI ABI or call to another language. The Makefile explicitly
  tracks the included file and the existing sanitizer command compiles
  the same translation unit. Every normal local-manual path is unchanged.
- The state owns five Jansson references, released exactly once by
  `mail_state_free`. Borrowed field pointers live only while their
  owning records live. When status copies a value, Jansson increments
  the reference. Prepared-record candidates are separate owned objects;
  publication does not transfer ownership. Result owns either a JSON
  object or an allocated wire buffer; cleanup on every failure path.
  EVP contexts and all temporary render/canonical buffers are released.
  No stack allocation of unbounded request data, pointer escape, or
  unchecked allocation from an attacker-declared length.
- Request text is the existing 1–65,536-byte bounded UTF-8 input.
  Jansson validates the UTF-8 string, length-based native checks reject
  embedded NUL, forbidden C0/DEL/C1 and directional controls, bare CR or
  malformed scalar sequence. Exact ASCII canonical mailbox grammar,
  local part case preserved, lowercase domain, bounded dot atoms and
  domain labels, one recipient, distinct from sender. UUIDv4 and random
  salt come from existing getrandom primitive. UTC date uses checked
  CLOCK_REALTIME/gmtime_r, explicit English month/weekday and exact
  proleptic Gregorian date grammar, four-digit years 1–9999. Clock time
  is metadata, not authority.
- Salted SHA-256 covers exact canonical JSON with UUID, From, To, date
  and reviewed text. Durable draft stores metadata/count/digest only.
  Preparation must match every review field and exact body count and
  digest, explicit consent, no denial or different prepared record.
  Canonical JSON Jansson encoding remains byte-compatible with Python
  and Rust. Strict shapes, unknown/duplicate/noncanonical key rejection,
  lowercase hex and exact types. Trusted same UID/root can forge
  consistent records; hashes are not authentication.
- Wire rendering accepts only validated canonical state. Normalize LF or
  CRLF to CRLF using an allocated 2*65536-byte buffer (at most two output
  bytes per input byte), then existing OpenSSL EVP_EncodeBlock into
  4*ceil(length/3)+1 bytes (include terminating NUL). Exact constant-order
  bounded 1,024-byte header buffer, checked snprintf, 76-column wraps,
  checked total wire length and exact SHA-256. No pointer escapes or
  text interpolation into shell/command. RFC bytes and local reviewed text
  have separate digests. See [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322)
  and [RFC 2045](https://www.rfc-editor.org/rfc/rfc2045).
- Existing no-follow descriptor-relative private directory traversal,
  owner/mode/single-link checks, bounded canonical record read and
  stat-before/after, flock acquisition limit 2s, exclusive temporary
  file + fsync + link-no-replace + directory sync; exact replay read-only.
  C loads all five existing mail envelope kinds, checks strict shape,
  count/digests/wire reproduction and state dependencies. Bound thread
  ID is exact, never falls back. No validation of actual raw selected
  source provenance is possible from digests alone. Refuse corrupt or
  contradictory binding/reply, including invalid prepared ancestor,
  malformed or reused IDs, reply digest and thread mismatch. C does not
  parse or write either selected envelope in this stage.
- Compose/export refuse after any binding or imported reply (stricter
  than Python's legacy export after unbound reply). Export requires
  explicit confirmation, nonterminal stdout, no JSON. Validation refusal
  occurs before wire output. A sink failure may leave partial bytes;
  C ignores SIGPIPE only in the mail branch to report failed export.
  Never send unsuccessful output, discard only your owned partial file,
  review again instead of blind retry. Export does not modify outbox.
  Follow releases lock before a finite sleep, reads only this one ID;
  budget 0–60s plus one bounded lock interval and at most 100ms sleep/
  finite validation overhead. It does not discover or execute anything.
- Native C text/argument acceptance is intentionally stricter than the
  reference for some legal syntax/controls, duplicate flags, noncanonical
  timeout spelling and state edge cases. No broad parser parity.
  Use the exact documented safe commands; an unsupported action is a
  refusal, not a reason to bypass or downgrade.

## Actual executable acceptance

```sh
python3 -B conformance/mail_c_prepare.py --reference ./dot-cli --candidate "$BIN"
# RUST_BIN is the independently built and verified complete local-file Rust client.
python3 -B conformance/mail_c_prepare.py --reference "$RUST_BIN" --candidate "$BIN"
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/verify_native_elf.py "$BIN"
# SAN_BIN is the independently compiled C ASan/UBSan executable.
python3 -B conformance/mail_c_prepare.py --reference ./dot-cli --candidate "$SAN_BIN"
```

Eleven actual groups exercise exact native initialized outbox, current
UTC/UUID/salt, canonical mixed-client records and wire, body/input/address
bounds, 40 seeded altered review bodies, corruption/duplicate flags,
denial/replay/concurrency, actual PTY export refusal, partial closed
sink, held flock timeout and RLIMIT_FSIZE partial publication cleanup,
max CRLF wire expansion and 65,536 UTF-8 bytes, explicit reference-created
bound/legacy reply validation and actual pending/completed follow. The
reference alone performs selected RFC intake in these fixtures. No
delegation inside C. Existing local 8-group and hardening 9-group gates
remain unchanged (normal and ASan/UBSan). The existing dual-architecture
jobs add only three runs of the eleven-group C scope: Python/C, Rust/C
and Python/ASan+UBSan C. All old Rust local mail and native/assembly/sanitizer
checks remain. Exact required hosted runs must pass before protected
publication. Local build evidence is not real mail, package/signing,
full native mail conformance or security certification.

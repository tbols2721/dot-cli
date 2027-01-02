# Native Rust local request preparation

This completes the bounded **local mail-file command lifecycle**, not live
email transport or production packaging. The normative version-one local
receipts are in [MAIL-ADAPTER.md](../../docs/MAIL-ADAPTER.md); the exact Rust
implementation is native safe source, not a wrapper opening Python, a mail
client, network connection or provider API. The earlier [Sent](MAIL-SENT.md)
and [reply](MAIL-REPLY.md) stages preserve their documented strict parser
and correlation rules. Only the explicitly supplied local directory,
specific UUID and bounded stdin are accessed.

## Command and state table

| Action after `dot-cli-rust mail --outbox ABS` | Effect |
|---|---|
| `init` | Create or verify explicit owned 0700 outbox outside Git; no mailbox. |
| `draft --from ADDRESS --to ADDRESS` | Review text on stdin; display from/to, exact subject, UUID, preview and review digest; persist salted metadata only. |
| `prepare ID --request-digest HEX --confirm` | Require exact reviewed body on stdin and matching digest/byte count; persist prepared canonical text plus exact RFC-message digest. |
| `compose ID` | Return exact prepared local body and metadata for deliberate owner use. |
| `export ID --confirm` | Emit exact RFC bytes only to nonterminal stdout without `--json`; no automatic file creation or mail client. |
| `deny ID` | Deny only an unprepared review; identical replay is read-only. Cannot recall a prepared draft. |
| `inspect-sent ID` / `bind-sent ID --source-digest HEX --confirm` | Explicit selected single-file validation/binding, no delivery claim. |
| `inspect-reply ID` / `import-reply ID --source-digest HEX --confirm` | Explicit single-file preview and confirmed import; unauthenticated local receipt. |
| `show ID` | Read only exact local state. |
| `follow ID --seconds 0..60` | Wait on one explicit local state, default 30 seconds; exit 2 if still prepared/bound, otherwise normal local result. No remote polling or automatic import. |

`mail capabilities` reports `prepare_rfc5322`, `selected_sent_binding`
and `selected_reply_import` true. Delivery, authentication, client
invocation, mailbox access, direct API and automatic sending/wake remain
false. Global native capabilities still report no remote transport, no
mock. No new provider dependency.

## Operator workflow (synthetic local files only)

```sh
cargo test --locked --offline --manifest-path prototypes/rust/Cargo.toml
cargo build --release --locked --offline --manifest-path prototypes/rust/Cargo.toml
BIN="$(pwd)/prototypes/rust/target/release/dot-cli-rust"
umask 077
OUTBOX="$(mktemp -d)/outbox"
"$BIN" --json mail capabilities
"$BIN" --json mail --outbox "$OUTBOX" init
printf '%s' 'Add eight and thirteen.' | "$BIN" --json mail --outbox "$OUTBOX" draft --from sender@example.invalid --to recipient@example.invalid
# Set ID and DIGEST from the exact displayed review; review the entire text.
printf '%s' 'Add eight and thirteen.' | "$BIN" --json mail --outbox "$OUTBOX" prepare "$ID" --request-digest "$DIGEST" --confirm
"$BIN" --json mail --outbox "$OUTBOX" compose "$ID"
# Use an exclusive new local filename; this is the owner's shell action.
(set -C; "$BIN" mail --outbox "$OUTBOX" export "$ID" --confirm > "$OUTBOX/synthetic-draft.eml")
"$BIN" --json mail --outbox "$OUTBOX" show "$ID"
```

Select the actual binary under an explicit CARGO_TARGET_DIR if configured.
A prepared draft is not sent; absent local binding or reply is not proof
of non-delivery. Do not resend automatically. An eventual authorized
external exchange requires the owner to select their existing official
Dot email channel, verify addresses in their authenticated mail client,
review actual message and personally send. No real delivery has been
attempted in this implementation. For a subsequent selected Sent or reply
follow the existing [manual source selection](../../docs/MAIL-ADAPTER.md)
and [strict native intake](MAIL-REPLY.md) instructions.

## Validation, data and failure handling

```text
explicit owner outbox + exact two canonical ASCII mailboxes
                 │
bounded UTF-8 input → draft preview + random UUIDv4/salt
                 │ write only metadata, exact count and salted review digest
                 ▼
confirm + same UUID, digest and exact text (stdin)
                 │ validate current durable draft under exclusive directory lock
                 │ reproduce canonical salted JSON and exact RFC bytes/digest
                 ▼
immutable prepared record → compose / explicitly confirmed raw export
                 │                 (only before binding/reply)
                 └─ explicit selected file binding/import, or local status/follow
```

- Rust's existing OS randomness supplies UUIDv4 and independent 16-byte
  salt. Native date generation uses wall-clock UTC seconds, bounded Gregorian
  conversion for 1970–9999, and existing exact weekday/calendar validation;
  unavailable, pre-epoch or out-of-range clock refuses. Wall-clock metadata
  provides no trusted proof of chronology. Independent tests cover epoch,
  leap year, century exception and last supported second.
- Bound text to 1–65,536 exact UTF-8 bytes. Refuse bare CR, forbidden ASCII
  controls, C1 and directional overrides (native stricter subset), no
  truncation. Canonical ASCII JSON escaped output; exact canonical
  lowercase domain and case-preserved local part; one mailbox each, no
  extras. No body in durable draft; salted SHA-256 of canonical JSON binds
  UUID/from/to/date/text and exact byte count, not authentication.
- Preparation independently checks original full review digest and count,
  strict canonical record shape and consent. Only after successful exact
  review publish the prepared text; wire digest is SHA-256 of exact ordered
  RFC fields, CRLF separators and UTF-8 text/plain base64 with 76-column
  wraps. Body line endings for transport canonicalize LF/CRLF only; retain
  original reviewed text in the local record. No header text injection.
  Use same [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322) and
  [RFC 2045](https://www.rfc-editor.org/rfc/rfc2045) restricted wire contract.
- Exact identical prepare or deny replay returns state without replacing
  any record. Mismatch and corrupt state fail closed, including a prepared
  record's body, count, canonical digest or wire checksum. Draft creation
  is a distinct new local action (new UUID), not resend. Concurrent
  cooperating processes serialize in existing descriptor-anchored flock.
- Export requires confirmation, no `--json` and nonterminal stdout;
  validation refusal occurs before any wire output. Stdout is a stream, not
  an atomic publication: an I/O error (for example, a closed pipe or full
  destination) can occur after partial bytes have reached the sink. An
  unsuccessful export is invalid; never send or silently retry it. Discard
  only the incomplete output file you explicitly created, leave the local
  outbox unchanged, and review the error and exact request before deciding
  whether to export anew. Compose and export refuse after Sent binding
  or any imported reply. This is deliberately stricter than legacy Python
  export after unbound reply; no implication that exporting again is safe.
- Follow releases the directory lock before its bounded sleep and reads
  only that explicit request; another independently initiated local import
  can complete it. The monotonic wait budget is 0–60s with at most one
  existing bounded lock-acquisition interval (2s) and finite validation
  overhead beyond the deadline. No polling other records, auto-import,
  thread/daemon or network. Failed or denied state is not auto-repaired.
- Same trusted UID/root, no-follow, trusted ancestors, mode 0700/single-link
  0600, canonical JSON and bounded descriptor read, atomic fsync/link
  no-overwrite and corruption checks as prior stages. Data is plaintext,
  not protected against a malicious current UID/root. See
  [SECURITY.md](../../SECURITY.md). No new unsafe blocks or dependencies.
  [Integer divisibility](https://doc.rust-lang.org/stable/std/primitive.u64.html#method.is_multiple_of)
  and safe standard time APIs are compatible with the declared minimum
  Rust 1.88; minimum compiler itself remains untested.

Unsupported legal syntax and intentionally stricter state/CLI refusals
do not claim broad RFC, provider or parser parity. On refusal, stop and
review the selected bytes/metadata, do not bypass any gate or downgrade.
Real sender identity, user authorization for further actions and delivery
are **not** established by any record, header or hash.

## Exact test contract and production boundary

```sh
python3 -B conformance/mail_prepare.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_protocol.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_sent_binding.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_selected_reply.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate "$BIN"
```

The unchanged full local eight-group mail contract now exercises real
native commands in both roles. The separate preparation eight-group suite
checks actual native private initialization, metadata-only draft creation,
random IDs/salts, independent current UTC date and exact canonical records,
mixed-client prep/wire/compose, 65,536-byte exact limit, 40 seeded altered
bodies, address/header/control and file/metadata refusals, confirmation,
idempotence/concurrency, actual pseudo-terminal export refusal, and real
bounded local follow completed by an independently initiated synthetic
import. It asserts no wire output or durable change on validation refusal;
this is not an assertion of atomic stdout during sink I/O failure. Existing
eight-group Sent and reply fixtures remain independent required scopes;
only their capability declarations/now-supported actions change.

Native CI runs the full local contract and three scoped suites on the
existing staged byte-identical, single-link actual native executable, ten
Rust units (eight previous plus two new), and all earlier real local pair,
assembly, C/C++ hardening and sanitizer gates. Existing required contexts,
toolchain/lock, permissions and workflows remain unchanged. Actual hosted
PR/main evidence must be checked for the exact candidate. Python full
self-comparison remains a reference check, not native evidence. These are
synthetic process tests, not real mail, package signing, dependency audit,
Rust sanitizer or production release proof. No artifact publication.

# Native selected-Sent stage

This records the earlier independently reviewed Sent-only milestone at
protected main `8c39c2d`. For current capabilities, reply intake and its
separate acceptance gate, see [MAIL-REPLY.md](MAIL-REPLY.md). Historical
commands and receipts below describe that earlier stage, not current limits.

## Contract and boundaries

This is an incremental **source implementation**, not production package or
a verified live mail transport. It implements selected-Sent inspection and
binding in native safe Rust, using an explicitly selected RFC message on
stdin and a previously prepared private protocol-v1 outbox. It neither
executes Python nor launches a mail client, reads a mailbox, sends, obtains
credentials, observes Dot messages, or claims authenticated provider identity.
No network or background process is added. The same Dot's documented
connected email channel remains the supported external communication path;
the owner manually chooses any future live transfer.

| Action | Rust support | Effect |
|---|---|---|
| `mail capabilities` | Yes | Reports selected_sent_binding true, preparation/reply import false, all delivery/identity/automation flags false. |
| `mail --outbox ABS show ID` | Yes | Strictly validates existing mail envelopes and shows state. |
| `inspect-sent ID` | Yes | Parses one explicitly selected message from bounded stdin, compares against the prepared request and shows its raw/expected-body digests; does not publish. |
| `bind-sent ID --source-digest HEX --confirm` | Yes | Revalidates same raw selected bytes, writes once or accepts an identical replay; never replaces. |
| Mail draft, prepare, export, compose, deny, inspect/import reply, follow | No | Use the existing Python CLI. Unsupported native actions refuse. |

The Python reference remains the normative full local mail protocol:
[MAIL-ADAPTER.md](../../docs/MAIL-ADAPTER.md), with complete
[mail conformance](../../docs/MAIL-CONFORMANCE.md). The Rust subset uses the
same on-disk canonical records, IDs and digests. It intentionally refuses
unsupported potentially valid RFC syntax rather than broadening
interpretation or claiming universal client compatibility. No native
full-mail or real provider compatibility assertion.

## Operator workflow (synthetic only)

Build the actual executable using the already reviewed, locked dependencies
and an isolated Cargo cache (no new dependency or installer):

```sh
cargo test --offline --locked --manifest-path prototypes/rust/Cargo.toml
cargo build --release --offline --locked --manifest-path prototypes/rust/Cargo.toml
BIN="$(pwd)/prototypes/rust/target/release/dot-cli-rust"
"$BIN" --json mail capabilities
python3 -B conformance/mail_sent_binding.py --reference ./dot-cli --candidate "$BIN"
```

If CARGO_TARGET_DIR is set, use its actual release binary path. The full
synthetic preparation step is still the Python workflow in MAIL-ADAPTER.md:
initialize private local outbox, draft and explicitly prepare exact text
and addresses. Use only synthetic addresses and explicitly selected fixture
files during tests.

```sh
# OUTBOX and ID are the exact initialized private Python outbox/request.
# SELECTED_SENT is one deliberately selected local .eml.
"$BIN" --json mail --outbox "$OUTBOX" inspect-sent "$ID" < "$SELECTED_SENT"
# Review exact from, to, subject, generated/actual ID and body preview.
# SOURCE_DIGEST is the exact source_digest returned by inspection.
"$BIN" --json mail --outbox "$OUTBOX" bind-sent "$ID" \
  --source-digest "$SOURCE_DIGEST" --confirm < "$SELECTED_SENT"
"$BIN" --json mail --outbox "$OUTBOX" show "$ID"
```

Identical replay preserves bytes, inode and modification time. A differing
raw selected file, body, provider ID, or review digest is refused without
replacement. A Python reply imported after Rust binding must name the actual
bound thread ID; the obsolete generated-ID reply is refused. Rust readback
recognizes this exact already-validated receipt. A reply imported before
binding refuses a late binding. Arguably valid but unsupported mail syntax is
a refusal, not an error to work around by normalizing or inventing a new ID.
Do not send again merely because a binding or reply is missing. The owner
must manually review any actual external message; this implementation has
not sent or verified one.

## Data flow and exact validation

```text
Python reviewed draft + prepared JSON
       │ explicit outbox / request UUID (private mode 0700)
       ▼
Rust descriptor-anchored directory lock
       ├── strict canonical draft / preparation integrity
       ├── reproduce reviewed salted canonical digest & original RFC bytes
       ├── validate previous denied / binding / reply state
       ▼
Bounded selected RFC message bytes on stdin (one explicit file)
       ├── strict header / MIME / text / exact body comparison
       ├── independently computed raw SHA-256 & original body SHA-256
       ▼
inspect: read-only receipt / preview
bind: explicit matching digest + --confirm + once-only atomic publication
       ▼
Python selected-reply import against actual bound Message-ID
```

The parser is a restricted implementation of the subset described in
[RFC 5322](https://www.rfc-editor.org/rfc/rfc5322),
[RFC 2045](https://www.rfc-editor.org/rfc/rfc2045), and
[RFC 2046](https://www.rfc-editor.org/rfc/rfc2046), not a generic
Internet-message or MIME renderer.

- Raw message cap 262,144 bytes. Consistent CRLF or LF wire endings only;
  mixed endings and bare CR refused. Header cap 16,384 bytes, 998 bytes per
  physical line, at most 128 physical lines and 64 fields. ASCII field
  names and fields, explicit singleton controlled fields, exact unfolding.
  Unknown routing fields are opaque and ignored, never authority.
- Exactly one From and To, case-sensitive local part and lowercase domain
  matching reviewed canonical addresses; bounded dot-atom and DNS label.
  Supports bare ASCII address, or a conservative unquoted display phrase
  (alphanumeric, spaces, hyphen, underscore; no unquoted periods)
  and one angle addr-spec. Refuses groups, quoted local parts, comments,
  RFC encoded-word display names and other unsupported syntax instead of
  guessing. No Cc/Bcc, Resent fields, In-Reply-To/References, or attachments
  on a selected Sent copy. Sender/Reply-To, when present, must equal From.
- Exact request subject and one syntactically validated Message-ID.
  A different local-generated ID namespace token is refused. Date of
  prepared local state is validated in exact canonical UTC format, real
  calendar day and weekday, without new date dependency. The selected
  Sent Date/routing headers supply no trusted time or identity proof.
- Exactly one text/plain body, optional ASCII charset declaration
  restricted to UTF-8 or US-ASCII. No HTML/multipart/embedded content.
  Supports canonical base64, strict uppercase hex quoted-printable, 7bit
  ASCII and 8bit UTF-8. Checked four-byte groups use the safe [slice as_chunks API](https://doc.rust-lang.org/stable/std/primitive.slice.html#method.as_chunks)
  (stable in Rust 1.88) and reject any remainder. Base64 re-encoding rejects noncanonical pad bits
  and misplaced padding. Decoded body cap 65,536 bytes.
- Compare only normalized CRLF/LF and one final appended newline when
  the prepared text has none. Keep exact original reviewed body for
  its digest. No signature, HTML, prefix, whitespace or quoted-body
  guessing. Reject forbidden ASCII controls, bare CR, C1 and directional
  controls in this native selected-text subset. Some technically valid
  Python inputs containing these controls or richer RFC syntax therefore
  refuse in Rust; they are not reported as compatible. Canonical status
  and diagnostics are escaped ASCII on stdout/stderr, not raw mail content.
- Validate local integer schema and count, all fields, UUIDv4, salt,
  reviewed digest of sender/recipient/date/id/body, byte count and exact
  RFC export digest before permitting binding. Canonical JSON re-encoding
  rejects duplicate keys, unknown fields and alternate number forms.
  Bound receipt and subsequent reply checks validate exact correlation,
  digests, body and state. Candidate records are independently constructed
  in Rust, not a launcher or translated Python output.
- Same descriptor-relative storage as local manual handoff: trusted
  ancestors, outside Git, no symlink, 0700 owned directory, O_PATH inspect
  before reading regular file with single link and mode 0600, metadata
  checks before/after, common directory flock and bounded wait. Atomic
  exclusive temporary write, fsync, link-no-overwrite publication and
  directory sync; remove only owned temporary file. Interruption can
  leave owned staging data; use the documented local recovery procedure,
  never infer actual delivery or automatically resend. Outbox is plaintext.
- Local same UID and trusted filesystem/toolchain remain assumptions;
  an owner or compromised same-UID process able to replace a complete
  consistent state is not a cryptographically distinct author. SHA-256
  identifies bytes, not a sender, provider or authorization.

## Dependencies and test gates

Existing dependencies unchanged: Rust 2024 edition, rust-version 1.88
(declared, not yet verified minimum); pinned rustix, serde_json, sha2,
getrandom versions and Cargo.lock, no new email parser, encoding crate,
date library, runtime package, secrets or unsafe code in this implementation.
The local x86-64 actual run used Rust 1.97.1, existing isolated reviewed
registry cache, offline locked compilation, no downloading or installing
packages. Cargo.lock SHA-256 unchanged
`9dac45c85ecd0cf3fff91c5b4efa52fb05854c830ffa841d382428bf2b81b2dd`.
Existing license and advisory review still needs refresh before a production
package. Registry integrity checks do not substitute for a dependency audit.

Actual local x86-64 proof: native six Rust unit tests (four mail, two
existing protocol), strict Clippy and native release-mode build passed.
Eight focused real cross-client Sent groups passed: exact record/readback,
both binding directions, Python subsequent bound reply, body and exact
consent, canonical/altered state, duplicate conflict and identical replay,
concurrent Python/Rust binding, unsafe path and file kinds, exact max body,
plain MIME variants, controlled header bounds, 24 differential negative unquoted-period display
  cases across four controlled address fields, 40 seeded body mutations,
eight raw digest tamper variants and terminal-output refusal. Existing
local-manual eight cross-client tests passed; unchanged full Python/Python
mail harness eight groups and offline Python 46 tests passed. Python self
comparison is not native full-mail coverage. No physical mail client was
tested. The exact independently approved source
`1c9739b4d7ad369d1f6f500f7ebbebf4bf102820` (tree
`1a04c2354a6e3b541b79989279336930b4e3124e`) also passed actual native AArch64
Linux Rust 1.100.0, locked offline: 6/6 units, strict Clippy, release-mode
build, 8/8 scoped Sent and 8/8 local-manual cross-client groups. Native
ARM64 executable SHA-256
`3ea15d83aea5cd84845091d5e019365640a64b0bdca7dba66b11cbfe203d3afe`.
The existing secure staging helper independently produced a byte-identical
exclusive single-link executable on both x86-64 and AArch64; actual native
ELF identity checks and the exact proposed eight-group staged selected-Sent
invocation passed on both. x86-64 staged executable SHA-256
`1a3b5d95bab46e99d683faca587ac9239bb7a1f3e14e1300b11005068c861d5d`;
ARM64 staged digest identical to its Cargo product above. Direct ARM ELF
inspection found native PIE, nonexecutable RW stack, RELRO and
immediate binding, no runtime search path; existing C-family checker
expects different linked libraries and is not a Rust hardening test.
No Rust sanitizer, physical mail or production package acceptance claim.
Independent differential review of 77 additional exact synthetic inputs
found no Rust-only accepts after the narrow correction (three deliberate
stricter refusals).

The full native mail acceptance remains a future gate; current scoped
harness is not substituted for it. The existing x86-64 and AArch64 native
jobs now run the eight focused groups using their already staged,
byte-compared and identity-checked Rust binary, and require all six Rust
units; all prior common-pair, C-family, assembly and sanitizer gates
remain. Exact CI success must be observed after protected PR/main
execution; no new context, dependency, permission, publication job or
hosted capability claim is introduced. Before actual release, independently review
exact source/lock and actual both architecture builds, run scoped and
existing local-manual tests with held filesystem assumptions, and retain
all existing required strict tests. Full native draft/preparation and
reply/transport parity require separate implementation and tests.

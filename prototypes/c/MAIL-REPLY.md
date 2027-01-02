# Native C selected-reply and complete bounded local-file mail lifecycle

Independent C17 implementation of the selected-reply part of the
[version-one Python contract](../../docs/MAIL-ADAPTER.md). It builds on
the independently reviewed [preparation](MAIL-PREPARE.md) and
[selected-Sent](MAIL-SENT.md) stages; the latter was protected main
`d83d030`. No subprocess delegates parsing, publication or state
transitions. The full bounded local-file mail command set now has a
native implementation; this is not a general RFC parser, live transport,
authenticated reply, remote assistant API or production distribution.
See the [production gates](../../docs/PRODUCTION-ROADMAP.md).

## Commands and consent

Use one explicitly selected local file. A prepared request already
exists in a separate owner-controlled private outbox; for a provider-
rewritten Message-ID, first inspect and explicitly bind the exact Sent
copy using the [Sent commands](MAIL-SENT.md). A selected reply matches
only that bound ID, never the older locally generated ID. For legacy
unbound requests, the exact locally generated ID for that explicitly
selected prepared request is allowed; never search messages for a match
or infer a thread by subject alone. Sending and selection are separate
human activities through the owner's existing authenticated channel.

```sh
make -C prototypes/c
BIN="$(pwd)/prototypes/c/dot-cli-c"
"$BIN" --json mail capabilities
# Use only an explicitly selected synthetic file when testing.
"$BIN" --json mail --outbox "$OUTBOX" inspect-reply "$ID" < "$SELECTED_REPLY"
# Inspect full plain text and both message IDs; then copy the reviewed raw
# source_digest exactly to SOURCE_DIGEST. Do not select a different file.
"$BIN" --json mail --outbox "$OUTBOX" import-reply "$ID" \
  --source-digest "$SOURCE_DIGEST" --confirm < "$SELECTED_REPLY"
"$BIN" --json mail --outbox "$OUTBOX" show "$ID"
"$BIN" --json mail --outbox "$OUTBOX" follow "$ID" --seconds 0
```

| Command | Exact local effect |
|---|---|
| `inspect-reply ID` | Revalidate entire applicable local envelope set; inspect bounded raw file, exact thread, extract plain text, return escaped preview and raw/body digests, no write. |
| `import-reply ID --source-digest HEX --confirm` | Repeat all validations and compare exact raw checksum; publish immutable canonical reply once or return identical existing result. No independent confirmation inferred from matching text. |
| `show ID`, `follow ID --seconds 0..60` | Read and validate existing state only; bounded local wait (exit 2 while prepared/bound pending). No automatic read of any other file or import. |

`prepare_rfc5322`, `selected_sent_binding`, `selected_reply_import` are
true in the mail capability response. Delivery, direct Dot API, invocation
of a mail client, mailbox access, automatic send/wake, authenticated
reply and remote delivery remain false. Import accepts a selected
unverified local copy only. From/To or an opaque Authentication-Results
header is not proof of identity, delivery or authority. Hashes identify
and correlate exact bytes, not provenance. Mail may contain untrusted
text: it is never executed, interpreted as approval or treated as code.

## Bounded parse and memory ownership

```text
explicit local UUID + descriptor lock + prepared/bound record validation
  raw selected bytes (<= 256 KiB), immutable
     ├─ exact raw SHA-256
     └─ consistent LF/CRLF normalized wire (new owned buffer)
           ├─ shared bounded header arena
           │   reversed addresses / exact thread / single Message-ID
           └─ one text/plain OR finite two-part alternative scan
                ├─ one bounded plain decode, strict UTF-8, body SHA-256
                └─ one opaque HTML part (no decode/display/persist)
  inspect preview only / confirmed exact raw digest → canonical reply
```

- Private `dot_mail_reply.inc` uses the existing C raw reader, normalized
  wire, bounded arena, exact mail address/Message-ID grammar, text decoder,
  Jansson canonical JSON and OpenSSL EVP SHA-256. Source limits: 262145-byte
  raw allocation (one-byte overflow sentinel), normalized header at most
  16384 bytes, 128 physical lines, 64 fields, 998 bytes per physical header
  line; a single decoded plain body 1–65536 bytes. Header arena values
  copied with NUL terminators, names borrow bounded wire spans. ASCII
  headers only, no malformed folds, embedded control/DEL, duplicate
  controlled fields. Consistent raw CRLF/LF required; bare CR and mixed raw
  line endings refused. Shared Sent decoding still requires exact reviewed
  Sent text, not these reply rules.
- Required exactly one reverse From/To, exact `Re: Dot CLI request UUID`,
  singleton In-Reply-To exactly equal to validated thread, and new valid
  Message-ID distinct from the request, never in reserved local request
  namespace. Optional References must be one exact thread, not a list.
  Sender/Reply-To if present must equal the expected From. Reject Cc/Bcc,
  any Resent fields, conflicting or duplicate controlled headers,
  unsupported display names/comments, generic mailbox lists. Other opaque
  tracing headers confer no trust. The native grammar may be narrower
  than Python; unsupported syntax is refusal, not fuzzy matching.
- MIME: one plain part (UTF-8 or US-ASCII, default ASCII), or exact
  `multipart/alternative` with one plain and one HTML part in either
  order. Optional MIME-Version 1.0 only; no Content-Disposition, Content-ID
  or Content-Location, no extra multipart parameters, no nesting or
  attachment fields. Boundary 1–70 approved ASCII bytes, quoted or valid
  unquoted token (apostrophes require quoting to avoid ambiguous extended
  parameters in normative Python; the older Rust subset may accept an
  unquoted apostrophe, which C deliberately refuses). A single forward traversal stores exactly two borrowed
  spans into immutable normalized wire; no recursion/part allocation.
  Require exact delimiter/closing line, reject extra boundary, premature
  closure, missing/extra part, non-space/tab preamble or epilogue and
  malformed part headers. Remove only the LF immediately before the
  boundary, preserving other leading/trailing text bytes. One heap header
  arena is reused serially for the two parts. No pointers escape the wire.
- Plain part only is decoded (7bit ASCII, 8bit UTF-8, canonical padded
  base64, uppercase quoted-printable and valid LF soft breaks). Exact
  decoded bytes form the body digest; no trimming signatures or interpreting
  internal text. A plain message consumes all body bytes; there is no
  general way to distinguish text resembling a second mail from quoted
  human text. Any changed raw bytes require a changed digest and explicit
  review; no parsing later text as an independent message. Refuse NUL,
  forbidden C0/DEL/C1, bidi controls, invalid UTF-8 or bare CR. Encoded
  CRLF can remain exact decoded data, not a raw wire separator.
- HTML is opaque: only the bounded MIME declaration and allowed encoding
  names are checked; raw forbidden C0/DEL fails. Encoded content is not
  decoded, sanitized, interpreted, executed, persisted, rendered or
  fetched, and no claim is made that encoded HTML itself is valid. Unknown
  charset/encoding is refused even there (narrower than Python). Only
  one plain body and its digest are copied into the candidate.
- Jansson retains/copies fields before freeing the borrowed wire, separate
  header/normalized/raw buffers and selected body. Each acquired allocation
  and candidate/state reference has one cleanup path. Publication occurs
  only in the existing descriptor-anchored private outbox lock, with
  canonical shape, owner, regular file, mode, link count and no-follow
  checks. The final filename cannot be replaced; partial publication
  cleans up its owned temporary file. Existing reply/output records are
  read back, not repaired or replaced. A different candidate, including
  a different raw checksum with the same text, also refuses preview after
  import (deliberately stricter than the Python preview). Exact replay
  returns the existing immutable receipt. Bound receipt includes
  request_message_id; legacy unbound receipt omits it, as specified in
  Python. Only explicit selected plain body and digests persist, not the
  raw selected file or HTML.
- Outbox is plaintext and trusted UID/root; consistency hashes cannot
  prove independent authenticity against a fully malicious same-user
  rewrite. A failure after final publication (e.g. stdout failure) does
  not imply rollback; inspect the same ID rather than send or repeat
  with different data. Raw export uses a nonterminal sink and may have
  partial bytes on sink failure; discard only your partial output and
  do not send it. No automatic cleanup of unrelated data.

Relevant specifications: [RFC 5322 message format](https://www.rfc-editor.org/rfc/rfc5322),
[RFC 2045 MIME body format](https://www.rfc-editor.org/rfc/rfc2045),
[RFC 2046 MIME media types](https://www.rfc-editor.org/rfc/rfc2046).
The contract deliberately supports a narrow subset rather than asserting
comprehensive RFC compliance. See [previous native decoder details](MAIL-SENT.md).

## Native build, debug and acceptance

Linux C17/GCC, existing authenticated Jansson 2.14 and OpenSSL 3 EVP
dependencies only, no new package or runtime service. Run exact tracked
Makefile warnings-as-errors, PIE/RELRO/NOW/noexec stack and existing ELF
verification. For a debug memory-error run compile the same translation
unit with the existing warning/hardening flags plus `-O1 -g
-fsanitize=address,undefined -fno-omit-frame-pointer
-fno-sanitize-recover=all`, and linker sanitizer flags. Inspect a local
synthetic failure with a native debugger, not real outbox or credentials.
Use actual separately built native binaries on x86-64 and AArch64; no
architecture-emulated result represented as native. No installed package
until separate SBOM/dependency/installation/security review and release.

```sh
python3 -B conformance/verify_native_elf.py "$BIN"
python3 -B conformance/mail_c_reply.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_c_reply.py --reference "$RUST_BIN" --candidate "$BIN"
python3 -B conformance/mail_protocol.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_protocol.py --reference "$RUST_BIN" --candidate "$BIN"
ASAN_OPTIONS=detect_leaks=1:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 -B conformance/mail_c_reply.py --reference ./dot-cli --candidate "$SAN_BIN"
ASAN_OPTIONS=detect_leaks=1:abort_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  python3 -B conformance/mail_protocol.py --reference ./dot-cli --candidate "$SAN_BIN"
```

The new focused suite inherits all eight unchanged shared selected-reply
groups. Four additional groups check actual CLI flags and review options,
boundary extremes/opaque HTML, 198 finite seeded raw mutations/valid
examples (reject native-only acceptance; exact previews on accepted
inputs; no writes), and native prepare→Sent→reply with held lock, actual
RLIMIT_FSIZE publication failure, concurrent different replies (only one
record wins), readback/follow and exact immutable replay. Prior
preparation (11 groups) and Sent (12 groups) fixtures stay: only new true
capabilities, help and formerly unsupported reply actions update their
scope assertions, replacement negative still refuses unconfirmed import.
The same existing dual-native CI jobs require the full eight-group C
mail contract and 12-group reply tests on Python/C, Rust/C and
Python/instrumented C, alongside all prior native/ELF/hardening/assembly/
sanitizer/offline checks. No new context, permissions, dependencies,
secrets or publication step. Finite tests are not an exhaustive
security proof, live email, provider compatibility, or a binary release.

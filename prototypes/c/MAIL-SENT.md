# Native C selected-Sent stage

Historical selected-Sent stage at protected main `d83d030`; see
[MAIL-REPLY.md](MAIL-REPLY.md) for current reply capabilities.
This added one independent native C17 selected-Sent intake stage to exact
[local preparation](MAIL-PREPARE.md). The normative version-one
[Python local protocol](../../docs/MAIL-ADAPTER.md) and
[Rust strict subset](../rust/MAIL-SENT.md) remain unchanged. C can prepare
a local request, inspect one explicitly selected plain RFC message and
bind its confirmed raw digest and actual Message-ID to that request.
At that stage it could not inspect/import a raw selected reply. No network, mailbox
access, automatic send/wake, provider authentication, credentials or
external process invocation. No production package or full local-mail
claim.

## Commands and safe operation

`mail capabilities` returns `prepare_rfc5322` and `selected_sent_binding`
true, `selected_reply_import` false; all delivery, client invocation,
mailbox, identity and automation flags remain false. All existing local
preparation commands remain. New commands:

| Action after `dot-cli-c --json mail --outbox ABS` | Effect |
|---|---|
| `inspect-sent ID` | bounded selected file on stdin; revalidate prepared state and exact text, display escaped preview plus source/body digest and actual ID; no writes. |
| `bind-sent ID --source-digest HEX --confirm` | independently repeat all checks; require exact raw digest and explicit consent, publish one immutable receipt or read identical existing binding. |
| `inspect-reply / import-reply` | unsupported; use Python or Rust for deliberately selected reply only. |

```sh
make -C prototypes/c
BIN="$(pwd)/prototypes/c/dot-cli-c"
"$BIN" --json mail capabilities
# OUTBOX and ID come from the exact previously reviewed local preparation.
# SELECTED_SENT is a single deliberately selected synthetic RFC file.
"$BIN" --json mail --outbox "$OUTBOX" inspect-sent "$ID" < "$SELECTED_SENT"
# Review complete From/To/subject/text/actual Message-ID.
# SOURCE_DIGEST is the exact inspected raw file checksum.
"$BIN" --json mail --outbox "$OUTBOX" bind-sent "$ID" \
  --source-digest "$SOURCE_DIGEST" --confirm < "$SELECTED_SENT"
"$BIN" --json mail --outbox "$OUTBOX" show "$ID"
```

Never bind a guessed ID or automatically read a mailbox. A matching
From/To/subject/body does not establish actual sending, delivery,
authenticated author, or authorization for another action. The user
must select the exact one local file and decide. No auto-bind fallback.
The local selected source digest identifies those exact bytes, not
provenance. A different selected copy, even same decoded text, must
not overwrite an existing binding. Exact identical replay is read-only.
A previously imported unbound reply prohibits a late binding; a bound
thread cannot fall back to generated ID. C readback can validate
explicit selected reply receipts written by Python/Rust without raw
reply parsing. No real mail test.

## Parser, ownership and memory bounds

```text
explicit UUID / confirmed prepared local state / descriptor lock
   + one raw immutable selected RFC file (up to 262144 bytes)
         ├── independent normalized CRLF/LF wire buffer
         ├── fixed header metadata & value arena with bounded spans
         ├── exact From/To/subject/ID/forbidden fields
         ├── plain-text MIME decoding, exact prepared normalized text
         └── independent raw SHA and original body SHA
                 │
        inspect ─┴─ confirm exact raw digest → immutable binding
```

- `dot_mail_sent.inc` is included once in the same private C translation
  unit (via preparation). No public ABI, foreign allocator or mail parser
  dependency. Retain all previous no-follow descriptor, ownership,
  mode/linked-file, canonical Jansson records and immutable atomic publish
  primitives. All original local-manual functions remain unchanged.
- Raw input is one heap allocation of 262145 bytes; read at most that many
  to reject overlimit, retain exact raw bytes for hashing. Normalize only
  consistent CRLF or LF into a separate at-most-raw-length buffer; reject
  bare CR or mixed endings. Header separator must be real and nonempty.
  Header cap 16384 normalized bytes, 128 physical lines, 998 bytes per
  line and 64 fields. Fixed heap-owned arena for 64 metadata entries and
  at most 16384+64+1 bytes of values. Names borrow length-bounded spans
  only from owned normalized wire; values are copied and terminated,
  checked before every append, folds retain actual leading whitespace.
  No pointer is retained after construction of owned canonical record.
  ASCII field names and values, no NUL/DEL/forbidden controls; controlled
  singleton duplicate refusal. Unknown opaque routing headers are not
  interpreted or authority.
- One exact From and To (same canonical mailbox grammar as preparation),
  plain bare mailbox or restricted ASCII display phrase and angle addr-spec;
  no comments, groups, encoded words, quoted local parts or unquoted
  period display phrase. Optional Sender/Reply-To must be single and
  equal to From. No Cc/Bcc, References, In-Reply-To or Resent fields.
  Exact subject and one valid bounded Message-ID, provider-rewritten ID
  allowed but a different generated local namespace token refused.
- One text/plain, optional single UTF-8 or US-ASCII charset parameter,
  no attachments, Content-ID/Location, HTML or multipart. Optional
  MIME-Version must equal 1.0. Supported encodings: ASCII 7bit, UTF-8
  8bit, canonical base64 and strict uppercase quoted-printable. Header
  grammar narrower than general RFC; do not bypass refusal. For base64,
  collect only permitted alphabet and final padding, ignoring LF; reject
  partial groups, internal padding, other whitespace and over-cap decoded
  length before decode. Existing OpenSSL [block encode/decode contract](https://docs.openssl.org/3.4/man3/EVP_EncodeInit/)
  emits three bytes per four encoded bytes, including zero padding bytes.
  Allocate that full padded length; subtract only verified tail padding
  and re-encode into exact length plus terminator, byte-compare to reject
  noncanonical pad bits. QP bounded to 65536 decoded bytes, verifies each
  uppercase hex pair or LF soft break. Jansson validates UTF-8, inherited
  native text scanner refuses embedded NUL, forbidden C0/DEL/C1,
  directional controls and bare CR. No rendering or interpretation.
- Compare exact logical bytes of prepared and selected text, allowing
  only CRLF/LF equivalence and exactly one appended terminal LF if the
  reviewed body did not end with one. Never strip signatures, quotes,
  prefixes or extra body text. Raw encoded line breaks remain part of
  raw digest. Hash the original reviewed body, not a normalized substitute.
  RFC standards: [5322](https://www.rfc-editor.org/rfc/rfc5322),
  [2045](https://www.rfc-editor.org/rfc/rfc2045), and [2046](https://www.rfc-editor.org/rfc/rfc2046).
- Header metadata and normalized/raw/decoder allocations released on all
  exits. Jansson copies candidate strings before freeing header/wire;
  state and candidate hold separately accounted references. The output
  preview copies fields or takes retained JSON refs, not dangling buffer
  pointers. Binding state validation and publication happen under the
  same exact private directory lock. Explicit consent and full lowercase
  raw digest required before state mutation; compare exact canonical
  candidate and existing binding, never replacement. No raw .eml body
  persisted; prepared body and exact source/body digests only. State is
  plaintext; trusted UID/root could replace an entirely consistent set,
  not an authenticated provider.

## Test contract and gates

```sh
python3 -B conformance/mail_c_sent.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_c_sent.py --reference "$RUST_BIN" --candidate "$BIN"
python3 -B conformance/mail_c_sent.py --reference ./dot-cli --candidate "$SAN_BIN"
python3 -B conformance/mail_c_prepare.py --reference ./dot-cli --candidate "$BIN"
```

Twelve actual scoped groups reuse seven unchanged Sent fixture groups
and add exact capability/consent refusals, 998/64/128/16384 header
boundaries, encoding and appended-body negatives, 101 bounded differential
synthetic raw cases (96 seeded mutations plus five valid), and native
prepare→bind with held lock, RLIMIT_FSIZE failure/no partial receipt
and explicit reference reply/readback. Also includes 40 seeded changed
reviewed text cases, 8 raw digest changes, exact Python/Rust-compatible
canonical records, legacy reply-first refusal, corruption, concurrent
identical bind, unsafe path/file kinds, controls and max decoded body.
A native-only accept fails differential testing; narrower deliberate
refusals are counted, not claimed compatibility.

Existing native C preparation eleven-group scopes remain; only respective
capability assertion and previously unsupported now-implemented actions
change. Existing Rust, C++/assembly, shared full mail contract, Python
offline, all ten local-manual pairs and ELF/sanitizer gates remain
unchanged. The same existing x86-64 and AArch64 workflows add three
twelve-group suites: Python/C, Rust/C and Python/ASan+UBSan C. No new
permissions, runner context, dependency or publishing job. Actual exact
normal and instrumented native builds and independent review are
required before protected merge. This is bounded synthetic evidence,
not live mail, production installer, comprehensive RFC coverage or
proof that any caller is authentic.

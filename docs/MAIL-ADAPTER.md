# Selected email draft and reply exchange, v1 local prototype

This is a local adapter prototype for an officially connected Dot email
channel, not remote delivery. No login, credential store, automatic wake,
direct API, mailbox discovery, external client launch, or account history
import. A connected Dot can receive email from the recognized owner;
the user must verify their configured addresses and send a reviewed draft
through their existing authenticated mail client. See
[official contact methods](https://learn.chatgpt.com/docs/dots/channels).

## Commands and states

The local manual and mock commands and capabilities remain unchanged.
This separately selected adapter uses its own unique absolute private
outbox path outside Git. `mail capabilities` reports this adapter's
limited capabilities, not full email transport.

| Command after `dot-cli --json mail --outbox ABS` | Side effect and status |
|---|---|
| `init` | Create/validate mode-0700 outbox; initialized |
| `draft --from ADDRESS --to ADDRESS` | Preview bounded UTF-8 stdin and exact addresses; store metadata and salted digest only; draft |
| `prepare ID --request-digest HEX --confirm` | Require the identical reviewed addresses, digest and body on stdin; retain exact RFC draft data privately; prepared, not sent |
| `compose ID` | Read-only prepared From, To, unique subject and body for manual composition; not delivery |
| `inspect-sent ID` | Review one selected plain-text Sent RFC message, exact request match and raw source digest; no writes |
| `bind-sent ID --source-digest HEX --confirm` | Bind the exact reviewed Sent copy and actual Message-ID once; selected_sent_bound, unauthenticated |
| `show ID` | Display state, correlation and imported response if available; no writes |
| `deny ID` | Deny a draft before preparation; cannot recall a prepared external draft |
| `inspect-reply ID` | Read the user's single selected RFC message from stdin; preview exact correlation, text and source digest; no writes |
| `import-reply ID --source-digest HEX --confirm` | Require the same selected reply bytes as inspected and matching request; store imported text and digests; reply_imported, unauthenticated |
| `follow ID --seconds 0..60` | Wait only for another explicit local import; no remote polling |

`dot-cli mail --outbox ABS export ID --confirm` emits the prepared draft
bytes to non-terminal stdout for deliberate handoff into the user's
mail client. No program executes, sends or queries mail. Use a private
file created with `umask 077`. Stdout is not an atomic file transaction:
a sink I/O failure can leave a partial export. Never use or send an
unsuccessful export; discard only your own partial output, then review
before deciding whether to export again. Preview and confirm From, To, subject and
body before sending. A local generated Message-ID is a correlation token;
if a mail client replaces it, the strict reply path refuses unless the
owner first reviews and binds an exact selected Sent copy as described
below. A missing matching In-Reply-To still refuses rather than guessing. No claim of client
compatibility until a benign owner-approved live test.

The RFC 5322 draft uses one explicit ASCII mailbox each for From/To,
an ID-specific subject and Message-ID, UTC Date and UTF-8 text/plain
MIME (base64 body, no HTML or attachment). The request text is exact
reviewed input, with LF/CRLF line breaks encoded as canonical MIME CRLF
for transport under RFC 2045. A bare CR or unsupported control is refused. No user-controlled header control characters, alternate
recipient, CC/BCC, shell argument or URL. Selected replies require one
matching From and To (after address parsing), an exact reply subject
and In-Reply-To, and distinct bounded Message-ID. Replies with additional recipients are not accepted. RFC headers can be
forged and do not authenticate author or sender. Never trust an email
body, header, or local import as authorization for a new tool action.

## Local usage (no live sending)

Run from the checked-out source with Python 3.11+; no third-party package
or installation is required. To learn the complete workflow, use
**synthetic** addresses and a private scratch outbox:

```sh
umask 077
OUTBOX="$(mktemp -d)/outbox"
./dot-cli --json mail capabilities
./dot-cli --json mail --outbox "$OUTBOX" init
printf '%s' 'Add eight and thirteen.' | ./dot-cli --json mail --outbox "$OUTBOX" draft --from owner@example.invalid --to dot@example.invalid
# Set ID and DIGEST to the id and request_digest from the reviewed JSON.
# Review both addresses and exact text before proceeding.
printf '%s' 'Add eight and thirteen.' | ./dot-cli --json mail --outbox "$OUTBOX" prepare "$ID" --request-digest "$DIGEST" --confirm
./dot-cli mail --outbox "$OUTBOX" export "$ID" --confirm > "$OUTBOX/synthetic-draft.eml"
./dot-cli --json mail --outbox "$OUTBOX" show "$ID"
```

The exported fixture is not an actual deliverable address. Use an
exclusive new export filename; shell redirection is the owner's
explicit file action, not managed by the CLI. Mode-private outbox files
are plaintext. Do not place them in Git, synced folders, shared
directories or untrusted mail clients. No need to change a saved mail
profile to use the synthetic test. For an authorized real exchange,
use the exact recognized owner address and configured Dot address,
inspect the prepared message in the existing authenticated client,
and personally initiate send only after review. No automated send
command is provided. The unique subject must survive the client; for ordinary composition
use the selected Sent binding below. Compatibility is not yet
established. Do not guess correlations or bypass a reply refusal.

### Ordinary mail-client composition (no EML import required)

From a confirmed prepared request, run:

```sh
./dot-cli --json mail --outbox "$OUTBOX" compose "$ID"
```

Copy only the displayed `to`, `subject`, and `body` values into the
corresponding fields of a **new plain-text message** in your existing
authenticated mail client. Check the From account also matches `from`.
Do not paste the full JSON, generated Message-ID, digest, or these
instructions. Do not add signature, quote, prefix, recipients or
attachments. Review the actual message before personally sending it.
Do not send a second time merely because the CLI cannot confirm delivery.

After sending, select only this one message in Sent and export/download
its original RFC message to a private file, not a screenshot, forwarded
message or mailbox export. Then:

```sh
./dot-cli --json mail --outbox "$OUTBOX" inspect-sent "$ID" < "$SELECTED_SENT"
# Review From, To, subject, body and actual Message-ID; use exact source_digest.
./dot-cli --json mail --outbox "$OUTBOX" bind-sent "$ID" --source-digest "$SOURCE_DIGEST" --confirm < "$SELECTED_SENT"
```

The actual Message-ID may differ from the generated draft header. The
selected plain-text message must have the exact prepared From, To and
unique subject, and identical decoded body (only CRLF/LF equivalence
and one added terminal LF when the reviewed body lacked one are allowed).
The parser supports bounded 7bit/8bit, base64 and strict quoted-printable
in UTF-8 or ASCII. It intentionally refuses HTML alternatives for the
Sent copy, attachments, forwarded/resent content, thread references,
extra recipients, mismatched Sender/Reply-To, signatures and altered
text. Use plain-text compose mode; if the provider still exports an
unsupported form, stop. No HTML equivalence or signature stripping is
guessed. The independently selected reply retains the existing
plain/HTML-alternative parser, ignoring HTML.

The raw source digest binds the specific selected bytes after review.
The private separate record fixes that Message-ID to this exact local
request digest and prepared body digest. It does not prove that the
selected file came from the account, that delivery occurred, or who
authored the reply. No provider receipt/header is treated as identity
authentication. An exact replay is read-only; another Sent copy,
even with the same subject, cannot replace it. Binding after an old
unbound reply is prohibited. A bound reply must match the new actual
In-Reply-To, reversed addresses and exact reply subject; the generated
draft ID is no fallback. Do not downgrade to a CLI version that
does not understand the selected Sent binding.

After selecting and exporting one reply in your existing client to a
private file (no mailbox-wide access), use:

```sh
./dot-cli --json mail --outbox "$OUTBOX" inspect-reply "$ID" < "$SELECTED_REPLY"
# Review the preview. Set SOURCE_DIGEST from its exact source_digest.
./dot-cli --json mail --outbox "$OUTBOX" import-reply "$ID" --source-digest "$SOURCE_DIGEST" --confirm < "$SELECTED_REPLY"
./dot-cli --json mail --outbox "$OUTBOX" follow "$ID" --seconds 0
```

If the client changes Message-ID and no verified Sent copy is bound,
or omits a reply header, uses a different subject/recipient or exports
an unsupported multipart structure, stop.
No status is changed by inspection or a failed import. If preparation
or import is interrupted, retry the same reviewed input, not a
different one; the program rejects conflicting existing records.
The outbox is an explicit local format with no account/session tokens.
Keep it intact on upgrade; future schema versions must reject rather
than silently migrate unknown records. Exported messages and imported
reply bodies remain sensitive local data until the owner explicitly
clears them. No background cleanup or destructive command is provided.

Test the exact CLI locally without actual mail:

```sh
python3 -B -m unittest discover -s tests -p test_mail_cli.py -v
python3 -B -m unittest discover -s tests -v
```

## Safety and acceptance

Draft, denied, prepared, selected Sent binding and selected reply records use separate
mail-prefixed kinds, canonical private JSON, existing descriptor-anchored
lock/no-follow/exclusive publication and full shape/digest validation.
No file overwrite on conflicting duplicate; exact replay is read-only.
The salted review digest binds the message identity, exact sender/recipient, date and UTF-8 body; preparation requires the previously displayed digest and byte count. No raw mailbox-file storage, attachment storage or mailbox enumeration. Selected
input is bounded to 256 KiB; bounded headers, text body 1–65536 UTF-8
bytes, no malformed duplicate singleton correlation headers, binary
attachments or nested MIME. Only a strict plain text or two-part
text/plain + text/html alternative subset may be accepted; HTML never
rendered or retained, links never visited. Unsupported message structures
fail closed; no unverified fallback. Preview/import source digest binds
the selected raw bytes, not sender authentication. After import only
the plain text, its body digest, source digest, thread reference and
message ID are retained; the original raw message is not stored or
rehashed from that record. The source digest records the selected-input
receipt, not whole-message authenticity. Unencoded CRLF and consistently LF-exported text are normalized to LF for display; the source digest always covers the original raw bytes. Encoded base64 text is decoded without line normalization. Safe terminal output
uses JSON escaping. Syntax errors before the guarded mail/local dispatch
exit 2 with a fixed diagnostic (a JSON usage error with global `--json`);
never echo invalid arguments or terminal controls. Normal `--help` remains
available for the complete command choices. Raw EML export is opt-in and nonterminal only.

Tests exercise real CLI synthetic messages, exact draft byte encoding,
invalid addresses/header injection, malformed/duplicate headers and body,
wrong reply recipient/subject/thread, raw digest mismatch, oversized input,
unsupported attachment/nested MIME, denied/unprepared state, exact repeated
prepare/import, conflicting reply, local lock/path/symlink/permissions
and bounded waiting. Additional synthetic CLI tests cover actual provider
Message-ID replacement, exact Sent copy matching, consent, conflicting
replay, concurrency, body tampering and old-ID rejection. Verify no
network, credentials or identity claims.
Existing capabilities and Python/native local handoff tests must remain
unchanged. Document actual supported clients and limits after real owner
approval; do not make a fake live exchange.

Primary standards: [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322)
(Internet message format), [RFC 2045](https://www.rfc-editor.org/rfc/rfc2045)
(MIME body encodings), [RFC 2046](https://www.rfc-editor.org/rfc/rfc2046)
(MIME media types). The selected subset is deliberately narrower than
all valid Internet mail. See [production promotion gate](PRODUCTION-ROADMAP.md).

# Selected email draft and reply exchange, v1 design

This is a proposed local adapter for an officially connected Dot email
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
| `prepare ID --confirm` | Require the identical reviewed body on stdin; retain exact RFC draft data privately; prepared, not sent |
| `show ID` | Display state, correlation and imported response if available; no writes |
| `deny ID` | Deny a draft before preparation; cannot recall a prepared external draft |
| `inspect-reply ID` | Read the user's single selected RFC message from stdin; preview exact correlation, text and source digest; no writes |
| `import-reply ID --source-digest HEX --confirm` | Require the same selected reply bytes as inspected and matching request; store imported text and digests; reply_imported, unauthenticated |
| `follow ID --seconds 0..60` | Wait only for another explicit local import; no remote polling |

`dot-cli mail --outbox ABS export ID --confirm` emits the prepared draft
bytes to non-terminal stdout for deliberate handoff into the user's
mail client. No program executes, sends or queries mail. Use a private
file created with `umask 077`. Preview and confirm From, To, subject and
body before sending. A local generated Message-ID is a correlation token;
if a mail client replaces it or a response lacks matching In-Reply-To,
the strict import refuses rather than guessing. No claim of client
compatibility until a benign owner-approved live test.

The RFC 5322 draft uses one explicit ASCII mailbox each for From/To,
an ID-specific subject and Message-ID, UTC Date and UTF-8 text/plain
MIME (base64 body, no HTML or attachment). The request text is exact
reviewed input. No user-controlled header control characters, alternate
recipient, CC/BCC, shell argument or URL. Selected replies require one
matching From and To (after address parsing), an exact reply subject
and In-Reply-To, and distinct bounded Message-ID. RFC headers can be
forged and do not authenticate author or sender. Never trust an email
body, header, or local import as authorization for a new tool action.

## Safety and acceptance

Draft, denied, prepared and selected reply records use separate
mail-prefixed kinds, canonical private JSON, existing descriptor-anchored
lock/no-follow/exclusive publication and full shape/digest validation.
No file overwrite on conflicting duplicate; exact replay is read-only.
No extra mail files, attachment storage or mailbox enumeration. Selected
input is bounded to 256 KiB; bounded headers, text body 1–65536 UTF-8
bytes, no malformed duplicate singleton correlation headers, binary
attachments or nested MIME. Only a strict plain text or two-part
text/plain + text/html alternative subset may be accepted; HTML never
rendered or retained, links never visited. Unsupported message structures
fail closed; no unverified fallback. Preview/import source digest binds
the selected raw bytes, not sender authentication. Safe terminal output
uses JSON escaping. Raw EML export is opt-in and nonterminal only.

Tests exercise real CLI synthetic messages, exact draft byte encoding,
invalid addresses/header injection, malformed/duplicate headers and body,
wrong reply recipient/subject/thread, raw digest mismatch, oversized input,
unsupported attachment/nested MIME, denied/unprepared state, exact repeated
prepare/import, conflicting reply, local lock/path/symlink/permissions
and bounded waiting. Verify no network, credentials or identity claims.
Existing capabilities and Python/native local handoff tests must remain
unchanged. Document actual supported clients and limits after real owner
approval; do not make a fake live exchange.

Primary standards: [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322)
(Internet message format), [RFC 2045](https://www.rfc-editor.org/rfc/rfc2045)
(MIME body encodings), [RFC 2046](https://www.rfc-editor.org/rfc/rfc2046)
(MIME media types). The selected subset is deliberately narrower than
all valid Internet mail. See [production promotion gate](PRODUCTION-ROADMAP.md).

"""Local RFC-message preparation and deliberate selected-reply import.

No network, mail-client execution, provider credentials, or authenticated
identity claim. This is not a full Internet-message parser.
"""
import base64
import binascii
import hashlib
import hmac
import os
import quopri
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from email import policy
from email.errors import MessageError
from email.parser import BytesHeaderParser
from email.utils import format_datetime, parsedate_to_datetime

from . import local

TRANSPORT = "mail-draft-import"
RAW_LIMIT = 256 * 1024
HEADER_LIMIT = 16 * 1024
HEADER_LINE_LIMIT = 998
FIELD_LIMIT = 64
DOT_ATOM = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*\Z")
DOMAIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")
MESSAGE_ID = re.compile(r"<([A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+)@([A-Za-z0-9.-]+)>\Z")
BOUNDARY = re.compile(r"[A-Za-z0-9'()+_,./:=?-]{1,70}\Z")
FIELD_NAME = re.compile(rb"[A-Za-z0-9-]+:")
KINDS = ("mail-draft", "mail-denied", "mail-prepared", "mail-reply", "mail-sent-binding")
PENDING = ("prepared_not_sent", "selected_sent_bound")


class MailError(Exception):
    pass


def fail(message="Unsupported or inconsistent mail message. Nothing written."):
    raise MailError(message)


def base(state):
    return {**local.base(state), "transport": TRANSPORT}


def capabilities():
    return {**base("capabilities"), "prepare_rfc5322": True,
            "selected_reply_import": True, "selected_sent_binding": True, "mail_client_invocation": False,
            "email_transport": False, "mailbox_access": False,
            "automatic_send": False, "direct_dot_api": False}


def mailbox(value):
    if not isinstance(value, str) or not value.isascii() or len(value) > 254 or value.count("@") != 1:
        fail("Supply one explicit ASCII mailbox address. Nothing written.")
    name, domain = value.split("@")
    if (not 0 < len(name) <= 64 or not DOT_ATOM.fullmatch(name)
            or len(domain) > 253 or "." not in domain
            or not all(DOMAIN_LABEL.fullmatch(label) for label in domain.split("."))):
        fail("Supply one explicit ASCII mailbox address. Nothing written.")
    return name + "@" + domain.lower()


def message_id(value):
    match = MESSAGE_ID.fullmatch(value) if isinstance(value, str) and len(value) <= 254 else None
    if not match or not DOT_ATOM.fullmatch(match[1]) or not all(
            DOMAIN_LABEL.fullmatch(label) for label in match[2].split(".")):
        fail()
    return value


def body_bytes(body):
    value = local.body_bytes(body)
    if (any(x < 32 and x not in (9, 10, 13) or x == 127 for x in value)
            or b"\r" in value.replace(b"\r\n", b"")):
        fail("Mail text contains unsupported control bytes.")
    return value


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def subject(rid):
    return "Dot CLI request " + local.request_id(rid)


def outbound_id(rid):
    return "<" + local.request_id(rid) + "@dot-cli.invalid>"


def review_digest(draft, body):
    # Include the exact reviewed sender, recipient, request identity and
    # date as well as its text, independently of the local-manual schema.
    review = {key: draft[key] for key in ("id", "from", "to", "date")}
    review["body"] = body
    body_bytes(body)
    return hash_bytes(bytes.fromhex(draft["salt"]) + local.canonical(review))


def render(draft, body):
    data = body_bytes(body)
    fields = [
        "From: " + draft["from"], "To: " + draft["to"],
        "Subject: " + subject(draft["id"]),
        "Date: " + draft["date"],
        "Message-ID: " + outbound_id(draft["id"]),
        "MIME-Version: 1.0",
        'Content-Type: text/plain; charset="utf-8"',
        "Content-Transfer-Encoding: base64",
    ]
    # RFC 2045 canonical text line endings; retain the exact reviewed input
    # independently in the digest and private prepared record.
    wire_data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    encoded = base64.encodebytes(wire_data).replace(b"\n", b"\r\n")
    return "\r\n".join(fields).encode("ascii") + b"\r\n\r\n" + encoded


def checked_date(value):
    try:
        parsed = parsedate_to_datetime(value)
        return (parsed.utcoffset() == timezone.utc.utcoffset(None)
                and format_datetime(parsed) == value)
    except (TypeError, ValueError, AttributeError, OverflowError):
        return False


def load(fd, rid):
    draft = local.shape(local.get(fd, rid, KINDS[0]), rid, KINDS[0],
                        {"from", "to", "date", "salt", "digest", "bytes"})
    if (mailbox(draft["from"]) != draft["from"] or mailbox(draft["to"]) != draft["to"]
            or draft["from"] == draft["to"] or not checked_date(draft["date"])
            or not local.hash_value(draft["salt"], local.SALT)
            or not local.hash_value(draft["digest"])
            or type(draft["bytes"]) is not int or not 0 < draft["bytes"] <= local.LIMIT):
        fail("Invalid mail draft.")
    denied = local.get(fd, rid, KINDS[1], True)
    prepared = local.get(fd, rid, KINDS[2], True)
    imported = local.get(fd, rid, KINDS[3], True)
    binding = local.get(fd, rid, KINDS[4], True)
    if denied is not None:
        local.shape(denied, rid, KINDS[1], {"request_digest"})
        if denied["request_digest"] != draft["digest"] or prepared is not None or imported is not None or binding is not None:
            fail("Conflicting mail state.")
    if prepared is not None:
        local.shape(prepared, rid, KINDS[2], {"request_digest", "message_digest", "body"})
        if (prepared["request_digest"] != draft["digest"]
                or len(body_bytes(prepared["body"])) != draft["bytes"]
                or not hmac.compare_digest(review_digest(draft, prepared["body"]), draft["digest"])
                or not local.hash_value(prepared["message_digest"])
                or not hmac.compare_digest(hash_bytes(render(draft, prepared["body"])),
                                           prepared["message_digest"])):
            fail("Prepared mail differs from reviewed draft.")
    expected_thread = outbound_id(rid)
    if binding is not None:
        local.shape(binding, rid, KINDS[4], {"request_digest", "message_id",
                                             "source_digest", "body_digest"})
        if (prepared is None or binding["request_digest"] != draft["digest"]
                or not local.hash_value(binding["source_digest"])
                or binding["body_digest"] != hash_bytes(body_bytes(prepared["body"]))):
            fail("Selected Sent binding integrity failed.")
        expected_thread = bound_message_id(rid, binding["message_id"])
    if imported is not None:
        fields = {"request_digest", "source_digest", "body_digest", "message_id", "body"}
        if binding is not None:
            fields.add("request_message_id")
        local.shape(imported, rid, KINDS[3], fields)
        if binding is not None and imported["request_message_id"] != expected_thread:
            fail("Imported reply thread differs from selected Sent binding.")
        if (prepared is None or imported["request_digest"] != draft["digest"]
                or not local.hash_value(imported["source_digest"])
                or not local.hash_value(imported["body_digest"])
                or not hmac.compare_digest(hash_bytes(body_bytes(imported["body"])), imported["body_digest"])
                or message_id(imported["message_id"]) in (outbound_id(rid), expected_thread)):
            fail("Imported reply integrity or correlation failed.")
    return draft, denied, prepared, imported, binding


def safe_wire(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= RAW_LIMIT:
        fail("Supply one selected mail message, 1–262144 bytes.")
    if b"\r" in data:
        remaining = data.replace(b"\r\n", b"")
        if b"\r" in remaining or b"\n" in remaining:
            fail("Mixed or malformed message line endings.")
        return data.replace(b"\r\n", b"\n")
    return data


def split_header(data):
    header, sep, body = data.partition(b"\n\n")
    if not sep or not 0 < len(header) <= HEADER_LIMIT or not header.isascii():
        fail("Missing, oversized or unsupported mail header.")
    lines = header.split(b"\n")
    if len(lines) > 128 or any(not line or len(line) > HEADER_LINE_LIMIT or
            any(x < 32 and x != 9 or x == 127 for x in line) for line in lines):
        fail("Malformed mail header.")
    names = []
    for line in lines:
        if line[:1] in (b" ", b"\t"):
            if not names:
                fail()
            continue
        match = FIELD_NAME.match(line)
        if not match:
            fail()
        names.append(match[0][:-1].lower().decode("ascii"))
    if not 0 < len(names) <= FIELD_LIMIT:
        fail("Too many mail fields.")
    message = BytesHeaderParser(policy=policy.default).parsebytes(
        header.replace(b"\n", b"\r\n") + b"\r\n\r\n")
    if message.defects or list(name.lower() for name in message.keys()) != names:
        fail()
    # Only selected header objects need parsing. All duplicate controlled
    # fields fail; other routing headers remain opaque and unused.
    return message, body


def singleton(message, field, required=True):
    values = message.get_all(field, [])
    if not values and not required:
        return None
    if len(values) != 1 or getattr(values[0], "defects", ()):
        fail("Missing, duplicate or malformed selected mail field.")
    return values[0]


def address_header(message, field):
    value = singleton(message, field)
    if (not hasattr(value, "addresses") or len(value.addresses) != 1
            or any(group.display_name is not None for group in value.groups)):
        fail("Selected message must contain one mailbox per address field.")
    return mailbox(value.addresses[0].addr_spec)


def mime(message):
    if any(message.get_all(field) for field in ("Content-Disposition", "Content-ID", "Content-Location")):
        fail("Attachments and embedded content are unsupported.")
    version = singleton(message, "MIME-Version", False)
    if version is not None and str(version) != "1.0":
        fail("Unsupported MIME version.")
    content = singleton(message, "Content-Type", False)
    if content is None:
        kind, params = "text/plain", {}
    else:
        kind = content.content_type
        params = dict(content.params)
    cte = singleton(message, "Content-Transfer-Encoding", False)
    return kind, params, str(cte).lower() if cte is not None else "7bit"


def decoded_text(payload, params, cte):
    if set(params) - {"charset"}:
        fail("Unsupported text MIME parameters.")
    charset = params.get("charset", "us-ascii").lower()
    if charset not in ("utf-8", "us-ascii"):
        fail("Only UTF-8 and US-ASCII text are supported.")
    try:
        if cte == "base64":
            compact = b"".join(payload.split(b"\n"))
            data = base64.b64decode(compact, validate=True)
            if base64.b64encode(data) != compact:
                fail("Noncanonical base64 message body.")
        elif cte == "quoted-printable":
            if not payload.isascii() or re.search(rb"=(?![0-9A-F]{2}|\n)", payload):
                fail("Malformed quoted-printable message body.")
            data = quopri.decodestring(payload)
        elif cte in ("7bit", "8bit"):
            if cte == "7bit" and not payload.isascii():
                fail("Malformed 7bit message body.")
            data = payload
        else:
            fail("Unsupported transfer encoding.")
        body = data.decode(charset, errors="strict")
    except (UnicodeError, binascii.Error, ValueError):
        fail("Invalid encoded message body.")
    body_bytes(body)
    return body


def alternatives(body, boundary):
    delimiter = b"--" + boundary.encode("ascii")
    ending = delimiter + b"--"
    parts = []
    lines = None
    closed = False
    for line in body.split(b"\n"):
        if line in (delimiter, ending):
            if closed:
                fail()
            if lines is not None:
                parts.append(b"\n".join(lines))
                if len(parts) > 2:
                    fail("Too many MIME alternatives.")
            if line == ending:
                closed = True
                lines = None
            else:
                lines = []
        elif lines is not None:
            lines.append(line)
        elif line.strip():
            fail("Unsupported MIME preamble or epilogue.")
    if not closed or len(parts) != 2:
        fail("Only one plain and one HTML alternative are supported.")
    return parts


def text_body(message, body):
    kind, params, cte = mime(message)
    if kind == "text/plain":
        return decoded_text(body, params, cte)
    if (kind != "multipart/alternative" or set(params) != {"boundary"}
            or not BOUNDARY.fullmatch(params["boundary"]) or cte != "7bit"):
        fail("Unsupported MIME structure; select plain text or plain/HTML alternative.")
    text = None
    seen = set()
    for part in alternatives(body, params["boundary"]):
        headers, payload = split_header(part)
        if any(name.lower() not in ("content-type", "content-transfer-encoding", "mime-version")
               for name in headers.keys()):
            fail("Unsupported MIME part fields.")
        mime_type, mime_params, encoding = mime(headers)
        if mime_type not in ("text/plain", "text/html") or mime_type in seen:
            fail("Unsupported MIME alternative.")
        if set(mime_params) - {"charset"} or encoding not in ("7bit", "8bit", "base64", "quoted-printable"):
            fail("Unsupported MIME alternative parameters or encoding.")
        seen.add(mime_type)
        if mime_type == "text/plain":
            text = decoded_text(payload, mime_params, encoding)
        # HTML payload is never decoded, interpreted, persisted or emitted.
    if seen != {"text/plain", "text/html"} or text is None:
        fail()
    return text


def bound_message_id(rid, value):
    value = message_id(value)
    # Do not accept another generated local request identifier as a provider ID.
    if value.lower().endswith("@dot-cli.invalid>") and value != outbound_id(rid):
        fail("Selected Sent message ID belongs to another local request.")
    return value


def _parse_sent(draft, prepared, raw):
    message, body = split_header(safe_wire(raw))
    if (any(message.get_all(k) for k in ("Cc", "Bcc", "In-Reply-To", "References"))
            or any(k.lower().startswith("resent-") for k in message.keys())):
        fail("Select one new Sent message without extra recipients or forwarding headers.")
    if (address_header(message, "From") != draft["from"]
            or address_header(message, "To") != draft["to"]
            or str(singleton(message, "Subject")) != subject(draft["id"])
            or (message.get_all("Sender") and address_header(message, "Sender") != draft["from"])
            or (message.get_all("Reply-To") and address_header(message, "Reply-To") != draft["from"])):
        fail("Selected Sent addresses or subject do not match the prepared request.")
    actual_id = bound_message_id(draft["id"], str(singleton(message, "Message-ID")))
    # Require a single text/plain body, not a different displayable HTML
    # alternative. Canonicalize only line endings and one appended final LF.
    kind, params, cte = mime(message)
    if kind != "text/plain":
        fail("Select a plain text Sent message (no HTML alternative or attachments).")
    selected = decoded_text(body, params, cte)
    expected = prepared["body"].replace("\r\n", "\n")
    normalized = selected.replace("\r\n", "\n")
    if normalized != expected and (expected.endswith("\n") or normalized != expected + "\n"):
        fail("Selected Sent body differs from the prepared request.")
    return {"message_id": actual_id, "source_digest": hash_bytes(raw),
            "body_digest": hash_bytes(body_bytes(prepared["body"]))}


def parse_sent(draft, prepared, raw):
    try:
        return _parse_sent(draft, prepared, raw)
    except (MessageError, UnicodeError, ValueError, TypeError, IndexError,
            AttributeError, RecursionError, OverflowError):
        fail("Invalid or unsupported selected Sent message. Nothing written.")


def _parse_reply(draft, raw, expected_thread):
    message, body = split_header(safe_wire(raw))
    if message.get_all("Cc") or message.get_all("Bcc"):
        fail("Selected reply must not include additional recipients.")
    if (address_header(message, "From") != draft["to"]
            or address_header(message, "To") != draft["from"]
            or str(singleton(message, "Subject")) != "Re: " + subject(draft["id"])
            or str(singleton(message, "In-Reply-To")) != expected_thread):
        fail("Selected reply addresses or thread do not match the prepared draft.")
    rid = message_id(str(singleton(message, "Message-ID")))
    if rid in (outbound_id(draft["id"]), expected_thread):
        fail("Reply message ID must differ from the request.")
    selected = text_body(message, body)
    return {"message_id": rid, "source_digest": hash_bytes(raw),
            "body": selected, "body_digest": hash_bytes(body_bytes(selected))}


def parse_reply(draft, raw, expected_thread):
    try:
        return _parse_reply(draft, raw, expected_thread)
    except (MessageError, UnicodeError, ValueError, TypeError, IndexError,
            AttributeError, RecursionError, OverflowError):
        fail("Invalid or unsupported selected mail. Nothing written.")


def status(draft, denied, prepared, imported, binding=None):
    state = "denied" if denied else "reply_imported" if imported else "selected_sent_bound" if binding else "prepared_not_sent" if prepared else "draft"
    result = {**base(state), "id": draft["id"], "request_digest": draft["digest"],
              "from": draft["from"], "to": draft["to"], "subject": subject(draft["id"]),
              "message_id": outbound_id(draft["id"])}
    if prepared:
        result["message_digest"] = prepared["message_digest"]
    if binding:
        result.update(generated_message_id=outbound_id(draft["id"]),
                      message_id=binding["message_id"],
                      sent_source_digest=binding["source_digest"],
                      sent_body_digest=binding["body_digest"])
    if imported:
        result.update(reply=imported["body"], body_digest=imported["body_digest"],
                      source_digest=imported["source_digest"], reply_message_id=imported["message_id"])
    return result


def run(args, body=None, raw=None):
    action = args.mail_action
    if action == "capabilities":
        return capabilities()
    if not args.outbox:
        fail("An explicit private --outbox is required.")
    if action == "init":
        with local.locked_inbox(args.outbox, create=True):
            return base("initialized")
    if action in ("prepare", "export", "import-reply", "bind-sent") and not args.confirm:
        fail("Explicit --confirm required. Nothing written.")
    if action == "follow":
        if not 0 <= args.seconds <= 60:
            fail("Follow timeout must be 0–60 seconds.")
        deadline = time.monotonic() + args.seconds
        while True:
            with local.locked_inbox(args.outbox) as fd:
                result = status(*load(fd, local.request_id(args.id)))
            if result["state"] not in PENDING or time.monotonic() >= deadline:
                return result
            time.sleep(min(.1, max(0, deadline - time.monotonic())))
    with local.locked_inbox(args.outbox) as fd:
        if action == "draft":
            sender, recipient = mailbox(args.sender), mailbox(args.recipient)
            if sender == recipient:
                fail("Owner and Dot mailbox must differ.")
            data = body_bytes(body)
            rid, salt = str(uuid.uuid4()), os.urandom(16).hex()
            draft = local.envelope(rid, KINDS[0], salt=salt,
                                   bytes=len(data), date=format_datetime(datetime.now(timezone.utc)),
                                   **{"from": sender, "to": recipient})
            draft["digest"] = review_digest(draft, body)
            local.publish(fd, rid, KINDS[0], draft)
            return {**status(draft, None, None, None), "bytes": len(data), "preview": body}
        rid = local.request_id(args.id)
        draft, denied, prepared, imported, binding = load(fd, rid)
        result = status(draft, denied, prepared, imported, binding)
        if action == "show":
            return result
        if action == "deny":
            if prepared is not None:
                fail("Prepared draft cannot be recalled. No state changed.")
            if denied is None:
                denied = local.envelope(rid, KINDS[1], request_digest=draft["digest"])
                local.publish(fd, rid, KINDS[1], denied)
            return status(draft, denied, None, None)
        if action == "prepare":
            body_bytes(body)
            if (denied or len(body_bytes(body)) != draft["bytes"]
                    or not local.hash_value(args.request_digest)
                    or not hmac.compare_digest(args.request_digest, draft["digest"])
                    or not hmac.compare_digest(review_digest(draft, body), draft["digest"])):
                fail("Draft denied or payload differs from reviewed text. Nothing written.")
            candidate = local.envelope(rid, KINDS[2], request_digest=draft["digest"],
                                       body=body, message_digest=hash_bytes(render(draft, body)))
            if prepared is not None and prepared != candidate:
                fail("Different prepared draft already exists.")
            if prepared is None:
                local.publish(fd, rid, KINDS[2], candidate)
            return status(draft, None, candidate, imported, binding)
        if prepared is None:
            fail("No matching prepared mail draft.")
        if action in ("compose", "export") and binding is not None:
            fail("A selected Sent copy is already bound. Use show or import the reply.")
        if action == "compose":
            if imported is not None:
                fail("A reply is already imported. Do not compose the request again.")
            return {**result, "body": prepared["body"]}
        if action == "export":
            return render(draft, prepared["body"])
        if action in ("inspect-sent", "bind-sent"):
            if imported is not None and binding is None:
                fail("Cannot bind a Sent copy after an imported reply.")
            selected = parse_sent(draft, prepared, raw)
            candidate = local.envelope(rid, KINDS[4], request_digest=draft["digest"], **selected)
            if binding is not None and binding != candidate:
                fail("A different selected Sent copy is already bound. Nothing overwritten.")
            if action == "inspect-sent":
                return {**base("selected_sent_preview"), "id": rid,
                        "request_digest": draft["digest"], "from": draft["from"], "to": draft["to"],
                        "subject": subject(rid), "message_id": selected["message_id"],
                        "source_digest": selected["source_digest"], "body_digest": selected["body_digest"],
                        "preview": prepared["body"]}
            if not local.hash_value(args.source_digest) or not hmac.compare_digest(
                    args.source_digest, selected["source_digest"]):
                fail("Selected Sent copy differs from inspected bytes. Nothing written.")
            if binding is None:
                local.publish(fd, rid, KINDS[4], candidate)
            return status(draft, None, prepared, imported, candidate)
        if action in ("inspect-reply", "import-reply"):
            expected_thread = binding["message_id"] if binding else outbound_id(rid)
            selected = parse_reply(draft, raw, expected_thread)
            if binding is not None:
                selected["request_message_id"] = expected_thread
            candidate = local.envelope(rid, KINDS[3], request_digest=draft["digest"], **selected)
            if action == "inspect-reply":
                return {**base("selected_reply_preview"), "id": rid, "request_digest": draft["digest"],
                        "source_digest": selected["source_digest"], "body_digest": selected["body_digest"],
                        "reply_message_id": selected["message_id"], "request_message_id": expected_thread, "preview": selected["body"]}
            if not local.hash_value(args.source_digest) or not hmac.compare_digest(
                    args.source_digest, selected["source_digest"]):
                fail("Selected reply differs from inspected bytes. Nothing written.")
            if imported is not None and imported != candidate:
                fail("A different selected reply already exists. Nothing overwritten.")
            if imported is None:
                local.publish(fd, rid, KINDS[3], candidate)
            return status(draft, None, prepared, candidate, binding)
        fail("Unsupported mail action.")


def add_parser(sub):
    parser = sub.add_parser("mail", help="local mail draft and selected reply import; never sends")
    parser.add_argument("--outbox", help="explicit private absolute directory outside Git")
    actions = parser.add_subparsers(dest="mail_action", required=True)
    actions.add_parser("capabilities", help="local draft/import support and limits")
    actions.add_parser("init", help="create or validate the private outbox")
    draft = actions.add_parser("draft", help="review text from stdin and two explicit addresses")
    draft.add_argument("--from", dest="sender", required=True)
    draft.add_argument("--to", dest="recipient", required=True)
    for action in ("prepare", "export", "compose", "deny", "show", "inspect-sent", "bind-sent", "inspect-reply", "import-reply", "follow"):
        child = actions.add_parser(action)
        child.add_argument("id")
        if action in ("prepare", "export", "import-reply", "bind-sent"):
            child.add_argument("--confirm", action="store_true")
        if action == "prepare":
            child.add_argument("--request-digest", required=True)
        if action in ("import-reply", "bind-sent"):
            child.add_argument("--source-digest", required=True)
        if action == "follow":
            child.add_argument("--seconds", type=int, default=30)


def invoke(args, payload):
    """CLI boundary: no raw message to terminal, and no input echoed on error."""
    if args.mail_action in ("prepare", "export", "import-reply", "bind-sent") and not args.confirm:
        fail("Explicit --confirm required. Nothing written.")
    if args.mail_action == "export" and (args.json or sys.stdout.isatty()):
        fail("Export requires nonterminal stdout and no --json.")
    body = payload() if args.mail_action in ("draft", "prepare") else None
    raw = sys.stdin.buffer.read(RAW_LIMIT + 1) if args.mail_action in ("inspect-reply", "import-reply", "inspect-sent", "bind-sent") else None
    return run(args, body, raw)

"""Explicit local manual handoff; never sends, executes, or wakes anything."""
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import stat
import time
import uuid

LIMIT = 65536
FILE_LIMIT = 6 * LIMIT + 4096  # JSON escapes are at most six bytes per input byte.
TRANSPORT = "local-manual"
VERSION = 1
HEX = re.compile(r"[0-9a-f]{64}\Z")
SALT = re.compile(r"[0-9a-f]{32}\Z")
FLAGS = os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW


class LocalError(Exception):
    pass


def fail(message):
    raise LocalError(message)


def base(state):
    return {"schema": VERSION, "transport": TRANSPORT, "state": state,
            "remote_delivery": False, "automatic_wake": False,
            "authenticated_reply": False}


def capabilities():
    return {"schema": VERSION, "mock": True, "local_manual": True,
            "local_manual_requires_connected_computer_and_explicit_chat": True,
            "direct_dot_api": False, "automatic_wake": False,
            "email_transport": False, "codex_transport": False,
            "account_history_import": False}


def uid():
    return os.getuid()


def trusted_directory(info):
    sticky_root = info.st_uid == 0 and bool(info.st_mode & stat.S_ISVTX)
    return (stat.S_ISDIR(info.st_mode) and info.st_uid in (uid(), 0)
            and (not (info.st_mode & 0o022) or sticky_root))


def ordinary_private(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == uid()
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)


@contextlib.contextmanager
def locked_inbox(path, create=False):
    # Require an explicit, existing trusted parent. Anchor every operation to
    # directory descriptors, not path strings interpreted after validation.
    if not isinstance(path, str) or not path.startswith("/") or path == "/":
        fail("Inbox must be an explicit absolute non-root directory.")
    parts = path[1:].split("/")
    if any(p in ("", ".", "..") for p in parts):
        fail("Inbox path must not contain empty, dot or parent components.")
    os.umask(0o077)
    fd = os.open("/", FLAGS)
    try:
        for index, part in enumerate(parts):
            if not trusted_directory(os.fstat(fd)):
                fail("Inbox ancestors must be trusted directories.")
            try:
                os.stat(".git", dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                fail("Inbox must be outside Git checkouts.")
            last = index == len(parts) - 1
            if create and last:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
            next_fd = os.open(part, FLAGS, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        info = os.fstat(fd)
        if info.st_uid != uid() or stat.S_IMODE(info.st_mode) != 0o700:
            fail("Inbox must be owned by this user with mode 0700.")
        try:
            os.stat(".git", dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            fail("Inbox must be outside Git checkouts.")
        # Local Linux flock serializes compliant clients; no additional lock
        # file or socket is needed. Bound contention, releasing on exit.
        deadline = time.monotonic() + 2
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    fail("Inbox busy. Retry explicitly.")
                time.sleep(.025)
        yield fd
    finally:
        os.close(fd)


def request_id(value):
    try:
        parsed = uuid.UUID(value)
        if parsed.version != 4 or str(parsed) != value:
            raise ValueError
    except (ValueError, AttributeError, TypeError):
        fail("Invalid request ID.")
    return value


def filename(rid, kind):
    return request_id(rid) + "." + kind + ".json"


def canonical(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            fail("Invalid local envelope.")
        out[key] = value
    return out


def no_constant(_):
    fail("Invalid local envelope.")


def get(fd, rid, kind, optional=False):
    name = filename(rid, kind)
    try:
        path_fd = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
    except FileNotFoundError:
        if optional:
            return None
        fail("Expected local envelope is missing.")
    try:
        before = os.fstat(path_fd)
        if not ordinary_private(before) or not 0 < before.st_size <= FILE_LIMIT:
            fail("Unsafe or oversized local envelope.")
        data_fd = os.open("/proc/self/fd/" + str(path_fd), os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if os.fstat(data_fd) != before:
                fail("Local envelope changed during read.")
            data = bytearray()
            while len(data) <= FILE_LIMIT:
                chunk = os.read(data_fd, min(65536, FILE_LIMIT + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            after = os.fstat(data_fd)
            current = os.stat(name, dir_fd=fd, follow_symlinks=False)
            # Opening/reading may update atime, which is not a content change.
            metadata = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_nlink,
                                  s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            if (metadata(before) != metadata(after) or metadata(after) != metadata(current)
                    or len(data) != before.st_size or len(data) > FILE_LIMIT):
                fail("Local envelope changed during read.")
        finally:
            os.close(data_fd)
    finally:
        os.close(path_fd)
    try:
        value = json.loads(data.decode("ascii"), object_pairs_hook=pairs, parse_constant=no_constant)
        if not isinstance(value, dict) or canonical(value) != data:
            fail("Noncanonical local envelope.")
    except (ValueError, UnicodeError, RecursionError, TypeError):
        fail("Invalid local envelope.")
    return value


def publish(fd, rid, kind, value):
    # Write, sync, then create a final name without overwrite. Readers use the
    # same directory lock. A crash between link/unlink may leave a second link:
    # refuse it rather than guessing recovery or overwriting a completed file.
    target = filename(rid, kind)
    temp = ".pending-" + uuid.uuid4().hex
    data = canonical(value)
    if len(data) > FILE_LIMIT:
        fail("Local envelope exceeds storage bound.")
    tmp_fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=fd)
    try:
        with os.fdopen(tmp_fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, target, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        os.fsync(fd)
    finally:
        os.unlink(temp, dir_fd=fd)
        os.fsync(fd)


def body_bytes(body):
    if not isinstance(body, str):
        fail("Invalid local body.")
    try:
        data = body.encode("utf-8")
    except UnicodeError:
        fail("Invalid local body.")
    if not 0 < len(data) <= LIMIT:
        fail("Local body must be 1–65536 UTF-8 bytes.")
    return data


def checksum(body, salt=""):
    return hashlib.sha256(bytes.fromhex(salt) + body_bytes(body)).hexdigest()


def shape(value, rid, kind, fields):
    if (not isinstance(value, dict) or set(value) != {"schema", "id", "kind", *fields}
            or type(value["schema"]) is not int or value["schema"] != VERSION
            or value["id"] != rid or value["kind"] != kind):
        fail("Unsupported or inconsistent local envelope.")
    return value


def envelope(rid, kind, **fields):
    return {"schema": VERSION, "id": rid, "kind": kind, **fields}


def hash_value(value, pattern=HEX):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def load(fd, rid):
    draft = shape(get(fd, rid, "draft"), rid, "draft", {"salt", "digest", "bytes"})
    if (not hash_value(draft["salt"], SALT) or not hash_value(draft["digest"])
            or type(draft["bytes"]) is not int or not 0 < draft["bytes"] <= LIMIT):
        fail("Invalid local draft.")
    denied = get(fd, rid, "denied", True)
    req = get(fd, rid, "request", True)
    reply = get(fd, rid, "reply", True)
    if denied is not None:
        shape(denied, rid, "denied", {"request_digest"})
        if denied["request_digest"] != draft["digest"] or req is not None or reply is not None:
            fail("Conflicting local envelope state.")
    if req is not None:
        shape(req, rid, "request", {"body", "request_digest"})
        if (req["request_digest"] != draft["digest"]
                or len(body_bytes(req["body"])) != draft["bytes"]
                or not hmac.compare_digest(checksum(req["body"], draft["salt"]), draft["digest"])):
            fail("Request differs from reviewed local draft.")
    if reply is not None:
        shape(reply, rid, "reply", {"body", "request_digest", "body_digest"})
        if (req is None or reply["request_digest"] != draft["digest"]
                or not hash_value(reply["body_digest"])
                or not hmac.compare_digest(checksum(reply["body"]), reply["body_digest"])):
            fail("Response correlation or integrity check failed.")
    return draft, denied, req, reply


def run(args, body=None):
    action = args.local_action
    if action == "init":
        with locked_inbox(args.inbox, create=True):
            return base("initialized")
    if action in ("submit", "reply") and not args.confirm:
        fail("Explicit --confirm required. Nothing written.")
    if action in ("draft", "submit", "reply"):
        body_bytes(body)
    if action == "follow":
        if not 0 <= args.seconds <= 60:
            fail("Follow timeout must be 0–60 seconds.")
        deadline = time.monotonic() + args.seconds
        while True:
            result = inspect(args)
            if result["state"] != "awaiting_manual_reply" or time.monotonic() >= deadline:
                return result
            time.sleep(min(.1, max(0, deadline - time.monotonic())))
    with locked_inbox(args.inbox) as fd:
        if action == "draft":
            rid, salt = str(uuid.uuid4()), os.urandom(16).hex()
            draft = envelope(rid, "draft", salt=salt, digest=checksum(body, salt), bytes=len(body_bytes(body)))
            publish(fd, rid, "draft", draft)
            return {**base("draft"), "id": rid, "bytes": draft["bytes"], "preview": body}
        rid = request_id(args.id)
        draft, denied, req, reply = load(fd, rid)
        result = {**base("denied" if denied else "reply_available" if reply else
                        "awaiting_manual_reply" if req else "draft"), "id": rid,
                  "request_digest": draft["digest"]}
        if action == "submit":
            if denied:
                fail("Draft denied. Create a new draft.")
            if (len(body_bytes(body)) != draft["bytes"]
                    or not hmac.compare_digest(checksum(body, draft["salt"]), draft["digest"])):
                fail("Payload differs from reviewed draft. Nothing written.")
            if req is None:
                publish(fd, rid, "request", envelope(rid, "request", body=body,
                                                    request_digest=draft["digest"]))
            return {**result, "state": "reply_available" if reply else "awaiting_manual_reply"}
        if action == "deny":
            if req is not None:
                fail("Request already submitted locally; retraction unsupported.")
            if denied is None:
                publish(fd, rid, "denied", envelope(rid, "denied", request_digest=draft["digest"]))
            return {**result, "state": "denied"}
        if action == "read":
            if req is None:
                fail("No reviewed submitted request to read.")
            return {**result, "request": req["body"]}
        if action == "reply":
            if req is None or not hash_value(args.request_digest) or args.request_digest != draft["digest"]:
                fail("No matching reviewed request and digest. Nothing written.")
            proposed = envelope(rid, "reply", body=body, request_digest=draft["digest"], body_digest=checksum(body))
            if reply is not None and reply != proposed:
                fail("A different local reply already exists. Nothing overwritten.")
            if reply is None:
                publish(fd, rid, "reply", proposed)
            return {**result, "state": "reply_available", "body_digest": proposed["body_digest"]}
        if action == "show":
            return output(result, reply)
        fail("Unsupported local action.")


def output(result, reply):
    return dict(result, reply=reply["body"], body_digest=reply["body_digest"]) if reply else result


def inspect(args):
    with locked_inbox(args.inbox) as fd:
        rid = request_id(args.id)
        draft, denied, req, reply = load(fd, rid)
        return output({**base("denied" if denied else "reply_available" if reply else
                              "awaiting_manual_reply" if req else "draft"),
                       "id": rid, "request_digest": draft["digest"]}, reply)


def add_parser(sub):
    p = sub.add_parser("local", help="manual file handoff (no automatic wake or delivery)")
    p.add_argument("--inbox", required=True, help="explicit absolute private directory outside Git")
    actions = p.add_subparsers(dest="local_action", required=True)
    actions.add_parser("init", help="create or validate the private inbox")
    actions.add_parser("draft", help="preview stdin; save only digest and metadata")
    for action in ("submit", "deny", "read", "reply", "show", "follow"):
        child = actions.add_parser(action)
        child.add_argument("id")
        if action in ("submit", "reply"):
            child.add_argument("--confirm", action="store_true")
        if action == "reply":
            child.add_argument("--request-digest", required=True)
        if action == "follow":
            child.add_argument("--seconds", type=int, default=30)

"""Independent mock and local manual handoff; no network or credentials."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import unicodedata
import uuid
from datetime import datetime, timezone

LIMIT = 64 * 1024
VERSION = 1


class UserError(Exception):
    pass


class SafeArgumentParser(argparse.ArgumentParser):
    """Refuse parser errors without printing untrusted option/argument text."""

    def error(self, message):
        # argparse formats the original argv into its error before this
        # dispatch boundary. Never emit that diagnostic; nested parsers
        # inherit this class through add_subparsers' default parser_class.
        diagnostic = "Invalid command or arguments; use --help."
        if sys.argv[1:2] == ["--json"]:
            output = json.dumps({"error": diagnostic, "kind": "usage"})
        else:
            output = "dot-cli: " + diagnostic
        self.exit(2, output + "\n")


def clean(text):
    output = []
    for ch in text:
        if ch == chr(92):
            output.append(chr(92) * 2)
        elif unicodedata.category(ch)[0] in ("C", "Z") and ch != " ":
            output.append((chr(92) + "u" + format(ord(ch), "04x"))
                          if ord(ch) <= 0xffff else
                          (chr(92) + "U" + format(ord(ch), "08x")))
        else:
            output.append(ch)
    return "".join(output)


def payload():
    data = sys.stdin.buffer.read(LIMIT + 1)
    if not data or len(data) > LIMIT:
        raise UserError("Provide 1–65536 UTF-8 bytes on stdin.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise UserError("Input must be valid UTF-8.") from None


def digest(body, salt):
    return hashlib.sha256(bytes.fromhex(salt) + body.encode("utf-8")).hexdigest()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def private(path, directory):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600)
            or (not directory and info.st_nlink != 1)):
        raise UserError("State path is not a private user-owned directory/file.")


def trusted_state_chain(path):
    """Check each directory before descending; never follow symlink ancestors.

    A different local UID must not be able to rename a validated directory.
    Root-owned sticky directories (such as /tmp) protect their root/current-user
    owned children. Root and the current UID are trusted, not other local users.
    """
    if not path.is_absolute() or ".." in path.parts:
        raise UserError("XDG_STATE_HOME must be absolute without parent traversal.")
    uid = os.getuid()
    for directory in (*reversed(path.parents), path):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            # Only create under an already validated ancestor. An untrusted
            # process racing creation under a sticky directory cannot pass the
            # subsequent owner/type validation.
            try:
                directory.mkdir(mode=0o700)
            except FileExistsError:
                pass
            info = directory.lstat()
        sticky_root = info.st_uid == 0 and bool(info.st_mode & stat.S_ISVTX)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, uid)
                or (info.st_mode & 0o022 and not sticky_root)):
            raise UserError("State ancestors must be trusted directories, not symlinks or writable by others.")
        # A .git file as used by worktrees also counts; do not follow links.
        if os.path.lexists(directory / ".git"):
            raise UserError("State must be outside Git checkouts.")


def connect():
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    os.umask(0o077)
    trusted_state_chain(root)
    info = root.lstat()
    if info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise UserError("XDG state root must be owned by the user and not writable by others.")
    path = root / "dot-cli"
    trusted_state_chain(path)
    private(path, True)
    db = path / "requests.sqlite3"
    fd = os.open(db, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    os.close(fd)
    private(db, False)
    conn = sqlite3.connect(db, timeout=5, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            conn.execute("""CREATE TABLE requests(
                  id TEXT PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL,
                  salt TEXT NOT NULL, digest TEXT NOT NULL, bytes INTEGER NOT NULL,
                  state TEXT NOT NULL CHECK(state IN ('draft','mock_sent','denied')),
                  receipt TEXT UNIQUE,
                  CHECK((state = 'mock_sent') = (receipt IS NOT NULL))
                  )""")
            conn.execute("PRAGMA user_version=1")
        elif version != VERSION:
            raise UserError("Unsupported state schema version.")
        conn.commit()
        return conn
    except BaseException:
        conn.close()
        raise


def record(conn, request_id):
    try:
        if str(uuid.UUID(request_id)) != request_id:
            raise ValueError
    except ValueError:
        raise UserError("Invalid request ID.") from None
    row = conn.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    if row is None:
        raise UserError("Unknown request ID.")
    return row


def public(row):
    return {"schema": VERSION, "transport": "mock", "remote_delivery": False,
            **{k: row[k] for k in ("id", "created", "updated", "bytes", "state", "receipt")}}


def run(args, conn):
    if args.command == "draft":
        body = payload()
        rid, salt, now = str(uuid.uuid4()), os.urandom(16).hex(), stamp()
        conn.execute("INSERT INTO requests VALUES (?,?,?,?,?,?,?,?)",
                     (rid, now, now, salt, digest(body, salt), len(body.encode()), "draft", None))
        return {**public(record(conn, rid)), "preview": clean(body)}
    if args.command in ("status", "tasks"):
        return {"schema": VERSION, "transport": "mock", "remote_delivery": False,
                "requests": [public(row) for row in conn.execute(
                    "SELECT * FROM requests ORDER BY created DESC, id DESC LIMIT 100")]}
    row = record(conn, args.id)
    if args.command == "show":
        return public(row)
    if args.command == "send":
        if not args.confirm:
            raise UserError("Send requires --confirm after reviewing the draft. Nothing sent.")
        body = payload()
        if not hmac.compare_digest(digest(body, row["salt"]), row["digest"]):
            raise UserError("Payload differs from reviewed draft. Nothing sent.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = record(conn, args.id)
        state = row["state"]
        if args.command == "send":
            if state == "denied":
                raise UserError("Draft denied. Create a new draft to reconsider.")
            if state == "draft":
                conn.execute("UPDATE requests SET state='mock_sent',receipt=?,updated=? WHERE id=?",
                             (str(uuid.uuid4()), stamp(), args.id))
        elif args.command == "deny":
            if state == "mock_sent":
                raise UserError("Mock send already recorded; cannot deny.")
            if state == "draft":
                conn.execute("UPDATE requests SET state='denied',updated=? WHERE id=?",
                             (stamp(), args.id))
        saved = public(record(conn, args.id))
        conn.commit()
        return saved
    except BaseException:
        conn.rollback()
        raise


def main():
    parser = SafeArgumentParser(prog="dot-cli", description="Mock and local manual handoff; never sends externally.")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("draft", help="preview bounded UTF-8 stdin; retain metadata only")
    for command in ("show", "deny", "send"):
        p = sub.add_parser(command)
        p.add_argument("id")
        if command == "send":
            p.add_argument("--confirm", action="store_true")
    for command in ("tasks", "status"):
        sub.add_parser(command)
    from . import local
    local.add_parser(sub)
    from . import mail
    mail.add_parser(sub)
    sub.add_parser("capabilities", help="report supported local features without opening any state")
    args = parser.parse_args()
    if args.command == "capabilities":
        print(json.dumps(local.capabilities(), ensure_ascii=True, indent=None if args.json else 2))
        return 0
    if args.command == "mail":
        try:
            result = mail.invoke(args, payload)
            if isinstance(result, bytes):
                sys.stdout.buffer.write(result)
                return 0
        except (UserError, local.LocalError, mail.MailError, OSError, ValueError,
                TypeError, RecursionError, OverflowError) as exc:
            msg = str(exc) if isinstance(exc, (UserError, local.LocalError, mail.MailError)) else "Mail draft/import error; check the input and private outbox."
            print(json.dumps({"error": msg, "transport": mail.TRANSPORT}) if args.json else msg, file=sys.stderr)
            return 1
        if not args.json:
            print("MAIL DRAFT/SELECTED IMPORT ONLY — no send, mailbox access or authenticated reply")
        print(json.dumps(result, ensure_ascii=True, indent=None if args.json else 2))
        return 2 if args.mail_action == "follow" and result["state"] == "prepared_not_sent" else 0
    if args.command == "local":
        try:
            if args.local_action in ("submit", "reply") and not args.confirm:
                raise local.LocalError("Explicit --confirm required. Nothing written.")
            body = payload() if args.local_action in ("draft", "submit", "reply") else None
            result = local.run(args, body)
        except (UserError, local.LocalError, OSError, ValueError, RecursionError) as exc:
            msg = str(exc) if isinstance(exc, (UserError, local.LocalError)) else "Local inbox error; check path, ownership and envelope integrity."
            print(json.dumps({"error": msg, "transport": local.TRANSPORT}) if args.json else msg, file=sys.stderr)
            return 1
        if not args.json:
            print("LOCAL MANUAL HANDOFF ONLY — no remote delivery, automatic wake or authenticated reply")
        print(json.dumps(result, ensure_ascii=True, indent=None if args.json else 2))
        return 2 if args.local_action == "follow" and result["state"] == "awaiting_manual_reply" else 0
    try:
        conn = connect()
        try:
            result = run(args, conn)
        finally:
            conn.close()
    except (UserError, OSError, sqlite3.Error, ValueError) as exc:
        msg = str(exc) if isinstance(exc, UserError) else "Local state/input error; check permissions and try again."
        print(json.dumps({"error": msg, "transport": "mock"}) if args.json else msg, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=True))
    else:
        print("MOCK ONLY — no remote delivery")
        print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

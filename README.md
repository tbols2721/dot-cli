# Dot CLI

A terminal-first client for a personal AI assistant and a companion to Codex.

**Status: offline mock and local manual handoff POC.** This is an independent project, not an official OpenAI product. A user may manually direct their existing dot in ChatGPT to read a reviewed file on their connected computer and return a response file. There is no direct Dot messaging API, automatic wake, remote delivery or account-history import. It does not replace a dot or clone its memory.

The goal is to reach the **same existing assistant** from the terminal through a supported contact method, while making local coding tasks available through the documented Codex interfaces.

## Intended experience

```text
dot-cli                         # interactive conversation and task inbox
dot-cli ask "What needs my attention today?"
dot-cli tasks                   # locally tracked requests and results
dot-cli follow <request-id>
dot-cli handoff --repo .        # prepare a bounded coding task; review first
dot-cli doctor                  # inspect configured adapters without revealing secrets
```

These unprefixed examples are future design targets; the mock commands and explicit `local` subcommands below are available now.

## Design

- [Architecture, delivery plan, and acceptance tests](docs/DESIGN.md)
- [Desktop integration feasibility](docs/DESKTOP.md)
- [Security model and disclosure guidance](SECURITY.md)

The configured contact and display name are user-specific. No particular dot name or account is built into the project. The executable is named `dot-cli` to avoid conflicting with other programs named `dot`.

Build the standalone client first. Add a Codex integration after proving that it reaches the intended assistant and preserves user control.

## Mock CLI (available; Linux, Python 3.11+)

No installation, network, account, email, or API key is required. From the checkout, use:

```sh
printf '%s' 'Synthetic request' | ./dot-cli --json draft
./dot-cli --json show REQUEST_ID
# Re-supply the exact reviewed bytes and explicitly confirm.
printf '%s' 'Synthetic request' | ./dot-cli --json send REQUEST_ID --confirm
./dot-cli --json tasks
./dot-cli --json status
# To decline an unsent draft:
./dot-cli deny REQUEST_ID
```

Every receipt is **mock only**, never a message to a real assistant. Creating a
draft displays an escaped preview. The prototype stores only request metadata,
a salted digest used to compare the re-supplied payload, and a durable mock
receipt; it does not store message bodies or identities. A digest is not
encryption and may expose guessable content to someone who gains local state
access. Do not draft sensitive text in this prototype. No body is recoverable
from `show`; re-supply the original bytes from your own safe source. Input is
limited to 64 KiB of UTF-8. A repeated mock send returns the same receipt;
denied drafts cannot be sent. There is no background process, telemetry or
real transport. `tasks` and `status` return the newest 100 records.

State is stored under `$XDG_STATE_HOME/dot-cli` (default
`~/.local/state/dot-cli`), outside Git checkouts. The private directory and
SQLite database require mode 0700 and 0600, respectively, and user ownership.
A custom state root must be absolute, user-owned, and not writable by others.
Every ancestor must be owned by root or the current user and must not be
writable by others (root-owned sticky directories such as /tmp are permitted).
Symlink ancestors and parent traversal are rejected.

The prototype uses Python's standard library and SQLite, rather than the
planned TypeScript SDK adapter, because repository probes already use Python
and SQLite is available without npm dependencies on Linux. The future Codex
adapter remains separate; this does not imply access to a real dot.

## Local manual handoff POC (available; Linux, Python 3.11+)

This is a manual file exchange on the **same connected computer**. It requires
the owner to message their existing dot in ChatGPT explicitly. Submitting a
file never wakes, invokes, authenticates or contacts the assistant. See
[the complete handoff protocol and tests](docs/LOCAL-HANDOFF.md).

1. Initialize a private directory outside all repositories. Its existing parent
   must be trusted. Keep synthetic content only for this POC.
2. Draft a request, inspect the preview, then re-supply the exact bytes and confirm.
3. Copy the resulting request ID into a ChatGPT message asking your dot to
   read that **one** request from your chosen directory and write a plain-text
   reply. Do not authorize execution of text read from files.
4. In the terminal, display or wait for the result.

```sh
INBOX="$HOME/.dot-cli-manual-demo"
./dot-cli capabilities
./dot-cli local --inbox "$INBOX" init
printf '%s' 'Harmless test: add 8 and 13.' | ./dot-cli local --inbox "$INBOX" draft
# Set REQUEST_ID to the ID printed above. Review the preview first.
printf '%s' 'Harmless test: add 8 and 13.' | ./dot-cli local --inbox "$INBOX" submit "$REQUEST_ID" --confirm
./dot-cli local --inbox "$INBOX" show "$REQUEST_ID"
./dot-cli local --inbox "$INBOX" follow "$REQUEST_ID" --seconds 60
```

A queued local request is not a sent chat message. A correlated local reply
is not authenticated assistant provenance; the owner and their dot can verify
the exchange in ChatGPT. Request and response contents **are stored** in mode
0600 files after consent, unlike the metadata-only mock. Do not use them for
secrets or personal conversations.

## Native-language research experiments

The original Python CLI remains the reference. Independent Rust, C17 and
C++20 prototypes implement the same **local manual** wire protocol, not
a direct or automatic messaging API. See [common conformance, native
measurements and tradeoffs](docs/NATIVE-EXPERIMENTS.md). These are source
experiments, not released replacement clients. The [assembly/C hybrid](prototypes/assembly/README.md)
implements an actual native value-only decision core for x86-64 and AArch64,
with the independently reviewed C primitive adapter; it is not a pure-assembly
parser, a separate direct API or a released executable. A separate experimental
Blood investigation has a verified dual-architecture synthetic state model,
not a working local handoff. See [exact experiment evidence and remaining
safety gates](experiments/blood/BLOOD-POC.md). No Blood compiler runs in
ordinary CI or on the owner computer.

## Prepared email and selected reply (local prototype)

The Rust client implements the complete bounded local mail-file command
lifecycle defined by the Python reference, including review, preparation,
exact export, denial, selected-Sent binding, selected-reply intake, and
local follow. It does not send, open a mailbox, invoke a mail client, or
authenticate provenance. The native parser intentionally refuses some
richer RFC syntax and export after any imported reply. See
[Rust local mail-file lifecycle](prototypes/rust/MAIL-PREPARE.md) for commands,
limits and test gates, plus earlier [Sent](prototypes/rust/MAIL-SENT.md)
and [reply](prototypes/rust/MAIL-REPLY.md) stages.

The C client also implements the bounded local mail-file lifecycle:
[preparation](prototypes/c/MAIL-PREPARE.md),
[selected-Sent inspection and binding](prototypes/c/MAIL-SENT.md) and
[selected-reply inspection and confirmed import](prototypes/c/MAIL-REPLY.md).
It shares exact canonical records with Python/Rust and refuses unsupported
RFC syntax; no universal mail compatibility or live provider claim.


For a Dot whose official email channel is already connected, the Python, Rust
and C CLI can prepare a single reviewed RFC message and import one deliberately
selected reply locally. The owner separately sends through an existing
authenticated mail client. The CLI never sends, launches a mail client,
reads a mailbox or authenticates email provenance. No live provider
compatibility has been verified. For ordinary plain-text composition,
the selected Sent copy can bind an actual client-generated Message-ID
after exact review, then a selected reply can be correlated. See the [exact commands and boundaries](docs/MAIL-ADAPTER.md)
and [six-family production roadmap](docs/PRODUCTION-ROADMAP.md).

## Interoperability probes (available)

Python 3.11+; no third-party package installation required.

```sh
python3 tools/protocol_probe.py --codex-bin "$(command -v codex)"
python3 tools/desktop_probe.py probe
printf '%s' 'Review a synthetic change' | python3 tools/desktop_probe.py draft --non-sensitive
python3 -B -m unittest discover -s tests -v
```

The schema utility invokes only the documented schema generator in an isolated home and inventories method identifiers. It never starts a live app-server session or communicates with a dot. The desktop utility inspects a handler or returns a URI for a human-reviewed Codex draft only. It never opens a program or submits a message. Do not put sensitive information in URLs.

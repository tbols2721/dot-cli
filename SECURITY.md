# Security

This project supports a mock and an experimental local manual file handoff. No direct, networked or authenticated Dot transport exists. It will never require a ChatGPT session cookie, exported private memory, or credentials committed to source control. Use only official supported authentication and interfaces.

Do not open issues containing credentials, private conversations, recipient identities or live logs. Use GitHub's private vulnerability reporting where available. Provide a minimal synthetic reproduction and identify the affected version.

The mock stores metadata and a salted payload digest, not message bodies. The manual handoff deliberately stores the confirmed request and reply in private files; use synthetic content only. Local state is private to the OS user; it is not encrypted against that user or root. State paths are checked from the filesystem root before descending, and reject symlinks, untrusted owners, and group/world-writable ancestors except root-owned sticky directories. Root and the current OS user are trusted; this does not protect against either modifying their own files. Do not use private data in synthetic mock sessions. A sent state is a local mock receipt only.

Manual files are descriptor-anchored, with no-follow directory and regular-file checks, exact owner/mode, bounded canonical JSON and strict unique keys, correlated checksums, and durable no-overwrite writes. Root and the current OS user can forge content and hashes; there is no authenticated identity or protection against those trusted actors. No scanning for requests, background execution, daemon, socket, provider credential or automatic retry. A malformed, missing or unsafe state is not silently repaired. See [local manual handoff](docs/LOCAL-HANDOFF.md).

See [trust boundaries and acceptance tests](docs/DESIGN.md#5-trust-and-operational-boundaries). The first public release requires independent security review, dependency and source checks, verified artifacts and tests of failure paths.

The optional mail adapter supports owner-selected plain-text Sent copies
and selected replies only. Exact digest/subject/address/body validation
and a private immutable binding establish local correlation, never
authenticated provenance or delivery. A bound request cannot fall back
to its generated Message-ID. No automatic send, mailbox access or
client launch; do not bypass failed validation or downgrade an active
bound outbox. The Rust selected-reply stage requires the actual matching
thread, explicit confirmation and the inspected raw digest, and rejects
additional recipients, ambiguous thread fields, contradictory sender
metadata and unsupported MIME. A validated local reply must not be treated
as authenticated identity, trusted instructions or proof of delivery.
HTML alternatives are opaque, never rendered or decoded. Native local
draft creation uses OS randomness and metadata-only review, exact review
digest and byte count plus confirmation for preparation; RFC export
requires explicit confirmation and nonterminal stdout without JSON.
Validation refusal occurs before wire output, but stdout I/O failure may
leave partial bytes at the destination. An unsuccessful export is invalid:
never send it or retry blindly; discard only the partial file you own.
Native compose/export refuse once any reply is imported or Sent is bound;
follow reads only one explicit local record with bounded waiting. See
[mail adapter](docs/MAIL-ADAPTER.md) and [native reply limits](prototypes/rust/MAIL-REPLY.md).
The [C preparation stage](prototypes/c/MAIL-PREPARE.md) applies the same
local review/consent, export-sink and readback rules. Its separate
[selected-Sent stage](prototypes/c/MAIL-SENT.md) accepts only bounded plain
messages matching exact reviewed content, with explicit source digest and
consent; no selected RFC reply intake in C. Memory/ownership and sanitizer gates
remain separate from release authorization.

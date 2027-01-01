# Security

This project is in the mock-only prototype phase. No real transport exists. It will never require a ChatGPT session cookie, exported private memory, or credentials committed to source control. Use only official supported authentication and interfaces.

Do not open issues containing credentials, private conversations, recipient identities or live logs. Use GitHub's private vulnerability reporting where available. Provide a minimal synthetic reproduction and identify the affected version.

The CLI stores metadata and a salted payload digest, not message bodies. Local state is private to the OS user; it is not encrypted against that user or root. State paths are checked from the filesystem root before descending, and reject symlinks, untrusted owners, and group/world-writable ancestors except root-owned sticky directories. Root and the current OS user are trusted; this does not protect against either modifying their own files. Do not use private data in synthetic mock sessions. A sent state is a local mock receipt only.

See [trust boundaries and acceptance tests](docs/DESIGN.md#5-trust-and-operational-boundaries). The first public release requires independent security review, dependency and source checks, verified artifacts and tests of failure paths.

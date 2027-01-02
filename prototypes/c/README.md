# C local-manual experiment

The separate [native C prepared-request stage](MAIL-PREPARE.md) supports
local mail draft/prepare/compose/export/deny/show/follow and validated
readback. The [native selected-Sent stage](MAIL-SENT.md) adds inspect/bind
of a deliberately selected plain message. The
[native selected-reply stage](MAIL-REPLY.md) adds inspect/import of one
selected reply with exact thread correlation, explicit consent and bounded
plain-text/alternative MIME. This completes the scoped local-file mail
lifecycle, not remote access or universal mail parsing. The existing
local-manual contract remains unchanged.

Independent C17 implementation of the reviewed Python manual protocol, not a
direct or automatic Dot transport. This binary implements `capabilities` and
the `local` commands in [the protocol](../../docs/LOCAL-HANDOFF.md).
It explicitly reports `mock: false`. All three delivery/authentication flags
remain false. No network, credentials, remote API, process execution, watcher,
or automatic message forwarding. Use only a dedicated synthetic inbox.
The Python implementation remains the reference; no replacement is intended.

## Build and verify

Linux, C17 compiler, Make, pkg-config, Jansson 2.14+ and OpenSSL 3 EVP.
Use your distribution's authenticated development dependencies. For a normal
development environment with installed headers:

```sh
make -C prototypes/c
prototypes/c/dot-cli-c --json capabilities
```

The POC uses Jansson's strict duplicate-key rejection, UTF-8 checking and
bounded canonical ASCII JSON serialization. Only genuine JSON escape hex
digits and raw DEL are normalized to match Python's canonical format. Hashing
uses OpenSSL EVP SHA-256, not a local cryptographic primitive; request
comparisons use CRYPTO_memcmp, UUIDv4 and salt use Linux getrandom.
The Jansson license is MIT; OpenSSL 3 is Apache-2.0. No dependency code is
vendored, and their licenses do not change the repository's licensing choice.
See [Jansson source and API](https://github.com/akheron/jansson/tree/v2.14),
[OpenSSL EVP digest documentation](https://docs.openssl.org/3.5/man3/EVP_DigestInit/).

Verified local x86_64 Debian 13 environment: GCC14.2, Jansson runtime
`libjansson4 2.14-2+b3`, OpenSSL3.5.10. The matching Debian
`libjansson-dev_2.14-2+b3_amd64.deb` was retrieved from the authenticated
Debian trixie package index with SHA-256
`393a2e3e20626a20f3b8566a7ff667c51371baae8753a4e9f6d387d41d9ee195`.
Only its headers were extracted into an isolated owner-controlled scratch
directory; no package was installed, no maintainer script was run, and no
source/header/binary from that package is checked into this repo. A local
build uses `CPPFLAGS=-I<extracted>/usr/include LDLIBS="-l:libjansson.so.4 -lcrypto"`
when the matching runtime already exists.

Compile warning-as-error and linker hardening are in Makefile. For synthetic
tests additionally build using `-fsanitize=address,undefined
-fno-omit-frame-pointer -O1 -g`, with the same dependency linkage. Run
one independent native binary per language against the shared conformance
harness, with a reviewed Python reference and dedicated disposable paths.
Do not run against a real owner's inbox. Host CI and cross-architecture
results are separate from local validation.

## Resource ownership and failure boundaries

- Directory descriptors are opened with `openat`, O_NOFOLLOW and O_DIRECTORY;
  trusted ancestors and exact final mode/owner checked before a bounded flock.
- Regular records are opened with O_PATH and reopened through the same
  procfs descriptor, checking metadata and identity before and after a
  bounded read, including exact current directory entry.
- The canonical parser validates exact field sets, types, byte counts, UUIDs,
  schema and digests. Corrupted/conflicting/id-mismatched envelopes fail;
  duplicate replies never overwrite. A draft's byte count must match the
  actual confirmed body before a new request can be published.
- C requires explicit cleanup of descriptors, buffers, Jansson references,
  and EVP context on every error path. The cleanup labels are intentionally
  close to their allocations; C++ uses RAII for the same mechanism.
- Exclusive temporary file, full write, fsync, link-no-replace, directory
  sync, unlink and final sync. A crash can leave an orphan or multi-link
  record; stop and inspect. No automatic repair, retention or secure erase.

The mode checks do not defend against root/current-user software, malicious
same-UID modification, ACL mount-policy deviations, or nonlocal filesystems.
Checksums are integrity/correlation only; never authentication. A bounded
follow may incur the final two-second directory lock acquisition.

### Earlier baseline measurement (x86_64)

Normal and ASan/UBSan binaries passed all seven shared synthetic conformance
groups, including both directions of Python interoperability, exact maximum
NUL payload, links/FIFO/corruption and concurrent duplicate reply. Direct
C/C++ round trips also passed all seven groups. Each benchmark samples 20
fresh processes, no disk-cache flush, using the shared small native launcher
to avoid inheriting Python's memory high-water mark. Measured median wall
time / CPU / peak RSS: Python capabilities 19.831 / 19.794 ms / 22556 KiB,
C capabilities 0.631 / 0.605 ms / 5576 KiB; Python show
20.358 / 20.303 ms / 22908 KiB, C show 1.429 / 1.407 ms / 7224 KiB.
These are local synthetic startup costs, not overall product latency or
proof of security. Physical or remote transport is not part of this POC.

## Production-readiness follow-up

See [production promotion gates](PRODUCTION.md) for the hardened native
ELF policy, independently exercised adversarial fixture groups, retained
resource/consent boundaries and separately proposed mail helper design.
The hardening candidate passed all 8 common and 9 extended groups on
native x86-64 and AArch64, for both normal and separately built ASan/UBSan
binaries, plus normal ELF verification. Integrated CI and release
acceptance remain required; this is still a local-manual prototype.

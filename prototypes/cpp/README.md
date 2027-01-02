# C++ local-manual experiment

An independent C++20 implementation of the same reviewed Python local-manual
handoff protocol. The Python reference remains untouched. This binary supports
only `capabilities` and `local` commands in
[the protocol](../../docs/LOCAL-HANDOFF.md), reports `mock: false`, and always
sets remote delivery, automatic wake and authenticated reply false.
It has no network, API agent, credentials, watcher, automatic request
execution, or remote-message facility. Operate only on disposable,
owner-chosen synthetic inboxes.

## Build

Linux, C++20 compiler, Make, pkg-config, Jansson 2.14+ and OpenSSL 3.
Use authenticated distribution dependencies for a normal development system.

```sh
make -C prototypes/cpp
prototypes/cpp/dot-cli-cpp --json capabilities
```

Jansson supplies duplicate-key rejection, UTF-8 and ASCII JSON encoding.
A narrow normalization of genuine Unicode escape hex digits and DEL gives
byte-equal Python canonical files; literal escaped backslashes remain
literal. OpenSSL EVP provides SHA-256 and CRYPTO_memcmp compares digests;
Linux getrandom provides UUIDv4 entropy and request salt. No private crypto
implementation or third-party code is vendored. Jansson is MIT and
OpenSSL 3 Apache-2.0; this does not change any repository license decision.
See [Jansson v2.14](https://github.com/akheron/jansson/tree/v2.14),
[OpenSSL EVP digest](https://docs.openssl.org/3.5/man3/EVP_DigestInit/).

Verified x86_64 Debian 13: GCC/G++14.2, Jansson runtime
`libjansson4 2.14-2+b3`, OpenSSL3.5.10. The matching Debian
`libjansson-dev_2.14-2+b3_amd64.deb` came from authenticated trixie index:
SHA-256
`393a2e3e20626a20f3b8566a7ff667c51371baae8753a4e9f6d387d41d9ee195`.
Only header extraction in an isolated owner-controlled scratch was used;
no package installation, system change or maintainer script. Build against
the existing runtime in that case with
`CPPFLAGS=-I<extracted>/usr/include LDLIBS="-l:libjansson.so.4 -lcrypto"`.
No dependency files or binaries reside in tracked source.

## Resource acquisition is initialization (RAII)

Move-only Fd closes the owned descriptor on every exception and normal return;
a checked close is used before durable publication. Jansson and OpenSSL
objects use unique_ptr with exact library cleanup functions. std::string owns
bounded buffers. The Pending class removes only the temporary name it
exclusively created on exception, never final names. The directory lock
releases when the owning descriptor closes. The C implementation uses
explicit cleanup labels instead; RAII reduces manual cleanup paths but
does not by itself prove memory or filesystem safety.

The filesystem path is resolved stepwise via openat/O_NOFOLLOW and anchored
directory descriptors; all ancestors must be trusted, end directory private
0700, records exact mode0600 and single link. O_PATH validates regular
objects before procfs reopen, with inode, identity, content size and
timestamps checked before/after a bounded read. Refuses ambiguous JSON,
extra fields and incorrect IDs, schema, checksums, body count, ownership,
type and link count. Confirmed draft bytes are checked before publication.
fsync/link-no-replace/fsync/unlink/fsync prevents replacing an existing
reply. Orphan or multiple-link crash outcomes stop rather than silently
repair. No auto-retention/secure erase/encryption.

Trust the OS user/root and local filesystem; checksums are correlation and
integrity, not authentication. Follow is limited to 0–60 seconds plus at
most final two-second lock acquisition. No deployment, physical device or
automatic transport verified.

## Earlier baseline synthetic evidence

Normal G++ warnings-as-errors build + linker hardening, ASan/UBSan
synthetic build, and shared seven-group conformance against Python all pass.
Direct C/C++ interoperability also passes all seven (bidirectional records,
maximum-size NUL input, tampering/links/FIFO, concurrent identical reply).
Build the sanitizer variant with `-fsanitize=address,undefined -O1 -g
-fno-omit-frame-pointer` and the same libraries.

Corrected native-launcher benchmark, 20 fresh processes per operation:
Python median wall/CPU/RSS capabilities 19.931/19.891 ms/22464 KiB;
C++ 1.012/0.995 ms/7844 KiB. Python show 19.874/19.826 ms/23070 KiB;
C++ 1.663/1.634 ms/9436 KiB. No disk-cache flush; synthetic startup
overhead only, not real product traffic. C and C++ dynamic library
initialization costs vary by host. Cross-architecture and CI validation
must be separately recorded.

## Production-readiness follow-up

The production-hardening candidate adds stack-clash protection and explicit
nonexecutable stack to the existing warnings-as-errors, PIE, fortified,
RELRO/immediate binding build. C++ refuses malformed double-sign timeout
tokens such as `+-0` rather than dropping a leading sign and accepting a
different value. Use canonical decimal timeout tokens 0 through 60;
duplicate and ambiguous options are refused. Exact common protocol and
new shared extended native acceptance were exercised on actual normal
and separately built ASan/UBSan Linux x86-64 and AArch64 binaries
(8/8 + 9/9 each). Native AArch64 used Ubuntu 24.04 GCC/G++ 13.3, matching
Jansson 2.14 headers and existing libjansson.so.4/libcrypto, without new
host package installation. Normal ELF verification showed native
ET_DYN/PIE, nonexecutable stack, RELRO/NOW, expected dependencies,
no RPATH/RUNPATH and stack-protection import. Integrated CI and release
acceptance remain required. No real transport,
published executable or production mail identity is claimed. A separate
reviewed shared mail helper may eventually be selected explicitly;
never disguise that hybrid as an independent native RFC/MIME parser.

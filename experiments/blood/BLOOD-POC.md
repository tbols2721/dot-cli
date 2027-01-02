# Blood local-manual CLI research (not a working implementation)

## Decision

Do not execute or distribute a Blood binary yet. This is a researched,
source-only feasibility gate; it has no production implementation or performance
result. The parent project Python reference is the conformance oracle.

## Exact upstream provenance

* Compiler source: anomalyco/blood, v0.0.19, 2d107f137191b2c89b36998034017627a48fbf34.
* Official immutable release: https://github.com/anomalyco/blood/releases/tag/v0.0.19
* Linux x86_64 archive SHA-256: 1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8
* Linux arm64 archive SHA-256: 248d179c4d42c238a05ab8508b5de2c9ee32782290532274e8056393e46d1e90
* SHA256SUMS.txt SHA-256: 4239c925e789e1dfeb44410f66206391fb010a5b4da4722b37b9037a80002ae2

Release documentation identifies a private build pipeline, no byte-for-byte
reproducibility, and public Stage 2 checks on Linux x86_64 and macOS arm64.
No independent artifact authentication/attestation established by this
investigation. The digests establish consistency with the published release
metadata, not independent compiler trust. Linux requires glibc >=2.27 and
Clang >=16. x86_64 requires x86-64-v3 (AVX2/BMI2); arm64 archive is cross-built.
Upstream says version 0.x has no compatibility guarantee and native crypto/TLS
are not independently audited. Do not use Blood native crypto, TLS, network
services, compiler auto-updates, or external package installation for this POC.

## Conformance contract, not a service connection

Match the approved reference a75c540 and doc-only successor 2a21e8d; draft
PR4 feature/local-manual-handoff. Source is the authority when this summary
differs. Commands:

    dot-cli --json capabilities
    dot-cli --json local --inbox ABS init
    dot-cli --json local --inbox ABS draft
    dot-cli --json local --inbox ABS submit ID --confirm
    dot-cli --json local --inbox ABS deny ID
    dot-cli --json local --inbox ABS read ID
    dot-cli --json local --inbox ABS reply ID --request-digest HEX --confirm
    dot-cli --json local --inbox ABS show ID
    dot-cli --json local --inbox ABS follow ID --seconds 0..60

Bounded 1–65536 UTF-8 bytes on stdin for draft, submit and reply. Exact
canonical sorted ASCII JSON + newline. Exact UUIDv4 filename and matching
record ID. Separate draft, denied, request and reply JSON records. Salt
32 lowercase hex, request correlation digest SHA-256(raw salt bytes + body);
reply correlation digest SHA-256(body). This is correlation only, not
authentication. Outputs must preserve false remote_delivery, automatic_wake
and authenticated_reply. Exit 0 valid, 1 error JSON stderr, follow 2 awaiting.
No hidden background process, network, credentials, remote delivery or
official Dot CLI implication.

## Required platform primitives before implementing state writes

Blood 0.0.19 has explicit services and FFI. Documented generic Fs offers
read/write/open/list/exists and standard JSON encode/decode. Those are not
evidence of Linux descriptor-relative trusted-path security, strict duplicate
key rejection, canonical byte encoding, bounded file reading or non-overwrite
publication. See exact documentation:
* https://github.com/anomalyco/blood/blob/v0.0.19/skills/blood/SKILL.md
* https://github.com/anomalyco/blood/blob/v0.0.19/skills/blood/references/language.md
* https://github.com/anomalyco/blood/blob/v0.0.19/std/sys.blood
* https://github.com/anomalyco/blood/blob/v0.0.19/std/os.blood

Verify all of the following on the exact pinned version before adding
filesystem or digest support:
1. Walk each absolute path component through held directory descriptors with
   O_NOFOLLOW/O_DIRECTORY and ownership/writable-mode policy identical to
   reference; no pathname check-then-open race.
2. Open read entries relative to held directory descriptor, reject symlinks,
   hardlinks, FIFO/device and wrong ownership/mode before blocking or reading,
   recheck inode identity, strict bounded raw read and UTF-8.
3. Exclusive no-overwrite publication using reference-equivalent directory
   relative primitives, fsync and cleanup. No generic Fs.write replacement.
4. Kernel cryptographic randomness for UUID/salt, vetted external library for
   SHA-256 only, e.g. OpenSSL EVP pinned and reviewed in an isolated native
   adapter. No handwritten replacement digest, no early-prealpha std.crypto.
5. Strict exact JSON schema, duplicate-member rejection, schema integer vs
   boolean, canonical escapes and length limits. Test bytes against Python
   reference; don't rely on generic derived JSON parser without proof.
6. Bounded stdin, timeout/poll contract, no echo of user bodies into errors,
   deterministic stdout/stderr/exit status and fail-closed resource errors.

A small C ABI adapter *may* be considered separately for descriptor-relative
filesystem safety and OpenSSL digest; that is a hybrid Blood/C build and must
be labeled in benchmarks. Do not make shell calls to substitute SHA-256;
do not outsource all state behavior to Python and call that native parity.

## Isolated build/review plan

A new, explicitly authorized disposable no-owner-data runner with no GitHub
token, credential mounts, host sockets or private network is required.
Fetch the immutable archive and checksum metadata with a reviewed downloader
outside the compiler sandbox. Independently authenticate distribution or
reproduce and review bootstrap as practical; verify hashes, bound archive
entries and size, reject unsafe member types and symlinks/traversal, extract
only into a unique temporary workspace. No pipe-to-shell installer, no
system/global install, no auto-downloads or updates. Lock egress off before
running the compiler. Use bounded CPU/memory/file limits and separately
discard build/runtime environment. Verify exact compiler version, build
capabilities-only, then pure protocol fixtures, then actual filesystem
primitives only after review. On both native Linux amd64 and arm64, run
the language-neutral reference conformance harness including cross-language
read/reply, malformed and duplicate JSON, bounded body, symlink/hardlink/FIFO,
race/no-overwrite, correlation mismatch, denied and pending follow.
A known-identical test environment with matched feature coverage, compiler
flags and workload is necessary before reporting timings or binary sizes;
do not compare an unsupported/bypassed Blood implementation with a full
Rust/C/C++ implementation.

## Current acceptance

Source/metadata investigation: completed. Independent compiler artifact
authentication and local execution: not established. Build amd64: NOT RUN.
Build arm64: NOT RUN. Conformance: NOT RUN. No binary or package fetched,
installed or executed. No production, remote integration, secrets, or
owner host configuration touched. Keep Blood in research rather than
claiming a fourth verified implementation.

## Narrow source experiment added

The experimental source implements only exact JSON capabilities and uniform
fail-closed local/other command refusal. It never reads input payloads,
creates an inbox, or writes an envelope; the capability output advertises
both mock and local_manual as false. It is intentionally not a conformant
client and not suitable for a performance comparison. The native Blood
unit cases exercise exact command dispatch; Python process tests assert
actual executable outputs and no state mutation. They do not substitute a
Python implementation. Synthetic archive tests exercise checksum, traversal,
duplicate, ancestor-file and nonregular type rejection.

The independently reviewable workflow proposal is limited to the exact
experiment branch, no PR or main trigger, GitHub-hosted Ubuntu native x86_64
and arm64 runners (see https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
No signing, credentials, install scripts, uploads or writes to repository
releases. Read-only checkout with persistence disabled; fetch checksum-locked
archive and validate all entries before extraction. Execute under distinct
nonprivileged user, clean environment, detached network and PID namespaces,
bounded execution; fail if environment cannot isolate. This is defense in
depth on a fresh public-runner VM, not an assertion of a fully verified
sandbox. No owner machine execution. The compiler and compiled executable
have NOT been run and native source is NOT yet compiler-validated.

## Meaningful native computation, still no real transport

The successor source adds a finite typed model rather than a refusal-only
skeleton. An explicit `--json experiment CASE` command selects one of 17
internally authored scenarios. It validates UUIDv4 and lower-hex correlation
token shape, compares an independently precomputed fixed synthetic digest,
checks consent and bounded modeled byte length, computes an accepted/refused
state transition, and roundtrips the internally generated typed fixture
through Blood's native derived JSON encoder/decoder. This never accepts
user JSON, files, payloads, digest or body-identity assertions. Digest bytes
and body identity flags are fixture inputs, not real SHA computation. The
model has no actual inbox and returns only explicitly synthetic results.
`local_manual` remains false and all genuine local actions remain refused.

The independent Python witness test uses a new empty mode-private temporary
inbox for each case with the actual reference CLI, compares accepted status
and observed post-operation state, and independently recomputes the fixed
synthetic checksum. Cases cover review consent, changed payload, deny,
deny after submission, reply without request, replay/idempotence, conflicting
reply, missing/wrong correlation, zero/limit/over-limit body, invalid UUID
and pending-follow. It passed 17 cases in reference-only mode; the native
actual comparison requires the disposable compiler run. No throughput
comparison with complete implementations.

### Possible later C boundary

Exact version language reference documents `extern service`, `@repr(C)`,
`@derive(abi.C)` and emitted C headers, and resource types `DirFd`/`Fd`
(https://github.com/anomalyco/blood/blob/v0.0.19/skills/blood/references/language.md).
That establishes potential FFI support, not a verified native adapter.
The independent C lead's candidate 8ba74e53c39943c09e6303df1369251384f32170
has CLI-local static functions and no stable reviewed ABI. Do not call it
through a shell or expose raw FDs/pointer lifetimes. If approved after its
independent review, design a separately versioned single-operation C ABI:
typed action and bounded length-delimited request buffers as inputs, caller
owned bounded JSON result buffer and exact result byte count/error code,
no retained pointers and no raw descriptor returned to Blood. C owns all
directory descriptors, locks, path checks, strict envelope parser, exclusive
publish and EVP SHA-256; all exits close resources. The caller must reject
invalid result length and strict parse of unexpected data. No environment
secrets or implicit inbox. Re-review refactoring and ABI ownership, and run
both native architectures and full cross-client tests with sanitizer/fuzz
where supported. It would be a Blood/C hybrid, not independent pure Blood
performance. No adapter is implemented or linked in this experiment.

### Superseding isolated runner proposal

The earlier distinct-UID namespace proposal is superseded by the separately
reviewable Docker-only protocol. The official Ubuntu multiarch base is pinned
to index SHA-256 `541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09`
([official Docker Hub index](https://hub.docker.com/layers/library/ubuntu/24.04?tab=layers)).
Trusted provisioning installs clang/lld/libc headers/Python from Ubuntu's
signed package archive; those package versions are not independently frozen,
so this is not a reproducible compiler comparison. Compiler image construction
copies only the validated archive and exact source, no harness, owner files,
reference code, token or socket. The compiler runs nonroot with immutable
source/toolchain/root filesystem, network none, no host bind mounts, default
seccomp, no-new-privileges, all capabilities dropped, CPU/memory/PID/time and
bounded output. Dedicated bounded tmpfs cache and 128 MiB internal tmpfs
named-volume output are its only intentional writable storage, not host
directory shares. The compiler container is removed before inspection or
runtime. A separate trusted runtime image (without Blood compiler) validates
the output inventory, regular-file type, link count, owner, short bounded
size, executable mode and exact native ELF architecture on a read-only
volume. The trusted VM harness runs each binary invocation in a fresh
read-only, nonroot, network-disabled container with no source/harness or
host mount, separately capped stdout/stderr and cleanup. Explicit JSON
duplicate keys, Boolean-vs-integer confusion and malformed outputs fail
the trusted oracle. No binary is executed by the VM host or published.
These are proposed controls, not a claim of tested container isolation.
The owner machine runs only the synthetic Python reference/supervisor,
archive/ELF metadata fixtures; actual Docker/compiler jobs require the
independently reviewed protected experiment branch and root authorization.

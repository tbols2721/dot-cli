# Rust local-manual and selected-mail prototype

**Research only, not installed or released.** This independently implements
protocol 1 in [the Python reference](../../docs/LOCAL-HANDOFF.md). It does
not implement the mock, email transport, Codex adapter, provider identity or automatic
wake. Its bounded native mail-file lifecycle creates and reviews native
drafts, prepares/exports/denies, binds selected Sent copies, imports selected
replies and reads/follows explicit local records. See [preparation and full
local contract](MAIL-PREPARE.md), [Sent-stage implementation](MAIL-SENT.md)
and [reply-stage implementation](MAIL-REPLY.md). No credentials, sockets, network calls, shell execution, remote
delivery or account-history access. The existing Python CLI remains intact.

## Build and use

Linux x86-64 or AArch64, declared minimum Rust 1.88 (actual tests used
1.97.1 and 1.100.0 respectively; the minimum itself is not yet tested). Build in an isolated checkout and use isolated Cargo and target
directories. Keep actual inbox directories private, outside any Git
checkout. No system installation is required. Use already installed trusted
toolchains; do not execute arbitrary downloaded installers.

```sh
cargo fetch --locked --manifest-path prototypes/rust/Cargo.toml
cargo test --offline --locked --manifest-path prototypes/rust/Cargo.toml
cargo build --release --offline --locked --manifest-path prototypes/rust/Cargo.toml
BIN="$(pwd)/prototypes/rust/target/release/dot-cli-rust"
"$BIN" --help
"$BIN" --json capabilities
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate "$BIN"
# Optional comparable benchmark: compile the small fixture launcher.
MEASURE_DIR=$(mktemp -d)
cc -O2 -std=c17 -Wall -Wextra -Werror conformance/measure.c -o "$MEASURE_DIR/measure"
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate "$BIN" \
  --benchmark 20 --measure "$MEASURE_DIR/measure"
```

If CARGO_TARGET_DIR is set, use the binary in that exact target directory.
Use a unique private scratch directory for the optional compiled launcher,
not an existing public or user-owned executable. The native client supports
the exact `local --inbox ABSOLUTE_DIRECTORY` protocol and JSON status keys.
It does not ship the mock database. In particular its capabilities report
`mock: false`. The human-readable mode prints an explicit local-only banner.

## Design and trust

- This crate has `forbid(unsafe_code)`. Descriptor ownership is represented
  by RAII `OwnedFd`/File; Linux operations use [rustix](https://docs.rs/rustix/1.1.7/rustix/fs/).
  This means our source does not contain an unsafe block, not that the
  underlying kernel, standard library or dependencies are free of unsafe code
  or vulnerabilities.
- File accesses mirror the Python reference: explicit absolute path,
  descriptor-relative no-follow ancestor traversal, reject Git checkouts
  and unsafe mode/owner; private single-link O_PATH regular-file check,
  Linux procfs reopen, bounded read and content-relevant before/after stat
  identity. The directory is locked for up to two seconds; exclusive temp
  write + sync + no-replacement hard link + sync/unlink/sync. Same crash and
  manual recovery boundary as the Python reference. Root/current UID and the
  local filesystem remain trusted. No defense against same-UID substitution
  of a complete consistent set of envelopes is claimed.
- [serde_json](https://docs.rs/serde_json/1.0.158/serde_json/) parses bounded
  ASCII JSON; strict typed shape and exact canonical byte re-encoding reject
  duplicate object keys, extra/unknown fields and noncanonical values. The
  encoder intentionally reproduces the reference's escaped ASCII form,
  including UTF-16 surrogate pairs for non-BMP Unicode. JSON integers, not
  booleans/floating point, are required for schema and byte size. No unchecked
  user-controlled path or shell evaluation.
- [getrandom](https://docs.rs/getrandom/0.4.4/getrandom/) supplies OS randomness
  for UUIDv4 and the salt; [sha2](https://docs.rs/sha2/0.11.3/sha2/) supplies
  SHA-256. Digests are not passwords or authentication tokens and do not
  establish an assistant identity. A reply and its digest are both local data.
- Input cap 65,536 UTF-8 bytes; encoded file cap 397,312 bytes. CLI status
  output is escaped ASCII and no input is executed. No scanning for requests.
  Follow bounds 0–60 seconds, plus at most the documented directory lock
  wait per validation attempt; exit 2 for still awaiting, exit 1 for refusals.

## Dependency and testing evidence

The direct registry dependencies use exact versions, and Cargo.lock
checksums pin the transitive set. Do not update pins silently. Before
compilation the locked crates were fetched from the standard registry in
an isolated cache. Build-script source operations were inspected for their
compiler feature/version probes and OUT_DIR generation. The actual build
used an isolated sanitized environment, offline and locked, with two
compiler jobs. No full third-party source audit is claimed. The exact lock
registry list (31 entries, including target-specific entries) was queried
through the official [OSV batch API](https://google.github.io/osv.dev/post-v1-querybatch/),
which [RustSec](https://rustsec.org/) supplies advisory data to; zero
reported advisory IDs and no pagination for the exact version set at the
checked time. This is a scoped public advisory check, not proof of safety.
Revalidate advisories and license obligations before any distribution.
Native compilation is a local experiment, not a release artifact; no
cross-target or reproducible-package claims before actual independent tests.

Conformance uses the Python reference as the wire oracle in both directions:
actual independent processes share a disposable inbox, one writes and the
other reads/replies, then roles reverse. Tests include exact canonical bytes,
correlation, duplicate identical replay without overwrite, true simultaneous
identical reply, differing replay, denial, malformed and altered envelopes,
symlink/hardlink/FIFO, writable/checkout ancestors, escaped terminal controls,
and exact maximum UTF-8 body. Fixture answers are synthetic; they do not
claim to be the actual assistant. Separate manual real-Dot verification
applies to the Python POC only.

The optional benchmark measures 20 fresh process starts against identical
synthetic `capabilities` and stored `show` data. The small C launcher runs
the selected binary directly with no shell and obtains Linux wait4 wall,
CPU and peak RSS; its small initial process avoids the large Python harness's
inherited pre-exec RSS high water. No disk-cache flush, isolated machine
reservation or steady-state throughput claim. Report per-run sample median
wall/CPU/maxRSS and p95 wall; interpret speed and memory as local measurements,
not evidence of authorization or security.

## Language choice ADR (provisional)

Rust is my leading long-term native candidate: deterministic ownership and
resource cleanup, no GC, relatively compact binaries, type/enum encoding and
interoperable Unix descriptors. It adds a registry supply chain, compiler
and platform-specific syscall dependency; those require lockfile, license,
build and advisory gates. C has minimal runtime/toolchain dependencies but
requires explicit memory and resource cleanup and robust parser safety.
C++ can add RAII while retaining native compatibility and C libraries, but
memory-safety and external-library risks remain. Blood is pre-alpha; its
toolchain, strict parser, filesystem and cryptographic primitives must meet
the contract independently before calling it a usable client. Python
remains the independent reference and entry point currently shipped. None
of the languages solves access authorization, identity, insecure local
ownership, protocol correctness or provider consent by itself.

### Actual dual-architecture check

Source commit `a16e1fba8a0893bc6746e76ec8aad82ac98062b6`, tree
`dad929618ce4c9375c2a44384f32930fb612954a`. Same lockfile SHA-256
`9dac45c85ecd0cf3fff91c5b4efa52fb05854c830ffa841d382428bf2b81b2dd`
on both. Native tests ran against the actual release-mode executables, not
a cross-compiled binary under emulation. Tested on separate local machines
and toolchain versions, not a controlled hardware comparison.

| Architecture | Rust compiler | Rust unit | cross-client | stripped optimized binary bytes |
|---|---|---:|---:|---:|
| x86-64 Linux | 1.97.1 | 2/2 | 7/7 | 517,280 |
| AArch64 Linux | 1.100.0 | 2/2 | 7/7 | 463,768 |

Both optimized builds used Cargo --locked and --offline, after fetching
the checksum-pinned registry crates. Their shared 31-version OSV query
returned zero advisory IDs and no pagination. Actual executable hashes:
x86-64 `5e37b4425cdcd07cdc7667d80bcc3b789d6a47dd08928d530ee26b5ec9ae89dd`;
AArch64 `bc3e19ef1b31966d1189caccb333a9aab353a774461c02f27a0ff8f449988df9`.
These identify local experimental builds only; there is no signed or released
package, bit-for-bit cross-machine reproducibility or independent binary
security certification.

| Architecture / client | caps median wall ms | show median wall ms | caps p95 / show p95 wall ms | caps / show median CPU ms | caps / show median peak RSS KiB |
|---|---:|---:|---:|---:|---:|
| x86-64 Python ref | 19.855 | 20.210 | 21.661 / 21.230 | 19.809 / 20.160 | 22,440 / 22,818 |
| x86-64 Rust | 0.311 | 0.327 | 0.566 / 0.669 | 0.292 / 0.306 | 1,998 / 1,998 |
| AArch64 Python ref | 35.970 | 36.305 | 37.169 / 38.138 | 35.799 / 36.137 | 18,844 / 18,844 |
| AArch64 Rust | 0.698 | 0.595 | 0.920 / 1.105 | 0.665 / 0.526 | 1,750 / 1,764 |

Twenty launches per action and implementation. No disk-cache flush; OS
scheduling, different machines and runtimes affect these figures. The
smaller process startup/peak-RSS costs here do not establish that Rust is
more secure, or predict actual mail/Dot latency.

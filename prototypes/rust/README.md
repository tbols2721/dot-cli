# Rust local-manual prototype

**Research only, not installed or released.** This independently implements
protocol 1 in [the Python reference](../../docs/LOCAL-HANDOFF.md). It does
not implement the mock, email, Codex adapter, provider identity or automatic
wake. No credentials, sockets, network calls, shell execution, remote
delivery or account-history access. The existing Python CLI remains intact.

## Build and use

Linux x86-64 or AArch64, Rust 1.88+ (tested separately on actual native
toolchains). Build in an isolated checkout and use isolated Cargo and target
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
cc -O2 -std=c17 -Wall -Wextra -Werror conformance/measure.c -o /tmp/dot-cli-benchmark-measure
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate "$BIN" \
  --benchmark 20 --measure /tmp/dot-cli-benchmark-measure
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

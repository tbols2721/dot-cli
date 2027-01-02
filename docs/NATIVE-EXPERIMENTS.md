# Comparable native local-manual protocol experiments

## Decision and scope

The Python reference in protected main 13aecde remains the working local
manual handoff proof of concept. The objective of native research is to
compare implementing the **same bounded file protocol** in several
languages, not to give any program a broader assistant identity, provider
credentials, command execution or remote authority. See the exact
[protocol and trust boundary](LOCAL-HANDOFF.md). Native clients accurately
report `mock: false`, `local_manual: true`, and no automatic wake, remote
delivery, authenticated reply, direct API, email transport or Codex adapter.
The [bounded Rust local mail-file lifecycle](../prototypes/rust/MAIL-PREPARE.md)
shares canonical local mail receipts with Python and exercises the full
local contract; it is not universal RFC support or live mail transport.
The [C preparation stage](../prototypes/c/MAIL-PREPARE.md) supports bounded
local request preparation, [selected-Sent binding](../prototypes/c/MAIL-SENT.md),
[selected-reply import](../prototypes/c/MAIL-REPLY.md) and validated readback:
the complete bounded mail-file lifecycle, not universal RFC or transport.

| Language | Source and present status | Main tradeoff |
|---|---|---|
| Python | Existing reference and actual owner-directed manual handoff | Simple, independent oracle; interpreter startup and larger process footprint |
| [Rust](../prototypes/rust/README.md) | Independent full protocol prototype, native Linux x86-64 and AArch64 | Resource ownership, safe source, smaller process startup; dependency, lock and toolchain audit still required |
| [C17](../prototypes/c/README.md) | Independent full protocol prototype, native Linux x86-64 and AArch64 | Direct system interfaces, Jansson/OpenSSL libraries; explicit memory and resource cleanup obligations |
| [C++20](../prototypes/cpp/README.md) | Independent full protocol prototype, native Linux x86-64 and AArch64 | RAII resource ownership with same C dependencies; remaining memory-safety and exception-boundary risks |
| Blood | Pre-alpha native synthetic experiment: 17/17 finite cases on each architecture, refuses real inbox actions | Full file/digest protocol, compiler provenance, descriptor APIs, canonical parser and crypto gates remain separate |

Rust is the leading native candidate for continued investigation, based on
its small startup footprint here and compile-time ownership model. That
is a recommendation, not a security certification or replacement decision.
The languages share the protocol, not code. The C and C++ examples use
the same system libraries instead of embedding third-party source.
No implementation is a sandbox against the current OS user or root and no
checksum is sender authentication. A feature cannot be considered complete
because it compiles quickly.

## Exact source provenance

On base 13aecde6ef4a7365279c98acdab7a6d56e4d863c, the three component source
trees were copied by cherry-picking independently reviewed commits. Every
tracked file in the corresponding prototype subdirectory is byte-identical
to its approved source. The shared test/measurement files are also exact.
The only cross-component conflict is the additive union of generated-binary
ignore patterns.

| Component | Independently reviewed prior commit |
|---|---|
| Common conformance harness and corrected native measurement helper | c4bae49f4d7db9cd612315982d8495c6617392d3 |
| Rust source + actual dual-native evidence docs | b72209f93ade3e1ebf098161f26bc09899d87129 |
| C source + evidence docs | fe18c8ccee354e769c0eeadd5c2166b7b91e36f3 |
| C++ source + evidence docs | f554aed3711e9571a41108c281fcc553c52367b7 |

New native code has no shared state with the Python mock database. If a
user chooses the native prototype explicitly, the same private local-manual
inbox format is interoperable with the reference: an already-reviewed
request may be read across the implementations, with no schema migration.

## Reproduce

Use a disposable source checkout and a trusted already-installed compiler
and authenticated dependencies appropriate to the platform. Never run this
experiment with a real personal inbox, secret-bearing environment or live
assistant/API. Read each component README for exact tested dependencies.
Cargo lockfile checksums pin its registry dependencies. C and C++ use
authenticated distribution Jansson/OpenSSL development headers and matching
runtime libraries; no vendoring or host package installation is required
for the experiment when the headers are already available in isolated
scratch. Do not grant a prototype wider filesystem permissions to bypass
a failed trust guard.

```sh
python3 -B -m unittest discover -s tests -v
cargo test --locked --offline --manifest-path prototypes/rust/Cargo.toml
cargo build --release --locked --offline --manifest-path prototypes/rust/Cargo.toml
make -C prototypes/c
make -C prototypes/cpp
# With a private build scratch directory chosen by you:
MEASURE_DIR=$(mktemp -d)
cc -O2 -std=c17 -Wall -Wextra -Werror conformance/measure.c -o "$MEASURE_DIR/measure"
# Example with default Cargo target path. Override with the actual path
# if CARGO_TARGET_DIR is set.
python3 -B conformance/local_protocol.py --reference ./dot-cli \
  --candidate prototypes/rust/target/release/dot-cli-rust \
  --benchmark 20 --measure "$MEASURE_DIR/measure"
python3 -B conformance/local_protocol.py --reference ./dot-cli \
  --candidate prototypes/c/dot-cli-c --benchmark 20 --measure "$MEASURE_DIR/measure"
python3 -B conformance/local_protocol.py --reference ./dot-cli \
  --candidate prototypes/cpp/dot-cli-cpp --benchmark 20 --measure "$MEASURE_DIR/measure"
```

Fetch the Rust lockfile-pinned crates explicitly first if they are absent;
the subsequent build and tests should remain offline. The harness creates
its own synthetic 0700 temporary inbox, clears the child environment to
a minimal PATH/HOME/locale, never accesses a real mailbox, requires bounded
process exit and verifies exact serialized files. Each pair tests both
directions of ownership: one implementation drafts, the other submits or
replies, then roles reverse. The tiny native measurement helper exists to
avoid inheriting the Python harness's larger resident-memory high-water
mark before exec. Its own startup is excluded from the measured child
wall interval. Native peak RSS is the Linux wait4 reported high-water
number, including loader/libraries; do not treat it as exact heap use.

## Actual integrated x86-64 source check

All component source postimages were preserved. On the same local x86-64
machine after integrating, actual results:

- Python reference offline suite 29/29, unchanged workflow and production code.
- Rust native source tests 2/2, release-mode binary built offline/locked.
- Python ↔ Rust, Python ↔ C, Python ↔ C++: **7/7 each**.
- C ↔ C++, C ↔ Rust, C++ ↔ Rust: **7/7 each**, including both directions
  and true concurrent identical reply. This is 42 passed shared test groups
  over six pairs, in addition to the original/reference and Rust source tests.
- Earlier separately approved C/C++ snapshots also passed ASan/UBSan
  versions of the seven-group conformance and direct pair, on both native
  Linux architectures. Sanitizer results are prior component evidence, not
  a newly repeated sanitizer run on the integrated source.

Each of the following pairs ran 20 fresh processes for each action. The
Python baseline was measured separately alongside **each** candidate;
the range across the three Python runs helps show ordinary timing variance.
All values are synthetic command startup/readback in milliseconds, not
remote service latency. Caps means machine-readable capabilities; Show
reads a small valid fixture with a correlated result.

| x86-64 client | Caps median wall / p95 ms | Show median wall / p95 ms | Caps / Show median CPU ms | Caps / Show median peak RSS KiB |
|---|---:|---:|---:|---:|
| Python alongside Rust | 20.043 / 21.712 | 21.118 / 22.404 | 19.998 / 21.070 | 22560 / 22824 |
| Rust | 0.326 / 0.563 | 0.344 / 0.699 | 0.306 / 0.322 | 1998 / 2176 |
| Python alongside C | 20.750 / 22.279 | 20.538 / 22.569 | 20.707 / 20.493 | 22410 / 22828 |
| C | 0.633 / 1.190 | 1.211 / 1.636 | 0.611 / 1.190 | 5576 / 7224 |
| Python alongside C++ | 19.506 / 20.824 | 19.966 / 21.714 | 19.460 / 19.914 | 22564 / 22792 |
| C++ | 0.873 / 1.230 | 1.514 / 2.016 | 0.855 / 1.490 | 7844 / 9404 |

The native Rust executable was compiled with Rust 1.97.1, and C/C++ with
GCC/G++ 14.2, Jansson runtime 2.14-2+b3 and OpenSSL 3.5.10 from Debian 13.
No cache flush, processor isolation or repeated steady-state server test.
Do not generalize these startup results to actual assistant interactions.

## Prior independently verified actual AArch64 native component runs

Same shared fixture/launcher on a separate ARM64 Linux computer. Components
tested on their independently reviewed exact source; those component files
were byte-identically integrated. This is not an ARM run of a final combined
tree. Rust used Rust 1.100.0; C/C++ used GCC/G++ 13.3.0 and existing Ubuntu Jansson 2.14
and OpenSSL 3.0.13, with exact authenticated matching development header
extraction (not a package install). All three normal Python ↔ native tests
7/7; Rust source 2/2; C/C++ sanitizer variants 7/7 each and their direct pair
7/7. No Rust↔C/C++ direct pair on ARM was run.

| AArch64 client | Caps median wall / p95 ms | Show median wall / p95 ms | Caps / Show median CPU ms | Caps / Show median peak RSS KiB |
|---|---:|---:|---:|---:|
| Python alongside Rust | 35.970 / 37.169 | 36.305 / 38.138 | 35.799 / 36.137 | 18844 / 18844 |
| Rust | 0.698 / 0.920 | 0.595 / 1.105 | 0.665 / 0.526 | 1750 / 1764 |
| Python alongside C | 24.536 / 37.706 | 36.635 / 39.700 | 24.392 / 36.502 | 18844 / 18844 |
| C | 0.868 / 1.213 | 1.314 / 2.302 | 0.815 / 1.251 | 2616 / 4888 |
| Python alongside C++ | 30.099 / 37.514 | 33.264 / 39.215 | 29.980 / 33.040 | 18844 / 18848 |
| C++ | 1.041 / 1.763 | 2.310 / 3.085 | 0.994 / 2.269 | 4716 / 7228 |

These separate measurements do not establish the relative hardware
performance or cross-platform binary reproducibility. They do confirm
the same protocol worked on both actual native instruction sets. Blood
is not included in this performance table unless independently proved
against the same complete protocol with matching fixture and measurement.

## Shared v1 corruption regression

The Python reference previously checked the salted request digest before
publishing a reviewed request but did not independently compare the
recorded draft byte count. The new fixture preserves the body and digest
while changing only the canonical draft count by plus or minus one.
Actual old reference returned success and published a request that a
subsequent load would reject. The corrected reference refuses before
request publication, matching the existing Rust, C and C++ clients.
The common harness adds an eighth test group that exercises both clients
and asserts no request exists and the draft's bytes, inode, modification
and change timestamps are unchanged. This detects inconsistent local
data; it does not authenticate the owner or protect against a process
with the same UID that can deliberately re-create matching fields.

## Blood experiment (separate coverage class)

The [exact one-time native experiment](https://github.com/tbols2721/dot-cli/actions/runs/53226333601)
on Linux AMD64 and ARM64 compiled the Blood 0.0.19 fixed synthetic state
model and matched 17 reference witness scenarios on each architecture.
It refuses all real local handoff actions. It is **not** a fourth
complete wire-protocol implementation and has no comparable timings.
The [source and exact evidence](../experiments/blood/BLOOD-POC.md)
describe the compiler provenance limitation, configured isolation,
ephemeral binary hashes and remaining gates. Main retains the source
without the experiment workflow; it does not execute this compiler.

## Separate native CI and release gate

The [native workflow](../.github/workflows/native-linux.yml) and
[actual executable test driver](../tools/native-linux-test.sh) are separate
from the existing Python `offline` check. Both native context names
and `offline` are now required by the strict default branch ruleset,
GitHub Actions integration 15368. This change followed actual successful
PR and main checks on the independently reviewed exact source. The rule
update did not change protected PR, no-bypass, force-push/deletion or
immutable tag settings. Hosted results for future versions still require
actual check success, not merely workflow source.

- Jobs are named `native-linux (x86_64)` and `native-linux (aarch64)`, using
  actual GitHub-hosted `ubuntu-24.04` and `ubuntu-24.04-arm` runners,
  push to main and ordinary pull request only, 25-minute limit,
  independent outcomes, read-only content access, pinned checkout with
  credential persistence disabled. No self-hosted runner, secrets, live
  assistant, mailbox, automatic send, artifact upload or publication.
  Each logs the actual checkout SHA and validates the runner ISA.
- Install C/C++ toolchain, Jansson, OpenSSL development headers and
  binutils using the runner's authenticated Ubuntu apt repositories.
  Log exact package/toolchain versions; this is not a reproducible
  distribution snapshot or a claim of locked system library bytes.
  Use the runner's Rustup and the fixed official Rust 1.100.1 toolchain,
  not the moving default. No host install on an owner's computer.
- Create a private temporary tracked-source snapshot and isolated Cargo
  cache, target, home and log directories. Acquire lockfile-pinned Rust
  dependencies in the setup phase; subsequent Cargo test/build has
  `--locked --offline` and no shared cache. Build/test is launched with
  a minimal explicit environment. Cargo offline mode is not an OS
  network sandbox or a dependency-code audit. Registry/advisory and
  license review remain release gates.
- Build the actual optimized Rust, C, C++ and assembly/C executables.
  Stage the fresh Cargo executable into an exclusive single-link file
  and compare the bytes (Cargo may hard-link its build output into deps).
  Check native ELF identity on all binaries (regular single-link ELF64
  ET_DYN, machine value) and full existing C-family ELF policy for C, C++ and
  assembly/C; Rust does not link against the C-family Jansson policy.
  Record binary SHA-256, not reproducible cross-run equality.
- Run Rust's ten actual unit tests (eight prior plus UTC generation and
  exact draft rendering), the full eight-group local mail cross-client
  contract and three eight-group scoped preparation, Sent and reply
  fixtures on the staged Rust executable and Python reference. Run the
  three-group assembly decision
  test including its 40,960 bounded triples, and the actual separately
  linked refusing adapter test. Run the common eight-group protocol
  test for each of the ten unique pairs among Python, Rust, C, C++ and
  assembly/C, including both directions inside each pair: 80 tests across ten
  groups per native architecture. Require actual expected test counts
  and exact success, no skipped groups. No production process or
  real user inbox.
- Run eleven C preparation, twelve C selected-Sent and twelve C
  selected-reply groups, and the unchanged eight-group full local-mail
  contract with Python and Rust separately, then the same four suites
  with Python and ASan/UBSan C. Test exact canonical interoperability,
  not universal RFC parsing or live transport.
- Run the nine-group extended hardening harness on both normal C and
  C++ binaries; separately instrument C, C++ and the assembly C adapter
  with ASan/UBSan and no sanitizer recovery, check actual native ELF
  and linked sanitizer runtimes, then repeat four common-pair suites
  and the two C/C++ extended suites. This does not instrument the
  assembly leaf or Rust. The full local-file mail contract and its focused
  suites do not establish live provider compatibility or production packaging; the
  Blood finite model remains outside the native gate. The Python `offline`
  check covers local mail fixture tests, not live transport.
- Any failed compiler, missing binary, unexpected architecture, test
  count, fixture assertion or sanitizer result fails the corresponding
  job. Do not bypass or retry blindly. Packaging, dependency/license
  review, checksums, real installation and separate release authorization
  remain subsequent gates. No auto-release follows a green result.

### Verified introduction

Exact reviewed native CI candidate
`066f75d732972ef89160ba996d6040741555d18e` was merged by protected
squash in [PR12](https://github.com/tbols2721/dot-cli/pull/12), yielding
main `26026e33467ae69426d224911b85f1081bf365ca`, exact reviewed tree
`c3f08552810ae31bd33b451bd9be695c05f1ff19`. Both jobs in the
[exact main native run](https://github.com/tbols2721/dot-cli/actions/runs/53235827991)
reported success, not a skipped or simulated architecture:

| Actual runner | Normal protocol tests (10 groups) | Normal C/C++ extended tests (2 groups) | Sanitizer protocol tests (4 groups) | Sanitizer C/C++ extended tests (2 groups) | Additional verified checks |
|---|---:|---:|---:|---:|---|
| [x86-64](https://github.com/tbols2721/dot-cli/actions/runs/53235827991/job/164859479114) | 80 | 18 | 32 | 18 | Rust 2; assembly 3 (40,960 finite cases) + rejecting adapter; C-family ELF |
| [AArch64](https://github.com/tbols2721/dot-cli/actions/runs/53235827991/job/164859479362) | 80 | 18 | 32 | 18 | Rust 2; assembly 3 (40,960 finite cases) + rejecting adapter; C-family ELF |

The total is 148 tests across 18 normal/sanitized common and extended
groups on each architecture,
plus separately identified Rust and assembly coverage. The [exact main
offline job](https://github.com/tbols2721/dot-cli/actions/runs/53235828082/job/164859479436)
passed 46 tests and the checksum-pinned redacted secret scan found no leaks.
The previous first native draft failed closed on Cargo's hard-linked
release artifact; the final source stages a byte-identical new
single-link copy and retains the ELF architecture and file guards.
The corrected exact postmerge logs contain the actual check counts and
final success markers. This is native local-file protocol acceptance,
not production deployment, signed/installed package acceptance, live
mail, a real Dot API or Blood parity.

Source for available public labels:
[GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
and [runner images](https://github.com/actions/runner-images).
Rust version is listed in the
[official Rust release announcements](https://blog.rust-lang.org/releases/).
See [Cargo locked/offline fetch semantics](https://doc.rust-lang.org/cargo/commands/cargo-fetch.html).

Primary sources: Linux [openat](https://man7.org/linux/man-pages/man2/openat.2.html)
and [flock](https://man7.org/linux/man-pages/man2/flock.2.html), Rust
[ownership](https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html),
[rustix fs](https://docs.rs/rustix/1.1.7/rustix/fs/), [Jansson](https://github.com/akheron/jansson/tree/v2.14),
[OpenSSL EVP](https://docs.openssl.org/3.5/man3/EVP_DigestInit/), and the
[official Codex platform boundary](https://developers.openai.com/blog/codex-as-a-platform).

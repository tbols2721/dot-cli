# Proposed Blood/C value-only ABI probe (C stub only)
This independent source-only design tests a potential minimal handoff
between a C trust-boundary adapter and an actual native Blood decision.
No Blood compiler execution, linkage, dependency download or real file
operations in this milestone; the C test supplies a fake callback.
Only an independent disposable dual-native experiment may establish
actual Blood linkage. The prior finite 17-case Blood experiment is evidence
of native computation, not a safe storage implementation.

The proposed callback receives three uint32 values and returns a uint32
publication plan. The numeric vocabulary in decision_abi.h is provisional
and local to this probe, **not** the existing assembly ABI or a public stable
wire format. The actual C frontend must derive flags from validated bytes,
not from untrusted arguments. It must hold the directory/transaction lock
across validation, native Blood decision, gated publication and post-read.
No pointers, FDs, outbox paths, body bytes, buffers or allocated objects
cross into Blood. Callback refusal must prevent publication; unknown or
inconsistent actions, states, flags or plan codes are rejected, with no
fallback. A defensive C veto rejects a plan contradicting the proven
facts, but can never authorize a write without the native decision. The
synthetic probe supports only four potential publication plans, not a
complete state machine; exact replay, read/follow, init, output rendering,
actual storage/crypto and all mail are outside its scope.

```sh
T=$(mktemp -d)
cc -std=c17 -Wall -Wextra -Werror -pedantic \
  experiments/blood/abi-spec/probe.c experiments/blood/abi-spec/probe_test.c \
  -o "$T/probe"
"$T/probe"
rm -f "$T/probe"
rmdir "$T"
```

The C fixture exhausts a bounded set of 1,048,576 action/state/proof/returned-plan
tuples (8 × 32 × 512 × 8), plus five invalid callback/high-bit cases;
only four exact plan requests can pass. This is a C veto and call-shape
probe, not evidence of real Blood ABI compatibility.

## Separate promotion requirements
1. Verify actual compiler provenance, exact v0.0.19 target artifacts, generated
   header and documented exported-function linkage using the [pinned
   language reference](https://github.com/anomalyco/blood/blob/v0.0.19/skills/blood/references/language.md).
   Use only a separately authorized disposable public-runner experiment:
   no owner-host compiler install/run, no network during compile/runtime, no
   credentials, read-only compiler source, bounded isolated output, independent
   trusted harness and native architecture checks, as in the prior
   [experiment design](../BLOOD-POC.md). Compiler and binary are not trusted
   automatically because a published archive matches a checksum.
2. Establish actual native exported Blood decision, exact call/return ABI
   and type/mapping correctness on Linux x86-64 and AArch64. Use reviewed
   native calling-convention tests, wrong return/high-bit probes, and C
   independent oracle; a C stand-in passing is insufficient.
3. Separately review C ownership, no-follow regular single-link private
   descriptor I/O, bounded strict canonical Jansson JSON, secure randomness,
   OpenSSL EVP SHA-256, exclusive atomic publication and file/dir sync.
   No generic Fs.write, shell or homemade hashing. Preserve complete existing
   protocol, including refusal and no-overwrite semantics. Extend native
   Blood decision beyond four probe actions before actual storage. Require
   independent C/ABI review and both native real cross-client file tests,
   sanitizers, negative and concurrent/replay tests. Prove actual Blood
   rejection prevents a write in the real adapter.
4. Mail is a separate five-record protocol; do not infer mail capability.
   No mailbox access, automatic sends, provider identity, real credentials
   or packaging/production security claim. Label the architecture Blood/C
   hybrid and benchmark only matched features on actual execution.

A later candidate must validate against the actual generated header and base
ABI references: [SysV AMD64](https://gitlab.com/x86-psABIs/x86-64-ABI),
[AAPCS64](https://github.com/ARM-software/abi-aa/tree/main/aapcs64).

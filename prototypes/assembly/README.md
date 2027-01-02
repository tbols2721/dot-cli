# Two native assembly decision implementations

This is a bounded local-manual Dot protocol experiment on Linux, using real
x86-64 System V and AArch64 AAPCS64 assembly. It is neither a complete
pure-assembly CLI nor an automatic personal-Dot API. The independently
reviewed [manual handoff contract](../../docs/LOCAL-HANDOFF.md) still applies:
one explicit request, human confirmation and an independently initiated
ChatGPT instruction. No network/credentials/account history, automatic
wake, email, Codex execution, daemon, or remote identity claim.

Both ISA implementations define the actual function invoked by the CLI for
all local state and command decisions. They are not launchers of the existing
C client. A separate C primitive adapter is derived from the previously
reviewed C helpers at 6a383876; it owns argument decoding, bounded input,
descriptor-anchored I/O, canonical Jansson JSON parsing, OpenSSL EVP SHA-256,
entropy, file locks, safe no-overwrite publication, and rendering of the
explicit returned plan. It never calls the complete C or Python client.
No crypto/parser is implemented in assembly.

## Value-only ABI v1

`uint32_t dot_decide_v1(uint32_t action, uint32_t state, uint32_t proof_flags)`

Names are in [decision.h](decision.h). The low four state bits identify
present envelopes (draft 1, denied 2, request 4, reply 8). Each corresponding
low proof bit means the primitive adapter validated that specific envelope’s
shape, canonical bytes and identity. Draft proof checks only digest syntax,
random-salt syntax and bounded declared byte count; the actual reviewed body
is not stored in the draft and its hash/count are verified at submit. Request
and reply proofs check actual stored-body digests and correlation; denial
proof checks its matching request digest.
The core rejects unknown bits, inconsistent proofs, illegal state combinations,
and any missing/invalid envelope for a non-init/non-draft action. Valid stored
states are draft 1, denied 3, pending 5, replied 13. Empty state 0 is required
only for init/draft.

High proof bits: explicit confirmation 16; bounded valid body 32; exact
reviewed body digest/byte count for submit or matching supplied correlation
digest for reply 64; exact existing reply equality 128. The latter is only
valid when a reply exists and other proofs apply. Irrelevant flags, unknown
action/state/proof values and impossible combinations fail closed. All values
are fixed-width integers; no pointer, descriptor, struct, hidden global,
retained ownership or memory sharing across the ABI.

| Operation | Result |
|---|---|
| Init/draft at state 0 | Private directory initialization / new draft, one bounded body for draft |
| Submit | Confirm + exact body proof; create request only for unsubmitted draft, identical replay returns current state, denied/mismatch rejected |
| Deny | Create denial for unsubmitted draft, identical denial no-op, submitted/completed cannot retract |
| Read | Only a valid submitted request, preserve pending or replied state |
| Reply | Confirm + exact request correlation; create only if unanswered, exact duplicate no-op, different duplicate fails |
| Show/follow | Read valid state; follow returns distinct WAIT only for pending state |
| Any invalid proof/state | Explicit reject code, no publication |

The implementation is a register-only leaf routine. On AMD64 inputs are
EDI/ESI/EDX and result EAX; on AArch64 W0/W1/W2 and result W0. No calls,
stack changes, load/store instructions, or callee-saved registers appear in
the core. The caller validates actual I/O and uses only the returned plan.
A syntactic consent preflight rejects missing `--confirm` before reading
stdin; the assembly independently enforces proof of confirmation when
choosing the real write plan. No C fallback computes a write permission.
After actual exclusive publication the adapter reads the same record and
revalidates the new state through the assembly under the same lock before
reporting success. A failed postcondition stops; no overwrite or automatic
repair.

The x86 and AArch64 implementations share the value ABI and behavior, not a
machine-code encoding. The ordinary C and C++ prototypes remain independent
and are unchanged. The small assembly leaf does not make the C boundary
memory-safe automatically; review of the primitives and sanitizer tests
remain necessary. This is experimental, not production authentication or
a substitute for an actual Dot transport.

## Native build and verification

Run on Linux native x86_64 or aarch64 with a C17 toolchain, Make, pkg-config,
Jansson 2.14 and OpenSSL 3 development packages. The same architecture-specific
assembly is linked into the actual executable selected by Makefile.

```sh
make -C prototypes/assembly
make -C prototypes/assembly test
python3 -B conformance/local_protocol.py --reference "$PWD/dot-cli" --candidate "$PWD/prototypes/assembly/dot-cli-asm"
make -C prototypes/assembly reject-probe
python3 -B prototypes/assembly/test_adapter_gate.py ./dot-cli ./prototypes/assembly/reject-probe
```

Do not distribute `reject-probe`; it supplies a refusing decision only to
demonstrate that the actual adapter cannot write or produce a receipt around
a rejecting core. `test_decision.py` independently checks 40,960 finite
action/state/proof triples, selected high-bit uint32 inputs and explicit
security decisions, invoking the actual assembled machine code through
ctypes. The shared protocol harness checks real files in both directions
with the reviewed Python client and other native clients. Use disposable
synthetic inboxes only.

Compiler warnings are errors; the normal linked executable is PIE with
stack protector, Fortify, RELRO, NOW and non-executable stack. ASan/UBSan
covers the adapter and C memory use; the assembly leaf itself is checked
with exhaustive bounded integer inputs and instruction review, not falsely
claimed to be sanitizer-instrumented. Use `-fsanitize=address,undefined
-O1 -g -fno-omit-frame-pointer` for the synthetic build.

The platform libraries are system-installed Jansson (MIT) and OpenSSL 3
(Apache-2.0). No dependency is vendored or new blanket repo license granted.
See [Jansson source](https://github.com/akheron/jansson/tree/v2.14),
[OpenSSL EVP digest](https://docs.openssl.org/3.5/man3/EVP_DigestInit/),
[AMD64 ABI](https://gitlab.com/x86-psABIs/x86-64-ABI),
[AAPCS64](https://github.com/ARM-software/abi-aa/blob/main/aapcs64/aapcs64.rst).
Use authenticated distro dependencies. The local development x86 build used
the already installed Debian Jansson2.14/OpenSSL3.5.10 runtime and only
isolated header extraction of official matching Debian libjansson-dev
2.14-2+b3 package SHA256
393a2e3e20626a20f3b8566a7ff667c51371baae8753a4e9f6d387d41d9ee195,
without system installation or maintainer scripts. With that setup use
`CPPFLAGS=-I<extracted>/usr/include LDLIBS="-l:libjansson.so.4 -lcrypto"`.

## x86_64 local evidence

Actual GCC14.2 native compile, exhaustive oracle 3/3 including 40,960 triples,
shared Python protocol 7/7 normal and ASan+UBSan, direct C and C++ 7/7 each,
and refusing-decision gate test PASS. Normal ELF inspected DYN PIE, GNU_RELRO,
BIND_NOW and GNU_STACK RW (not executable). Benchmark 20 fresh processes
with shared small native launcher, no cache flush: Python capabilities
19.811 ms median, 21.030 p95, 19.768 CPU, 22676 KiB RSS; assembly adapter
0.682 ms, 0.993 p95, 0.665 CPU, 5580 KiB. Python show 19.796 ms,
20.603 p95, 19.749 CPU, 22902 KiB; assembly adapter 1.490 ms, 1.687 p95,
1.460 CPU, 7100 KiB. These measure local synthetic startup/verification,
not an external assistant's latency or a security guarantee. Local code is not production-ready until independent review and complete
architecture gates pass.

## AArch64 actual native evidence

Spark Ubuntu 24.04 ARM64, GCC 13.3.0-6ubuntu2~24.04.2, existing
libjansson4 2.14-2build2 and libssl-dev/OpenSSL3.0.13. The exact official
matching Ubuntu noble ARM64 header package
libjansson-dev_2.14-2build2_arm64.deb SHA256
9b3a67208864fe18d612f643dd2e400658a554770bacc1c41fd5e8d0a17c5af4
was previously extracted into isolated scratch, then hash-checked and
extracted again for this test. No package was installed and no external
compiler code/credential or real inbox was used.

The exact 46b973f source snapshot (source SHA256
4376e8a29f50c96cd4e3139afbc33b4c609c9626cadc4a8527593ff40db07fd6;
source-only archive containing the reference, harness and assembly files)
compiled natively. Results: exhaustive independent oracle 3/3 including
all 40,960 input triples, refusing-decision gate PASS, real Python file
interoperability normal and ASan/UBSan 7/7 each, direct C and C++ 7/7 each.
The actual binary is AArch64 DYN PIE, non-executable RW GNU_STACK, GNU_RELRO
and BIND_NOW. C adapter sanitizer instrumentation is not applied to the
register-only assembly function; the machine-code test covers its finite
decision truth table and explicit out-of-range values.

Paired ARM64 20 fresh processes per operation, same native measure launcher
and synthetic fixture, no disk-cache flush:

| Client | Operation | Median wall ms | p95 wall ms | Median CPU ms | Median peak RSS KiB |
|---|---|---:|---:|---:|---:|
| Python | capabilities | 24.367 | 38.531 | 24.227 | 18836 |
| AArch64 adapter + assembly | capabilities | 0.703 | 1.225 | 0.661 | 2620 |
| Python | show | 24.523 | 34.972 | 24.328 | 18880 |
| AArch64 adapter + assembly | show | 1.296 | 2.324 | 1.224 | 4892 |

These are measured local startup/verification costs; different host load and
CPU scaling affect the numbers. They do not measure remote Dot response,
mail transport, or imply assembly is more trustworthy than the reviewed
primitive libraries.

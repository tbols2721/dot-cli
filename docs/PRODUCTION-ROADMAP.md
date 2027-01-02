# Dot CLI production engineering plan

Status: design gate, not a production release. The published Python local
manual handoff is the reference; Rust, C and C++ have passed the documented
local protocol prototype tests. Blood has a separate finite in-memory
experiment, not real inbox handling. The reviewed x86-64 and AArch64
assembly decision cores with a C primitive adapter are now retained in
main at c77ab68; see [actual native evidence](../prototypes/assembly/README.md).
Rust additionally implements the bounded local mail-file lifecycle; [full
local-contract tests and stricter refusals](../prototypes/rust/MAIL-PREPARE.md)
are distinct from live delivery. C additionally has a bounded
[native prepared-request/readback stage](../prototypes/c/MAIL-PREPARE.md),
[native selected-Sent binding](../prototypes/c/MAIL-SENT.md) and
[native selected-reply import](../prototypes/c/MAIL-REPLY.md).
The bounded local-file lifecycle is complete in Python, Rust and C.
C++ mail, assembly/C mail and the Blood/C file ABI remain separate gates.
No installable native package or live transport parity follows. No one may substitute a
demo, skipped test or language wrapper for claimed complete functionality.

## Scope and decision records

| ADR | Decision | Consequence |
|---|---|---|
| 01 | Preserve the exact v1 manual handoff file/CLI contract and Python reference | Do not change existing states, canonical encoding or capability output when adding another adapter |
| 02 | Separate transport from the protocol, and select explicitly | No direct personal Dot API is established; use supported connected channels, not session extraction |
| 03 | Choose an independently testable value-only state core for assembly | C owns safe filesystem/encoding/hash primitives. Clearly identify assembly/C as a hybrid, not a full pure-assembly parser |
| 04 | Consider a narrow reviewed C ABI for Blood | Preserve native Blood decision/control; no fake pure Blood parity, unsafe crypto substitution, or owner-machine compiler execution |
| 05 | Build from pinned inputs on disposable native runners | No automatic compiler or package downloads on an owner's host; no binaries in Git |

The six families are Python, Rust, C, C++, Blood and assembly. The latter
two are eligible to become complete clients only when their separately
identified adapters and actual executable pass the *same* end-to-end
contract. Linux x86-64 and AArch64 are both required; cross-compilation
alone does not establish that an executable behaves on its target.

## Trust model and supported channels

The local protocol trusts the current Unix UID and root, not other UIDs.
Directory anchoring, no-follow, ownership/mode, single-link and regular-file
checks, strict bounded reads and revalidation, serialized transactions and
exclusive publication defend against other-user path substitution and
untrusted malformed files. A malicious same-UID process or administrator can
alter both the bytes and their hashes. SHA-256 is correlation and integrity
evidence between cooperating clients, not authenticated authorship. It is
not an encryption scheme; mode-private storage is still plaintext. Treat
requests/replies as untrusted text, never execute or evaluate them.

The [official Dot contact-method documentation](https://learn.chatgpt.com/docs/dots/channels)
establishes the same Dot across connected channels, with distinct channel
histories. Computer connection and app permissions are separate.
A user who has configured the official email channel can review a single
prepared RFC 5322 draft, send through their existing authenticated client
from the recognized owner address, and deliberately export one reply for
import. The CLI itself must not obtain these credentials, inspect a whole
mailbox, send without approval or claim authenticated reply provenance.
Approval-sensitive work may still need the ChatGPT conversation.

See [MAIL-ADAPTER.md](MAIL-ADAPTER.md) for the entirely local mail
draft/import contract. A later automatic send/read adapter is a distinct
scope requiring explicit provider/account approval. For example, Google's
[official OAuth scope definitions](https://developers.google.com/workspace/gmail/api/auth/scopes)
show that `gmail.send` is not recipient-scoped, while body retrieval needs
restricted access such as `gmail.readonly`; an exact thread or label filter
does not narrow that token's underlying scope. Do not add broad mail access
merely to reduce the import step. Do not claim a general automatic personal
assistant API through the Codex app-server or the OpenAI API.

## Shared conformance v1

Use the current Python contract and actual executable as the reference, not
a mock whose outputs were copied from the candidate. Existing
[local handoff specification](../README.md) and
[conformance implementation](../conformance/local_protocol.py) define
the initial common groups.

* CLI contract: exact command/options, UTF-8 1–65536 bytes, UUIDv4, strict
  lowercase digest fields, schema integer rather than Boolean, stable
  success/error/follow exits and JSON fields. State derives from the
  validated envelope set; do not silently repair corrupt or contradictory
  combinations.
* Disk format: exact canonical sorted ASCII JSON plus newline, no extra or
  duplicate keys, no NaN, bounded reads, exact request and reply digest
  semantics. Distinguish independent real providers from local transport.
* Review/consent: changed body, unreviewed/denied request, wrong digest,
  expired follow window, replay and mismatching existing reply must not
  create or replace an invalid record. Concurrent compliant clients must
  converge without overwriting any final record.
* Adversarial negatives: empty/overlimit, invalid UTF-8, malformed or
  noncanonical JSON, type confusion, unsupported versions, wrong path
  component, symlink/hardlink/FIFO, wrong owner/mode, directory replacement,
  tampered correlation and unexpected state, I/O failure/interrupt. All
  synthetic, private temporary directories; no scanning real owner state.
* Keep all six clients and adapters separate in reported results.
  Cross-check each complete client against Python and each other complete
  client on the same filesystem on both actual native instruction sets.
  Test Python entry point, binary entry point, exact file bytes and error
  semantics; reject skip, missing binary, wrong architecture or ref mismatch.
* Preserve existing read-only/formally scoped workflows; no remote provider,
  email, credential, real assistant history or production keys in CI.

## Internal ABI and ownership

Assembly has a reviewed [shared header](../prototypes/assembly/decision.h)
with exact enum/bitmask values and an independent executable truth-table
test. The value-only signature is:
`uint32_t dot_decide_v1(uint32_t action, uint32_t state, uint32_t proof_flags)`.
The values represent only the current validated envelope presence and
facts established by the trusted storage/parser frontend, not raw user
claims. The core owns state transitions, confirmation/review/correlation
acceptance and replay/collision decisions. Unknown actions/state/flags
return reject. Its finite plan code is validated before application.
C frontend owns argument parsing, bounded UTF-8/JSON, directory
descriptors/locks, random generation/EVP, safe rechecks and atomic
publication while the same validated directory remains held. No pointers,
FDs, heap ownership or retained state cross the value-only assembly ABI.
Test all bit patterns supported by the frozen header and invalid extra
bits as well as real executable invocation; use
[System V x86-64 ABI](https://gitlab.com/x86-psABIs/x86-64-ABI) and
[AAPCS64](https://github.com/ARM-software/abi-aa/tree/main/aapcs64).
No user data, external execution or network.

For Blood, the pinned
[v0.0.19 language reference](https://github.com/anomalyco/blood/blob/v0.0.19/skills/blood/references/language.md)
documents foreign services, C representation and generated ABI machinery.
That is not proof of exact binary compatibility, syscall safety or
production compiler trust. A possible distinct C ABI v1 must preserve
the transaction across the Blood decision: the C frontend validates and
holds a scoped transaction, invokes a native Blood value-only decision
callback with bounded facts, validates the returned plan and applies it
under the same lock, releases every descriptor/resource on all exits.
An exported Blood decision function/callback is contingent on verified
linkage and generated header in an authorized disposable compiler run.
A second cross-ABI entry point may expose only bounded caller-owned
result buffers plus explicit byte counts, not raw descriptors or resource
pointers. Never return allocated C memory that Blood must free with
another allocator. Never accept unvalidated lengths or a plan that
contradicts the proven facts. Do not call the complete C CLI and label it
Blood parity. A C adapter must receive the same independent memory and
I/O review as the assembly adapter. No production Blood use until compiler
provenance/trust, actual FFI, both native architectures and full state
and failure tests are established.

## Per-family readiness and release evidence

| Family | Build and debug acceptance | Dependency/ABI acceptance | Current limit |
|---|---|---|---|
| Python | `python3 -B -m unittest discover -s tests -v`, complete conformance and mail fixture tests; document supported interpreter and installation path | Stdlib inventory, canonical protocol oracle, interpreter security updates | Local manual POC verified; actual mail channel not tested |
| Rust | Locked Cargo build/tests for both targets, optimized benchmark and dependency review | Exact lock/audit, safe Rust source, review transitive native and build-script boundaries | Native local prototype verified; no new adapter parity/release |
| C | Compiler warning-as-error, native debug/optimized, ASan/UBSan, independent static review and failure tests | Pin distribution Jansson/OpenSSL versions; explicit ownership/cleanup, no custom crypto; SBOM and license notices | Native local prototype verified |
| C++ | Matching native targets and sanitizer/failure matrix, RAII lifecycle tests | Same dependencies and explicit exception/ownership boundaries, no allocation across ABI | Native local prototype verified |
| Blood/C hybrid | Separate trusted pinned compiler containment; check/lint and actual native full contract and FFI tests | Review generated header, exact architecture/calling convention, adapter sanitizer/provenance; compiler remains pre-alpha | Finite synthetic model only; no real file/digest ABI |
| Assembly/C hybrid | Actual x86-64 and AArch64 debug/native harness, exhaustive core oracle and full filesystem conformance | Frozen integer ABI, symbol/disassembly review and caller/callee preservation; C adapter owns memory/FDs | Source merged; both native ISA cores and local v1 adapter exercised, separate production/package/transport gates outstanding |

Build instructions, exact commands, tool versions and observed
prototype results currently live in each prototype README and
[NATIVE-EXPERIMENTS.md](NATIVE-EXPERIMENTS.md). Update each per-family
document before advancing its phase: supported platforms and explicit
installation/upgrade/rollback procedure; error and recovery examples;
ABI/ownership and resource model; audited dependency inventory/versions,
license/source notice and security fixes; actual passing test and build
identities. Use a signed manifest or authenticated distribution before
presenting a native package as installable; package digests and candidate
build evidence alone do not establish signature or binary provenance.

## Pipeline and promotion

1. **Source**: freeze exact commit+tree, validate scope/licensing, no
   binaries, keys, local paths or real data; existing Python offline
   and secrets gates must continue to pass.
2. **Native**: independent code review; pinned toolchain and dependencies;
   native matrix on two architectures; exact full semantic and
   filesystem negative tests, memory checks and reproducible commands.
   A Blood compiler run remains independent and explicitly authorized,
   isolated from the owner host. Native tests must not trigger actual mail.
3. **Transport**: verify a real benign owner-approved exchange through
   the supported channel only after independent synthetic acceptance.
   Report sent/delivered/replied only from actual confirming evidence,
   not from locally prepared output. Manual mail import is not a live
   Dot API or synchronized conversation history.
4. **Packaging**: versioned reproducible artifacts, checksums, license
   notices/SBOM, documented install/upgrade/rollback verified on clean
   target environments, preserved user state and exact prior version
   compatibility; no package or signing secret without separate approval.
5. **Review/release**: protected PR and exact required checks, independent
   code and actual acceptance; verify exact normal main run; any
   subsequent release is separate and immutable. No production claim
   until every mandatory gate for that family and adapter actually passes.
6. **Operations**: documented refusal/error states, no silent repair,
   avoid automatic retrieval or repeated sends after uncertainty; preserve
   private local files on interruption, recover only under explicit
   user direction. Use the project security reporting boundary.

[PIPELINE.md](../PIPELINE.md) identifies workflow commands and permissions.
Only secret names (if ever necessary), never values, are permitted in
documentation. Current ordinary workflows do not need service or signing
secrets; no changes to those permissions are included in this design.

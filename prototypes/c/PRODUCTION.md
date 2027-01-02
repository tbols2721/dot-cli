# C and C++ local handoff promotion gate

The original C and C++ local-manual v1 scope remains unchanged.
They do not send mail, connect to Dot, wake an assistant, authenticate a
reply, run a background daemon or implement Python's mock adapter. SHA-256
correlates two local messages; it does not authenticate sender identity.
Keep the existing documented trust boundary (current UID/root trusted).
A held descriptor remains anchored after a path rename; it does not protect
against arbitrary malicious same-UID software or a compromised filesystem.

## Hardened build and exact executable acceptance

Use authenticated distribution packages for compiler, Jansson and OpenSSL
and record their versions and package provenance. Do not install packages
on a user's machine merely to test. On separately disposable native x86-64
and AArch64 Linux jobs, build both clients using the tracked Makefiles.
Warnings are errors; PIE, stack protection, fortify, stack-clash protection,
RELRO/immediate binding, and nonexecutable stack are explicit. The
[partitioned ELF policy](../../conformance/verify_native_elf.py) checks
actual machine ID, ET_DYN/PIE, GNU_STACK, GNU_RELRO/NOW, required shared
libraries, no RPATH/RUNPATH, and stack-check import. Do not infer memory
safety or full syscall isolation from these flags.

Run both existing eight-group conformance and new nine-group finite
adversarial executable suite, with the actual Python reference and actual
C/C++ peers (not a substitute implementation):

```sh
make -C prototypes/c
make -C prototypes/cpp
python3 -B conformance/verify_native_elf.py prototypes/c/dot-cli-c
python3 -B conformance/verify_native_elf.py prototypes/cpp/dot-cli-cpp
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate prototypes/c/dot-cli-c
python3 -B conformance/local_protocol.py --reference ./dot-cli --candidate prototypes/cpp/dot-cli-cpp
python3 -B conformance/native_hardening.py --reference ./dot-cli --candidate prototypes/c/dot-cli-c --peer prototypes/cpp/dot-cli-cpp
python3 -B conformance/native_hardening.py --reference ./dot-cli --candidate prototypes/cpp/dot-cli-cpp --peer prototypes/c/dot-cli-c
```

Repeat both suites against independent AddressSanitizer/UndefinedBehaviorSanitizer
binaries, built with `-O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer`
and normal warning/linker flags. Keep sanitizer failures hard errors. All
fixtures are new synthetic private directories; no user inbox. The extended
suite includes exact unchanged bytes/metadata on corrupted draft byte count,
strict canonical shape/types, 48 deterministic one-bit record mutations,
conflicting states, duplicate/different concurrent replies (exact winner),
bounded lock wait and interrupted child, actual retained directory descriptor
through rename/symlink substitution, actual RLIMIT_FSIZE partial-write
failure and cleanup, ASCII-safe terminal JSON roundtrip across C0/DEL/C1,
bidi/non-BMP/NUL/literal escapes, strict options and input size. The directory
rename and resource-limit cases model specific mechanisms, not a guarantee
against hostile same UID/root, every possible crash point or all filesystems.
Finite deterministic malformed input testing is not an exhaustive fuzzer
or proof of absence of vulnerabilities.

The native v1 parser accepts the documented explicit options/decimal timeout
tokens and refuses duplicate/ambiguous options; Python argparse can accept
some additional spelling forms. Do not rely on undocumented forms. Use
canonical decimal `0` through `60` for interoperable invocation. In
particular, C++ refuses malformed double signs such as `+-0`.
No output error should be interpreted as proof of non-publication: an
already committed local record can survive stdout failure or interruption.
Inspect the existing ID after a failed repeat; do not blindly retry with
new data or assume secure erasure.

### Observed evidence

Exact published baseline previously demonstrated native Linux amd64/arm64
local-protocol parity. The production-hardening successor was actually tested
on Linux x86-64 Debian 13 (GCC/G++ 14.2, Jansson 2.14 and OpenSSL 3.5.10)
and native AArch64 Ubuntu 24.04 (GCC/G++ 13.3, matching Jansson 2.14 headers
and the existing libjansson.so.4/libcrypto runtimes). No host packages were
installed. For each architecture and each client, normal binaries passed
all 8 common and all 9 extended groups; independent ASan/UBSan binaries
passed the same groups, and normal ELF checks passed. These observations
cover tested code and fixtures, not an exhaustive race or security proof.
Integrated CI and release acceptance remain required. No main merge,
published binary or remote service claim follows from this local evidence.

## Native C bounded mail and future optional helper boundary

The [actual prepared-request stage](MAIL-PREPARE.md) implements native
draft preparation and exact export using existing audited primitives. The
[native selected-Sent stage](MAIL-SENT.md) independently parses the narrow
plain-text subset and imports immutable bindings. The
[native selected-reply stage](MAIL-REPLY.md) implements exact thread
correlation, selected MIME parsing, consent and immutable local import.
The complete bounded local-file CLI is still not universal RFC handling,
live mail or a production package. The following proposed optional helper
boundary remains separate and unimplemented for other clients.

Avoid redundant unreviewed RFC 5322/MIME and sensitive mail-state rules. The planned selected-mail contract (separate design, not part of this
candidate) is distinct from native local handoff. A future optional adapter on the same
authorized local machine may explicitly select a reviewed installed helper
implementation. Label its actual backend (e.g. C client + shared Python
mail helper), not independent native mail processing. Design another
reviewed release/installer manifest to pin exact helper/interpreter identity,
version and SHA-256; don't search PATH, current directory, environment,
browser/session or download a replacement. If the verified backend is
absent, report unsupported and do not invoke anything.

Proposed boundary: one typed mail operation with explicit absolute private
outbox, action enum and bounded selected input. Only fixed canonical
arguments enumerated in the future independently reviewed selected-mail contract, exact ID and explicit confirmation;
no shell, command string, redirect, URL, user-selected executable, plugins,
or implicit remote transport. A native process can execute the verified
absolute helper entry point using a reviewed `execve`/spawn policy with
a minimal allowlisted environment, close-on-exec descriptors, no unrelated
state access, no credentials, and no automatic mail client launch. The
helper alone owns its outbox descriptors, locking, canonical envelope,
digest/MIME validation and no-overwrite transaction. The frontend must
not parse or transform message body content; input limit is 64 KiB body
or 256 KiB selected RFC message per operation, bounded before forwarding.
Read-only JSON output on normal commands must be bounded, strict typed
schema with duplicate rejection, exact exit result, no terminal controls,
and truthful unauthenticated state. Raw prepared EML export is a separately
confirmed nonterminal stdout data path, never embedded in JSON/UI or sent.
No arbitrary data is ever treated as command/approval. No body, credential
or configuration is logged. Cancellation, timeout and output failure
must retain explicit committed-vs-unconfirmed semantics without invented
send status; a local helper error can still follow an acknowledged local
write. The caller may inspect the existing ID, not silently re-prepare or
import. Do not claim the separate mail helper until it passes the same
independent actual end-to-end synthetic contract and an explicitly
authorized benign owner test.

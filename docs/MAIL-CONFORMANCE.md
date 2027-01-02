# Selected-mail cross-client intake
This is a source-only test milestone, not native transport implementation.
The Python CLI remains the reference. Test both entry points against
independently constructed RFC fixtures and expected canonical file bytes.
No network, account access, credentials, real addresses, provider keys, live
mail or automated sending. Use only explicitly reviewed executable paths in
a disposable directory and existing trusted toolchain; the harness gives
the child a synthetic HOME/XDG and minimal environment, but is **not** an
OS sandbox and must not be used to execute untrusted compiler outputs.
Each subprocess has a ten-second timeout and tests run finite synthetic
inputs. An untrusted executable must be tested separately in a bounded
resource/network/filesystem sandbox.

```sh
python3 -B conformance/mail_protocol.py --reference ./dot-cli --candidate ./dot-cli
```

A self-comparison runs two independent processes against the same private
outbox with role reversal; it is not a second implementation. Eight groups
cover capability limits, both directions of reviewed request/preparation and
provider-assigned Sent binding, exact RFC export bytes, actual cross-client
reply import, legacy unbound reply, denial and confirmation, malformed
selected Sent and reply, no overwrite/replay, limits/unsafe path/file kinds,
and concurrent identical bind/import. Verify the 18 normal/sanitized
local-manual groups and existing 46 offline tests remain unchanged as
separate current protocol gates. The v1 mail receipt contract is described
in [MAIL-ADAPTER.md](MAIL-ADAPTER.md); exact schema and fixture bytes in
the harness independently reconstruct the reviewed digest and canonical
ASCII JSON with trailing LF. SHA-256 identifies bytes, not a sender,
provider receipt or authorization.

The Rust local mail-file lifecycle now exercises the unchanged full
eight-group contract against the Python reference, alongside three
distinct actual native conformance fixtures:
[mail_prepare.py](../conformance/mail_prepare.py),
[mail_sent_binding.py](../conformance/mail_sent_binding.py), and
[mail_selected_reply.py](../conformance/mail_selected_reply.py).
The full cross-client test is not universal RFC parsing or a live provider
exchange. The strict native subset and extra refusal cases are documented
in [preparation](../prototypes/rust/MAIL-PREPARE.md),
[Sent](../prototypes/rust/MAIL-SENT.md) and [reply](../prototypes/rust/MAIL-REPLY.md).
The C preparation stage runs [mail_c_prepare.py](../conformance/mail_c_prepare.py)
with either Python or Rust as the full reference. Eleven groups verify
actual C draft/prepare/export/deny/compose/show/follow and strict readback.
A separate twelve-group [mail_c_sent.py](../conformance/mail_c_sent.py)
suite tests native selected-Sent inspection and confirmed binding against
both Python and Rust. A twelve-group [mail_c_reply.py](../conformance/mail_c_reply.py)
suite then verifies selected replies, and the unchanged full eight-group
local mail suite tests actual C interoperability. Also exercise each C
scope with Python and ASan/UBSan C. See
[C preparation](../prototypes/c/MAIL-PREPARE.md),
[C Sent scope](../prototypes/c/MAIL-SENT.md) and
[C reply scope](../prototypes/c/MAIL-REPLY.md). Another full candidate
must implement its own local state machine, storage, canonical records,
consent and correlation. A narrowly shared, vetted, bounded RFC/MIME parser
may be separately reviewed; it must not access the outbox or send mail or
replace the language's state machine. Report hybrid dependency/limitations
explicitly. A whole-client launcher or translated output is not language
parity. Before such an adapter can claim compatibility it must also pass
the existing Python parser adversarial fixtures, explicit malformed and
unsupported MIME handling, architecture-specific native tests, sanitizer
gates as applicable, and byte-level cross-client exchange in both
directions. Implementation-specific error wording is not a proof of
compatibility. Unsupported selected messages must fail closed; do not
silently truncate, guess addresses, or normalize signatures/HTML into a
match. [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322),
[RFC 2045](https://www.rfc-editor.org/rfc/rfc2045) and
[RFC 2046](https://www.rfc-editor.org/rfc/rfc2046) are relevant standards,
not claims that every valid RFC message is supported.

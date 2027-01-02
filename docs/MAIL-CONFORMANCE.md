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

No native mail entry point currently claims this **full** suite.
The Rust selected-Sent stage has a deliberately smaller, distinct actual
native conformance harness, [mail_sent_binding.py](../conformance/mail_sent_binding.py).
It reuses independent fixture/byte oracles, does not substitute for the
full harness, and exercises Python preparation/reply with native Rust
inspection, binding, and status. The separate selected-reply stage
[mail_selected_reply.py](../conformance/mail_selected_reply.py) tests
native preview, explicit confirmed import and canonical readback in both
directions after Python preparation and optional provider-assigned binding.
See [Sent contract](../prototypes/rust/MAIL-SENT.md) and
[reply contract](../prototypes/rust/MAIL-REPLY.md). Native preparation remains
unsupported. A future full candidate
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

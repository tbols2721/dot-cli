# Pipeline runbook

**Repository:** dot-cli  
**Scope:** Current default branch `main`, verified against source commit `26026e33467ae69426d224911b85f1081bf365ca` on 2027-01-02. Workflow files are the executable authority. This document explains their operation; it does not change their behavior or grant permission to run releases.

## Architecture and trust boundary

See [README.md](README.md), [SECURITY.md](SECURITY.md), and [design](docs/DESIGN.md). Phase 1 includes a local terminal-first mock; the local manual handoff POC is a separate file-exchange mode. It uses standard-library Python 3.11+ and SQLite. Local state records request metadata, a salted payload digest and mock receipt, not the raw message body. A hash is not encryption; do not use sensitive content. The private state directory is outside checkout with restrictive owner/mode checks. Input bounds, escaping, explicit consent, durable duplicate handling and a refusal of unsafe state paths are part of the contract. No direct Dot API, memory access, automatic wake or external message delivery exists. Manual handoff uses explicit synthetic file requests and responses on a chosen connected computer, not a delivery receipt.

Two interoperability probes are separate: schema generation inventories documented Codex methods in an isolated home; the desktop probe can inspect a registered handler or prepare a human-reviewed draft URI, not open programs or send messages. They are not evidence of a real integration.

## Pipeline and required checks

[Offline CLI and interoperability checks](.github/workflows/probes.yml) runs on main push and PR. Required strict context `offline` on Ubuntu 24.04 (10 min); main requires PR and resolved reviews. It executes `python3 -B -m unittest discover -s tests -v`, including synthetic real-process local handoff, correlation, duplicate/denial, malformed input and path boundary cases, then the exact tracked-source scan. All external Actions in these workflow definitions use full commit SHA pins. Checkout disables credential persistence; default workflow scope is contents read. The secret scan downloads Gitleaks 8.30.1 over HTTPS, validates the fixed SHA-256 archive checksum before extracting the executable, scans a Git archive of the exact tracked tree, and redacts findings completely. No uploaded artifacts, dependency auditor or separate SAST job is configured. Standard-library-only Python has no external lockfile; adding a dependency requires a reviewed lock and security coverage change.

## Native research experiment boundary

The Rust, C and C++ experiments are separate source-only implementations of
the reviewed local manual protocol. The existing required `offline` job
still runs the Python and probe tests plus exact tracked-source secret
scan. It does **not** establish native build, conformance, sanitizer, ARM64
or package-release success. Separate [Native Linux local protocol](.github/workflows/native-linux.yml)
uses pinned Rust 1.100.1 and authenticated Ubuntu build dependencies on
actual GitHub-hosted x86-64 and ARM64 jobs, names `native-linux (x86_64)`
and `native-linux (aarch64)`, 25 minutes each. It checks native executable
identity, all ten real local-protocol pairs, C-family ELF and C/C++ extended
hardening, separate ASan/UBSan binaries, Rust unit and assembly core/reject
fixtures. Read [native experiment evidence and test matrix](docs/NATIVE-EXPERIMENTS.md)
for the distinct coverage classes and exact script. After independently reviewed PR12 and exact post-main success, both
native contexts and `offline` are required by the active strict default
branch ruleset, all pinned to GitHub Actions integration 15368. The
verified policy retains protected pull requests, resolved review threads,
no bypass, no force push or deletion. Immutable release-tag rules are
unchanged. See the [exact successful main native run](https://github.com/tbols2721/dot-cli/actions/runs/53235827991)
and [offline run](https://github.com/tbols2721/dot-cli/actions/runs/53235828082). No provider, credentials, artifact publication, or live mailbox.
Do not silently substitute fixture-only or skipped native jobs for passed
checks. There are no signing credentials, live mailbox tests, or native
publication workflows in this experiment. Blood source is retained as a
separate finite synthetic model. Its independently reviewed, one-time
[branch experiment](https://github.com/tbols2721/dot-cli/actions/runs/53226333601)
completed on both architectures. The experiment workflow is excluded from
main; no Blood compiler download, build or execution occurs in ordinary CI.
See [actual scope and limits](experiments/blood/BLOOD-POC.md).

### Rust local mail-file contract (not live delivery)

The Rust local mail-file lifecycle runs the unchanged full cross-client
Python/Rust contract and three focused suites after a locked offline build:

```sh
python3 -B conformance/mail_protocol.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_prepare.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_sent_binding.py --reference ./dot-cli --candidate "$BIN"
python3 -B conformance/mail_selected_reply.py --reference ./dot-cli --candidate "$BIN"
```

See [preparation contract and tests](prototypes/rust/MAIL-PREPARE.md),
[Sent stage evidence](prototypes/rust/MAIL-SENT.md) and
[reply stage evidence](prototypes/rust/MAIL-REPLY.md). Each existing required
dual-architecture native job runs four eight-group actual CLI suites on
the exact staged, byte-compared single-link executable and requires ten
Rust units (the previous eight plus two preparation units).
The existing ten local-manual pair groups, ELF/assembly and sanitizer
checks, Python offline tests, strict context names, runner/toolchain pins
and permissions are unchanged. The scoped suites are additional gates
inside each existing native context, not a new context. Hosted success for
this new source requires actual protected PR/main runs; no prior local
result substitutes. No release, signing, secrets or live mail workflow
is introduced.

### C bounded local-file mail

C supports preparation, compose/export, denial, selected-Sent inspection
and confirmed binding, selected-reply inspection and confirmed import,
and validated status/follow of explicit local records. Each existing native
context runs the eleven-group [C preparation test](conformance/mail_c_prepare.py),
twelve-group [C selected-Sent test](conformance/mail_c_sent.py), and
twelve-group [C selected-reply test](conformance/mail_c_reply.py) three
times each: Python/C, Rust/C and Python/instrumented C. The unchanged
eight-group [full local-mail contract](conformance/mail_protocol.py) also
runs with each C peer and instrumented C. See
[preparation](prototypes/c/MAIL-PREPARE.md), [Sent scope](prototypes/c/MAIL-SENT.md)
and [reply scope](prototypes/c/MAIL-REPLY.md).
All earlier normal and ASan/UBSan, ELF, pair/assembly and offline gates,
permissions, context names and dependency setup remain unchanged.

## Local reproduction

```sh
python3 -B -m unittest discover -s tests -v
```

Use synthetic fixture text and isolated temporary state, not a real assistant account.
The Python selected email adapter is exercised by the same offline
unit discovery (actual CLI synthetic drafts, local exports and selected
reply imports). No SMTP, provider, mailbox, credentials, client
execution or network is required; test evidence is not live delivery.
See [mail adapter](docs/MAIL-ADAPTER.md) and
[production promotion criteria](docs/PRODUCTION-ROADMAP.md). If manually testing the mock CLI, follow its documented draft/review/confirm sequence in [README.md](README.md). Verify restart, duplicate, mismatch, denial, permission and oversized-input cases. The mock delivery receipt is local; it is never a remote confirmation. Do not run an actual Codex session as a CI substitute, scrape private endpoints, use session cookies or export account state.

## Delivery and credential boundaries

No packaging or release/deploy workflow, schedule or provider secret is configured. The standalone CLI offers mock and explicitly selected local manual file exchange; intended networked commands in the README remain design targets. CI requires no owner account or API access; any supported real transport/authentication must undergo separate design, privacy/consent review and authorization. Keep state, actual conversations, user identities, credentials and logs out of Git and URLs. Follow the project's security reporting boundary. Do not turn ordinary protected merges into published releases without verified package and explicit release approval.

## Change and incident procedure

1. Work on an isolated branch. Review the exact diff, dependency and action changes, output scope, and affected tests. Update this document when workflow commands, permissions, required contexts, artifact names, or triggers change.
2. Open a pull request; check the exact candidate SHA and all applicable required contexts in the Actions UI. A green check on a different commit is not evidence. Automated tests never involve an actual assistant; the optional owner-directed synthetic closed-loop check is a separate manual acceptance test. Investigate failures without disabling checks, suppressing findings, widening credentials, or creating fake test results.
3. Merge only through the normal review and branch policy. Verify post-merge workflow results for the exact new main SHA. Do not mistake a skipped publication job for a published release.
4. If a security gate fails, preserve redacted evidence, contain any actual exposure, revoke/rotate affected credentials through the authorized service, repair the cause, and rerun the exact candidate. Scanner success is not proof of complete vulnerability coverage. Never commit private scan logs, raw credentials or actual personal data.

GitHub primary references: [Actions workflow syntax](https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions), [security hardening for GitHub Actions](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions), [repository rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets). Repo-specific claims are sourced to the linked workflow and operational documentation above.

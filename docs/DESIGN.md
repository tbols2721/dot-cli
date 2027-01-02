# Dot CLI: architecture and phased delivery

**Draft 0.2 | 2027-01-01 | Architecture; local manual POC implemented separately**

## 1. Objective

One terminal interface for a personal assistant and coding agent. The primary experience is a continuation of an existing ChatGPT dot, including relevant context and ongoing work where the supported channel permits it. The second experience is structured handoff to Codex, with local workspaces, progress, results and approvals.

This distinction is critical: a new API agent with a similar prompt is not the same dot. An open-source Codex harness cannot confer access to a managed personal assistant, its memory, or its connected accounts.

## 2. Feasibility and integration choices

| Route | What it can provide | Status |
|---|---|---|
| Official dot API | A direct terminal-native connection to the existing assistant | No documented public personal-Dot messaging API identified in the reviewed sources. Do not invent one. |
| Local manual file handoff | Owner-directed ChatGPT read/reply on a connected computer | Implemented offline POC; no automatic wake or authenticated reply. See [local protocol](LOCAL-HANDOFF.md). |
| dot email | Owner-authenticated messages and replies on a supported contact channel; existing dot identity and context | Best first supported-channel candidate. Availability, sender identity, reply behavior and latency must be verified on an authorized account. |
| dot Slack DM | Existing Dot conversation in an authorized Slack channel | Optional later adapter only if official API permits the owner's messaging workflow. Do not impersonate an owner through a bot account. |
| Codex SDK/app-server | Local Codex threads, streamed work, approvals and interruption | Documented independent coding integration. Does not expose dot memory. |
| New API assistant | Separate assistant with application-owned context and billing | Optional distinct future mode, labeled clearly; not a silent replacement. |

OpenAI documents that supported contact methods reach the same dot, but conversation histories remain channel-specific and sharing protections still apply. Email requests must originate from the owner's verified account. The CLI will not obtain ChatGPT session cookies, reverse-engineer private endpoints, scrape private chats, extract credentials, or bypass approval systems.

Use a user-configured official mail-provider API with OAuth (or another provider's supported owner-authenticated submission mechanism) for the initial transport. No mailbox-wide import. First prove the intended account can send a harmless request, receive an authenticated reply and correlate it to the original request. The owner must authorize the live test and the chosen credential flow. If transport fails, the UI must report that it is disconnected, not switch identities.

## 3. User experience

A profile contains a user-selected display label, channel capabilities, and references to credentials. No identity, account, provider-specific ID, machine, or dot name is hard-coded. Support multiple profiles with strict isolation. The transport and coding adapter contracts are independent. Avoid coupling core state to any mail provider, operating system, TUI library or particular Codex version. Only the adapter may depend on a provider-specific SDK. Use the official product terms: ChatGPT, dot (a personal assistant), Codex, ChatGPT desktop app, Work, MCP and plugin. Dot CLI is an independent project name.


- **Chat:** terminal-native scrollback, multiline editing, markdown rendered without dangerous terminal control codes, keyboard shortcuts, search and explicit copy.
- **Requests:** durable IDs, draft/send distinction, pending/accepted/unknown/delivered/replied states, cancellation only where supported, explicit retry on uncertain delivery.
- **Work:** handoff drafts, workspace and file selection, task progress, links to source artifacts, explicit distinction between remote dot replies and local Codex messages.
- **Approvals:** surface original approval links or documented Codex approval requests. Never approve on the user's behalf; never imply that a mail message can authorize a privileged action.
- **Pipelines:** optionally pipe text into a draft; review exact recipient and payload before transmission. Machine-readable JSONL output for scripts, with plain text output for humans. Stdin is content, not executable shell instructions.
- **Local-first:** no default cloud backend operated by this project; no telemetry. Preserve the user's choice of official authentication and sandbox.

Examples (design targets only):

```sh
git diff --stat | dot-cli draft --subject "Review these changes"
dot-cli ask --wait "Summarize my open tasks"
dot-cli follow 01EXAMPLE
dot-cli handoff --repo . --plan "Add regression tests; do not merge"
dot-cli status --json
```

Human-facing output distinguishes "queued locally", "submitted to transport", "reply received" and "work verified". A transport acceptance receipt is not evidence that the dot performed any action.

## 4. Architecture

```text
             +--------------------------+
             | CLI / keyboard-first TUI |
             +------------+-------------+
                          |
             +------------v-------------+
             | Request router + policy  |
             | Preview, scope, consent  |
             +------+-------------+-----+
                    |             |
          +---------v------+  +---v------------------+
          | dot transport  |  | Codex adapter         |
          | mock / manual / email |  | SDK or app-server     |
          +---------+------+  +---+------------------+
                    |             |
       Supported Dot channel    Local Codex process
                    |             |
             Existing Dot       Sandboxed workspace
                    |
             Acknowledgments / replies

      Local SQLite: request IDs + state + correlation;
      message bodies opt-in, never committed to Git.
      Credentials: OS keyring / provider OAuth, separate from DB.
```

**Implementation recommendation:** start with TypeScript and a small Node LTS CLI core to share the official Codex SDK integration surface. Use a transport interface and standard system-native credential storage. Start with basic line-oriented terminal UX; add a richer TUI only after transport and reliability work. If protocol integration requires more control, use the official app-server client protocol in a separate adapter. Keep a later Rust native client possible by documenting a compact JSON protocol and transport contracts, but avoid maintaining two clients in the first release.

Core modules:

- `core/`: request lifecycle, typed event envelope, correlation, policy and error handling.
- `transports/`: mock (no network), owner-authenticated email, future supported channel adapters.
- `codex/`: explicit-handoff adapter; SDK first, app-server where needed.
- `storage/`: migrations, opt-in local history, retention and purge; restrictive permissions.
- `cli/`, `tui/`: input/output, previews, accessibility and safe text rendering.
- `tests/`: synthetic transport contracts, malformed responses, interrupted transactions, security and protocol compatibility.

Store configuration outside the repository using XDG directories (Linux); the manual POC instead requires the explicit path of a private inbox. Store tokens in an approved system credential store, never in command-line arguments, stdout, logs or SQLite. Use restrictive permissions and an explicit permission error if secure storage is unavailable; do not fall back to plaintext secrets.

### Event contract

Use versioned, bounded JSON records: request_id, transport_id, event type, timestamp, channel, state, correlation ID, optional sanitized display text. Never accept an email body, model output or repository file as a control event. Reject unknown privileged event types. Use strict schemas, bounded payload sizes and authenticated transport metadata. Keep correlation IDs random, non-secret and unique; deduplicate notifications. Never blindly resend after a timeout.

### Codex integration

1. Standalone `dot-cli` sends reviewed requests, receives replies, and optionally prepares a local task.
2. Codex SDK executes a user-approved handoff in a selected workspace with existing sandbox and approval policies; no automatic execution of text from the dot.
3. Add a minimal local MCP server that exposes read-only request status and a **draft** handoff tool. Sending a request must be confirmed explicitly in the trusted client. MCP is a tool interface for Codex, not a personal dot API.
4. Consider a Codex plugin or upstream-compatible UI integration only after contract tests pass. Use a small feature branch and documented extension points; avoid increasing the long-term merge burden of a custom Codex fork.
5. If a future official dot API becomes available, implement a new transport behind the same interface after reviewing its documented scopes.

## Desktop integration

See [desktop integration feasibility](DESKTOP.md). Prefer documented application deep links and local plugin/MCP support for human-reviewed Codex handoffs. This does not establish a Dot messaging API. A desktop adapter must accurately advertise its supported capabilities and never silently fall back to a separate identity.

## 5. Trust and operational boundaries

- Do not import ChatGPT sessions, private history, account credentials or memory. A request includes only user-approved content.
- A network message is untrusted input, including a message from a legitimate assistant. No remote response executes a local command, writes a file, sends mail, changes a repository or grants access automatically.
- Require user confirmation for outbound messages, file attachments, worktree paths and execution. Preserve provider-native approvals; never auto-approve.
- Bind any optional local service to a user-owned Unix socket, restrictive permissions, and peer identity; no default listening TCP port.
- Limit recipient to the user's verified dot contact. Reject CC/BCC and unexpected forwarding. Verify reply provenance using provider-supported authentication signals and exact thread correlation. Authentication failures are quarantined, not rendered as trusted results.
- Redact secrets and PII in diagnostics; no remote crash reports or broad mailbox reads.
- Make destructive local operations separate and reversible when possible. No background daemon that executes arbitrary requests. Respect provider limits and quotas; expose unknown and not-supported states.
- Separate dot subscription entitlements from Codex and developer API billing. The client must not claim included usage or silently use a paid API.
- Public repository contains only source, documentation and synthetic fixtures. No owner-specific email address, machine paths, repo state, conversations or credentials.

## 6. Milestones and decision gates

| Phase | Deliverable | Exit criteria |
|---|---|---|
| 0 (design; now) | Public specification and trust model | Decide on channel feasibility, interface and risks; no live secrets. |
| 1 (prototype) | Mock adapter, CLI, SQLite state, synthetic fixtures | Unit and integration tests for draft/send, bounded input, duplicate replies, crash recovery, control-character handling; no network needed. |
| 2 (real identity proof) | Owner-approved official email adapter | One harmless closed-loop request, correct owner identity, actual reply correlation; cross-channel continuity test with non-sensitive fact; live test only after explicit authorization. If unavailable, stop and document blocker. |
| 3 (TUI) | Conversation view, inbox, links and persistent tasks | Keyboard-only workflows; safe rendering; reconnect, timeout, offline and cancellation states; no accidental duplicate transmission. |
| 4 (Codex companion) | SDK/app-server integration and optional local MCP read-only + draft tools | Real synthetic workspace with approval deny/allow, stop, resume, no unintended write; exact tested Codex version recorded. |
| 5 (public beta) | Reproducible Linux x86_64/ARM64 packages, documented install/uninstall; optional macOS | Independent review, CI on both architectures, no high-severity blockers, dependency and secret scans, integrity checks, no real user data. |
| 6 (later) | Optional native UI/plugin and officially supported new transport | Only after stable identity, latency, protocol compatibility and safety evidence. |

Estimated engineering order, not a promise: mock CLI first, real channel and desktop feasibility next, then TUI and Codex integration. A supported direct dot API would remove mail-specific latency, but must be an actual documented and authorized capability.

## 7. Acceptance tests

- **Identity:** prove the same configured assistant replies; test that an approved non-sensitive fact from another supported channel is available where appropriate. No direct memory dump.
- **Authentication:** missing/revoked token, wrong verified identity, mail spoof, unexpected recipient and reply mismatch fail closed.
- **Transport:** dropped connection, partial/uncertain send, duplicate notification, out-of-order replies, delayed work, loop prevention, bounded attachment size.
- **Terminal:** ESC and OSC sequences, link targets, malformed Unicode, multiline input; never allow clipboard escape, terminal title overwrite or command substitution.
- **Consent:** user declines send, attachment, handoff or privileged action; no network/write occurs. Unsupported cancellation is truthful.
- **Codex:** isolated temporary repository test; native sandbox blocks an out-of-scope write, user denial is honored; compare actual diff and test status.
- **Data:** private state outside checkout; purge and retention, database migration and restart, permission test; no credentials in logs or artifacts.
- **CI:** pinned action commits, read-only jobs, reproducible lockfiles, secret/dependency scanners, static analysis, synthetic tests, versioned checksummed immutable releases; signing only after a documented key plan.

## 8. Public engineering decisions

Document assumptions, protocol versions, threat model and limitations. Open issues for milestones and use small reviewed pull requests. The first public commit contained design only. The mock and manual POC do not establish a direct networked assistant transport. Pick a project license before soliciting external contributions. Do not use OpenAI branding to imply endorsement.

## 9. Primary sources

- [OpenAI: Message your dot](https://learn.chatgpt.com/docs/dots/channels) (official contact methods, same dot identity, owner-authenticated email).
- [OpenAI: Connect computers and apps to your dot](https://learn.chatgpt.com/docs/dots/computers-and-apps) (connected computers and Codex tasks).
- [OpenAI: Codex as a platform](https://developers.openai.com/blog/codex-as-a-platform) (open harness, SDK, app-server, scope boundaries).
- [OpenAI: Build an MCP server](https://developers.openai.com/plugins/build/mcp-server) (tool interfaces and authentication).
- [OpenAI: Codex source](https://github.com/openai/codex) (open implementation, version-specific verification).
- [OpenAI: Dots security](https://learn.chatgpt.com/docs/enterprise/dots-security) (managed permission and identity boundaries).

Reviewed on 2027-01-01 UTC. Recheck documentation before implementing live adapters; account availability and protocol versions can change.

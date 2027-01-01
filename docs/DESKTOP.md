# ChatGPT desktop app integration

## Verified documented surfaces

1. **Deep links.** The ChatGPT desktop app supports the `codex://` URL scheme. The documented `codex://new?prompt=...` form prepopulates a local chat composer. A user can review and send it. An optional workspace path or existing repository origin can select the workspace. It is not a personal dot messaging endpoint and cannot return responses to a terminal.
2. **Plugins and MCP.** The desktop app, Codex CLI, and IDE extension can share configuration for the same Codex host. A local STDIO MCP server can expose narrowly scoped request/status and draft-handoff tools from Dot CLI. A plugin can package the tool schema and instructions. This makes the companion accessible from supported Codex/Work contexts; it does not itself grant access to a personal dot's conversation or memory.
3. **Connected computer.** The dot may work on an authorized connected computer and coordinate local Codex tasks. An opt-in companion can make a specific, reviewed local request file available for a dot to inspect when the owner asks. This is a useful handoff pattern, not a push-message API or automatic wake mechanism.
4. **Official app UI.** A dot has a supported interface in the desktop app. On compatible macOS versions there is a menu-bar/keyboard entry point. Opening a user-selected UI is different from automating a send or reading private history. No documented Linux dot-specific deep link was identified in the reviewed reference.
5. **Codex app-server.** Intended for client protocols with streams and approvals; the local command is currently documented as experimental. Integrate against a supported version, isolate protocol changes, and do not treat it as a production-stable personal-dot API.

A Linux environment check confirmed the installed ChatGPT desktop application is the registered handler for the documented `codex://` scheme. This establishes that the desktop launcher exists, not that a personal dot API exists. No chat was opened and no message was sent.

## Proposed adapter

- `desktop launch`: present an exact, non-sensitive draft and offer to open a documented Codex composer using a validated URI; the user sends in the desktop app.
- `desktop attach`: optionally discover supported local MCP configuration only with authorization. Publish a read-only request status API and explicit draft tool. Install through an official plugin flow rather than editing or injecting desktop application internals.
- `desktop open`: user selects and opens their existing dot using the app's supported UI. Keep this a human-reviewed navigation feature; do not automate submit or transcript retrieval.
- `transport`: actual dot send/receive only through an explicitly configured, verified supported channel. Initially evaluate owner-authenticated email; reserve a native adapter for a future official interface.

Capability flags must distinguish launch, draft, send, receive, follow, cancel and approvals. Never present a draft-only adapter as a full duplex chat transport. Tests use a mock launcher and synthetic URLs; validate percent-encoding, forbid credential data in links (which may enter OS logs), and confirm a draft is not auto-sent. No network sending or configuration writes in the default test suite.

## Rejected routes

Do not read session tokens, browser cookies, desktop private databases or service internals; do not patch the signed desktop application, intercept authentication, invoke undocumented bridge endpoints, scrape private chat history or automate confirmations. Do not use a Codex plugin to misrepresent a new agent as the owner's existing dot.

## Sources

- [Desktop commands and documented deep links](https://learn.chatgpt.com/docs/app/commands)
- [Model Context Protocol for ChatGPT and Codex](https://learn.chatgpt.com/docs/extend/mcp)
- [Plugins](https://learn.chatgpt.com/docs/plugins)
- [Message your dot](https://learn.chatgpt.com/docs/dots/channels)
- [Connect computers and apps to your dot](https://learn.chatgpt.com/docs/dots/computers-and-apps)
- [Codex app-server migration guidance](https://learn.chatgpt.com/docs/mcp-server)

## Probe results: installed CLI protocol

The documented `codex app-server generate-json-schema` command was run in an isolated temporary home (no session credentials) using Codex CLI 0.179.0. It emitted 333 JSON schema files, including the four message-direction schemas. The inventory recorded 110 client request methods, one client notification, ten server requests, and 88 server notifications. Known thread/turn and approval methods were present. No method identifier matched the lexical pattern for "dot". This is a limited observation of the exported Codex protocol, not proof about undocumented managed services.

The independent utilities in `tools/` reproduce the schema inventory or inspect the registered desktop protocol handler. They expose only a version, schema file digests, validated method names and capabilities; they do not inspect personal messages, session credentials, network traffic, private endpoints or desktop databases.

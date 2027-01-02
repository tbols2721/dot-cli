#![forbid(unsafe_code)]
mod mail;
mod protocol;
mod storage;

use protocol::{LIMIT, Result, base, body, canonical, check_id, digest, is_hex, shape};
use serde_json::{Value, json};
use std::{
    env,
    io::{self, IsTerminal, Read, Write},
    process::ExitCode,
    thread,
    time::{Duration, Instant},
};
use storage::Inbox;

struct Args {
    inbox: String,
    action: String,
    id: String,
    confirm: bool,
    request_digest: String,
    seconds: u64,
}

fn args(input: &[String]) -> Result<Args> {
    if input.len() < 4 || input[0] != "local" || input[1] != "--inbox" {
        return Err("Use local --inbox ABSOLUTE_DIRECTORY followed by a local action.");
    }
    let action = input[3].clone();
    let mut a = Args {
        inbox: input[2].clone(),
        action,
        id: String::new(),
        confirm: false,
        request_digest: String::new(),
        seconds: 30,
    };
    if matches!(a.action.as_str(), "init" | "draft") {
        if input.len() != 4 {
            return Err("Unexpected local argument.");
        }
        return Ok(a);
    }
    if !matches!(
        a.action.as_str(),
        "submit" | "deny" | "read" | "reply" | "show" | "follow"
    ) || input.len() < 5
    {
        return Err("Unsupported local action.");
    }
    a.id = input[4].clone();
    check_id(&a.id)?;
    let mut i = 5;
    let mut timing_set = false;
    while i < input.len() {
        match input[i].as_str() {
            "--confirm" if matches!(a.action.as_str(), "submit" | "reply") && !a.confirm => {
                a.confirm = true
            }
            "--request-digest"
                if a.action == "reply" && a.request_digest.is_empty() && i + 1 < input.len() =>
            {
                i += 1;
                a.request_digest = input[i].clone();
                if !is_hex(&a.request_digest, 64) {
                    return Err("Invalid request digest.");
                }
            }
            "--seconds" if a.action == "follow" && !timing_set && i + 1 < input.len() => {
                i += 1;
                timing_set = true;
                a.seconds = input[i]
                    .parse()
                    .map_err(|_| "Follow timeout must be 0–60 seconds.")?;
                if a.seconds > 60 {
                    return Err("Follow timeout must be 0–60 seconds.");
                }
            }
            _ => return Err("Unexpected local argument."),
        }
        i += 1;
    }
    if matches!(a.action.as_str(), "submit" | "reply") && !a.confirm {
        return Err("Explicit --confirm required. Nothing written.");
    }
    if a.action == "reply" && a.request_digest.is_empty() {
        return Err("Request digest required.");
    }
    Ok(a)
}

fn stdin_body() -> Result<String> {
    let mut bytes = Vec::new();
    io::stdin()
        .lock()
        .take((LIMIT + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| "Local input error.")?;
    if bytes.is_empty() || bytes.len() > LIMIT {
        return Err("Provide 1–65536 UTF-8 bytes on stdin.");
    }
    String::from_utf8(bytes).map_err(|_| "Input must be valid UTF-8.")
}

struct Loaded {
    draft: Value,
    denied: Option<Value>,
    req: Option<Value>,
    reply: Option<Value>,
}
impl Loaded {
    fn load(inbox: &Inbox, id: &str) -> Result<Self> {
        let draft = inbox
            .read(id, "draft", false)?
            .ok_or("Expected local envelope is missing.")?;
        shape(&draft, id, "draft", &["salt", "digest", "bytes"])?;
        let salt = draft["salt"].as_str().ok_or("Invalid local draft.")?;
        let checksum = draft["digest"].as_str().ok_or("Invalid local draft.")?;
        let length = draft["bytes"].as_u64().ok_or("Invalid local draft.")?;
        if !is_hex(salt, 32) || !is_hex(checksum, 64) || length == 0 || length > LIMIT as u64 {
            return Err("Invalid local draft.");
        }
        let denied = inbox.read(id, "denied", true)?;
        let req = inbox.read(id, "request", true)?;
        let reply = inbox.read(id, "reply", true)?;
        if let Some(x) = &denied {
            shape(x, id, "denied", &["request_digest"])?;
            if x["request_digest"].as_str() != Some(checksum) || req.is_some() || reply.is_some() {
                return Err("Conflicting local envelope state.");
            }
        }
        if let Some(x) = &req {
            shape(x, id, "request", &["body", "request_digest"])?;
            let text = body(&x["body"])?;
            if x["request_digest"].as_str() != Some(checksum)
                || text.len() as u64 != length
                || digest(text, Some(salt))? != checksum
            {
                return Err("Request differs from reviewed local draft.");
            }
        }
        if let Some(x) = &reply {
            shape(x, id, "reply", &["body", "request_digest", "body_digest"])?;
            let text = body(&x["body"])?;
            if req.is_none()
                || x["request_digest"].as_str() != Some(checksum)
                || x["body_digest"].as_str() != Some(digest(text, None)?.as_str())
            {
                return Err("Response correlation or integrity check failed.");
            }
        }
        Ok(Self {
            draft,
            denied,
            req,
            reply,
        })
    }
    fn result(&self, id: &str) -> Value {
        let mut result = base(if self.denied.is_some() {
            "denied"
        } else if self.reply.is_some() {
            "reply_available"
        } else if self.req.is_some() {
            "awaiting_manual_reply"
        } else {
            "draft"
        });
        result["id"] = json!(id);
        result["request_digest"] = self.draft["digest"].clone();
        result
    }
    fn shown(&self, id: &str) -> Value {
        let mut result = self.result(id);
        if let Some(x) = &self.reply {
            result["reply"] = x["body"].clone();
            result["body_digest"] = x["body_digest"].clone();
        }
        result
    }
}

fn run(a: &Args, text: Option<String>) -> Result<Value> {
    if a.action == "init" {
        let _inbox = Inbox::open(&a.inbox, true)?;
        return Ok(base("initialized"));
    }
    if a.action == "follow" {
        let deadline = Instant::now() + Duration::from_secs(a.seconds);
        loop {
            let result = {
                let inbox = Inbox::open(&a.inbox, false)?;
                Loaded::load(&inbox, &a.id)?.shown(&a.id)
            };
            if result["state"] != "awaiting_manual_reply" || Instant::now() >= deadline {
                return Ok(result);
            }
            thread::sleep(
                Duration::from_millis(100).min(deadline.saturating_duration_since(Instant::now())),
            );
        }
    }
    let inbox = Inbox::open(&a.inbox, false)?;
    if a.action == "draft" {
        let text = text.ok_or("Invalid local body.")?;
        let id = protocol::new_id()?;
        let salt = protocol::random_hex()?;
        let d = digest(&text, Some(&salt))?;
        inbox.publish(
            &id,
            "draft",
            &json!({"schema":1,"id":id,"kind":"draft","salt":salt,"digest":d,"bytes":text.len()}),
        )?;
        let mut result = base("draft");
        result["id"] = json!(id);
        result["bytes"] = json!(text.len());
        result["preview"] = json!(text);
        return Ok(result);
    }
    let st = Loaded::load(&inbox, &a.id)?;
    let mut result = st.result(&a.id);
    let rid = &a.id;
    let checksum = st.draft["digest"].as_str().ok_or("Invalid local draft.")?;
    match a.action.as_str() {
        "submit" => {
            if st.denied.is_some() {
                return Err("Draft denied. Create a new draft.");
            }
            let text = text.ok_or("Invalid local body.")?;
            if digest(&text, st.draft["salt"].as_str())? != checksum
                || st.draft["bytes"].as_u64() != Some(text.len() as u64)
            {
                return Err("Payload differs from reviewed draft. Nothing written.");
            }
            if st.req.is_none() {
                inbox.publish(
                    rid,
                    "request",
                    &json!({"schema":1,"id":rid,"kind":"request",
                                                   "body":text,"request_digest":checksum}),
                )?;
            }
            result["state"] = json!(if st.reply.is_some() {
                "reply_available"
            } else {
                "awaiting_manual_reply"
            });
        }
        "deny" => {
            if st.req.is_some() {
                return Err("Request already submitted locally; retraction unsupported.");
            }
            if st.denied.is_none() {
                inbox.publish(
                    rid,
                    "denied",
                    &json!({"schema":1,"id":rid,"kind":"denied",
                                                                     "request_digest":checksum}),
                )?;
            }
            result["state"] = json!("denied");
        }
        "read" => {
            let req = st
                .req
                .as_ref()
                .ok_or("No reviewed submitted request to read.")?;
            result["request"] = req["body"].clone();
        }
        "reply" => {
            if st.req.is_none() || a.request_digest != checksum {
                return Err("No matching reviewed request and digest. Nothing written.");
            }
            let text = text.ok_or("Invalid local body.")?;
            let body_digest = digest(&text, None)?;
            let proposed = json!({"schema":1,"id":rid,"kind":"reply","body":text,
                                "request_digest":checksum,"body_digest":body_digest});
            match &st.reply {
                Some(existing) if *existing != proposed => {
                    return Err("A different local reply already exists. Nothing overwritten.");
                }
                None => inbox.publish(rid, "reply", &proposed)?,
                _ => {}
            }
            result["state"] = json!("reply_available");
            result["body_digest"] = json!(body_digest);
        }
        "show" => return Ok(st.shown(rid)),
        _ => return Err("Unsupported local action."),
    }
    Ok(result)
}

fn execute(raw: Vec<String>) -> Result<(mail::Output, bool)> {
    let options = if raw.first().is_some_and(|x| x == "--json") {
        &raw[1..]
    } else {
        &raw[..]
    };
    if options.len() == 1 && options[0] == "capabilities" {
        return Ok((protocol::capabilities().into(), false));
    }
    if options.first().is_some_and(|x| x == "mail") {
        return mail::execute(
            options,
            raw.first().is_some_and(|x| x == "--json"),
            io::stdout().is_terminal(),
        );
    }
    let a = args(options)?;
    let text = if matches!(a.action.as_str(), "draft" | "submit" | "reply") {
        Some(stdin_body()?)
    } else {
        None
    };
    let output = run(&a, text)?;
    let pending = a.action == "follow" && output["state"] == "awaiting_manual_reply";
    Ok((output.into(), pending))
}

fn main() -> ExitCode {
    // args_os avoids panicking on malformed UTF-8 environment/arguments.
    let raw: std::result::Result<Vec<_>, _> =
        env::args_os().skip(1).map(|x| x.into_string()).collect();
    let (output, human, local, mail) = match raw {
        Ok(raw) => {
            if raw == ["mail", "--help"] {
                println!(
                    "Local prepared mail file exchange; no send or mailbox access. Usage: dot-cli-rust [--json] mail capabilities | mail --outbox ABSOLUTE_DIRECTORY ACTION. Actions: init | draft --from ADDRESS --to ADDRESS | prepare ID --request-digest HEX --confirm | deny ID | compose ID | export ID --confirm (nonterminal stdout, no --json) | show ID | follow ID [--seconds 0..60] | inspect-sent ID | bind-sent ID --source-digest HEX --confirm | inspect-reply ID | import-reply ID --source-digest HEX --confirm. Draft/prepare text and selected .eml bytes on stdin."
                );
                return ExitCode::SUCCESS;
            }
            if raw == ["--help"] || raw == ["-h"] || raw == ["local", "--help"] {
                println!("dot-cli-rust: local manual handoff and local prepared mail files; Python owns the mock. No delivery.
\
                          Usage: dot-cli-rust [--json] capabilities
\
                          dot-cli-rust [--json] local --inbox ABSOLUTE_DIRECTORY ACTION
\
                          Actions: init | draft | submit ID --confirm | deny ID | read ID |
\
                          reply ID --request-digest HEX --confirm | show ID | follow ID [--seconds 0..60]
\
                          No network, automatic wake or authenticated reply. Draft, submit and reply use bounded UTF-8 stdin.");
                return ExitCode::SUCCESS;
            }
            let human = raw.first().is_none_or(|x| x != "--json");
            let command = raw.get(if human { 0 } else { 1 });
            let local = command.is_some_and(|x| x == "local");
            let mail = command.is_some_and(|x| x == "mail");
            (execute(raw), human, local, mail)
        }
        Err(_) => (Err("Arguments must be valid UTF-8."), false, false, false),
    };
    match output {
        Ok((value, pending)) => {
            let mut stdout = io::stdout().lock();
            if human && local && stdout.write_all(b"LOCAL MANUAL HANDOFF ONLY - no remote delivery, automatic wake or authenticated reply\n").is_err() {
                return ExitCode::from(1);
            }
            let written = match value {
                mail::Output::Json(v) => stdout.write_all(canonical(&v).as_bytes()),
                mail::Output::Wire(bytes) => stdout.write_all(&bytes),
            };
            if written.is_err() {
                return ExitCode::from(1);
            }
            ExitCode::from(if pending { 2 } else { 0 })
        }
        Err(message) => {
            let _ = io::stderr().lock().write_all(
                canonical(&json!({"error":message,"transport":if mail{"mail-draft-import"}else{"local-manual"}})).as_bytes(),
            );
            ExitCode::from(1)
        }
    }
}

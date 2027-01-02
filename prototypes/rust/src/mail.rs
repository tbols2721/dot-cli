//! Bounded local mail lifecycle. No mail transport or provider authentication.
//! This is a native, deliberately restricted counterpart to Python mail.py.
use crate::{
    protocol::{self, LIMIT, Result, body, canonical, check_id, digest, hex, is_hex, shape},
    storage::Inbox,
};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    io::{self, Read},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const RAW_LIMIT: usize = 256 * 1024;
const HEADER_LIMIT: usize = 16 * 1024;
const HEADER_LINE_LIMIT: usize = 998;
const FIELD_LIMIT: usize = 64;
const ERROR: &str = "Unsupported or inconsistent selected mail. Nothing written.";
const BASE64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

fn base(state: &str) -> Value {
    let mut value = protocol::base(state);
    value["transport"] = json!("mail-draft-import");
    value
}
fn capabilities() -> Value {
    let mut value = base("capabilities");
    // Local prepared file exchange only; no remote delivery or identity.
    for (k, v) in [
        ("prepare_rfc5322", true),
        ("selected_reply_import", true),
        ("selected_sent_binding", true),
        ("mail_client_invocation", false),
        ("email_transport", false),
        ("mailbox_access", false),
        ("automatic_send", false),
        ("direct_dot_api", false),
    ] {
        value[k] = json!(v)
    }
    value
}
fn field<'a>(v: &'a Value, key: &str) -> Result<&'a str> {
    v[key].as_str().ok_or(ERROR)
}
fn hash(data: &[u8]) -> String {
    hex(&Sha256::digest(data))
}
fn atom(s: &str) -> bool {
    !s.is_empty()
        && s.split('.').all(|part| {
            !part.is_empty()
                && part
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"!#$%&'*+/=?^_`{|}~-".contains(&b))
        })
}
fn domain(s: &str) -> bool {
    !s.is_empty()
        && s.split('.').all(|label| {
            !label.is_empty()
                && label.len() <= 63
                && label.as_bytes()[0].is_ascii_alphanumeric()
                && label.as_bytes()[label.len() - 1].is_ascii_alphanumeric()
                && label
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-')
        })
}
fn mailbox(s: &str) -> Result<String> {
    let (name, d) = s.split_once('@').ok_or(ERROR)?;
    if !s.is_ascii()
        || s.len() > 254
        || name.len() > 64
        || !atom(name)
        || d.len() > 253
        || !d.contains('.')
        || !domain(d)
    {
        return Err(ERROR);
    }
    Ok(format!("{name}@{}", d.to_ascii_lowercase()))
}
fn message_id(s: &str) -> Result<&str> {
    let inner = s
        .strip_prefix('<')
        .and_then(|v| v.strip_suffix('>'))
        .ok_or(ERROR)?;
    let (name, d) = inner.split_once('@').ok_or(ERROR)?;
    if s.len() > 254 || !atom(name) || !domain(d) {
        return Err(ERROR);
    }
    Ok(s)
}
fn subject(id: &str) -> String {
    format!("Dot CLI request {id}")
}
fn outbound_id(id: &str) -> String {
    format!("<{id}@dot-cli.invalid>")
}
fn bound_id<'a>(id: &str, s: &'a str) -> Result<&'a str> {
    let s = message_id(s)?;
    if s.to_ascii_lowercase().ends_with("@dot-cli.invalid>") && s != outbound_id(id) {
        return Err(ERROR);
    }
    Ok(s)
}
// Restrict literal terminal controls and invisible directional overrides. The
// JSON output is ASCII escaped even for accepted natural-language Unicode.
fn mail_body(s: &str) -> Result<&str> {
    if s.is_empty()||s.len()>LIMIT||s.chars().any(|c|
        (c.is_control()&&!matches!(c,'\t'|'\n'|'\r'))
        || matches!(c,'\u{061c}'|'\u{200e}'|'\u{200f}'|'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
        ||s.as_bytes().iter().enumerate().any(|(i,b)|*b==b'\r'&&s.as_bytes().get(i+1)!=Some(&b'\n')) {
      return Err(ERROR)
    }
    Ok(s)
}
fn text(v: &Value) -> Result<&str> {
    mail_body(body(v)?)
}

// The Python writer uses email.utils.format_datetime UTC dates exactly:
// canonical weekday, 2-digit day, named month, 4-digit year, time, +0000.
// Validate calendar and weekday without a new date dependency.
fn checked_date(s: &str) -> bool {
    const WEEK: [&str; 7] = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const MONTH: [&str; 12] = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ];
    if !s.is_ascii() || s.len() != 31 {
        return false;
    }
    let parts: Vec<_> = s.split(' ').collect();
    if parts.len() != 6
        || parts[0].len() != 4
        || !parts[0].ends_with(',')
        || parts[1].len() != 2
        || parts[3].len() != 4
        || parts[5] != "+0000"
    {
        return false;
    }
    let Some(w) = WEEK.iter().position(|v| *v == &parts[0][..3]) else {
        return false;
    };
    let Some(m) = MONTH.iter().position(|v| *v == parts[2]) else {
        return false;
    };
    fn number(s: &str) -> Option<u32> {
        if s.bytes().all(|b| b.is_ascii_digit()) && !s.is_empty() {
            s.parse().ok()
        } else {
            None
        }
    }
    let (Some(day), Some(year)) = (number(parts[1]), number(parts[3])) else {
        return false;
    };
    let clock: Vec<_> = parts[4].split(':').collect();
    if clock.len() != 3 || clock.iter().any(|s| s.len() != 2) {
        return false;
    }
    let (Some(h), Some(min), Some(sec)) = (number(clock[0]), number(clock[1]), number(clock[2]))
    else {
        return false;
    };
    let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let days = [
        31,
        if leap { 29 } else { 28 },
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ];
    if year == 0 || day == 0 || day > days[m] || h > 23 || min > 59 || sec > 59 {
        return false;
    }
    // 1 Jan year 1 was Monday in the proleptic Gregorian calendar.
    let y = year - 1;
    let before = 365 * y + y / 4 - y / 100 + y / 400;
    (before + days[..m].iter().sum::<u32>() + day) % 7 == w as u32
}
// UTC wall-clock metadata, not trusted time or delivery proof. Bounded
// proleptic Gregorian conversion with the same 4-digit RFC date grammar as
// checked_date; no external executable/timezone library or unsafe FFI.
fn utc_date(seconds: u64) -> Result<String> {
    const WEEK: [&str; 7] = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const MONTH: [&str; 12] = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ];
    fn leap(y: u64) -> bool {
        y.is_multiple_of(4) && (!y.is_multiple_of(100) || y.is_multiple_of(400))
    }
    let mut days = seconds / 86400;
    let weekday = WEEK[((days % 7 + 4) % 7) as usize];
    let clock = seconds % 86400;
    let mut year = 1970;
    // Bounded even if the local clock is invalid (year > 9999).
    while year <= 9999 {
        let n = if leap(year) { 366 } else { 365 };
        if days < n {
            break;
        }
        days -= n;
        year += 1;
    }
    if year > 9999 {
        return Err(ERROR);
    }
    let counts = [
        31,
        if leap(year) { 29 } else { 28 },
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ];
    let mut month = 0;
    while month < counts.len() && days >= counts[month] {
        days -= counts[month];
        month += 1;
    }
    let name = MONTH.get(month).ok_or(ERROR)?;
    let result = format!(
        "{weekday}, {:02} {name} {year:04} {:02}:{:02}:{:02} +0000",
        days + 1,
        clock / 3600,
        (clock % 3600) / 60,
        clock % 60
    );
    if !checked_date(&result) {
        return Err(ERROR);
    }
    Ok(result)
}
fn now_date() -> Result<String> {
    utc_date(
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|_| ERROR)?
            .as_secs(),
    )
}
fn b64_encode(bytes: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let a = c[0];
        let b = *c.get(1).unwrap_or(&0);
        let d = *c.get(2).unwrap_or(&0);
        out.push(BASE64[(a >> 2) as usize]);
        out.push(BASE64[((a & 3) << 4 | b >> 4) as usize]);
        out.push(if c.len() > 1 {
            BASE64[((b & 15) << 2 | d >> 6) as usize]
        } else {
            b'='
        });
        out.push(if c.len() > 2 {
            BASE64[(d & 63) as usize]
        } else {
            b'='
        });
    }
    out
}
fn b64_decode(payload: &[u8]) -> Result<Vec<u8>> {
    let compact: Vec<_> = payload.iter().copied().filter(|b| *b != b'\n').collect();
    let (chunks, remainder) = compact.as_chunks::<4>();
    if compact.is_empty() || !remainder.is_empty() {
        return Err(ERROR);
    }
    let mut out = Vec::with_capacity(compact.len() / 4 * 3);
    let val = |b: u8| {
        BASE64
            .iter()
            .position(|x| *x == b)
            .map(|n| n as u8)
            .ok_or(ERROR)
    };
    for c in chunks {
        let a = val(c[0])?;
        let b = val(c[1])?;
        out.push((a << 2) | (b >> 4));
        if c[2] != b'=' {
            let d = val(c[2])?;
            out.push((b << 4) | (d >> 2));
            if c[3] != b'=' {
                out.push((d << 6) | val(c[3])?);
            }
        } else if c[3] != b'=' {
            return Err(ERROR);
        }
        if out.len() > LIMIT {
            return Err(ERROR);
        }
    }
    // Canonical comparison rejects internal padding and nonzero pad bits.
    if b64_encode(&out) != compact {
        return Err(ERROR);
    }
    Ok(out)
}
fn qp_decode(payload: &[u8]) -> Result<Vec<u8>> {
    if !payload.is_ascii() {
        return Err(ERROR);
    }
    fn nibble(b: u8) -> Option<u8> {
        match b {
            b'0'..=b'9' => Some(b - b'0'),
            b'A'..=b'F' => Some(b - b'A' + 10),
            _ => None,
        }
    }
    let mut out = Vec::new();
    let mut i = 0;
    while i < payload.len() {
        if payload[i] != b'=' {
            out.push(payload[i]);
            i += 1
        } else if payload.get(i + 1) == Some(&b'\n') {
            i += 2
        } else {
            let a = payload.get(i + 1).and_then(|b| nibble(*b)).ok_or(ERROR)?;
            let b = payload.get(i + 2).and_then(|b| nibble(*b)).ok_or(ERROR)?;
            out.push(a * 16 + b);
            i += 3
        }
        if out.len() > LIMIT {
            return Err(ERROR);
        }
    }
    Ok(out)
}
fn reviewed(draft: &Value, body: &str) -> Result<String> {
    let review = json!({"id":draft["id"],"from":draft["from"],"to":draft["to"],"date":draft["date"],"body":body});
    digest(&canonical(&review), Some(field(draft, "salt")?))
}
fn render(draft: &Value, text: &str) -> Result<Vec<u8>> {
    let id = field(draft, "id")?;
    let mut out=format!("From: {}\r\nTo: {}\r\nSubject: {}\r\nDate: {}\r\nMessage-ID: {}\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=\"utf-8\"\r\nContent-Transfer-Encoding: base64\r\n\r\n",field(draft,"from")?,field(draft,"to")?,subject(id),field(draft,"date")?,outbound_id(id)).into_bytes();
    let data = text.replace("\r\n", "\n").replace('\n', "\r\n");
    let encoded = b64_encode(data.as_bytes());
    for line in encoded.chunks(76) {
        out.extend(line);
        out.extend(b"\r\n")
    }
    Ok(out)
}
struct MailState {
    draft: Value,
    denied: Option<Value>,
    prepared: Option<Value>,
    reply: Option<Value>,
    binding: Option<Value>,
}
impl MailState {
    fn load(inbox: &Inbox, id: &str) -> Result<Self> {
        let draft = inbox.read(id, "mail-draft", false)?.ok_or(ERROR)?;
        shape(
            &draft,
            id,
            "mail-draft",
            &["from", "to", "date", "salt", "digest", "bytes"],
        )?;
        let from = field(&draft, "from")?;
        let to = field(&draft, "to")?;
        let checksum = field(&draft, "digest")?;
        let length = draft["bytes"].as_u64().ok_or(ERROR)?;
        if mailbox(from)? != from
            || mailbox(to)? != to
            || from == to
            || !checked_date(field(&draft, "date")?)
            || !is_hex(field(&draft, "salt")?, 32)
            || !is_hex(checksum, 64)
            || length == 0
            || length > LIMIT as u64
        {
            return Err(ERROR);
        }
        let denied = inbox.read(id, "mail-denied", true)?;
        let prepared = inbox.read(id, "mail-prepared", true)?;
        let reply = inbox.read(id, "mail-reply", true)?;
        let binding = inbox.read(id, "mail-sent-binding", true)?;
        if let Some(d) = &denied {
            shape(d, id, "mail-denied", &["request_digest"])?;
            if field(d, "request_digest")? != checksum
                || prepared.is_some()
                || reply.is_some()
                || binding.is_some()
            {
                return Err(ERROR);
            }
        }
        if let Some(p) = &prepared {
            shape(
                p,
                id,
                "mail-prepared",
                &["request_digest", "message_digest", "body"],
            )?;
            let t = text(&p["body"])?;
            if field(p, "request_digest")? != checksum
                || t.len() as u64 != length
                || reviewed(&draft, t)? != checksum
                || field(p, "message_digest")? != hash(&render(&draft, t)?)
            {
                return Err(ERROR);
            }
        }
        let generated = outbound_id(id);
        let expected = if let Some(b) = &binding {
            shape(
                b,
                id,
                "mail-sent-binding",
                &[
                    "request_digest",
                    "message_id",
                    "source_digest",
                    "body_digest",
                ],
            )?;
            let p = prepared.as_ref().ok_or(ERROR)?;
            if field(b, "request_digest")? != checksum
                || !is_hex(field(b, "source_digest")?, 64)
                || field(b, "body_digest")? != hash(text(&p["body"])?.as_bytes())
            {
                return Err(ERROR);
            }
            bound_id(id, field(b, "message_id")?)?
        } else {
            generated.as_str()
        };
        if let Some(r) = &reply {
            let mut fields = vec![
                "request_digest",
                "source_digest",
                "body_digest",
                "message_id",
                "body",
            ];
            if binding.is_some() {
                fields.push("request_message_id")
            }
            shape(r, id, "mail-reply", &fields)?;
            let t = text(&r["body"])?;
            let rid = message_id(field(r, "message_id")?)?;
            if prepared.is_none()
                || field(r, "request_digest")? != checksum
                || !is_hex(field(r, "source_digest")?, 64)
                || field(r, "body_digest")? != hash(t.as_bytes())
                || rid == generated
                || rid == expected
                || (binding.is_some() && field(r, "request_message_id")? != expected)
            {
                return Err(ERROR);
            }
        }
        Ok(Self {
            draft,
            denied,
            prepared,
            reply,
            binding,
        })
    }
    fn status(&self, id: &str) -> Value {
        let state = if self.denied.is_some() {
            "denied"
        } else if self.reply.is_some() {
            "reply_imported"
        } else if self.binding.is_some() {
            "selected_sent_bound"
        } else if self.prepared.is_some() {
            "prepared_not_sent"
        } else {
            "draft"
        };
        let mut v = base(state);
        v["id"] = json!(id);
        v["request_digest"] = self.draft["digest"].clone();
        v["from"] = self.draft["from"].clone();
        v["to"] = self.draft["to"].clone();
        v["subject"] = json!(subject(id));
        v["message_id"] = json!(outbound_id(id));
        if let Some(p) = &self.prepared {
            v["message_digest"] = p["message_digest"].clone()
        }
        if let Some(b) = &self.binding {
            v["generated_message_id"] = json!(outbound_id(id));
            v["message_id"] = b["message_id"].clone();
            v["sent_source_digest"] = b["source_digest"].clone();
            v["sent_body_digest"] = b["body_digest"].clone();
        }
        if let Some(r) = &self.reply {
            v["reply"] = r["body"].clone();
            v["body_digest"] = r["body_digest"].clone();
            v["source_digest"] = r["source_digest"].clone();
            v["reply_message_id"] = r["message_id"].clone();
        }
        v
    }
}

type Headers = BTreeMap<String, Vec<String>>;
fn wire(raw: &[u8]) -> Result<Vec<u8>> {
    if raw.is_empty() || raw.len() > RAW_LIMIT {
        return Err(ERROR);
    }
    if raw.contains(&b'\r') {
        let mut out = Vec::with_capacity(raw.len());
        let mut i = 0;
        while i < raw.len() {
            match raw[i] {
                b'\r' if raw.get(i + 1) == Some(&b'\n') => {
                    out.push(b'\n');
                    i += 2
                }
                b'\r' | b'\n' => return Err(ERROR),
                x => {
                    out.push(x);
                    i += 1
                }
            }
        }
        Ok(out)
    } else {
        Ok(raw.to_vec())
    }
}
fn headers(data: &[u8]) -> Result<(Headers, &[u8])> {
    let end = data.windows(2).position(|x| x == b"\n\n").ok_or(ERROR)?;
    let h = &data[..end];
    let payload = &data[end + 2..];
    if h.is_empty() || h.len() > HEADER_LIMIT || !h.is_ascii() {
        return Err(ERROR);
    }
    let h = std::str::from_utf8(h).map_err(|_| ERROR)?;
    let mut fields: Headers = BTreeMap::new();
    let mut current: Option<String> = None;
    let mut count = 0;
    for (i, line) in h.split('\n').enumerate() {
        if i >= 128
            || line.is_empty()
            || line.len() > HEADER_LINE_LIMIT
            || line.bytes().any(|b| b < 32 && b != b'\t' || b == 127)
        {
            return Err(ERROR);
        }
        if line.starts_with([' ', '\t']) {
            let key = current.as_ref().ok_or(ERROR)?;
            // Unfold by deleting CRLF, not by guessing whitespace. Control
            // fields later must equal exact expected syntax.
            fields
                .get_mut(key)
                .and_then(|v| v.last_mut())
                .ok_or(ERROR)?
                .push_str(line);
            continue;
        }
        let (key, value) = line.split_once(':').ok_or(ERROR)?;
        if key.is_empty() || !key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-') {
            return Err(ERROR);
        }
        count += 1;
        if count > FIELD_LIMIT {
            return Err(ERROR);
        }
        let key = key.to_ascii_lowercase();
        fields
            .entry(key.clone())
            .or_default()
            .push(value.trim_start_matches([' ', '\t']).to_string());
        current = Some(key);
    }
    Ok((fields, payload))
}
fn single<'a>(h: &'a Headers, k: &str, required: bool) -> Result<Option<&'a str>> {
    match h.get(k) {
        None if !required => Ok(None),
        Some(v) if v.len() == 1 => Ok(Some(&v[0])),
        _ => Err(ERROR),
    }
}
fn need<'a>(h: &'a Headers, k: &str) -> Result<&'a str> {
    single(h, k, true)?.ok_or(ERROR)
}
fn address(s: &str) -> Result<String> {
    // Narrow plain ASCII address or one unquoted display phrase + angle
    // addr-spec. Unquoted periods are malformed display phrases for the
    // reference parser. No groups, comments, quoted local parts, encoded words or
    // ambiguous extra tokens. Reject unsupported legal RFC forms outright.
    let s = s.trim_matches([' ', '\t']);
    if let Some((name, addr)) = s.split_once('<') {
        if name
            .bytes()
            .any(|b| !b.is_ascii_alphanumeric() && !b" _-".contains(&b))
            || name.contains("=?")
        {
            return Err(ERROR);
        }
        return mailbox(addr.strip_suffix('>').ok_or(ERROR)?);
    }
    mailbox(s)
}
// Exact supported MIME types and a single optional parameter. A multipart
// boundary is data, not a regex or shell token; matching is byte-exact.
struct Mime {
    kind: String,
    param: Option<(String, String)>,
    cte: String,
}
fn mime(h: &Headers) -> Result<Mime> {
    for k in ["content-disposition", "content-id", "content-location"] {
        if h.contains_key(k) {
            return Err(ERROR);
        }
    }
    if single(h, "mime-version", false)?.is_some_and(|v| v != "1.0") {
        return Err(ERROR);
    }
    let content = single(h, "content-type", false)?.unwrap_or("text/plain");
    let mut parts = content.split(';');
    let kind = parts.next().ok_or(ERROR)?.trim().to_ascii_lowercase();
    let param = if let Some(param) = parts.next() {
        let (key, value) = param.split_once('=').ok_or(ERROR)?;
        let v = value.trim();
        let v = if let Some(v) = v.strip_prefix('"') {
            v.strip_suffix('"').ok_or(ERROR)?
        } else {
            // RFC 2045 token syntax: unquoted tspecials are not valid
            // parameter values. Quoted supported boundaries are checked
            // separately; no comments, escapes, or encoded parameters.
            if v.is_empty()
                || v.bytes()
                    .any(|b| b <= 32 || b >= 127 || br#"()<>@,;:\"/[]?="#.contains(&b))
            {
                return Err(ERROR);
            }
            v
        };
        Some((key.trim().to_ascii_lowercase(), v.to_string()))
    } else {
        None
    };
    if parts.next().is_some() {
        return Err(ERROR);
    }
    let cte = single(h, "content-transfer-encoding", false)?
        .unwrap_or("7bit")
        .to_ascii_lowercase();
    Ok(Mime { kind, param, cte })
}
fn charset(m: &Mime) -> Result<String> {
    let charset = match m.param.as_ref() {
        None => "us-ascii".to_string(),
        Some((k, v)) if k == "charset" => v.to_ascii_lowercase(),
        _ => return Err(ERROR),
    };
    if !matches!(charset.as_str(), "utf-8" | "us-ascii") {
        return Err(ERROR);
    }
    Ok(charset)
}
fn decoded_text(m: &Mime, payload: &[u8]) -> Result<String> {
    let charset = charset(m)?;
    let cte = &m.cte;
    let bytes = match cte.as_str() {
        "base64" => b64_decode(payload)?,
        "quoted-printable" => qp_decode(payload)?,
        "7bit" if payload.is_ascii() => payload.to_vec(),
        "8bit" => payload.to_vec(),
        _ => return Err(ERROR),
    };
    if charset == "us-ascii" && !bytes.is_ascii() {
        return Err(ERROR);
    }
    let s = String::from_utf8(bytes).map_err(|_| ERROR)?;
    mail_body(&s)?;
    Ok(s)
}
fn mime_body(h: &Headers, payload: &[u8]) -> Result<String> {
    let m = mime(h)?;
    if m.kind != "text/plain" {
        return Err(ERROR);
    }
    decoded_text(&m, payload)
}
fn reply_body(h: &Headers, payload: &[u8]) -> Result<String> {
    let m = mime(h)?;
    if m.kind == "text/plain" {
        return decoded_text(&m, payload);
    }
    let Some((key, boundary)) = m.param.as_ref() else {
        return Err(ERROR);
    };
    if m.kind != "multipart/alternative"
        || m.cte != "7bit"
        || key != "boundary"
        || boundary.is_empty()
        || boundary.len() > 70
        || !boundary
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"'()+_,./:=?-".contains(&b))
    {
        return Err(ERROR);
    }
    let delimiter = format!("--{boundary}");
    let ending = format!("{delimiter}--");
    // A finite state traversal, exactly two parts; no recursive MIME, no
    // non-whitespace preamble/epilogue or extra boundary after closing.
    let mut parts = Vec::with_capacity(2);
    let mut current: Option<Vec<u8>> = None;
    let mut closed = false;
    for line in payload.split(|b| *b == b'\n') {
        if line == delimiter.as_bytes() || line == ending.as_bytes() {
            if closed {
                return Err(ERROR);
            }
            if let Some(part) = current.take() {
                if parts.len() == 2 {
                    return Err(ERROR);
                }
                parts.push(part);
            }
            if line == ending.as_bytes() {
                closed = true;
            } else {
                current = Some(Vec::new());
            }
        } else if let Some(part) = current.as_mut() {
            if !part.is_empty() {
                part.push(b'\n');
            }
            // Empty initial line would otherwise disappear when joined.
            // Every part must start with an actual header.
            if part.is_empty() && line.is_empty() {
                return Err(ERROR);
            }
            part.extend_from_slice(line);
        } else if line.iter().any(|b| !b.is_ascii_whitespace()) {
            return Err(ERROR);
        }
    }
    if !closed || parts.len() != 2 {
        return Err(ERROR);
    }
    let mut plain = None;
    let mut html = false;
    for part in parts {
        let (headers, body) = headers(&part)?;
        if headers.keys().any(|k| {
            !matches!(
                k.as_str(),
                "content-type" | "content-transfer-encoding" | "mime-version"
            )
        }) {
            return Err(ERROR);
        }
        let item = mime(&headers)?;
        charset(&item)?;
        if item.kind == "text/plain" && plain.is_none() {
            plain = Some(decoded_text(&item, body)?);
        } else if item.kind == "text/html"
            && !html
            && matches!(
                item.cte.as_str(),
                "7bit" | "8bit" | "base64" | "quoted-printable"
            )
        {
            // Never decode, display, interpret, or persist the HTML part.
            // Raw forbidden C0/DEL bytes are still refused. Encoded HTML
            // remains opaque and is not claimed to be validated content.
            if body
                .iter()
                .any(|b| (*b < 32 && !matches!(b, b'\t' | b'\n')) || *b == 127)
            {
                return Err(ERROR);
            }
            html = true;
        } else {
            return Err(ERROR);
        }
    }
    if !html {
        return Err(ERROR);
    }
    plain.ok_or(ERROR)
}
fn reply_thread(state: &MailState, id: &str) -> Result<String> {
    if state.prepared.is_none() {
        return Err(ERROR);
    }
    match &state.binding {
        Some(binding) => Ok(field(binding, "message_id")?.to_owned()),
        None => Ok(outbound_id(id)),
    }
}
fn parse_reply(state: &MailState, id: &str, raw: &[u8]) -> Result<Value> {
    let expected = reply_thread(state, id)?;
    let wire = wire(raw)?;
    let (h, payload) = headers(&wire)?;
    // Python permits opaque References/Sender/Reply-To; this native subset
    // refuses contradictions and ambiguous thread/recipient variants.
    if h.keys()
        .any(|k| matches!(k.as_str(), "cc" | "bcc") || k.starts_with("resent-"))
    {
        return Err(ERROR);
    }
    let from = field(&state.draft, "to")?;
    let to = field(&state.draft, "from")?;
    if address(need(&h, "from")?)? != from
        || address(need(&h, "to")?)? != to
        || need(&h, "subject")? != format!("Re: {}", subject(id))
        || message_id(need(&h, "in-reply-to")?)? != expected
    {
        return Err(ERROR);
    }
    if single(&h, "references", false)?.is_some_and(|v| v != expected) {
        return Err(ERROR);
    }
    for k in ["sender", "reply-to"] {
        match single(&h, k, false)? {
            Some(s) if address(s)? != from => return Err(ERROR),
            _ => {}
        }
    }
    let mid = message_id(need(&h, "message-id")?)?;
    if mid == expected
        || mid == outbound_id(id)
        || mid.to_ascii_lowercase().ends_with("@dot-cli.invalid>")
    {
        return Err(ERROR);
    }
    let selected = reply_body(&h, payload)?;
    let mut record = json!({"schema":1,"id":id,"kind":"mail-reply",
        "request_digest":state.draft["digest"],"message_id":mid,
        "source_digest":hash(raw),"body_digest":hash(selected.as_bytes()),"body":selected});
    if state.binding.is_some() {
        record["request_message_id"] = json!(expected);
    }
    Ok(record)
}
fn parse_sent(state: &MailState, id: &str, raw: &[u8]) -> Result<Value> {
    let p = state.prepared.as_ref().ok_or(ERROR)?;
    let wire = wire(raw)?;
    let (h, payload) = headers(&wire)?;
    if h.keys().any(|k| {
        matches!(k.as_str(), "cc" | "bcc" | "in-reply-to" | "references")
            || k.starts_with("resent-")
    }) {
        return Err(ERROR);
    }
    let from = field(&state.draft, "from")?;
    let to = field(&state.draft, "to")?;
    if address(need(&h, "from")?)? != from
        || address(need(&h, "to")?)? != to
        || need(&h, "subject")? != subject(id)
    {
        return Err(ERROR);
    }
    for k in ["sender", "reply-to"] {
        match single(&h, k, false)? {
            Some(s) if address(s)? != from => return Err(ERROR),
            _ => {}
        }
    }
    let sent_id = bound_id(id, need(&h, "message-id")?)?;
    let selected = mime_body(&h, payload)?;
    let text = text(&p["body"])?;
    let expect = text.replace("\r\n", "\n");
    let normal = selected.replace("\r\n", "\n");
    if normal != expect && (expect.ends_with('\n') || normal != format!("{expect}\n")) {
        return Err(ERROR);
    }
    Ok(
        json!({"schema":1,"id":id,"kind":"mail-sent-binding","request_digest":state.draft["digest"],"message_id":sent_id,"source_digest":hash(raw),"body_digest":hash(text.as_bytes())}),
    )
}
fn raw_input() -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    io::stdin()
        .lock()
        .take((RAW_LIMIT + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| ERROR)?;
    if bytes.is_empty() || bytes.len() > RAW_LIMIT {
        return Err(ERROR);
    }
    Ok(bytes)
}
pub enum Output {
    Json(Value),
    Wire(Vec<u8>),
}
impl From<Value> for Output {
    fn from(value: Value) -> Self {
        Self::Json(value)
    }
}
fn mail_text_input() -> Result<String> {
    let value = crate::stdin_body()?;
    mail_body(&value)?;
    Ok(value)
}
fn draft(input: &[String], path: &str) -> Result<Value> {
    let mut from = None;
    let mut to = None;
    let mut i = 0;
    while i < input.len() {
        if i + 1 >= input.len() {
            return Err(ERROR);
        }
        match input[i].as_str() {
            "--from" if from.is_none() => from = Some(mailbox(&input[i + 1])?),
            "--to" if to.is_none() => to = Some(mailbox(&input[i + 1])?),
            _ => return Err(ERROR),
        }
        i += 2;
    }
    let from = from.ok_or(ERROR)?;
    let to = to.ok_or(ERROR)?;
    if from == to {
        return Err(ERROR);
    }
    let body = mail_text_input()?;
    let inbox = Inbox::open(path, false)?;
    let id = protocol::new_id()?;
    let mut record = json!({"schema":1,"id":id,"kind":"mail-draft",
        "from":from,"to":to,"date":now_date()?,"salt":protocol::random_hex()?,"bytes":body.len()});
    record["digest"] = json!(reviewed(&record, &body)?);
    inbox.publish(&id, "mail-draft", &record)?;
    let state = MailState {
        draft: record,
        denied: None,
        prepared: None,
        reply: None,
        binding: None,
    };
    let mut result = state.status(&id);
    result["bytes"] = json!(body.len());
    result["preview"] = json!(body);
    Ok(result)
}
fn pending(value: &Value) -> bool {
    matches!(
        value["state"].as_str(),
        Some("prepared_not_sent" | "selected_sent_bound")
    )
}
fn follow(path: &str, id: &str, seconds: u64) -> Result<(Output, bool)> {
    let deadline = Instant::now() + Duration::from_secs(seconds);
    loop {
        // The descriptor lock is released before sleeping, allowing a
        // separate, explicit local import. Never read anything else.
        let value = {
            let inbox = Inbox::open(path, false)?;
            MailState::load(&inbox, id)?.status(id)
        };
        let waiting = pending(&value);
        let now = Instant::now();
        if !waiting || now >= deadline {
            return Ok((value.into(), waiting));
        }
        thread::sleep(Duration::from_millis(100).min(deadline.duration_since(now)));
    }
}
pub fn execute(input: &[String], machine: bool, terminal: bool) -> Result<(Output, bool)> {
    // The caller removed optional --json. An export requires human-mode
    // nonterminal stdout, not the JSON status channel. No client invocation.
    if input == ["mail", "capabilities"]
        || (input.len() == 4
            && input[0] == "mail"
            && input[1] == "--outbox"
            && input[3] == "capabilities")
    {
        return Ok((capabilities().into(), false));
    }
    if input.len() < 4 || input[0] != "mail" || input[1] != "--outbox" {
        return Err(ERROR);
    }
    let path = &input[2];
    let action = input[3].as_str();
    if action == "init" {
        if input.len() != 4 {
            return Err(ERROR);
        }
        let _inbox = Inbox::open(path, true)?;
        return Ok((base("initialized").into(), false));
    }
    if action == "draft" {
        return Ok((draft(&input[4..], path)?.into(), false));
    }
    if input.len() < 5 {
        return Err(ERROR);
    }
    let id = &input[4];
    check_id(id)?;
    if !matches!(
        action,
        "show"
            | "inspect-sent"
            | "bind-sent"
            | "inspect-reply"
            | "import-reply"
            | "prepare"
            | "deny"
            | "compose"
            | "export"
            | "follow"
    ) {
        return Err(ERROR);
    }
    let selected_write = matches!(action, "bind-sent" | "import-reply");
    let confirmable = selected_write || matches!(action, "prepare" | "export");
    let mut confirm = false;
    let mut source = None;
    let mut request = None;
    let mut seconds = None;
    let mut i = 5;
    while i < input.len() {
        match input[i].as_str() {
            "--confirm" if confirmable && !confirm => confirm = true,
            "--source-digest" if selected_write && source.is_none() && i + 1 < input.len() => {
                i += 1;
                if !is_hex(&input[i], 64) {
                    return Err(ERROR);
                }
                source = Some(input[i].as_str());
            }
            "--request-digest"
                if action == "prepare" && request.is_none() && i + 1 < input.len() =>
            {
                i += 1;
                if !is_hex(&input[i], 64) {
                    return Err(ERROR);
                }
                request = Some(input[i].as_str());
            }
            "--seconds" if action == "follow" && seconds.is_none() && i + 1 < input.len() => {
                i += 1;
                let n: u64 = input[i].parse().map_err(|_| ERROR)?;
                if n > 60 {
                    return Err(ERROR);
                }
                seconds = Some(n);
            }
            _ => return Err(ERROR),
        }
        i += 1;
    }
    if confirmable && !confirm
        || selected_write && source.is_none()
        || action == "prepare" && request.is_none()
    {
        return Err(
            "Explicit confirmation and applicable review digest required. Nothing written.",
        );
    }
    if action == "export" && (machine || terminal) {
        return Err("Export requires nonterminal stdout and no --json.");
    }
    if action == "follow" {
        return follow(path, id, seconds.unwrap_or(30));
    }
    let body = if action == "prepare" {
        Some(mail_text_input()?)
    } else {
        None
    };
    let raw = if matches!(
        action,
        "inspect-sent" | "bind-sent" | "inspect-reply" | "import-reply"
    ) {
        Some(raw_input()?)
    } else {
        None
    };
    let inbox = Inbox::open(path, false)?;
    let mut state = MailState::load(&inbox, id)?;
    if action == "show" {
        return Ok((state.status(id).into(), false));
    }
    if action == "deny" {
        if state.prepared.is_some() {
            return Err(ERROR);
        }
        if state.denied.is_none() {
            let denied = json!({"schema":1,"id":id,"kind":"mail-denied","request_digest":state.draft["digest"]});
            inbox.publish(id, "mail-denied", &denied)?;
            state.denied = Some(denied);
        }
        return Ok((state.status(id).into(), false));
    }
    if action == "prepare" {
        let body = body.as_deref().ok_or(ERROR)?;
        let checksum = field(&state.draft, "digest")?;
        if state.denied.is_some()
            || request != Some(checksum)
            || state.draft["bytes"].as_u64() != Some(body.len() as u64)
            || reviewed(&state.draft, body)? != checksum
        {
            return Err(ERROR);
        }
        let prepared = json!({"schema":1,"id":id,"kind":"mail-prepared","request_digest":checksum,
            "body":body,"message_digest":hash(&render(&state.draft, body)?)});
        if state
            .prepared
            .as_ref()
            .is_some_and(|existing| existing != &prepared)
        {
            return Err(ERROR);
        }
        if state.prepared.is_none() {
            inbox.publish(id, "mail-prepared", &prepared)?;
            state.prepared = Some(prepared);
        }
        return Ok((state.status(id).into(), false));
    }
    if matches!(action, "compose" | "export") {
        let prepared = state.prepared.as_ref().ok_or(ERROR)?;
        if state.binding.is_some() || state.reply.is_some() {
            return Err(ERROR);
        }
        if action == "export" {
            return Ok((
                Output::Wire(render(&state.draft, text(&prepared["body"])?)?),
                false,
            ));
        }
        let mut result = state.status(id);
        result["body"] = prepared["body"].clone();
        return Ok((result.into(), false));
    }
    if matches!(action, "inspect-reply" | "import-reply") {
        let candidate = parse_reply(&state, id, raw.as_deref().ok_or(ERROR)?)?;
        if state.reply.as_ref().is_some_and(|r| r != &candidate) {
            return Err(ERROR);
        }
        if action == "inspect-reply" {
            let mut v = base("selected_reply_preview");
            v["id"] = json!(id);
            v["request_digest"] = state.draft["digest"].clone();
            v["source_digest"] = candidate["source_digest"].clone();
            v["body_digest"] = candidate["body_digest"].clone();
            v["reply_message_id"] = candidate["message_id"].clone();
            v["request_message_id"] = json!(reply_thread(&state, id)?);
            v["preview"] = candidate["body"].clone();
            return Ok((v.into(), false));
        }
        if source != Some(field(&candidate, "source_digest")?) {
            return Err(ERROR);
        }
        if state.reply.is_none() {
            inbox.publish(id, "mail-reply", &candidate)?;
            state.reply = Some(candidate);
        }
        return Ok((state.status(id).into(), false));
    }
    if state.reply.is_some() && state.binding.is_none() {
        return Err(ERROR);
    }
    let candidate = parse_sent(&state, id, raw.as_deref().ok_or(ERROR)?)?;
    if state.binding.as_ref().is_some_and(|b| b != &candidate) {
        return Err(ERROR);
    }
    if action == "inspect-sent" {
        let mut v = base("selected_sent_preview");
        v["id"] = json!(id);
        v["request_digest"] = state.draft["digest"].clone();
        v["from"] = state.draft["from"].clone();
        v["to"] = state.draft["to"].clone();
        v["subject"] = json!(subject(id));
        v["message_id"] = candidate["message_id"].clone();
        v["source_digest"] = candidate["source_digest"].clone();
        v["body_digest"] = candidate["body_digest"].clone();
        v["preview"] = state.prepared.as_ref().ok_or(ERROR)?["body"].clone();
        return Ok((v.into(), false));
    }
    if source != Some(field(&candidate, "source_digest")?) {
        return Err(ERROR);
    }
    if state.binding.is_none() {
        inbox.publish(id, "mail-sent-binding", &candidate)?;
        state.binding = Some(candidate)
    }
    Ok((state.status(id).into(), false))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn date_calendar() {
        assert!(checked_date("Sat, 02 Jan 2027 05:43:47 +0000"));
        assert!(checked_date("Thu, 29 Feb 2024 00:00:00 +0000"));
        for s in [
            "Fri, 02 Jan 2027 05:43:47 +0000",
            "Mon, 29 Feb 2027 00:00:00 +0000",
            "Sat, 02 Jan 2027 05:43:60 +0000",
            "Sat, 02 Jan 2027 05:43:47 -0000",
        ] {
            assert!(!checked_date(s));
        }
    }
    #[test]
    fn utc_date_epoch_calendar_and_overflow() {
        let cases = [
            (0, "Thu, 01 Jan 1970 00:00:00 +0000"),
            (86399, "Thu, 01 Jan 1970 23:59:59 +0000"),
            (86400, "Fri, 02 Jan 1970 00:00:00 +0000"),
            (951782400, "Tue, 29 Feb 2000 00:00:00 +0000"),
            (1709164800, "Thu, 29 Feb 2024 00:00:00 +0000"),
            (4107542400, "Mon, 01 Mar 2100 00:00:00 +0000"),
            (253402300799, "Fri, 31 Dec 9999 23:59:59 +0000"),
        ];
        for (seconds, expected) in cases {
            assert_eq!(utc_date(seconds).unwrap(), expected);
        }
        assert!(utc_date(253402300800).is_err());
        assert!(utc_date(u64::MAX).is_err());
    }
    #[test]
    fn draft_rfc_render_exact_line_endings() {
        let draft = json!({"id":"00000000-0000-4000-8000-000000000000","from":"sender@example.invalid","to":"recipient@example.invalid","date":"Thu, 01 Jan 1970 00:00:00 +0000"});
        let wire = render(&draft, "a\nb\r\nc").unwrap();
        assert!(wire.ends_with(b"\r\n\r\nYQ0KYg0KYw==\r\n"));
        assert!(wire.windows(2).filter(|w| *w == b"\r\n").count() > 8);
        assert_eq!(render(&draft, "a\r\nb\nc").unwrap(), wire);
    }
    #[test]
    fn strict_base64() {
        assert_eq!(b64_decode(b"YWJj\n").unwrap(), b"abc");
        for s in [
            b"YR==".as_slice(),
            b"YQ==YQ==",
            b"Y Q==",
            b"YQ=",
            b"YQ=A",
            b"====",
        ] {
            assert!(b64_decode(s).is_err())
        }
        for size in 1..128 {
            let bytes: Vec<_> = (0..size).map(|i| (i * 37 + size) as u8).collect();
            assert_eq!(b64_decode(&b64_encode(&bytes)).unwrap(), bytes)
        }
    }
    #[test]
    fn qp_and_terminal_bounds() {
        assert_eq!(qp_decode(b"c=61=\nfe=CC=81").unwrap(), b"cafe\xcc\x81");
        assert!(qp_decode(b"bad=aa").is_err());
        assert!(qp_decode(b"bad=").is_err());
        for x in ["a\u{1b}", "a\u{85}", "a\u{202e}", "a\rb"] {
            assert!(mail_body(x).is_err())
        }
    }
    #[test]
    fn reply_mime_boundary_and_parts() {
        let (h, payload) = headers(b"Content-Type: multipart/alternative; boundary=\"a:b\"\n\n--a:b\nContent-Type: text/plain\n\nFirst\n\n--a:b\nContent-Type: text/html\n\nIgnored\n--a:b--\n").unwrap();
        assert_eq!(reply_body(&h, payload).unwrap(), "First\n");
        for wire in [
            b"Content-Type: multipart/alternative; boundary=a:b\n\n--a:b--".as_slice(),
            b"Content-Type: multipart/alternative; boundary=x\n\n--x--",
            b"Content-Type: multipart/alternative; boundary=x\n\n--x\n\n--x--",
            b"Content-Type: multipart/alternative; boundary=x\n\n--x\nContent-Type: text/plain\n\na\n--x\nContent-Type: text/html\n\n\x1b\n--x--",
        ] {
            let (h, body) = headers(wire).unwrap();
            assert!(reply_body(&h, body).is_err());
        }
    }
    #[test]
    fn reply_thread_and_canonical_record() {
        let id = "00000000-0000-4000-8000-000000000000";
        let state = MailState {
            draft: json!({"from":"owner@example.invalid","to":"dot@example.invalid","digest":"test"}),
            denied: None,
            prepared: Some(json!({})),
            reply: None,
            binding: Some(json!({"message_id":"<bound@example.invalid>"})),
        };
        let raw = format!(
            "From: dot@example.invalid\nTo: owner@example.invalid\nSubject: Re: {}\nIn-Reply-To: <bound@example.invalid>\nReferences: <bound@example.invalid>\nMessage-ID: <answer@example.invalid>\n\nAnswer.",
            subject(id)
        );
        let record = parse_reply(&state, id, raw.as_bytes()).unwrap();
        assert_eq!(record["request_message_id"], "<bound@example.invalid>");
        assert_eq!(record["source_digest"], hash(raw.as_bytes()));
        assert_eq!(record["body_digest"], hash(b"Answer."));
        assert_eq!(record["body"], "Answer.");
        let conflict = raw.replace(
            "References: <bound@example.invalid>",
            "References: <other@example.invalid>",
        );
        assert!(parse_reply(&state, id, conflict.as_bytes()).is_err());
    }
    #[test]
    fn address_and_header_bounds() {
        assert_eq!(
            address("Owner <sender@EXAMPLE.INVALID>").unwrap(),
            "sender@example.invalid"
        );
        for x in [
            "a@example.invalid,b@example.invalid",
            "Alias: a@example.invalid;",
            "Name (comment) <a@example.invalid>",
            ". <a@example.invalid>",
            "Owner. <a@example.invalid>",
            "A. B <a@example.invalid>",
            "A.B <a@example.invalid>",
            "A....B <a@example.invalid>",
            "... <a@example.invalid>",
            "a..b@example.invalid",
            "\"a\"@example.invalid",
        ] {
            assert!(address(x).is_err())
        }
        assert_eq!(
            address("A_B-C <sender@example.invalid>").unwrap(),
            "sender@example.invalid"
        );
        assert!(headers(b" From: x\n\ntext").is_err());
        let (h, _) = headers(b"From: x\nFrom: y\n\ntext").unwrap();
        assert!(need(&h, "from").is_err());
        assert!(wire(b"From: x\r\nTo: y\n\ntext").is_err());
    }
}

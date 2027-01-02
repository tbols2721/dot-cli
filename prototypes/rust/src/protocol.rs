use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::fmt::Write as _;

pub const LIMIT: usize = 65_536;
pub const FILE_LIMIT: usize = 6 * LIMIT + 4096;
pub type Result<T> = std::result::Result<T, &'static str>;

pub fn base(state: &str) -> Value {
    json!({"schema":1,"transport":"local-manual","state":state,
           "remote_delivery":false,"automatic_wake":false,"authenticated_reply":false})
}

pub fn capabilities() -> Value {
    json!({"schema":1,"mock":false,"local_manual":true,
        "local_manual_requires_connected_computer_and_explicit_chat":true,
        "direct_dot_api":false,"automatic_wake":false,"email_transport":false,
        "codex_transport":false,"account_history_import":false})
}

pub fn is_hex(s: &str, len: usize) -> bool {
    s.len() == len
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

pub fn check_id(id: &str) -> Result<()> {
    let b = id.as_bytes();
    if b.len() == 36
        && b.iter().enumerate().all(|(i, c)| match i {
            8 | 13 | 18 | 23 => *c == b'-',
            14 => *c == b'4',
            19 => matches!(*c, b'8' | b'9' | b'a' | b'b'),
            _ => c.is_ascii_digit() || (b'a'..=b'f').contains(c),
        })
    {
        Ok(())
    } else {
        Err("Invalid request ID.")
    }
}

pub fn hex(data: &[u8]) -> String {
    let mut out = String::with_capacity(data.len() * 2);
    for b in data {
        let _ = write!(out, "{b:02x}");
    }
    out
}

fn random<const N: usize>() -> Result<[u8; N]> {
    let mut data = [0u8; N];
    getrandom::fill(&mut data).map_err(|_| "System randomness unavailable.")?;
    Ok(data)
}

pub fn random_hex() -> Result<String> {
    Ok(hex(&random::<16>()?))
}

pub fn new_id() -> Result<String> {
    let mut b = random::<16>()?;
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    let h = hex(&b);
    Ok(format!(
        "{}-{}-{}-{}-{}",
        &h[..8],
        &h[8..12],
        &h[12..16],
        &h[16..20],
        &h[20..]
    ))
}

pub fn body(value: &Value) -> Result<&str> {
    let s = value.as_str().ok_or("Invalid local body.")?;
    if s.is_empty() || s.len() > LIMIT {
        return Err("Local body must be 1–65536 UTF-8 bytes.");
    }
    Ok(s)
}

pub fn digest(s: &str, salt: Option<&str>) -> Result<String> {
    let mut hasher = Sha256::new();
    if let Some(salt) = salt {
        if !is_hex(salt, 32) {
            return Err("Invalid local draft.");
        }
        let mut bytes = [0u8; 16];
        for (i, b) in bytes.iter_mut().enumerate() {
            *b = u8::from_str_radix(&salt[2 * i..2 * i + 2], 16)
                .map_err(|_| "Invalid local draft.")?;
        }
        hasher.update(bytes);
    }
    hasher.update(s.as_bytes());
    Ok(hex(&hasher.finalize()))
}

// Exact Python ensure_ascii=True compact string encoding, including UTF-16
// surrogate pairs for supplementary Unicode. No raw control characters.
fn string(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{20}'..='\u{7e}' => out.push(ch),
            _ => {
                let mut units = [0u16; 2];
                for unit in ch.encode_utf16(&mut units) {
                    let _ = write!(out, "\\u{unit:04x}");
                }
            }
        }
    }
    out.push('"');
}

fn encode(v: &Value, out: &mut String) {
    match v {
        Value::Null => out.push_str("null"),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Number(n) => {
            let _ = write!(out, "{n}");
        }
        Value::String(s) => string(s, out),
        Value::Array(a) => {
            out.push('[');
            for (i, x) in a.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                encode(x, out);
            }
            out.push(']');
        }
        Value::Object(o) => {
            let mut keys: Vec<_> = o.keys().collect();
            keys.sort_unstable();
            out.push('{');
            for (i, k) in keys.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                string(k, out);
                out.push(':');
                encode(&o[*k], out);
            }
            out.push('}');
        }
    }
}

pub fn canonical(v: &Value) -> String {
    let mut out = String::new();
    encode(v, &mut out);
    out.push('\n');
    out
}

pub fn parse(data: &[u8]) -> Result<Value> {
    if data.is_empty() || data.len() > FILE_LIMIT || !data.is_ascii() {
        return Err("Invalid local envelope.");
    }
    // serde_json has a finite nesting limit with default features. The
    // comparison rejects duplicate names even if the parser keeps one value:
    // canonical output contains each object key exactly once. Also rejects
    // extra whitespace, alternative escapes, number forms and ordering.
    let value: Value = serde_json::from_slice(data).map_err(|_| "Invalid local envelope.")?;
    if !value.is_object() || canonical(&value).as_bytes() != data {
        return Err("Noncanonical local envelope.");
    }
    Ok(value)
}

pub fn shape(v: &Value, rid: &str, kind: &str, fields: &[&str]) -> Result<()> {
    let obj = v
        .as_object()
        .ok_or("Unsupported or inconsistent local envelope.")?;
    if obj.len() != fields.len() + 3
        || !fields.iter().all(|k| obj.contains_key(*k))
        || v["schema"].as_u64() != Some(1)
        || v["id"].as_str() != Some(rid)
        || v["kind"].as_str() != Some(kind)
    {
        return Err("Unsupported or inconsistent local envelope.");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn canonical_ascii_exact() {
        assert_eq!(
            canonical(&json!({"s":"😀 π\n\x7f\0","a":1})),
            "{\"a\":1,\"s\":\"\\ud83d\\ude00 \\u03c0\\n\\u007f\\u0000\"}\n"
        );
        assert!(parse(b"{\"x\":1,\"x\":1}\n").is_err());
        assert!(parse(b"{\"x\":1.0}\n").is_ok()); // shape rejects float schema
        assert!(
            shape(
                &json!({"schema":true,"id":"x","kind":"draft"}),
                "x",
                "draft",
                &[]
            )
            .is_err()
        );
    }
    #[test]
    fn fixed_hash() {
        assert_eq!(
            digest("abc", None).unwrap(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert!(check_id(&new_id().unwrap()).is_ok());
    }
}

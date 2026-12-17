//! Signed GitHub-Release auto-updater for VPGScout (modeled on Ember's update.rs).
//!
//! Each release (`vX.Y.Z`) publishes `VPGScoutSetup.exe` plus three updater assets:
//!   - `vpgscout.update`         (the signed Windows executable)
//!   - `vpgscout.update.minisig` (Ed25519 minisign signature with `version:X.Y.Z` trusted comment)
//!   - `vpgscout.update.sha256`  (SHA-256 hex digest)
//!
//! Security guarantees:
//!   - Refuses to install if `PUBLIC_KEY` is still a placeholder or signature fails.
//!   - Verifies both SHA-256 digest and Ed25519 minisign signature (including trusted-comment
//!     version binding to prevent rollback attacks).
//!   - Atomic Windows swap: renames running exe -> `.old` (cleaned up on next launch), moves
//!     verified `.new` into place, and restores `.old` if rename fails.

use ring::digest::{Context, SHA256};
use ring::signature::{UnparsedPublicKey, ED25519};
use serde_json::Value;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::Duration;

/// GitHub repository publishing VPGScout releases (`owner/name`).
pub const REPO: &str = "Taxents/VPGScout";
const UA: &str = concat!("VPGScout/", env!("CARGO_PKG_VERSION"));
const ASSET: &str = "vpgscout.update";
const MAX_EXE: u64 = 200 * 1024 * 1024;

/// Minisign public key (second line of `vpgscout.pub`, starts with `RW`).
/// Replace with your generated `minisign -G -W` public key before cutting the first release;
/// until replaced, the updater refuses to install any downloaded binary.
pub const PUBLIC_KEY: &str = "RWSbVhsYr63hud43AqNhDJ8VhNLGxENkq2RAyq8HW2KwsOBjBHHskIcL";

#[derive(Clone, Debug, PartialEq)]
pub enum Status {
    Checking,
    UpToDate,
    Available(String),
    Downloading(String, u8),
    Ready(String),
    Unverified(String),
    DownloadFailed(String),
    Failed,
    Off,
}

#[derive(Clone)]
struct Release {
    version: String,
    exe_url: String,
    exe_size: u64,
    sig_url: String,
    hash_url: Option<String>,
}

static FOUND: Mutex<Option<Release>> = Mutex::new(None);

/// Deletes `.old` and `.new` leftovers from the previous update. Call once at startup.
pub fn clean_up() {
    if let Ok(exe) = std::env::current_exe() {
        let _ = std::fs::remove_file(sibling(&exe, ".old"));
        let _ = std::fs::remove_file(sibling(&exe, ".new"));
    }
}

/// Check GitHub Releases for a newer version without downloading the binary.
pub fn check(report: &dyn Fn(Status)) -> Status {
    let done = |s: Status| {
        report(s.clone());
        s
    };
    if cfg!(debug_assertions) {
        return done(Status::Off);
    }
    report(Status::Checking);
    let Some(releases) = get_json(&format!(
        "https://api.github.com/repos/{REPO}/releases?per_page=10"
    )) else {
        return done(Status::Failed);
    };
    let none = Value::Null;
    let release = releases
        .as_array()
        .and_then(|l| l.iter().find(|r| r["prerelease"] == false && r["draft"] == false))
        .unwrap_or(&none);

    let Some(version) = release["tag_name"]
        .as_str()
        .map(|t| t.trim_start_matches('v').to_string())
        .filter(|v| plain_version(v))
    else {
        return done(Status::UpToDate);
    };

    if !newer(&version, env!("CARGO_PKG_VERSION")) {
        return done(Status::UpToDate);
    }

    let asset = |name: &str| {
        release["assets"]
            .as_array()?
            .iter()
            .find(|a| a["name"].as_str() == Some(name))
    };
    let url = |a: &Value| a["browser_download_url"].as_str().map(str::to_string);

    let Some(exe_asset) = asset(ASSET) else {
        return done(Status::UpToDate);
    };
    let Some(exe_url) = url(exe_asset) else {
        return done(Status::UpToDate);
    };
    let exe_size = exe_asset["size"].as_u64().unwrap_or(0);
    if exe_size == 0 || exe_size > MAX_EXE {
        return done(Status::Unverified("Invalid release binary size".into()));
    }
    let Some(sig_url) = asset(&format!("{ASSET}.minisig")).and_then(url) else {
        return done(Status::Unverified("Missing minisign signature".into()));
    };
    let hash_url = asset(&format!("{ASSET}.sha256")).and_then(url);

    *FOUND.lock().unwrap() = Some(Release {
        version: version.clone(),
        exe_url,
        exe_size,
        sig_url,
        hash_url,
    });
    done(Status::Available(version))
}

/// Download, cryptographically verify, and atomically swap in the discovered release.
pub fn install_now(report: &dyn Fn(Status)) -> Status {
    let done = |s: Status| {
        report(s.clone());
        s
    };
    let Some(rel) = FOUND.lock().unwrap().clone() else {
        return done(Status::UpToDate);
    };
    let Ok((key_id, pubkey)) = decode_minisign_pubkey(PUBLIC_KEY) else {
        return done(Status::Unverified("Release signing key not configured".into()));
    };
    let Ok(exe) = std::env::current_exe() else {
        return done(Status::DownloadFailed("Cannot resolve executable path".into()));
    };

    report(Status::Downloading(rel.version.clone(), 0));
    let Some(sig_bytes) = get_bytes(&rel.sig_url, 64 * 1024) else {
        return done(Status::DownloadFailed("Could not download signature".into()));
    };
    let Ok(sig_text) = std::str::from_utf8(&sig_bytes) else {
        return done(Status::Unverified("Signature is not UTF-8".into()));
    };
    let Some(data) = get_bytes(&rel.exe_url, MAX_EXE) else {
        return done(Status::DownloadFailed("Could not download update binary".into()));
    };
    if data.len() as u64 != rel.exe_size {
        return done(Status::DownloadFailed("Incomplete download".into()));
    }
    report(Status::Downloading(rel.version.clone(), 80));

    if let Some(ref hurl) = rel.hash_url {
        if let Some(hbytes) = get_bytes(hurl, 1024) {
            let want = String::from_utf8_lossy(&hbytes).trim().to_ascii_lowercase();
            let got = sha256_hex(&data);
            if want.len() == 64 && got != want {
                return done(Status::Unverified("SHA-256 digest mismatch".into()));
            }
        }
    }

    if let Err(reason) = verify_minisign(&key_id, &pubkey, &data, sig_text, &rel.version) {
        return done(Status::Unverified(reason));
    }

    let new_path = sibling(&exe, ".new");
    let write_ok = std::fs::File::create(&new_path)
        .and_then(|mut f| f.write_all(&data).and_then(|_| f.sync_all()));
    if let Err(e) = write_ok {
        let _ = std::fs::remove_file(&new_path);
        return done(Status::DownloadFailed(format!("Write failed: {e}")));
    }
    if let Err(e) = swap_in(&exe, &new_path) {
        let _ = std::fs::remove_file(&new_path);
        return done(Status::DownloadFailed(format!("Install swap failed: {e}")));
    }
    done(Status::Ready(rel.version))
}

fn swap_in(exe: &Path, new: &Path) -> std::io::Result<()> {
    let old = sibling(exe, ".old");
    let _ = std::fs::remove_file(&old);
    std::fs::rename(exe, &old)?;
    if let Err(e) = std::fs::rename(new, exe) {
        let _ = std::fs::rename(&old, exe);
        return Err(e);
    }
    Ok(())
}

fn sibling(exe: &Path, suffix: &str) -> PathBuf {
    let mut s = exe.as_os_str().to_owned();
    s.push(suffix);
    PathBuf::from(s)
}

fn sha256_hex(data: &[u8]) -> String {
    let mut ctx = Context::new(&SHA256);
    ctx.update(data);
    ctx.finish().as_ref().iter().map(|b| format!("{b:02x}")).collect()
}

/// Minimal, zero-dependency RFC 4648 base64 decoder for minisign keys & signatures.
fn b64_decode(input: &str) -> Result<Vec<u8>, String> {
    let clean: Vec<u8> = input.bytes().filter(|b| !b.is_ascii_whitespace()).collect();
    if clean.len() % 4 != 0 {
        return Err("invalid base64 length".into());
    }
    let val = |c: u8| -> Result<u8, String> {
        match c {
            b'A'..=b'Z' => Ok(c - b'A'),
            b'a'..=b'z' => Ok(c - b'a' + 26),
            b'0'..=b'9' => Ok(c - b'0' + 52),
            b'+' => Ok(62),
            b'/' => Ok(63),
            _ => Err("invalid base64 char".into()),
        }
    };
    let mut out = Vec::with_capacity(clean.len() * 3 / 4);
    for chunk in clean.chunks_exact(4) {
        let a = val(chunk[0])?;
        let b = val(chunk[1])?;
        out.push((a << 2) | (b >> 4));
        if chunk[2] != b'=' {
            let c = val(chunk[2])?;
            out.push((b << 4) | (c >> 2));
            if chunk[3] != b'=' {
                let d = val(chunk[3])?;
                out.push((c << 6) | d);
            }
        }
    }
    Ok(out)
}

/// Decode a minisign public key string (`RW...` -> 2-byte alg `Ed` + 8-byte key_id + 32-byte Ed25519 pk).
pub fn decode_minisign_pubkey(s: &str) -> Result<([u8; 8], [u8; 32]), String> {
    let raw = b64_decode(s)?;
    if raw.len() != 42 || &raw[0..2] != b"Ed" {
        return Err("not a valid minisign Ed25519 public key".into());
    }
    let mut key_id = [0u8; 8];
    let mut pk = [0u8; 32];
    key_id.copy_from_slice(&raw[2..10]);
    pk.copy_from_slice(&raw[10..42]);
    Ok((key_id, pk))
}

/// Verify a minisign Ed25519 signature (legacy `Ed` or prehashed `ED` + trusted comment version).
pub fn verify_minisign(
    key_id: &[u8; 8],
    pubkey: &[u8; 32],
    data: &[u8],
    sig_text: &str,
    expected_version: &str,
) -> Result<(), String> {
    let lines: Vec<&str> = sig_text.lines().collect();
    if lines.len() < 4 {
        return Err("incomplete minisign file".into());
    }
    let sig_blob = b64_decode(lines[1])?;
    if sig_blob.len() != 74 {
        return Err("invalid minisign signature length".into());
    }
    let alg = &sig_blob[0..2];
    if alg != b"Ed" && alg != b"ED" {
        return Err("unsupported minisign algorithm".into());
    }
    if &sig_blob[2..10] != key_id {
        return Err("signature key ID mismatch".into());
    }
    let sig_raw = &sig_blob[10..74];

    let tc_line = lines[2]
        .strip_prefix("trusted comment: ")
        .ok_or_else(|| "missing trusted comment".to_string())?;
    let global_sig = b64_decode(lines[3])?;
    if global_sig.len() != 64 {
        return Err("invalid global signature length".into());
    }

    let verifier = UnparsedPublicKey::new(&ED25519, pubkey);
    // Verify data signature: legacy `Ed` signs raw bytes; `ED` (minisign 0.12 default) signs BLAKE2b-512(data).
    if alg == b"Ed" {
        verifier
            .verify(data, sig_raw)
            .map_err(|_| "Ed25519 data signature invalid".to_string())?;
    } else {
        let digest = blake2b_512(data);
        verifier
            .verify(&digest, sig_raw)
            .map_err(|_| "Ed25519 prehashed data signature invalid".to_string())?;
    }
    let mut tc_msg = Vec::with_capacity(64 + tc_line.len());
    tc_msg.extend_from_slice(sig_raw);
    tc_msg.extend_from_slice(tc_line.as_bytes());
    verifier
        .verify(&tc_msg, &global_sig)
        .map_err(|_| "Ed25519 trusted comment signature invalid".to_string())?;

    let want = format!("version:{expected_version}");
    if !tc_line.split_whitespace().any(|w| w == want) {
        return Err(format!("signature is for {tc_line:?}, not {expected_version}"));
    }
    Ok(())
}

pub fn plain_version(v: &str) -> bool {
    let parts: Vec<&str> = v.split('.').collect();
    parts.len() == 3
        && parts
            .iter()
            .all(|p| (1..=9).contains(&p.len()) && p.bytes().all(|b| b.is_ascii_digit()))
}

pub fn newer(a: &str, b: &str) -> bool {
    let parts = |v: &str| -> Vec<u64> {
        v.split(['.', '-'])
            .take(3)
            .map(|p| p.parse().unwrap_or(0))
            .collect()
    };
    parts(a) > parts(b)
}

/// Pure-Rust RFC 7693 BLAKE2b-512 for verifying minisign prehashed (`ED`) signatures without extra crates.
fn blake2b_512(input: &[u8]) -> [u8; 64] {
    const IV: [u64; 8] = [
        0x6a09e667f3bcc908, 0xbb67ae8584caa73b, 0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1,
        0x510e527fade682d1, 0x9b05688c2b3e6c1f, 0x1f83d9abfb41bd6b, 0x5be0cd19137e2179,
    ];
    const SIGMA: [[usize; 16]; 12] = [
        [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
        [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
        [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
        [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
        [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
        [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
        [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
        [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
        [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
        [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
        [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
        [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    ];
    #[inline]
    fn g(v: &mut [u64; 16], a: usize, b: usize, c: usize, d: usize, x: u64, y: u64) {
        v[a] = v[a].wrapping_add(v[b]).wrapping_add(x);
        v[d] = (v[d] ^ v[a]).rotate_right(32);
        v[c] = v[c].wrapping_add(v[d]);
        v[b] = (v[b] ^ v[c]).rotate_right(24);
        v[a] = v[a].wrapping_add(v[b]).wrapping_add(y);
        v[d] = (v[d] ^ v[a]).rotate_right(16);
        v[c] = v[c].wrapping_add(v[d]);
        v[b] = (v[b] ^ v[c]).rotate_right(63);
    }
    fn compress(h: &mut [u64; 8], block: &[u8; 128], t: u128, last: bool) {
        let mut m = [0u64; 16];
        for i in 0..16 {
            m[i] = u64::from_le_bytes(block[i * 8..(i + 1) * 8].try_into().unwrap());
        }
        let mut v = [0u64; 16];
        v[..8].copy_from_slice(h);
        v[8..].copy_from_slice(&IV);
        v[12] ^= t as u64;
        v[13] ^= (t >> 64) as u64;
        if last {
            v[14] = !v[14];
        }
        for s in &SIGMA {
            g(&mut v, 0, 4, 8, 12, m[s[0]], m[s[1]]);
            g(&mut v, 1, 5, 9, 13, m[s[2]], m[s[3]]);
            g(&mut v, 2, 6, 10, 14, m[s[4]], m[s[5]]);
            g(&mut v, 3, 7, 11, 15, m[s[6]], m[s[7]]);
            g(&mut v, 0, 5, 10, 15, m[s[8]], m[s[9]]);
            g(&mut v, 1, 6, 11, 12, m[s[10]], m[s[11]]);
            g(&mut v, 2, 7, 8, 13, m[s[12]], m[s[13]]);
            g(&mut v, 3, 4, 9, 14, m[s[14]], m[s[15]]);
        }
        for i in 0..8 {
            h[i] ^= v[i] ^ v[i + 8];
        }
    }

    let mut h = IV;
    h[0] ^= 0x0101_0000 ^ 64; // fanout=1, depth=1, digest_len=64
    let mut offset = 0usize;
    let mut t: u128 = 0;
    while input.len().saturating_sub(offset) > 128 {
        let block: &[u8; 128] = input[offset..offset + 128].try_into().unwrap();
        offset += 128;
        t += 128;
        compress(&mut h, block, t, false);
    }
    let rem = &input[offset..];
    let mut last_block = [0u8; 128];
    last_block[..rem.len()].copy_from_slice(rem);
    t += rem.len() as u128;
    compress(&mut h, &last_block, t, true);

    let mut out = [0u8; 64];
    for i in 0..8 {
        out[i * 8..(i + 1) * 8].copy_from_slice(&h[i].to_le_bytes());
    }
    out
}

fn allowed_release_url(url: &str) -> bool {
    let Ok(parsed) = url::Url::parse(url) else {
        return false;
    };
    if parsed.scheme() != "https" {
        return false;
    }
    matches!(
        parsed.host_str(),
        Some(
            "api.github.com"
                | "github.com"
                | "objects.githubusercontent.com"
                | "release-assets.githubusercontent.com"
        )
    )
}

fn get_json(url: &str) -> Option<Value> {
    serde_json::from_slice(&get_bytes(url, 4 * 1024 * 1024)?).ok()
}

fn get_bytes(url: &str, limit: u64) -> Option<Vec<u8>> {
    if !allowed_release_url(url) {
        return None;
    }
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .ok()?;
    rt.block_on(async {
        let client = reqwest::Client::builder()
            .timeout(Duration::from_secs(30))
            .user_agent(UA)
            .build()
            .ok()?;
        let resp = client
            .get(url)
            .header(
                "Accept",
                "application/vnd.github+json, application/octet-stream",
            )
            .send()
            .await
            .ok()?;
        if !resp.status().is_success() {
            return None;
        }
        let bytes = resp.bytes().await.ok()?;
        if bytes.len() as u64 > limit {
            return None;
        }
        Some(bytes.to_vec())
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn versions_and_plain() {
        assert!(newer("3.1.0", "3.0.0"));
        assert!(newer("3.10.0", "3.9.3"));
        assert!(!newer("3.0.0", "3.0.0"));
        assert!(!newer("2.9.9", "3.0.0"));
        assert!(plain_version("3.1.0"));
        assert!(!plain_version("3.1"));
        assert!(!plain_version("3.1.0-beta"));
        assert!(!plain_version("3.1.0/../x"));
    }

    #[test]
    fn configured_pubkey_valid_and_placeholder_refused() {
        assert!(decode_minisign_pubkey(PUBLIC_KEY).is_ok());
        assert!(decode_minisign_pubkey("PLACEHOLDER-not-a-key").is_err());
    }

    #[test]
    fn release_urls_pinned_to_github_https() {
        assert!(allowed_release_url("https://api.github.com/repos/Taxents/VPGScout/releases"));
        assert!(allowed_release_url("https://github.com/Taxents/VPGScout/releases/download/v3.0.1/vpgscout.update"));
        assert!(allowed_release_url("https://objects.githubusercontent.com/github-production-release-asset-123"));
        assert!(!allowed_release_url("http://github.com/Taxents/VPGScout/releases"));
        assert!(!allowed_release_url("https://evil.example.com/vpgscout.update"));
        assert!(!allowed_release_url("file:///C:/Windows/System32/cmd.exe"));
    }

    #[test]
    fn real_ed25519_minisign_verification() {
        use ring::rand::SystemRandom;
        use ring::signature::{Ed25519KeyPair, KeyPair};
        let rng = SystemRandom::new();
        let pkcs8 = Ed25519KeyPair::generate_pkcs8(&rng).unwrap();
        let kp = Ed25519KeyPair::from_pkcs8(pkcs8.as_ref()).unwrap();
        let key_id = [1u8, 2, 3, 4, 5, 6, 7, 8];
        let mut pk = [0u8; 32];
        pk.copy_from_slice(kp.public_key().as_ref());

        let data = b"vpgscout signed binary payload";
        let sig_raw = kp.sign(data);
        let tc = "timestamp:1765900000\tversion:3.1.0 file:vpgscout.update";
        let mut tc_msg = Vec::new();
        tc_msg.extend_from_slice(sig_raw.as_ref());
        tc_msg.extend_from_slice(tc.as_bytes());
        let gsig = kp.sign(&tc_msg);

        fn b64(bytes: &[u8]) -> String {
            const T: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
            let mut out = String::new();
            for ch in bytes.chunks(3) {
                let n = ((ch[0] as u32) << 16)
                    | ((*ch.get(1).unwrap_or(&0) as u32) << 8)
                    | (*ch.get(2).unwrap_or(&0) as u32);
                out.push(T[((n >> 18) & 63) as usize] as char);
                out.push(T[((n >> 12) & 63) as usize] as char);
                out.push(if ch.len() > 1 { T[((n >> 6) & 63) as usize] as char } else { '=' });
                out.push(if ch.len() > 2 { T[(n & 63) as usize] as char } else { '=' });
            }
            out
        }

        let mut blob = Vec::with_capacity(74);
        blob.extend_from_slice(b"Ed");
        blob.extend_from_slice(&key_id);
        blob.extend_from_slice(sig_raw.as_ref());
        let sig_text = format!(
            "untrusted comment: test\n{}\ntrusted comment: {}\n{}",
            b64(&blob),
            tc,
            b64(gsig.as_ref())
        );

        assert_eq!(verify_minisign(&key_id, &pk, data, &sig_text, "3.1.0"), Ok(()));
        assert!(verify_minisign(&key_id, &pk, data, &sig_text, "3.2.0").is_err());
        assert!(verify_minisign(&key_id, &pk, b"tampered", &sig_text, "3.1.0").is_err());

        // Also test prehashed `ED` (minisign 0.12 default) with BLAKE2b-512
        let digest = blake2b_512(data);
        let sig_pre = kp.sign(&digest);
        let mut tc_pre = Vec::new();
        tc_pre.extend_from_slice(sig_pre.as_ref());
        tc_pre.extend_from_slice(tc.as_bytes());
        let gsig_pre = kp.sign(&tc_pre);
        let mut blob_pre = Vec::with_capacity(74);
        blob_pre.extend_from_slice(b"ED");
        blob_pre.extend_from_slice(&key_id);
        blob_pre.extend_from_slice(sig_pre.as_ref());
        let sig_text_pre = format!(
            "untrusted comment: prehashed\n{}\ntrusted comment: {}\n{}",
            b64(&blob_pre),
            tc,
            b64(gsig_pre.as_ref())
        );
        assert_eq!(verify_minisign(&key_id, &pk, data, &sig_text_pre, "3.1.0"), Ok(()));
        assert!(verify_minisign(&key_id, &pk, b"tampered", &sig_text_pre, "3.1.0").is_err());
    }

    #[test]
    fn blake2b_512_rfc7693_empty_vector() {
        let digest = blake2b_512(b"");
        let hex: String = digest.iter().map(|b| format!("{b:02x}")).collect();
        assert_eq!(
            hex,
            "786a02f742015903c6c6fd852552d272912f4740e15847618a86e217f71f5419d25e1031afee585313896444934eb04b903a685b1448b755d56f701afe9be2ce"
        );
    }
}

use hmac::Hmac;
use pbkdf2::pbkdf2;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};

pub const IMAGE_EXTS: &[&str] = &["png", "jpg", "jpeg", "webp", "bmp"];

pub const ACCENTS: &[(&str, &str, (f64, f64, f64))] = &[
    ("ice", "Ice Blue", (0.49, 0.83, 0.99)),
    ("cyan", "Cyber Cyan", (0.13, 0.83, 0.93)),
    ("emerald", "Matrix Green", (0.20, 0.83, 0.60)),
    ("amber", "Amber Deck", (0.98, 0.75, 0.14)),
    ("crimson", "Neon Red", (0.98, 0.44, 0.52)),
    ("mono", "Pure White", (0.96, 0.98, 1.00)),
];

pub const AVATAR_PRESETS: &[(&str, &str)] = &[
    ("Solid Circle", "●"),
    ("Diamond", "◈"),
    ("Delta", "▲"),
    ("Bolt", "⚡"),
    ("Command", "⌘"),
    ("Star", "★"),
    ("Lambda", "λ"),
    ("Omega", "Ω"),
    ("Hex", "⬡"),
];

pub fn accent_rgb(key: &str) -> (f64, f64, f64) {
    ACCENTS
        .iter()
        .find(|(k, _, _)| *k == key)
        .map(|(_, _, rgb)| *rgb)
        .unwrap_or(ACCENTS[0].2)
}

pub fn accent_name(key: &str) -> &'static str {
    ACCENTS
        .iter()
        .find(|(k, _, _)| *k == key)
        .map(|(_, name, _)| *name)
        .unwrap_or(ACCENTS[0].1)
}

pub fn next_accent(cur: &str, step: isize) -> String {
    let idx = ACCENTS.iter().position(|(k, _, _)| *k == cur).unwrap_or(0) as isize;
    let len = ACCENTS.len() as isize;
    let next = ((idx + step).rem_euclid(len)) as usize;
    ACCENTS[next].0.to_string()
}

pub fn is_image_path(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .map(|e| IMAGE_EXTS.contains(&e.to_ascii_lowercase().as_str()))
        .unwrap_or(false)
}

#[derive(Debug, Clone, Default)]
pub struct MenuItem {
    pub id: String,
    pub name: String,
    pub category: String,
    pub exec: String,
    pub action: String,
    pub badge: String,
    pub avatar_type: String,
    pub avatar_value: String,
    pub path: String,
    pub kind: String,
}

impl MenuItem {
    pub fn simple(id: &str, name: &str, action: &str) -> Self {
        Self {
            id: id.to_string(),
            name: name.to_string(),
            action: action.to_string(),
            ..Default::default()
        }
    }
}

pub fn builtin_items() -> Vec<MenuItem> {
    vec![
        MenuItem {
            id: "builtin:settings".into(),
            name: "Settings".into(),
            category: "system".into(),
            exec: "__settings__".into(),
            ..Default::default()
        },
        MenuItem {
            id: "builtin:terminal".into(),
            name: "Terminal".into(),
            category: "linux".into(),
            exec: "foot".into(),
            ..Default::default()
        },
        MenuItem {
            id: "builtin:browser".into(),
            name: "Browser".into(),
            category: "linux".into(),
            exec: "chromium --ozone-platform=wayland".into(),
            ..Default::default()
        },
        MenuItem {
            id: "builtin:files".into(),
            name: "Files".into(),
            category: "system".into(),
            exec: "__files__".into(),
            ..Default::default()
        },
    ]
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct UserConfig {
    pub name: String,
    pub avatar_type: String,
    pub avatar_value: String,
    pub password_hash: String,
}

impl Default for UserConfig {
    fn default() -> Self {
        Self {
            name: "user".to_string(),
            avatar_type: "icon".to_string(),
            avatar_value: "●".to_string(),
            password_hash: String::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct RootConfig {
    pub password_hash: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ShellConfig {
    pub setup_completed: bool,
    pub require_login: bool,
    pub wallpaper: String,
    pub accent: String,
    pub wave_enabled: bool,
    pub user: UserConfig,
    pub root: RootConfig,
}

impl Default for ShellConfig {
    fn default() -> Self {
        Self {
            setup_completed: false,
            require_login: true,
            wallpaper: String::new(),
            accent: "ice".to_string(),
            wave_enabled: true,
            user: UserConfig::default(),
            root: RootConfig::default(),
        }
    }
}

pub fn home_dir() -> PathBuf {
    std::env::var_os("HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("/tmp"))
}

pub fn config_dir() -> PathBuf {
    home_dir().join(".config").join("cyberdeck")
}

pub fn config_file() -> PathBuf {
    config_dir().join("shell.json")
}

pub fn load_config() -> ShellConfig {
    let path = config_file();
    let mut cfg = if path.is_file() {
        fs::read_to_string(&path)
            .ok()
            .and_then(|s| serde_json::from_str::<ShellConfig>(&s).ok())
            .unwrap_or_default()
    } else {
        ShellConfig::default()
    };
    if !ACCENTS.iter().any(|(k, _, _)| *k == cfg.accent) {
        cfg.accent = "ice".to_string();
    }
    if cfg.user.name.is_empty() {
        cfg.user.name = "user".to_string();
    }
    if cfg.user.avatar_value.is_empty() {
        cfg.user.avatar_value = "●".to_string();
    }
    cfg
}

pub fn save_config(cfg: &ShellConfig) {
    use std::os::unix::fs::PermissionsExt;

    let dir = config_dir();
    let _ = fs::create_dir_all(&dir);
    if let Ok(json) = serde_json::to_string_pretty(cfg) {
        let final_path = config_file();
        let tmp_path = dir.join("shell.json.tmp");
        if fs::write(&tmp_path, json).is_ok() {
            let _ = fs::set_permissions(&tmp_path, fs::Permissions::from_mode(0o600));
            let _ = fs::rename(&tmp_path, &final_path);
        }
    }
}

pub fn shell_quote(arg: &str) -> String {
    if !arg.is_empty()
        && arg
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "-_./:=@+".contains(c))
    {
        arg.to_string()
    } else {
        format!("'{}'", arg.replace('\'', "'\"'\"'"))
    }
}

fn ct_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (&x, &y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

pub fn hash_password(raw: &str) -> String {
    if raw.is_empty() {
        return String::new();
    }
    let mut salt = [0u8; 16];
    getrandom::getrandom(&mut salt).expect("OS CSPRNG unavailable");
    let mut dk = [0u8; 32];
    let _ = pbkdf2::<Hmac<Sha256>>(raw.as_bytes(), &salt, 100_000, &mut dk);
    format!("pbkdf2_sha256${}${}", hex::encode(salt), hex::encode(dk))
}

pub fn verify_password(raw: &str, stored_hash: &str) -> bool {
    if stored_hash.is_empty() {
        return true;
    }
    if let Some(rest) = stored_hash.strip_prefix("pbkdf2_sha256$") {
        let Some((salt_hex, dk_hex)) = rest.split_once('$') else {
            return false;
        };
        let Ok(salt) = hex::decode(salt_hex) else {
            return false;
        };
        let Ok(expected_dk) = hex::decode(dk_hex) else {
            return false;
        };
        let mut dk = [0u8; 32];
        if pbkdf2::<Hmac<Sha256>>(raw.as_bytes(), &salt, 100_000, &mut dk).is_err() {
            return false;
        }
        return ct_eq(&dk, &expected_dk);
    }
    // Legacy unsalted SHA-256 compatibility
    let mut hasher = Sha256::new();
    hasher.update(raw.as_bytes());
    ct_eq(hex::encode(hasher.finalize()).as_bytes(), stored_hash.as_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn password_hash_and_verify_roundtrip() {
        let h = hash_password("s3cr3t!");
        assert!(h.starts_with("pbkdf2_sha256$"));
        assert!(verify_password("s3cr3t!", &h));
        assert!(!verify_password("wrong", &h));
        assert!(verify_password("", ""));
    }

    #[test]
    fn shell_quote_escapes_metacharacters() {
        assert_eq!(shell_quote("/usr/bin/app"), "/usr/bin/app");
        assert_eq!(shell_quote("my file $(id).exe"), "'my file $(id).exe'");
        assert_eq!(shell_quote("a'b"), "'a'\"'\"'b'");
    }

    #[test]
    fn accent_cycling_wraps() {
        assert_eq!(next_accent("ice", -1), "mono");
        assert_eq!(next_accent("mono", 1), "ice");
    }
}

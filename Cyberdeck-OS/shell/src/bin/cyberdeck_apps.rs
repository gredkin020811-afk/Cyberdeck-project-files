use serde::Serialize;
use std::collections::HashSet;
use std::env;
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{exit, Command};

#[derive(Debug, Clone, Serialize)]
struct AppEntry {
    id: String,
    name: String,
    category: String,
    runtime: String,
    icon: String,
    exec: String,
}

fn shell_quote(arg: &str) -> String {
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

fn clean_exec(raw: &str) -> String {
    let mut parts = Vec::new();
    for token in raw.split_whitespace() {
        if token.len() == 2
            && token.starts_with('%')
            && matches!(
                token.as_bytes()[1],
                b'f' | b'F' | b'u' | b'U' | b'd' | b'D' | b'n' | b'N' | b'i' | b'c' | b'k' | b'v' | b'm'
            )
        {
            continue;
        }
        parts.push(token);
    }
    parts.join(" ")
}

fn parse_desktop_file(path: &Path) -> Option<AppEntry> {
    let content = fs::read_to_string(path).ok()?;
    let mut in_desktop_entry = false;
    let mut entry_type = String::new();
    let mut no_display = false;
    let mut name = String::new();
    let mut icon = String::new();
    let mut exec_raw = String::new();

    for line in content.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        if trimmed.starts_with('[') && trimmed.ends_with(']') {
            in_desktop_entry = trimmed == "[Desktop Entry]";
            continue;
        }
        if !in_desktop_entry {
            continue;
        }
        if let Some((k, v)) = trimmed.split_once('=') {
            let key = k.trim();
            let val = v.trim();
            match key {
                "Type" => entry_type = val.to_string(),
                "NoDisplay" => no_display = val.eq_ignore_ascii_case("true"),
                "Name" => name = val.to_string(),
                "Icon" => icon = val.to_string(),
                "Exec" => exec_raw = val.to_string(),
                _ => {}
            }
        }
    }

    if no_display || entry_type != "Application" {
        return None;
    }
    let exec_cmd = clean_exec(&exec_raw);
    if name.is_empty() || exec_cmd.is_empty() {
        return None;
    }
    let stem = path.file_stem()?.to_string_lossy().into_owned();
    Some(AppEntry {
        id: format!("linux:{stem}"),
        name,
        category: "linux".to_string(),
        runtime: "linux-arm64".to_string(),
        icon,
        exec: exec_cmd,
    })
}

fn scan_linux_desktop() -> Vec<AppEntry> {
    let mut dirs = vec![PathBuf::from("/usr/share/applications")];
    if let Ok(home) = env::var("HOME") {
        dirs.push(PathBuf::from(home).join(".local/share/applications"));
    }

    let mut apps = Vec::new();
    let mut seen = HashSet::new();

    for base in dirs {
        let Ok(rd) = fs::read_dir(&base) else {
            continue;
        };
        let mut entries: Vec<PathBuf> = rd
            .filter_map(|e| e.ok().map(|x| x.path()))
            .filter(|p| p.extension().and_then(|e| e.to_str()) == Some("desktop"))
            .collect();
        entries.sort();

        for path in entries {
            let Some(fname) = path.file_name().map(|n| n.to_string_lossy().into_owned()) else {
                continue;
            };
            if seen.contains(&fname) {
                continue;
            }
            if let Some(app) = parse_desktop_file(&path) {
                seen.insert(fname);
                apps.push(app);
            }
        }
    }
    apps
}

fn is_executable(path: &Path) -> bool {
    fs::metadata(path)
        .map(|m| m.is_file() && (m.permissions().mode() & 0o111 != 0))
        .unwrap_or(false)
}

fn scan_linux_x86() -> Vec<AppEntry> {
    let dir = Path::new("/opt/cyberdeck/apps/linux-x86");
    let Ok(rd) = fs::read_dir(dir) else {
        return Vec::new();
    };
    let mut paths: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
    paths.sort();

    paths
        .into_iter()
        .filter(|p| is_executable(p))
        .filter_map(|p| {
            let fname = p.file_name()?.to_string_lossy().into_owned();
            let stem = p.file_stem()?.to_string_lossy().into_owned();
            Some(AppEntry {
                id: format!("x86:{fname}"),
                name: stem,
                category: "x86".to_string(),
                runtime: "box64".to_string(),
                icon: String::new(),
                exec: format!("box64 {}", shell_quote(&p.to_string_lossy())),
            })
        })
        .collect()
}

fn collect_exe_recursive(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(rd) = fs::read_dir(dir) else {
        return;
    };
    let mut entries: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
    entries.sort();
    for p in entries {
        if p.is_dir() {
            collect_exe_recursive(&p, out);
        } else if p
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.eq_ignore_ascii_case("exe"))
            .unwrap_or(false)
        {
            out.push(p);
        }
    }
}

fn scan_windows_apps() -> Vec<AppEntry> {
    let base = Path::new("/opt/cyberdeck/apps/windows");
    if !base.is_dir() {
        return Vec::new();
    }
    let mut exes = Vec::new();
    collect_exe_recursive(base, &mut exes);

    exes.into_iter()
        .filter_map(|exe| {
            let rel = exe.strip_prefix(base).ok()?.to_string_lossy().into_owned();
            let stem = exe.file_stem()?.to_string_lossy().into_owned();
            Some(AppEntry {
                id: format!("win:{rel}"),
                name: stem,
                category: "windows".to_string(),
                runtime: "wine".to_string(),
                icon: String::new(),
                exec: format!(
                    "/usr/local/bin/cyberdeck-exe-runner {}",
                    shell_quote(&exe.to_string_lossy())
                ),
            })
        })
        .collect()
}

fn scan_android_apps() -> Vec<AppEntry> {
    let Ok(out) = Command::new("waydroid").args(["app", "list"]).output() else {
        return Vec::new();
    };
    if !out.status.success() {
        return Vec::new();
    }
    let stdout = String::from_utf8_lossy(&out.stdout);
    let mut apps = Vec::new();
    let mut current_name = String::new();

    for raw in stdout.lines() {
        let line = raw.trim();
        if let Some(val) = line.strip_prefix("Name:") {
            current_name = val.trim().to_string();
        } else if let Some(val) = line.strip_prefix("packageName:") {
            let pkg = val.trim().to_string();
            if !pkg.is_empty() {
                let name = if current_name.is_empty() {
                    pkg.clone()
                } else {
                    current_name.clone()
                };
                apps.push(AppEntry {
                    id: format!("android:{pkg}"),
                    name,
                    category: "android".to_string(),
                    runtime: "waydroid".to_string(),
                    icon: String::new(),
                    exec: format!("waydroid app launch {}", shell_quote(&pkg)),
                });
            }
            current_name.clear();
        }
    }
    apps
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 || args[1] != "list" {
        eprintln!("Usage: cyberdeck-apps list [--json]");
        exit(1);
    }
    let as_json = args.iter().any(|a| a == "--json");

    let mut all_apps = Vec::new();
    all_apps.extend(scan_linux_desktop());
    all_apps.extend(scan_linux_x86());
    all_apps.extend(scan_windows_apps());
    all_apps.extend(scan_android_apps());

    if as_json {
        println!(
            "{}",
            serde_json::to_string_pretty(&all_apps).unwrap_or_else(|_| "[]".to_string())
        );
    } else {
        for app in &all_apps {
            println!("[{:7}] {} -> {}", app.category, app.name, app.exec);
        }
    }
}

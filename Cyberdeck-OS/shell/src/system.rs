use crate::config::{builtin_items, home_dir, is_image_path, MenuItem};
use serde::Deserialize;
use std::collections::HashSet;
use std::env;
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::Command;

#[derive(Debug, Deserialize)]
struct DiscoveredApp {
    #[serde(default)]
    id: String,
    #[serde(default)]
    name: String,
    #[serde(default)]
    category: String,
    #[serde(default)]
    exec: String,
}

pub fn which(bin: &str) -> Option<PathBuf> {
    let path_var = env::var_os("PATH")?;
    for dir in env::split_paths(&path_var) {
        let candidate = dir.join(bin);
        if let Ok(meta) = fs::metadata(&candidate) {
            if meta.is_file() && (meta.permissions().mode() & 0o111 != 0) {
                return Some(candidate);
            }
        }
    }
    None
}

fn find_sibling_bin(name: &str) -> Option<PathBuf> {
    if let Ok(exe) = env::current_exe() {
        if let Some(dir) = exe.parent() {
            let cand = dir.join(name);
            if cand.is_file() {
                return Some(cand);
            }
        }
    }
    which(name)
}

pub fn wm_helper() -> Option<PathBuf> {
    which("cyberdeck-wm").or_else(|| find_sibling_bin("cyberdeck-wm"))
}

pub fn has_sway() -> bool {
    env::var_os("SWAYSOCK")
        .map(|v| !v.is_empty())
        .unwrap_or(false)
        && which("swaymsg").is_some()
}

pub fn discover_apps() -> Vec<MenuItem> {
    let mut items = builtin_items();
    let Some(apps_bin) = which("cyberdeck-apps").or_else(|| find_sibling_bin("cyberdeck-apps")) else {
        return items;
    };

    let Ok(out) = Command::new(apps_bin).args(["list", "--json"]).output() else {
        return items;
    };
    if !out.status.success() {
        return items;
    }
    let Ok(discovered) = serde_json::from_slice::<Vec<DiscoveredApp>>(&out.stdout) else {
        return items;
    };

    let mut existing: HashSet<String> = items.iter().map(|i| i.name.to_lowercase()).collect();
    for app in discovered {
        if app.name.is_empty() || existing.contains(&app.name.to_lowercase()) {
            continue;
        }
        existing.insert(app.name.to_lowercase());
        items.push(MenuItem {
            id: app.id,
            name: app.name,
            category: app.category,
            exec: app.exec,
            ..Default::default()
        });
    }
    items
}

pub fn discover_images(limit: usize) -> Vec<PathBuf> {
    let home = home_dir();
    let dirs = [
        home.join("Pictures"),
        home.join("Wallpapers"),
        PathBuf::from("/usr/share/cyberdeck/wallpapers"),
        PathBuf::from("/usr/share/backgrounds"),
    ];
    let mut found = Vec::new();
    let mut seen = HashSet::new();

    fn scan_dir(
        path: &Path,
        depth: usize,
        limit: usize,
        found: &mut Vec<PathBuf>,
        seen: &mut HashSet<String>,
    ) {
        if found.len() >= limit {
            return;
        }
        let Ok(rd) = fs::read_dir(path) else {
            return;
        };
        let mut entries: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
        entries.sort();

        for p in entries {
            if found.len() >= limit {
                return;
            }
            let Some(fname) = p.file_name().and_then(|n| n.to_str()) else {
                continue;
            };
            if fname.starts_with('.') {
                continue;
            }
            if p.is_file() && is_image_path(&p) {
                let key = p.to_string_lossy().into_owned();
                if seen.insert(key) {
                    found.push(p);
                }
            } else if p.is_dir() && depth > 0 {
                scan_dir(&p, depth - 1, limit, found, seen);
            }
        }
    }

    for d in dirs {
        if d.is_dir() {
            scan_dir(&d, 1, limit, &mut found, &mut seen);
            if found.len() >= limit {
                break;
            }
        }
    }
    found
}

pub fn get_volume_percent() -> i32 {
    if which("wpctl").is_some() {
        if let Ok(out) = Command::new("wpctl")
            .args(["get-volume", "@DEFAULT_AUDIO_SINK@"])
            .output()
        {
            if out.status.success() {
                let text = String::from_utf8_lossy(&out.stdout);
                for tok in text.split_whitespace() {
                    if let Ok(val) = tok.parse::<f64>() {
                        return (val * 100.0).round().clamp(0.0, 100.0) as i32;
                    }
                }
            }
        }
    }
    75
}

pub fn set_volume_delta(delta_pct: i32) -> i32 {
    if which("wpctl").is_some() {
        let sign = if delta_pct >= 0 { "+" } else { "-" };
        let arg = format!("{}%{}", delta_pct.abs(), sign);
        let _ = Command::new("wpctl")
            .args(["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", &arg])
            .status();
        return get_volume_percent();
    }
    (75 + delta_pct).clamp(0, 100)
}

pub fn get_brightness_percent() -> i32 {
    let bl_root = Path::new("/sys/class/backlight");
    if let Ok(rd) = fs::read_dir(bl_root) {
        let mut devs: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
        devs.sort();
        for dev in devs {
            let Ok(cur_s) = fs::read_to_string(dev.join("brightness")) else {
                continue;
            };
            let Ok(max_s) = fs::read_to_string(dev.join("max_brightness")) else {
                continue;
            };
            if let (Ok(cur), Ok(mx)) = (cur_s.trim().parse::<f64>(), max_s.trim().parse::<f64>()) {
                if mx > 0.0 {
                    return (cur * 100.0 / mx).round().clamp(5.0, 100.0) as i32;
                }
            }
        }
    }
    80
}

pub fn set_brightness_delta(delta_pct: i32, current_pct: i32) -> i32 {
    let target = (current_pct + delta_pct).clamp(5, 100);
    if which("brightnessctl").is_some() {
        let _ = Command::new("brightnessctl")
            .args(["set", &format!("{target}%")])
            .output();
        return get_brightness_percent();
    }
    let bl_root = Path::new("/sys/class/backlight");
    if let Ok(rd) = fs::read_dir(bl_root) {
        let mut devs: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
        devs.sort();
        for dev in devs {
            if let Ok(max_s) = fs::read_to_string(dev.join("max_brightness")) {
                if let Ok(mx) = max_s.trim().parse::<f64>() {
                    if mx > 0.0 {
                        let val = ((mx * target as f64 / 100.0).round() as i64)
                            .clamp(1, mx as i64);
                        if fs::write(dev.join("brightness"), format!("{val}\n")).is_ok() {
                            return target;
                        }
                    }
                }
            }
        }
    }
    target
}

pub fn get_dsi_rotation() -> i32 {
    if let Ok(text) = fs::read_to_string("/etc/cyberdeck/display.conf") {
        for line in text.lines() {
            if let Some(val_s) = line.strip_prefix("DSI_ROTATION=") {
                if let Ok(val) = val_s.trim().parse::<i32>() {
                    if matches!(val, 0 | 90 | 180 | 270) {
                        return val;
                    }
                }
            }
        }
    }
    90
}

pub fn set_dsi_rotation(deg: i32) -> i32 {
    let deg = if matches!(deg, 0 | 90 | 180 | 270) {
        deg
    } else {
        90
    };
    if which("cyberdeck-display-mode").is_some() {
        let _ = Command::new("sudo")
            .args(["-n", "cyberdeck-display-mode", "rotate", &deg.to_string()])
            .output();
    }
    if has_sway() {
        let _ = Command::new("swaymsg")
            .arg(format!("output DSI-1 transform {deg}"))
            .output();
    }
    deg
}

fn lipo_1s_voltage_to_pct(volts: f64) -> i32 {
    const CURVE: &[(f64, f64)] = &[
        (3.30, 0.0),
        (3.55, 10.0),
        (3.68, 20.0),
        (3.74, 30.0),
        (3.78, 40.0),
        (3.82, 50.0),
        (3.87, 60.0),
        (3.94, 70.0),
        (4.02, 80.0),
        (4.11, 90.0),
        (4.20, 100.0),
    ];
    if volts <= CURVE[0].0 {
        return 0;
    }
    if volts >= CURVE[CURVE.len() - 1].0 {
        return 100;
    }
    for win in CURVE.windows(2) {
        let (v0, p0) = win[0];
        let (v1, p1) = win[1];
        if v0 <= volts && volts <= v1 {
            return (p0 + (volts - v0) / (v1 - v0) * (p1 - p0)).round() as i32;
        }
    }
    50
}

pub fn get_rk3576_telemetry() -> String {
    let mut parts = Vec::new();
    let ps_root = Path::new("/sys/class/power_supply");
    if let Ok(rd) = fs::read_dir(ps_root) {
        let mut psys: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
        psys.sort();
        for psy in psys {
            let st = fs::read_to_string(psy.join("status"))
                .unwrap_or_default()
                .trim()
                .to_string();
            let bolt = if st.eq_ignore_ascii_case("charging") {
                "⚡"
            } else {
                ""
            };
            if let Ok(cap_s) = fs::read_to_string(psy.join("capacity")) {
                if let Ok(cap) = cap_s.trim().parse::<i32>() {
                    parts.push(format!("BAT {cap}%{bolt}"));
                    break;
                }
            } else if let Ok(volt_s) = fs::read_to_string(psy.join("voltage_now")) {
                if let Ok(uv) = volt_s.trim().parse::<f64>() {
                    let volts = uv / 1_000_000.0;
                    if (2.5..=4.5).contains(&volts) {
                        if st.eq_ignore_ascii_case("charging") {
                            parts.push(format!("BAT {volts:.2}V{bolt}"));
                        } else {
                            let cap = lipo_1s_voltage_to_pct(volts);
                            parts.push(format!("BAT ~{cap}% ({volts:.2}V){bolt}"));
                        }
                        break;
                    }
                }
            }
        }
    }

    if let Ok(temp_s) = fs::read_to_string("/sys/class/thermal/thermal_zone0/temp") {
        if let Ok(milli_c) = temp_s.trim().parse::<f64>() {
            parts.push(format!("RK3576 {:.0}°C", milli_c / 1000.0));
        }
    }

    if parts.is_empty() {
        "BPi-CM5 Pro (RK3576)".to_string()
    } else {
        parts.join("  •  ")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lipo_curve_bounds_and_midpoint() {
        assert_eq!(lipo_1s_voltage_to_pct(3.0), 0);
        assert_eq!(lipo_1s_voltage_to_pct(3.82), 50);
        assert_eq!(lipo_1s_voltage_to_pct(4.25), 100);
    }
}

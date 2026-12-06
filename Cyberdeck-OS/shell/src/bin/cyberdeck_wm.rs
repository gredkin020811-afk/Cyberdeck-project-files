use serde_json::Value;
use std::env;
use std::process::{exit, Command};
use std::thread;
use std::time::Duration;

const MENU_WS: &str = "1";
const APP_WS: &str = "2";

fn swaymsg(args: &[&str]) -> Option<String> {
    let out = Command::new("swaymsg").args(args).output().ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).into_owned())
}

fn sway_cmd(cmd: &str) {
    let _ = Command::new("swaymsg").arg(cmd).status();
}

fn get_tree() -> Value {
    swaymsg(&["-t", "get_tree"])
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .unwrap_or(Value::Null)
}

fn children_of(node: &Value) -> Vec<&Value> {
    let mut out = Vec::new();
    for key in ["nodes", "floating_nodes"] {
        if let Some(arr) = node.get(key).and_then(|v| v.as_array()) {
            out.extend(arr.iter());
        }
    }
    out
}

fn find_workspace<'a>(node: &'a Value, name: &str) -> Option<&'a Value> {
    if node.get("type").and_then(|v| v.as_str()) == Some("workspace")
        && node.get("name").and_then(|v| v.as_str()) == Some(name)
    {
        return Some(node);
    }
    for child in children_of(node) {
        if let Some(found) = find_workspace(child, name) {
            return Some(found);
        }
    }
    None
}

fn has_leaves(node: &Value) -> bool {
    let children = children_of(node);
    if children.is_empty() && node.get("pid").and_then(|v| v.as_i64()).is_some() {
        return true;
    }
    children.iter().any(|c| has_leaves(c))
}

fn get_focused_workspace<'a>(node: &'a Value, current_ws: Option<&'a str>) -> Option<&'a str> {
    let ws = if node.get("type").and_then(|v| v.as_str()) == Some("workspace") {
        node.get("name").and_then(|v| v.as_str())
    } else {
        current_ws
    };
    if node.get("focused").and_then(|v| v.as_bool()) == Some(true) {
        if let Some(w) = ws {
            return Some(w);
        }
    }
    for child in children_of(node) {
        if let Some(res) = get_focused_workspace(child, ws) {
            return Some(res);
        }
    }
    None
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

fn cmd_launch(command: &str) {
    sway_cmd(&format!("workspace {APP_WS}"));
    sway_cmd("layout splith");
    sway_cmd(&format!("exec {command}"));
}

fn cmd_launch_split(cmd1: &str, cmd2: &str) {
    sway_cmd(&format!("workspace {APP_WS}"));
    sway_cmd("layout splith");
    sway_cmd(&format!("exec {cmd1}"));
    thread::sleep(Duration::from_millis(350));
    sway_cmd("splith");
    sway_cmd(&format!("exec {cmd2}"));
}

fn cmd_close() {
    let tree = get_tree();
    if get_focused_workspace(&tree, None) == Some(MENU_WS) {
        return;
    }
    sway_cmd("kill");
    thread::sleep(Duration::from_millis(150));

    let tree_after = get_tree();
    let any_left = find_workspace(&tree_after, APP_WS)
        .map(has_leaves)
        .unwrap_or(false);
    if !any_left {
        sway_cmd(&format!("workspace {MENU_WS}"));
    }
}

fn cmd_toggle_menu() {
    let tree = get_tree();
    if get_focused_workspace(&tree, None) == Some(MENU_WS) {
        let any_apps = find_workspace(&tree, APP_WS)
            .map(has_leaves)
            .unwrap_or(false);
        if any_apps {
            sway_cmd(&format!("workspace {APP_WS}"));
        }
    } else {
        sway_cmd(&format!("workspace {MENU_WS}"));
    }
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        eprintln!("Usage: cyberdeck-wm <launch|launch-split|close|toggle-menu> [args...]");
        exit(1);
    }

    match args[1].as_str() {
        "launch" if args.len() >= 3 => {
            let cmd = if args.len() > 3 {
                args[2..]
                    .iter()
                    .map(|a| shell_quote(a))
                    .collect::<Vec<_>>()
                    .join(" ")
            } else {
                args[2].clone()
            };
            cmd_launch(&cmd);
        }
        "launch-split" if args.len() >= 4 => cmd_launch_split(&args[2], &args[3]),
        "close" => cmd_close(),
        "toggle-menu" => cmd_toggle_menu(),
        other => {
            eprintln!("Unknown or invalid action: {other}");
            exit(1);
        }
    }
}

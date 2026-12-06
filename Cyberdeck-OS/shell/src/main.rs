mod config;
mod system;
mod widgets;

use config::{
    accent_name, accent_rgb, hash_password, home_dir, is_image_path, load_config, next_accent,
    save_config, shell_quote, verify_password, MenuItem, ShellConfig, AVATAR_PRESETS,
};
use gtk4::gdk::{Display, Key, ModifierType};
use gtk4::gio::ApplicationFlags;
use gtk4::glib::{self, ControlFlow};
use gtk4::prelude::*;
use gtk4::{
    Align, Application, ApplicationWindow, Box as GtkBox, ContentFit, CssProvider,
    EventControllerKey, EventControllerScroll, EventControllerScrollFlags, GestureClick, Label,
    Orientation, Overlay, Picture, Stack, StackTransitionType, STYLE_PROVIDER_PRIORITY_APPLICATION,
};
use std::cell::RefCell;
use std::env;
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::rc::Rc;
use std::time::Duration;
use system::{
    discover_apps, discover_images, get_brightness_percent, get_dsi_rotation, get_rk3576_telemetry,
    get_volume_percent, has_sway, set_brightness_delta, set_dsi_rotation, set_volume_delta,
    wm_helper,
};
use widgets::{AvatarWidget, CyclicMenuWheel, XmbWaveBackground};

const EMBEDDED_CSS: &str = include_str!("../style.css");

#[derive(Clone)]
struct LoginAccount {
    name: String,
    avatar_type: String,
    avatar_value: String,
    password_hash: String,
}

#[derive(Clone, Default)]
struct WizardDraft {
    user_name: String,
    avatar_type: String,
    avatar_value: String,
    user_pass: String,
    root_pass: String,
    wallpaper: String,
}

struct ShellUi {
    stack: Stack,
    wallpaper_picture: Picture,
    wave_bg: XmbWaveBackground,
    all_wheels: Vec<CyclicMenuWheel>,

    // Login
    login_rows_box: GtkBox,
    login_error_label: Label,
    login_row_widgets: Vec<GtkBox>,

    // Menu
    menu_wheel: CyclicMenuWheel,
    split_banner: Label,

    // Settings / Profile / Appearance
    settings_wheel: CyclicMenuWheel,
    profile_wheel: CyclicMenuWheel,
    appearance_wheel: CyclicMenuWheel,

    // Avatar / Wallpaper
    avatar_wheel: CyclicMenuWheel,
    avatar_header: Label,
    avatar_preview_widget: AvatarWidget,
    wallpaper_wheel: CyclicMenuWheel,
    wallpaper_header: Label,

    // Editor
    editor_step_lbl: Label,
    editor_title_lbl: Label,
    editor_sub_lbl: Label,
    editor_avatar: AvatarWidget,
    editor_slots_box: GtkBox,
    editor_text_lbl: Label,

    // Files
    files_wheel: CyclicMenuWheel,
    files_header: Label,

    // Preview
    preview_box: GtkBox,
}

struct ShellState {
    cfg: ShellConfig,
    apps: Vec<MenuItem>,
    split_first_app: Option<MenuItem>,
    volume_pct: i32,
    brightness_pct: i32,
    dsi_rotation: i32,
    files_dir: PathBuf,
    files_pick_mode: Option<String>,
    prev_wallpaper_before_picker: String,

    login_user_idx: usize,
    login_buffer: String,
    login_error_text: String,

    wizard_active: bool,
    wizard_step: usize,
    wizard_draft: WizardDraft,
    editor_mode: Option<String>,
    editor_buffer: String,
    editor_is_password: bool,
}

#[derive(Clone)]
struct ShellController {
    ui: Rc<RefCell<ShellUi>>,
    st: Rc<RefCell<ShellState>>,
}

impl ShellController {
    fn accent_rgb(&self) -> (f64, f64, f64) {
        accent_rgb(&self.st.borrow().cfg.accent)
    }

    fn apply_theme(&self) {
        let (rgb, wave_enabled) = {
            let st = self.st.borrow();
            (accent_rgb(&st.cfg.accent), st.cfg.wave_enabled)
        };
        {
            let ui = self.ui.borrow();
            ui.wave_bg.set_accent(rgb);
            ui.wave_bg.area.set_visible(wave_enabled);
            for w in &ui.all_wheels {
                w.set_accent(rgb);
            }
        }
        self.render_login();
    }

    fn apply_wallpaper(&self, path_str: &str) {
        let ui = self.ui.borrow();
        if !path_str.is_empty() && Path::new(path_str).is_file() {
            ui.wallpaper_picture.set_filename(Some(path_str));
            ui.wallpaper_picture.set_visible(true);
        } else {
            ui.wallpaper_picture.set_visible(false);
        }
    }

    fn login_accounts(&self) -> Vec<LoginAccount> {
        let st = self.st.borrow();
        let u = &st.cfg.user;
        vec![
            LoginAccount {
                name: if u.name.is_empty() {
                    "user".into()
                } else {
                    u.name.clone()
                },
                avatar_type: if u.avatar_type.is_empty() {
                    "icon".into()
                } else {
                    u.avatar_type.clone()
                },
                avatar_value: if u.avatar_value.is_empty() {
                    "●".into()
                } else {
                    u.avatar_value.clone()
                },
                password_hash: u.password_hash.clone(),
            },
            LoginAccount {
                name: "root".into(),
                avatar_type: "icon".into(),
                avatar_value: "@".into(),
                password_hash: st.cfg.root.password_hash.clone(),
            },
        ]
    }

    // ---------------- First-Boot Setup Wizard ----------------

    fn start_setup_wizard(&self) {
        {
            let mut st = self.st.borrow_mut();
            st.wizard_active = true;
            st.wizard_step = 0;
            st.wizard_draft = WizardDraft {
                user_name: if st.cfg.user.name.is_empty() {
                    "user".into()
                } else {
                    st.cfg.user.name.clone()
                },
                avatar_type: st.cfg.user.avatar_type.clone(),
                avatar_value: st.cfg.user.avatar_value.clone(),
                user_pass: String::new(),
                root_pass: String::new(),
                wallpaper: st.cfg.wallpaper.clone(),
            };
        }
        self.show_wizard_step(0);
    }

    fn show_wizard_step(&self, step: usize) {
        let draft = {
            let mut st = self.st.borrow_mut();
            st.wizard_step = step;
            st.wizard_draft.clone()
        };
        match step {
            0 => self.open_editor(
                "wizard_user_name",
                "FIRST-TIME SETUP  •  STEP 1 / 5",
                "Choose your username",
                "Type your name and press Enter",
                &draft.user_name,
                false,
                ("icon", &draft.avatar_value),
            ),
            1 => self.open_avatar_picker(true),
            2 => self.open_editor(
                "wizard_user_pass",
                "FIRST-TIME SETUP  •  STEP 3 / 5",
                &format!("Set password for {}", draft.user_name),
                "Enter PIN/password (or leave empty for quick login)",
                &draft.user_pass,
                true,
                (&draft.avatar_type, &draft.avatar_value),
            ),
            3 => self.open_editor(
                "wizard_root_pass",
                "FIRST-TIME SETUP  •  STEP 4 / 5",
                "Set password for root",
                "Root name and @ icon are fixed; set its password",
                &draft.root_pass,
                true,
                ("icon", "@"),
            ),
            _ => self.open_wallpaper_picker(true),
        }
    }

    fn finish_setup_wizard(&self) {
        let wallpaper = {
            let mut st = self.st.borrow_mut();
            let draft = st.wizard_draft.clone();
            let trimmed = draft.user_name.trim();
            st.cfg.user.name = if trimmed.is_empty() {
                "user".into()
            } else {
                trimmed.to_string()
            };
            st.cfg.user.avatar_type = draft.avatar_type;
            st.cfg.user.avatar_value = draft.avatar_value;
            st.cfg.user.password_hash = hash_password(&draft.user_pass);
            st.cfg.root.password_hash = hash_password(&draft.root_pass);
            st.cfg.wallpaper = draft.wallpaper.clone();
            st.cfg.setup_completed = true;
            save_config(&st.cfg);
            st.wizard_active = false;
            draft.wallpaper
        };
        self.apply_wallpaper(&wallpaper);
        self.render_login();
        let ui = self.ui.borrow();
        ui.stack.set_transition_type(StackTransitionType::SlideLeft);
        ui.stack.set_visible_child_name("menu");
    }

    // ---------------- Login ----------------

    fn render_login(&self) {
        let accounts = self.login_accounts();
        let rgb = self.accent_rgb();
        let (active_idx, typed_buf, err_text) = {
            let mut st = self.st.borrow_mut();
            if !accounts.is_empty() {
                st.login_user_idx %= accounts.len();
            }
            (
                st.login_user_idx,
                st.login_buffer.clone(),
                st.login_error_text.clone(),
            )
        };

        let rows_box = self.ui.borrow().login_rows_box.clone();
        while let Some(child) = rows_box.first_child() {
            rows_box.remove(&child);
        }
        let mut new_rows = Vec::new();

        for (idx, acc) in accounts.iter().enumerate() {
            let is_active = idx == active_idx;
            let row = GtkBox::new(Orientation::Horizontal, 18);
            row.set_valign(Align::Center);
            row.add_css_class("login-row");
            if is_active {
                row.add_css_class("active");
            }

            let avatar = AvatarWidget::new(&acc.avatar_type, &acc.avatar_value, 74, rgb, is_active);
            row.append(&avatar.area);

            let name_lbl = Label::new(Some(&format!("{}:", acc.name)));
            name_lbl.add_css_class("login-username");
            row.append(&name_lbl);

            let slots_box = GtkBox::new(Orientation::Horizontal, 10);
            slots_box.set_valign(Align::Center);
            let typed = if is_active { &typed_buf } else { "" };
            let typed_chars = typed.chars().count();
            let slot_count = typed_chars.max(4);
            for i in 0..slot_count {
                let filled = i < typed_chars;
                let slot = Label::new(Some(if filled { "•" } else { " " }));
                slot.add_css_class("login-slot");
                if filled {
                    slot.add_css_class("filled");
                }
                slots_box.append(&slot);
            }
            row.append(&slots_box);

            let click = GestureClick::new();
            let ctrl = self.clone();
            click.connect_pressed(move |_g, _n, _x, _y| {
                let changed = {
                    let mut st = ctrl.st.borrow_mut();
                    if idx != st.login_user_idx {
                        st.login_user_idx = idx;
                        st.login_buffer.clear();
                        st.login_error_text.clear();
                        true
                    } else {
                        false
                    }
                };
                if changed {
                    ctrl.render_login();
                }
            });
            row.add_controller(click);

            rows_box.append(&row);
            new_rows.push(row);
        }

        let mut ui = self.ui.borrow_mut();
        ui.login_row_widgets = new_rows;
        ui.login_error_label.set_text(&err_text);
    }

    fn shake_active_login_row(&self) {
        let row = {
            let st = self.st.borrow();
            let ui = self.ui.borrow();
            ui.login_row_widgets.get(st.login_user_idx).cloned()
        };
        let Some(row) = row else {
            return;
        };
        const STEPS: &[&str] = &["shake-left", "shake-right", "shake-left", "shake-right", ""];

        fn apply_step(row: GtkBox, i: usize) {
            row.remove_css_class("shake-left");
            row.remove_css_class("shake-right");
            if !STEPS[i].is_empty() {
                row.add_css_class(STEPS[i]);
            }
            if i + 1 < STEPS.len() {
                let row_next = row.clone();
                glib::timeout_add_local(Duration::from_millis(55), move || {
                    apply_step(row_next.clone(), i + 1);
                    ControlFlow::Break
                });
            }
        }
        apply_step(row, 0);
    }

    fn submit_login(&self) {
        let accounts = self.login_accounts();
        let (idx, buf) = {
            let st = self.st.borrow();
            (st.login_user_idx, st.login_buffer.clone())
        };
        let Some(acc) = accounts.get(idx) else {
            return;
        };
        if verify_password(&buf, &acc.password_hash) {
            {
                let mut st = self.st.borrow_mut();
                st.login_buffer.clear();
                st.login_error_text.clear();
            }
            let ui = self.ui.borrow();
            ui.stack.set_transition_type(StackTransitionType::SlideLeft);
            ui.stack.set_visible_child_name("menu");
        } else {
            {
                let mut st = self.st.borrow_mut();
                st.login_error_text = format!("Invalid password for {}", acc.name);
                st.login_buffer.clear();
            }
            self.render_login();
            self.shake_active_login_row();
        }
    }

    // ---------------- Menu & Launching ----------------

    fn update_split_banner(&self) {
        let first = self.st.borrow().split_first_app.clone();
        let ui = self.ui.borrow();
        if let Some(ref app) = first {
            ui.menu_wheel.set_split_first_id(Some(app.id.clone()));
            ui.split_banner.set_text(&format!(
                "SPLIT I: {}  →  select Program II (Esc to cancel)",
                app.name
            ));
            ui.split_banner.set_visible(true);
        } else {
            ui.menu_wheel.set_split_first_id(None);
            ui.split_banner.set_visible(false);
        }
    }

    fn activate_selected(&self, split_trigger: bool) {
        let item = self.ui.borrow().menu_wheel.current_item();
        let Some(item) = item else {
            return;
        };

        if item.exec == "__settings__" {
            self.st.borrow_mut().split_first_app = None;
            self.update_split_banner();
            self.open_settings(false);
            return;
        }
        if item.exec == "__files__" {
            let dir = {
                let mut st = self.st.borrow_mut();
                st.split_first_app = None;
                st.files_pick_mode = None;
                st.files_dir.clone()
            };
            self.update_split_banner();
            self.open_files(&dir);
            return;
        }

        let has_first = self.st.borrow().split_first_app.is_some();
        if split_trigger && !has_first {
            self.st.borrow_mut().split_first_app = Some(item);
            self.ui.borrow().menu_wheel.trigger_launch_flash();
            self.update_split_banner();
            return;
        }

        if has_first {
            let first = self.st.borrow_mut().split_first_app.take();
            self.update_split_banner();
            self.ui.borrow().menu_wheel.trigger_launch_flash();
            if let Some(first) = first {
                let ctrl = self.clone();
                glib::timeout_add_local(Duration::from_millis(110), move || {
                    ctrl.launch_split(&first, &item);
                    ControlFlow::Break
                });
            }
            return;
        }

        self.ui.borrow().menu_wheel.trigger_launch_flash();
        let ctrl = self.clone();
        glib::timeout_add_local(Duration::from_millis(110), move || {
            ctrl.launch_single(&item);
            ControlFlow::Break
        });
    }

    fn launch_single(&self, item: &MenuItem) {
        if has_sway() {
            if let Some(wm) = wm_helper() {
                let _ = Command::new(wm).args(["launch", &item.exec]).spawn();
                return;
            }
        }
        self.show_preview_single(item);
    }

    fn launch_split(&self, first: &MenuItem, second: &MenuItem) {
        if has_sway() {
            if let Some(wm) = wm_helper() {
                let _ = Command::new(wm)
                    .args(["launch-split", &first.exec, &second.exec])
                    .spawn();
                return;
            }
        }
        self.show_preview_split(first, second);
    }

    // ---------------- Settings ----------------

    fn settings_items(&self) -> Vec<MenuItem> {
        let st = self.st.borrow();
        let uname = if st.cfg.user.name.is_empty() {
            "user"
        } else {
            &st.cfg.user.name
        };
        let hw_badge = get_rk3576_telemetry();
        vec![
            MenuItem {
                id: "set:profile".into(),
                name: format!("Profile ({uname} / root)"),
                action: "profile".into(),
                badge: hw_badge,
                ..Default::default()
            },
            MenuItem::simple("set:appearance", "Appearance & Wallpaper", "appearance"),
            MenuItem {
                id: "set:brightness".into(),
                name: format!("Brightness: {}%", st.brightness_pct),
                action: "brightness".into(),
                badge: "← / →".into(),
                ..Default::default()
            },
            MenuItem {
                id: "set:volume".into(),
                name: format!("Volume: {}%", st.volume_pct),
                action: "volume".into(),
                badge: "← / →".into(),
                ..Default::default()
            },
            MenuItem {
                id: "set:rotation".into(),
                name: format!("Display Rotation: {}°", st.dsi_rotation),
                action: "rotation".into(),
                badge: "ST7703".into(),
                ..Default::default()
            },
            MenuItem::simple("set:refresh", "Refresh Apps", "refresh"),
            MenuItem::simple("set:wizard", "Run Setup Wizard", "wizard"),
            MenuItem::simple("set:lock", "Lock Screen", "lock"),
            MenuItem::simple("set:reboot", "Reboot", "reboot"),
            MenuItem::simple("set:poweroff", "Power Off", "poweroff"),
            MenuItem::simple("set:back", "Back", "back"),
        ]
    }

    fn open_settings(&self, slide_right: bool) {
        {
            let mut st = self.st.borrow_mut();
            st.volume_pct = get_volume_percent();
            st.brightness_pct = get_brightness_percent();
            st.dsi_rotation = get_dsi_rotation();
        }
        let items = self.settings_items();
        let ui = self.ui.borrow();
        ui.settings_wheel
            .set_items(items, if slide_right { None } else { Some(0) });
        ui.stack.set_transition_type(if slide_right {
            StackTransitionType::SlideRight
        } else {
            StackTransitionType::SlideLeft
        });
        ui.stack.set_visible_child_name("settings");
    }

    fn on_settings_activate(&self, item: &MenuItem) {
        match item.action.as_str() {
            "profile" => self.open_profile(false),
            "appearance" => self.open_appearance(false),
            "brightness" => {
                {
                    let mut st = self.st.borrow_mut();
                    let step = if st.brightness_pct < 100 { 10 } else { -90 };
                    st.brightness_pct = set_brightness_delta(step, st.brightness_pct);
                }
                let items = self.settings_items();
                self.ui.borrow().settings_wheel.set_items(items, None);
            }
            "volume" => {
                {
                    let mut st = self.st.borrow_mut();
                    let step = if st.volume_pct < 100 { 5 } else { -100 };
                    st.volume_pct = set_volume_delta(step);
                }
                let items = self.settings_items();
                self.ui.borrow().settings_wheel.set_items(items, None);
            }
            "rotation" => {
                {
                    let mut st = self.st.borrow_mut();
                    let order = [0, 90, 180, 270];
                    let nxt = order
                        .iter()
                        .position(|&d| d == st.dsi_rotation)
                        .map(|i| order[(i + 1) % order.len()])
                        .unwrap_or(90);
                    st.dsi_rotation = set_dsi_rotation(nxt);
                }
                let items = self.settings_items();
                self.ui.borrow().settings_wheel.set_items(items, None);
            }
            "refresh" => {
                let apps = discover_apps();
                self.st.borrow_mut().apps = apps.clone();
                self.ui.borrow().menu_wheel.set_items(apps, None);
                self.go_menu(true);
            }
            "wizard" => self.start_setup_wizard(),
            "lock" => self.go_login(),
            "reboot" => {
                if has_sway() {
                    let _ = Command::new("sh")
                        .args(["-c", "sudo -n systemctl reboot || systemctl reboot"])
                        .spawn();
                } else {
                    self.go_menu(true);
                }
            }
            "poweroff" => {
                if has_sway() {
                    let _ = Command::new("sh")
                        .args(["-c", "sudo -n systemctl poweroff || systemctl poweroff"])
                        .spawn();
                } else {
                    self.go_menu(true);
                }
            }
            "back" => self.go_menu(true),
            _ => {}
        }
    }

    // ---------------- Profile ----------------

    fn profile_items(&self) -> Vec<MenuItem> {
        let st = self.st.borrow();
        let u = &st.cfg.user;
        let avatar_lbl = if u.avatar_type == "image" {
            Path::new(&u.avatar_value)
                .file_stem()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_else(|| "image".into())
        } else if u.avatar_value.is_empty() {
            "●".into()
        } else {
            u.avatar_value.clone()
        };
        let uname = if u.name.is_empty() { "user" } else { &u.name };

        vec![
            MenuItem::simple("prof:name", &format!("User Name: {uname}"), "user_name"),
            MenuItem::simple(
                "prof:avatar",
                &format!("User Avatar: {avatar_lbl}"),
                "user_avatar",
            ),
            MenuItem::simple("prof:upass", "Change User Password", "user_pass"),
            MenuItem {
                id: "prof:rpass".into(),
                name: "Change Root Password".into(),
                action: "root_pass".into(),
                badge: "@ ROOT".into(),
                ..Default::default()
            },
            MenuItem::simple("prof:back", "Back", "back"),
        ]
    }

    fn open_profile(&self, slide_right: bool) {
        let items = self.profile_items();
        let ui = self.ui.borrow();
        ui.profile_wheel
            .set_items(items, if slide_right { None } else { Some(0) });
        ui.stack.set_transition_type(if slide_right {
            StackTransitionType::SlideRight
        } else {
            StackTransitionType::SlideLeft
        });
        ui.stack.set_visible_child_name("profile");
    }

    fn on_profile_activate(&self, item: &MenuItem) {
        let u = self.st.borrow().cfg.user.clone();
        let uname = if u.name.is_empty() { "user" } else { &u.name };
        match item.action.as_str() {
            "user_name" => self.open_editor(
                "user_name",
                "PROFILE  •  USERNAME",
                "Change username",
                "Type new name and press Enter (Esc to cancel)",
                uname,
                false,
                (&u.avatar_type, &u.avatar_value),
            ),
            "user_avatar" => self.open_avatar_picker(false),
            "user_pass" => self.open_editor(
                "user_pass",
                "PROFILE  •  USER PASSWORD",
                &format!("New password for {uname}"),
                "Leave empty to disable password, press Enter to save",
                "",
                true,
                (&u.avatar_type, &u.avatar_value),
            ),
            "root_pass" => self.open_editor(
                "root_pass",
                "PROFILE  •  ROOT PASSWORD",
                "New password for root",
                "Root account (@) password — press Enter to save",
                "",
                true,
                ("icon", "@"),
            ),
            "back" => self.open_settings(true),
            _ => {}
        }
    }

    // ---------------- Appearance ----------------

    fn appearance_items(&self) -> Vec<MenuItem> {
        let st = self.st.borrow();
        let acc_name = accent_name(&st.cfg.accent);
        let wave_lbl = if st.cfg.wave_enabled { "ON" } else { "OFF" };
        let login_lbl = if st.cfg.require_login { "ON" } else { "OFF" };
        vec![
            MenuItem::simple("app:wallpaper", "Wallpaper", "wallpaper"),
            MenuItem {
                id: "app:accent".into(),
                name: format!("Accent Color: {acc_name}"),
                action: "accent".into(),
                badge: "← / →".into(),
                ..Default::default()
            },
            MenuItem::simple(
                "app:wave",
                &format!("Background Wave: {wave_lbl}"),
                "wave",
            ),
            MenuItem::simple(
                "app:login",
                &format!("Login Screen: {login_lbl}"),
                "login",
            ),
            MenuItem::simple("app:back", "Back", "back"),
        ]
    }

    fn open_appearance(&self, slide_right: bool) {
        let items = self.appearance_items();
        let ui = self.ui.borrow();
        ui.appearance_wheel
            .set_items(items, if slide_right { None } else { Some(0) });
        ui.stack.set_transition_type(if slide_right {
            StackTransitionType::SlideRight
        } else {
            StackTransitionType::SlideLeft
        });
        ui.stack.set_visible_child_name("appearance");
    }

    fn cycle_accent(&self, step: isize) {
        {
            let mut st = self.st.borrow_mut();
            st.cfg.accent = next_accent(&st.cfg.accent, step);
            save_config(&st.cfg);
        }
        self.apply_theme();
        let items = self.appearance_items();
        self.ui.borrow().appearance_wheel.set_items(items, None);
    }

    fn on_appearance_activate(&self, item: &MenuItem) {
        match item.action.as_str() {
            "wallpaper" => self.open_wallpaper_picker(false),
            "accent" => self.cycle_accent(1),
            "wave" => {
                {
                    let mut st = self.st.borrow_mut();
                    st.cfg.wave_enabled = !st.cfg.wave_enabled;
                    save_config(&st.cfg);
                }
                self.apply_theme();
                let items = self.appearance_items();
                self.ui.borrow().appearance_wheel.set_items(items, None);
            }
            "login" => {
                {
                    let mut st = self.st.borrow_mut();
                    st.cfg.require_login = !st.cfg.require_login;
                    save_config(&st.cfg);
                }
                let items = self.appearance_items();
                self.ui.borrow().appearance_wheel.set_items(items, None);
            }
            "back" => self.open_settings(true),
            _ => {}
        }
    }

    // ---------------- Avatar Picker ----------------

    fn open_avatar_picker(&self, from_wizard: bool) {
        let mut items = Vec::new();
        for &(label, sym) in AVATAR_PRESETS {
            items.push(MenuItem {
                id: format!("av:{sym}"),
                name: format!("{sym}  {label}"),
                avatar_type: "icon".into(),
                avatar_value: sym.into(),
                ..Default::default()
            });
        }
        for p in discover_images(25) {
            let stem = p
                .file_stem()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_else(|| "image".into());
            items.push(MenuItem {
                id: format!("avimg:{}", p.display()),
                name: stem,
                avatar_type: "image".into(),
                avatar_value: p.to_string_lossy().into_owned(),
                badge: "IMG".into(),
                ..Default::default()
            });
        }
        items.push(MenuItem::simple(
            "av:browse",
            "Browse Image in Files...",
            "browse",
        ));
        if !from_wizard {
            items.push(MenuItem::simple("av:back", "Back", "back"));
        }

        let first = items.first().cloned();
        {
            let ui = self.ui.borrow();
            ui.avatar_header.set_text(if from_wizard {
                "FIRST-TIME SETUP  •  STEP 2 / 5  •  USER AVATAR"
            } else {
                "PROFILE  •  USER AVATAR"
            });
            ui.avatar_wheel.set_items(items, Some(0));
            ui.stack.set_transition_type(StackTransitionType::SlideLeft);
            ui.stack.set_visible_child_name("avatar");
        }
        if let Some(item) = first {
            self.on_avatar_focus(&item);
        }
    }

    fn on_avatar_focus(&self, item: &MenuItem) {
        if !item.avatar_type.is_empty() {
            let rgb = self.accent_rgb();
            self.ui
                .borrow()
                .avatar_preview_widget
                .update(&item.avatar_type, &item.avatar_value, rgb, true);
        }
    }

    fn on_avatar_activate(&self, item: &MenuItem) {
        if item.action == "browse" {
            self.st.borrow_mut().files_pick_mode = Some("avatar".into());
            self.open_files(&home_dir());
            return;
        }
        if item.action == "back" {
            self.open_profile(true);
            return;
        }
        let wizard = self.st.borrow().wizard_active;
        if wizard {
            {
                let mut st = self.st.borrow_mut();
                st.wizard_draft.avatar_type = item.avatar_type.clone();
                st.wizard_draft.avatar_value = item.avatar_value.clone();
            }
            self.show_wizard_step(2);
        } else {
            {
                let mut st = self.st.borrow_mut();
                st.cfg.user.avatar_type = item.avatar_type.clone();
                st.cfg.user.avatar_value = item.avatar_value.clone();
                save_config(&st.cfg);
            }
            self.render_login();
            self.open_profile(true);
        }
    }

    // ---------------- Wallpaper Picker ----------------

    fn open_wallpaper_picker(&self, from_wizard: bool) {
        {
            let mut st = self.st.borrow_mut();
            st.prev_wallpaper_before_picker = st.cfg.wallpaper.clone();
        }
        let mut items = vec![MenuItem {
            id: "wp:default".into(),
            name: "Default Cyberdeck Wave".into(),
            path: String::new(),
            kind: "wp".into(),
            ..Default::default()
        }];
        for p in discover_images(50) {
            let stem = p
                .file_stem()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_else(|| "image".into());
            let ext = p
                .extension()
                .map(|e| e.to_string_lossy().to_uppercase())
                .unwrap_or_default();
            items.push(MenuItem {
                id: format!("wp:{}", p.display()),
                name: stem,
                path: p.to_string_lossy().into_owned(),
                badge: ext,
                kind: "wp".into(),
                ..Default::default()
            });
        }
        items.push(MenuItem::simple("wp:browse", "Browse in Files...", "browse"));
        if !from_wizard {
            items.push(MenuItem::simple("wp:back", "Back", "back"));
        }

        let ui = self.ui.borrow();
        ui.wallpaper_header.set_text(if from_wizard {
            "FIRST-TIME SETUP  •  STEP 5 / 5  •  WALLPAPER"
        } else {
            "APPEARANCE  •  WALLPAPER"
        });
        ui.wallpaper_wheel.set_items(items, Some(0));
        ui.stack.set_transition_type(StackTransitionType::SlideLeft);
        ui.stack.set_visible_child_name("wallpaper");
    }

    fn on_wallpaper_focus(&self, item: &MenuItem) {
        if item.kind == "wp" {
            self.apply_wallpaper(&item.path);
        }
    }

    fn on_wallpaper_activate(&self, item: &MenuItem) {
        if item.action == "browse" {
            let prev = self.st.borrow().prev_wallpaper_before_picker.clone();
            self.apply_wallpaper(&prev);
            self.st.borrow_mut().files_pick_mode = Some("wallpaper".into());
            self.open_files(&home_dir());
            return;
        }
        if item.action == "back" {
            let prev = self.st.borrow().prev_wallpaper_before_picker.clone();
            self.apply_wallpaper(&prev);
            self.open_appearance(true);
            return;
        }
        let chosen = item.path.clone();
        let wizard = self.st.borrow().wizard_active;
        if wizard {
            self.st.borrow_mut().wizard_draft.wallpaper = chosen;
            self.finish_setup_wizard();
        } else {
            {
                let mut st = self.st.borrow_mut();
                st.cfg.wallpaper = chosen.clone();
                save_config(&st.cfg);
            }
            self.apply_wallpaper(&chosen);
            self.open_appearance(true);
        }
    }

    // ---------------- Inline Field Editor ----------------

    #[allow(clippy::too_many_arguments)]
    fn open_editor(
        &self,
        mode: &str,
        step_label: &str,
        title: &str,
        subtitle: &str,
        initial_text: &str,
        is_password: bool,
        avatar: (&str, &str),
    ) {
        {
            let mut st = self.st.borrow_mut();
            st.editor_mode = Some(mode.to_string());
            st.editor_buffer = initial_text.to_string();
            st.editor_is_password = is_password;
        }
        let rgb = self.accent_rgb();
        {
            let ui = self.ui.borrow();
            ui.editor_step_lbl.set_text(step_label);
            ui.editor_title_lbl.set_text(title);
            ui.editor_sub_lbl.set_text(subtitle);
            ui.editor_avatar.update(avatar.0, avatar.1, rgb, true);
        }
        self.render_editor_input();
        let ui = self.ui.borrow();
        ui.stack.set_transition_type(StackTransitionType::SlideLeft);
        ui.stack.set_visible_child_name("editor");
    }

    fn render_editor_input(&self) {
        let (is_pw, buf) = {
            let st = self.st.borrow();
            (st.editor_is_password, st.editor_buffer.clone())
        };
        let ui = self.ui.borrow();
        if is_pw {
            ui.editor_text_lbl.set_visible(false);
            ui.editor_slots_box.set_visible(true);
            while let Some(c) = ui.editor_slots_box.first_child() {
                ui.editor_slots_box.remove(&c);
            }
            let len = buf.chars().count();
            let slot_count = len.max(4);
            for i in 0..slot_count {
                let filled = i < len;
                let lbl = Label::new(Some(if filled { "•" } else { " " }));
                lbl.add_css_class("login-slot");
                if filled {
                    lbl.add_css_class("filled");
                }
                ui.editor_slots_box.append(&lbl);
            }
        } else {
            ui.editor_slots_box.set_visible(false);
            ui.editor_text_lbl.set_visible(true);
            ui.editor_text_lbl.set_text(&format!("{buf}▏"));
        }
    }

    fn submit_editor(&self) {
        let (mode, val) = {
            let st = self.st.borrow();
            (st.editor_mode.clone(), st.editor_buffer.clone())
        };
        match mode.as_deref() {
            Some("wizard_user_name") => {
                let t = val.trim();
                self.st.borrow_mut().wizard_draft.user_name = if t.is_empty() {
                    "user".into()
                } else {
                    t.to_string()
                };
                self.show_wizard_step(1);
            }
            Some("wizard_user_pass") => {
                self.st.borrow_mut().wizard_draft.user_pass = val;
                self.show_wizard_step(3);
            }
            Some("wizard_root_pass") => {
                self.st.borrow_mut().wizard_draft.root_pass = val;
                self.show_wizard_step(4);
            }
            Some("user_name") => {
                {
                    let mut st = self.st.borrow_mut();
                    let t = val.trim();
                    st.cfg.user.name = if t.is_empty() {
                        "user".into()
                    } else {
                        t.to_string()
                    };
                    save_config(&st.cfg);
                }
                self.render_login();
                self.open_profile(true);
            }
            Some("user_pass") => {
                {
                    let mut st = self.st.borrow_mut();
                    st.cfg.user.password_hash = hash_password(&val);
                    save_config(&st.cfg);
                }
                self.open_profile(true);
            }
            Some("root_pass") => {
                {
                    let mut st = self.st.borrow_mut();
                    st.cfg.root.password_hash = hash_password(&val);
                    save_config(&st.cfg);
                }
                self.open_profile(true);
            }
            _ => {}
        }
    }

    // ---------------- Files ----------------

    fn open_files(&self, directory: &Path) {
        let target = if directory.is_dir() {
            directory.to_path_buf()
        } else {
            home_dir()
        };
        let resolved = fs::canonicalize(&target).unwrap_or(target);
        let pick_mode = {
            let mut st = self.st.borrow_mut();
            st.files_dir = resolved.clone();
            st.files_pick_mode.clone()
        };

        let prefix = match pick_mode.as_deref() {
            Some("avatar") => "PICK AVATAR",
            Some("wallpaper") => "PICK WALLPAPER",
            _ => "FILES",
        };

        let mut items = Vec::new();
        if let Some(parent) = resolved.parent() {
            if parent != resolved {
                items.push(MenuItem {
                    id: "file:..".into(),
                    name: "..".into(),
                    path: parent.to_string_lossy().into_owned(),
                    kind: "dir".into(),
                    badge: "UP".into(),
                    ..Default::default()
                });
            }
        }

        if let Ok(rd) = fs::read_dir(&resolved) {
            let mut entries: Vec<PathBuf> = rd.filter_map(|e| e.ok().map(|x| x.path())).collect();
            entries.sort_by(|a, b| {
                let da = a.is_dir();
                let db = b.is_dir();
                db.cmp(&da).then_with(|| {
                    a.file_name()
                        .unwrap_or_default()
                        .to_string_lossy()
                        .to_lowercase()
                        .cmp(
                            &b.file_name()
                                .unwrap_or_default()
                                .to_string_lossy()
                                .to_lowercase(),
                        )
                })
            });

            for entry in entries {
                let Some(fname) = entry.file_name().map(|n| n.to_string_lossy().into_owned()) else {
                    continue;
                };
                if fname.starts_with('.') {
                    continue;
                }
                if entry.is_dir() {
                    items.push(MenuItem {
                        id: format!("file:{}", entry.display()),
                        name: format!("{fname}/"),
                        path: entry.to_string_lossy().into_owned(),
                        kind: "dir".into(),
                        badge: "DIR".into(),
                        ..Default::default()
                    });
                } else {
                    let is_img = is_image_path(&entry);
                    if pick_mode.is_some() && !is_img {
                        continue;
                    }
                    let ext = entry
                        .extension()
                        .map(|e| e.to_string_lossy().to_ascii_lowercase())
                        .unwrap_or_default();
                    let badge = if ext == "exe" {
                        "EXE".to_string()
                    } else if is_img {
                        "IMG".to_string()
                    } else {
                        ext.to_uppercase().chars().take(4).collect()
                    };
                    items.push(MenuItem {
                        id: format!("file:{}", entry.display()),
                        name: fname,
                        path: entry.to_string_lossy().into_owned(),
                        kind: "file".into(),
                        badge,
                        ..Default::default()
                    });
                }
            }
        }

        if items.is_empty() {
            items.push(MenuItem {
                id: "file:empty".into(),
                name: "(empty folder)".into(),
                kind: "none".into(),
                ..Default::default()
            });
        }

        let ui = self.ui.borrow();
        ui.files_header
            .set_text(&format!("{prefix}  •  {}", resolved.display()));
        ui.files_wheel.set_items(items, Some(0));
        ui.stack.set_transition_type(StackTransitionType::SlideLeft);
        ui.stack.set_visible_child_name("files");
    }

    fn on_files_activate(&self, item: &MenuItem) {
        if item.kind == "dir" && !item.path.is_empty() {
            self.open_files(Path::new(&item.path));
            return;
        }
        if item.kind != "file" || item.path.is_empty() {
            return;
        }
        let p = PathBuf::from(&item.path);
        let is_img = is_image_path(&p);
        let pick_mode = self.st.borrow().files_pick_mode.clone();

        if pick_mode.as_deref() == Some("avatar") && is_img {
            self.st.borrow_mut().files_pick_mode = None;
            let wizard = self.st.borrow().wizard_active;
            if wizard {
                {
                    let mut st = self.st.borrow_mut();
                    st.wizard_draft.avatar_type = "image".into();
                    st.wizard_draft.avatar_value = item.path.clone();
                }
                self.show_wizard_step(2);
            } else {
                {
                    let mut st = self.st.borrow_mut();
                    st.cfg.user.avatar_type = "image".into();
                    st.cfg.user.avatar_value = item.path.clone();
                    save_config(&st.cfg);
                }
                self.render_login();
                self.open_profile(true);
            }
            return;
        }

        if pick_mode.as_deref() == Some("wallpaper") && is_img {
            self.st.borrow_mut().files_pick_mode = None;
            let wizard = self.st.borrow().wizard_active;
            if wizard {
                self.st.borrow_mut().wizard_draft.wallpaper = item.path.clone();
                self.finish_setup_wizard();
            } else {
                {
                    let mut st = self.st.borrow_mut();
                    st.cfg.wallpaper = item.path.clone();
                    save_config(&st.cfg);
                }
                self.apply_wallpaper(&item.path);
                self.open_appearance(true);
            }
            return;
        }

        if is_img {
            {
                let mut st = self.st.borrow_mut();
                st.cfg.wallpaper = item.path.clone();
                save_config(&st.cfg);
            }
            self.apply_wallpaper(&item.path);
            self.ui.borrow().files_wheel.trigger_launch_flash();
        } else if p
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.eq_ignore_ascii_case("exe"))
            .unwrap_or(false)
        {
            let stem = p
                .file_stem()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_default();
            let quoted = shell_quote(&p.to_string_lossy());
            self.launch_single(&MenuItem {
                name: stem,
                exec: format!("/usr/local/bin/cyberdeck-exe-runner {quoted}"),
                ..Default::default()
            });
        } else if fs::metadata(&p)
            .map(|m| m.permissions().mode() & 0o111 != 0)
            .unwrap_or(false)
        {
            let stem = p
                .file_stem()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_default();
            let quoted = shell_quote(&p.to_string_lossy());
            self.launch_single(&MenuItem {
                name: stem,
                exec: quoted,
                ..Default::default()
            });
        } else {
            let quoted = shell_quote(&p.to_string_lossy());
            self.launch_single(&MenuItem {
                name: item.name.clone(),
                exec: format!("xdg-open {quoted}"),
                ..Default::default()
            });
        }
    }

    fn exit_files(&self) {
        let (mode, wizard) = {
            let mut st = self.st.borrow_mut();
            (st.files_pick_mode.take(), st.wizard_active)
        };
        match mode.as_deref() {
            Some("avatar") => self.open_avatar_picker(wizard),
            Some("wallpaper") => self.open_wallpaper_picker(wizard),
            _ => self.go_menu(true),
        }
    }

    // ---------------- Navigation & Preview ----------------

    fn go_login(&self) {
        {
            let mut st = self.st.borrow_mut();
            st.login_buffer.clear();
            st.login_error_text.clear();
        }
        self.render_login();
        let ui = self.ui.borrow();
        ui.stack.set_transition_type(StackTransitionType::SlideRight);
        ui.stack.set_visible_child_name("login");
    }

    fn go_menu(&self, slide_right: bool) {
        let ui = self.ui.borrow();
        ui.stack.set_transition_type(if slide_right {
            StackTransitionType::SlideRight
        } else {
            StackTransitionType::Crossfade
        });
        ui.stack.set_visible_child_name("menu");
    }

    fn make_preview_pane(&self, title: &str, subtitle: &str) -> GtkBox {
        let pane = GtkBox::new(Orientation::Vertical, 10);
        pane.set_hexpand(true);
        pane.set_vexpand(true);
        pane.set_valign(Align::Fill);
        pane.set_halign(Align::Fill);
        pane.add_css_class("preview-app-pane");

        let inner = GtkBox::new(Orientation::Vertical, 8);
        inner.set_valign(Align::Center);
        inner.set_halign(Align::Center);
        inner.set_vexpand(true);

        let lbl = Label::new(Some(title));
        lbl.add_css_class("preview-app-title");
        let sub = Label::new(Some(subtitle));
        sub.add_css_class("preview-app-sub");
        let hint = Label::new(Some("Press F12 or Esc to simulate physical Close button"));
        hint.add_css_class("preview-app-sub");

        inner.append(&lbl);
        inner.append(&sub);
        inner.append(&hint);
        pane.append(&inner);
        pane
    }

    fn show_preview_single(&self, item: &MenuItem) {
        let pbox = self.ui.borrow().preview_box.clone();
        while let Some(c) = pbox.first_child() {
            pbox.remove(&c);
        }
        pbox.append(&self.make_preview_pane(
            &item.name,
            &format!("Fullscreen (0% chrome) • cmd: {}", item.exec),
        ));
        let ui = self.ui.borrow();
        ui.stack.set_transition_type(StackTransitionType::Crossfade);
        ui.stack.set_visible_child_name("preview");
    }

    fn show_preview_split(&self, first: &MenuItem, second: &MenuItem) {
        let pbox = self.ui.borrow().preview_box.clone();
        while let Some(c) = pbox.first_child() {
            pbox.remove(&c);
        }
        pbox.append(&self.make_preview_pane(&format!("Program I: {}", first.name), &first.exec));
        let div = GtkBox::new(Orientation::Vertical, 0);
        div.add_css_class("preview-split-divider");
        pbox.append(&div);
        pbox.append(&self.make_preview_pane(&format!("Program II: {}", second.name), &second.exec));
        let ui = self.ui.borrow();
        ui.stack.set_transition_type(StackTransitionType::Crossfade);
        ui.stack.set_visible_child_name("preview");
    }

    // ---------------- Input Handlers ----------------

    fn wheel_for_view(&self, view: Option<&str>) -> Option<CyclicMenuWheel> {
        let ui = self.ui.borrow();
        match view {
            Some("menu") => Some(ui.menu_wheel.clone()),
            Some("settings") => Some(ui.settings_wheel.clone()),
            Some("profile") => Some(ui.profile_wheel.clone()),
            Some("appearance") => Some(ui.appearance_wheel.clone()),
            Some("wallpaper") => Some(ui.wallpaper_wheel.clone()),
            Some("avatar") => Some(ui.avatar_wheel.clone()),
            Some("files") => Some(ui.files_wheel.clone()),
            _ => None,
        }
    }

    fn handle_scroll(&self, dy: f64) -> bool {
        let view = self
            .ui
            .borrow()
            .stack
            .visible_child_name()
            .map(|g| g.to_string());
        let step: isize = if dy > 0.0 { 1 } else { -1 };
        if let Some(wheel) = self.wheel_for_view(view.as_deref()) {
            wheel.move_by(step);
            return true;
        }
        if view.as_deref() == Some("login") {
            let accounts = self.login_accounts();
            if !accounts.is_empty() {
                let mut st = self.st.borrow_mut();
                let len = accounts.len() as isize;
                st.login_user_idx = ((st.login_user_idx as isize + step).rem_euclid(len)) as usize;
                st.login_buffer.clear();
                st.login_error_text.clear();
            }
            self.render_login();
            return true;
        }
        false
    }

    fn handle_key(&self, keyval: Key, state: ModifierType) -> bool {
        let view = self
            .ui
            .borrow()
            .stack
            .visible_child_name()
            .map(|g| g.to_string());

        match view.as_deref() {
            Some("preview") => {
                if matches!(keyval, Key::Escape | Key::F12 | Key::Close) {
                    self.go_menu(false);
                    return true;
                }
                false
            }
            Some("editor") => {
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    self.submit_editor();
                    return true;
                }
                if keyval == Key::BackSpace {
                    self.st.borrow_mut().editor_buffer.pop();
                    self.render_editor_input();
                    return true;
                }
                if keyval == Key::Escape {
                    let (wizard, step, completed) = {
                        let st = self.st.borrow();
                        (st.wizard_active, st.wizard_step, st.cfg.setup_completed)
                    };
                    if wizard {
                        if step > 0 {
                            self.show_wizard_step(step - 1);
                        } else if completed {
                            self.st.borrow_mut().wizard_active = false;
                            self.open_settings(true);
                        }
                    } else {
                        self.open_profile(true);
                    }
                    return true;
                }
                if let Some(ch) = keyval.to_unicode() {
                    if !ch.is_control() {
                        self.st.borrow_mut().editor_buffer.push(ch);
                        self.render_editor_input();
                        return true;
                    }
                }
                false
            }
            Some("settings") => {
                let wheel = self.ui.borrow().settings_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Left | Key::Right) {
                    if let Some(cur) = wheel.current_item() {
                        let delta_dir = if keyval == Key::Right { 1 } else { -1 };
                        match cur.action.as_str() {
                            "brightness" => {
                                {
                                    let mut st = self.st.borrow_mut();
                                    st.brightness_pct =
                                        set_brightness_delta(10 * delta_dir, st.brightness_pct);
                                }
                                wheel.set_items(self.settings_items(), None);
                                return true;
                            }
                            "volume" => {
                                self.st.borrow_mut().volume_pct = set_volume_delta(5 * delta_dir);
                                wheel.set_items(self.settings_items(), None);
                                return true;
                            }
                            "rotation" => {
                                {
                                    let mut st = self.st.borrow_mut();
                                    let order = [0, 90, 180, 270];
                                    let cur_idx = order
                                        .iter()
                                        .position(|&d| d == st.dsi_rotation)
                                        .unwrap_or(1)
                                        as isize;
                                    let nxt = order
                                        [(cur_idx + delta_dir as isize)
                                            .rem_euclid(order.len() as isize)
                                            as usize];
                                    st.dsi_rotation = set_dsi_rotation(nxt);
                                }
                                wheel.set_items(self.settings_items(), None);
                                return true;
                            }
                            _ => {}
                        }
                    }
                    if keyval == Key::Left {
                        self.go_menu(true);
                        return true;
                    }
                }
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    if let Some(cur) = wheel.current_item() {
                        wheel.trigger_launch_flash();
                        self.on_settings_activate(&cur);
                    }
                    return true;
                }
                if keyval == Key::Escape {
                    self.go_menu(true);
                    return true;
                }
                false
            }
            Some("profile") => {
                let wheel = self.ui.borrow().profile_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Return | Key::KP_Enter | Key::Right) {
                    if let Some(cur) = wheel.current_item() {
                        wheel.trigger_launch_flash();
                        self.on_profile_activate(&cur);
                    }
                    return true;
                }
                if matches!(keyval, Key::Escape | Key::Left) {
                    self.open_settings(true);
                    return true;
                }
                false
            }
            Some("appearance") => {
                let wheel = self.ui.borrow().appearance_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Left | Key::Right) {
                    if let Some(cur) = wheel.current_item() {
                        if cur.action == "accent" {
                            self.cycle_accent(if keyval == Key::Right { 1 } else { -1 });
                            return true;
                        }
                    }
                    if keyval == Key::Left {
                        self.open_settings(true);
                        return true;
                    }
                }
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    if let Some(cur) = wheel.current_item() {
                        wheel.trigger_launch_flash();
                        self.on_appearance_activate(&cur);
                    }
                    return true;
                }
                if keyval == Key::Escape {
                    self.open_settings(true);
                    return true;
                }
                false
            }
            Some("avatar") => {
                let wheel = self.ui.borrow().avatar_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    if let Some(cur) = wheel.current_item() {
                        self.on_avatar_activate(&cur);
                    }
                    return true;
                }
                if matches!(keyval, Key::Escape | Key::Left) {
                    if self.st.borrow().wizard_active {
                        self.show_wizard_step(0);
                    } else {
                        self.open_profile(true);
                    }
                    return true;
                }
                false
            }
            Some("wallpaper") => {
                let wheel = self.ui.borrow().wallpaper_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    if let Some(cur) = wheel.current_item() {
                        self.on_wallpaper_activate(&cur);
                    }
                    return true;
                }
                if matches!(keyval, Key::Escape | Key::Left) {
                    let prev = self.st.borrow().prev_wallpaper_before_picker.clone();
                    self.apply_wallpaper(&prev);
                    if self.st.borrow().wizard_active {
                        self.show_wizard_step(3);
                    } else {
                        self.open_appearance(true);
                    }
                    return true;
                }
                false
            }
            Some("files") => {
                let wheel = self.ui.borrow().files_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Return | Key::KP_Enter | Key::Right) {
                    if let Some(cur) = wheel.current_item() {
                        wheel.trigger_launch_flash();
                        self.on_files_activate(&cur);
                    }
                    return true;
                }
                if matches!(keyval, Key::Left | Key::BackSpace) {
                    let cur_dir = self.st.borrow().files_dir.clone();
                    if let Some(parent) = cur_dir.parent() {
                        if parent != cur_dir {
                            self.open_files(parent);
                            return true;
                        }
                    }
                    self.exit_files();
                    return true;
                }
                if keyval == Key::Escape {
                    self.exit_files();
                    return true;
                }
                false
            }
            Some("login") => {
                if matches!(keyval, Key::Up | Key::Down | Key::Tab) {
                    let step: isize = if keyval == Key::Up { -1 } else { 1 };
                    let accounts = self.login_accounts();
                    if !accounts.is_empty() {
                        let mut st = self.st.borrow_mut();
                        let len = accounts.len() as isize;
                        st.login_user_idx =
                            ((st.login_user_idx as isize + step).rem_euclid(len)) as usize;
                        st.login_buffer.clear();
                        st.login_error_text.clear();
                    }
                    self.render_login();
                    return true;
                }
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    self.submit_login();
                    return true;
                }
                if keyval == Key::BackSpace {
                    self.st.borrow_mut().login_buffer.pop();
                    self.render_login();
                    return true;
                }
                if let Some(ch) = keyval.to_unicode() {
                    if !ch.is_control() {
                        {
                            let mut st = self.st.borrow_mut();
                            st.login_buffer.push(ch);
                            st.login_error_text.clear();
                        }
                        self.render_login();
                        return true;
                    }
                }
                false
            }
            Some("menu") => {
                let wheel = self.ui.borrow().menu_wheel.clone();
                if matches!(keyval, Key::Up | Key::Down) {
                    wheel.move_by(if keyval == Key::Up { -1 } else { 1 });
                    return true;
                }
                if matches!(keyval, Key::Return | Key::KP_Enter) {
                    let is_shift = state.contains(ModifierType::SHIFT_MASK);
                    self.activate_selected(is_shift);
                    return true;
                }
                if matches!(keyval, Key::Right | Key::s | Key::S) {
                    self.activate_selected(true);
                    return true;
                }
                if keyval == Key::Escape {
                    let had_split = self.st.borrow_mut().split_first_app.take().is_some();
                    if had_split {
                        self.update_split_banner();
                        return true;
                    }
                }
                false
            }
            _ => false,
        }
    }
}

fn load_css() {
    let provider = CssProvider::new();
    let css_path = env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.join("style.css")))
        .filter(|p| p.is_file())
        .or_else(|| {
            let opt = PathBuf::from("/opt/cyberdeck/shell/style.css");
            opt.is_file().then_some(opt)
        });

    if let Some(path) = css_path {
        provider.load_from_path(&path);
    } else {
        provider.load_from_data(EMBEDDED_CSS);
    }

    if let Some(display) = Display::default() {
        gtk4::style_context_add_provider_for_display(
            &display,
            &provider,
            STYLE_PROVIDER_PRIORITY_APPLICATION,
        );
    }
}

fn make_sysapp_overlay(
    wheel: &CyclicMenuWheel,
    header_text: &str,
    hint_text: &str,
) -> (Overlay, Label) {
    let overlay = Overlay::new();
    overlay.set_hexpand(true);
    overlay.set_vexpand(true);
    overlay.set_child(Some(&wheel.area));

    let hdr = Label::new(Some(header_text));
    hdr.set_halign(Align::Start);
    hdr.set_valign(Align::Start);
    hdr.add_css_class("sysapp-header");
    overlay.add_overlay(&hdr);

    let hint = Label::new(Some(hint_text));
    hint.set_halign(Align::Start);
    hint.set_valign(Align::End);
    hint.add_css_class("sysapp-hint");
    overlay.add_overlay(&hint);

    (overlay, hdr)
}

fn build_and_present(app: &Application, start_login: bool, windowed: bool) {
    load_css();

    let win = ApplicationWindow::builder()
        .application(app)
        .title("Cyberdeck Shell")
        .build();
    win.add_css_class("cyberdeck-window");
    win.set_decorated(windowed);
    if windowed {
        win.set_default_size(1280, 720);
    } else {
        win.fullscreen();
    }

    let cfg = load_config();
    let apps = discover_apps();
    let rgb = accent_rgb(&cfg.accent);
    let initial_idx = 2.min(apps.len().saturating_sub(1));

    let root_overlay = Overlay::new();
    win.set_child(Some(&root_overlay));

    let wallpaper_bg = GtkBox::new(Orientation::Vertical, 0);
    wallpaper_bg.add_css_class("wallpaper-layer");
    wallpaper_bg.set_hexpand(true);
    wallpaper_bg.set_vexpand(true);
    root_overlay.set_child(Some(&wallpaper_bg));

    let wallpaper_picture = Picture::new();
    wallpaper_picture.set_content_fit(ContentFit::Cover);
    wallpaper_picture.set_hexpand(true);
    wallpaper_picture.set_vexpand(true);
    root_overlay.add_overlay(&wallpaper_picture);

    let wave_bg = XmbWaveBackground::new(rgb);
    wave_bg.area.set_visible(cfg.wave_enabled);
    root_overlay.add_overlay(&wave_bg.area);

    let scrim = GtkBox::new(Orientation::Vertical, 0);
    scrim.add_css_class("wallpaper-scrim");
    scrim.set_hexpand(true);
    scrim.set_vexpand(true);
    scrim.set_can_target(false);
    root_overlay.add_overlay(&scrim);

    let stack = Stack::new();
    stack.set_transition_type(StackTransitionType::SlideLeftRight);
    stack.set_transition_duration(260);
    root_overlay.add_overlay(&stack);

    // Late-bound controller handle for wheel callbacks
    let ctrl_slot: Rc<RefCell<Option<ShellController>>> = Rc::new(RefCell::new(None));

    // 1. Login view
    let login_outer = GtkBox::new(Orientation::Vertical, 18);
    login_outer.set_valign(Align::Center);
    login_outer.set_halign(Align::Start);
    login_outer.add_css_class("login-container");
    let login_rows_box = GtkBox::new(Orientation::Vertical, 22);
    login_outer.append(&login_rows_box);
    let login_error_label = Label::new(Some(""));
    login_error_label.set_halign(Align::Start);
    login_error_label.add_css_class("login-error");
    login_outer.append(&login_error_label);
    stack.add_named(&login_outer, Some("login"));

    // 2. Menu view
    let menu_slot = ctrl_slot.clone();
    let menu_wheel = CyclicMenuWheel::new(
        apps.clone(),
        initial_idx,
        rgb,
        Some(Rc::new(move |_| {
            if let Some(ref c) = *menu_slot.borrow() {
                c.activate_selected(false);
            }
        })),
        None,
    );
    let menu_overlay = Overlay::new();
    menu_overlay.set_hexpand(true);
    menu_overlay.set_vexpand(true);
    menu_overlay.set_child(Some(&menu_wheel.area));
    let split_banner = Label::new(Some(""));
    split_banner.set_halign(Align::Start);
    split_banner.set_valign(Align::Start);
    split_banner.add_css_class("split-banner");
    split_banner.set_visible(false);
    menu_overlay.add_overlay(&split_banner);
    stack.add_named(&menu_overlay, Some("menu"));

    // 3. Settings view
    let set_slot = ctrl_slot.clone();
    let settings_wheel = CyclicMenuWheel::new(
        Vec::new(),
        0,
        rgb,
        Some(Rc::new(move |item| {
            if let Some(ref c) = *set_slot.borrow() {
                c.on_settings_activate(&item);
            }
        })),
        None,
    );
    let (settings_ov, _) = make_sysapp_overlay(
        &settings_wheel,
        "SETTINGS",
        "Wheel / ↑↓: navigate   Enter: select   ← / Esc: back",
    );
    stack.add_named(&settings_ov, Some("settings"));

    // 4. Profile view
    let prof_slot = ctrl_slot.clone();
    let profile_wheel = CyclicMenuWheel::new(
        Vec::new(),
        0,
        rgb,
        Some(Rc::new(move |item| {
            if let Some(ref c) = *prof_slot.borrow() {
                c.on_profile_activate(&item);
            }
        })),
        None,
    );
    let (profile_ov, _) = make_sysapp_overlay(
        &profile_wheel,
        "SETTINGS  •  PROFILE",
        "Wheel / ↑↓: navigate   Enter: edit   ← / Esc: back",
    );
    stack.add_named(&profile_ov, Some("profile"));

    // 5. Appearance view
    let app_slot = ctrl_slot.clone();
    let appearance_wheel = CyclicMenuWheel::new(
        Vec::new(),
        0,
        rgb,
        Some(Rc::new(move |item| {
            if let Some(ref c) = *app_slot.borrow() {
                c.on_appearance_activate(&item);
            }
        })),
        None,
    );
    let (appearance_ov, _) = make_sysapp_overlay(
        &appearance_wheel,
        "SETTINGS  •  APPEARANCE",
        "Wheel / ↑↓: navigate   Enter / ←→: change   Esc: back",
    );
    stack.add_named(&appearance_ov, Some("appearance"));

    // 6. Avatar view
    let av_act_slot = ctrl_slot.clone();
    let av_foc_slot = ctrl_slot.clone();
    let avatar_wheel = CyclicMenuWheel::new(
        Vec::new(),
        0,
        rgb,
        Some(Rc::new(move |item| {
            if let Some(ref c) = *av_act_slot.borrow() {
                c.on_avatar_activate(&item);
            }
        })),
        Some(Rc::new(move |item| {
            if let Some(ref c) = *av_foc_slot.borrow() {
                c.on_avatar_focus(&item);
            }
        })),
    );
    let (avatar_ov, avatar_header) = make_sysapp_overlay(
        &avatar_wheel,
        "USER AVATAR",
        "Wheel / ↑↓: preview avatar   Enter: select   ← / Esc: back",
    );
    let preview_box_av = GtkBox::new(Orientation::Vertical, 10);
    preview_box_av.set_halign(Align::End);
    preview_box_av.set_valign(Align::Center);
    preview_box_av.set_margin_end(110);
    let avatar_preview_widget = AvatarWidget::new("icon", "●", 148, rgb, true);
    preview_box_av.append(&avatar_preview_widget.area);
    avatar_ov.add_overlay(&preview_box_av);
    stack.add_named(&avatar_ov, Some("avatar"));

    // 7. Wallpaper view
    let wp_act_slot = ctrl_slot.clone();
    let wp_foc_slot = ctrl_slot.clone();
    let wallpaper_wheel = CyclicMenuWheel::new(
        Vec::new(),
        0,
        rgb,
        Some(Rc::new(move |item| {
            if let Some(ref c) = *wp_act_slot.borrow() {
                c.on_wallpaper_activate(&item);
            }
        })),
        Some(Rc::new(move |item| {
            if let Some(ref c) = *wp_foc_slot.borrow() {
                c.on_wallpaper_focus(&item);
            }
        })),
    );
    let (wallpaper_ov, wallpaper_header) = make_sysapp_overlay(
        &wallpaper_wheel,
        "WALLPAPER",
        "Wheel / ↑↓: live preview   Enter: apply   ← / Esc: back",
    );
    stack.add_named(&wallpaper_ov, Some("wallpaper"));

    // 8. Editor view
    let editor_outer = GtkBox::new(Orientation::Vertical, 12);
    editor_outer.set_valign(Align::Center);
    editor_outer.set_halign(Align::Start);
    editor_outer.add_css_class("wizard-container");

    let editor_step_lbl = Label::new(Some(""));
    editor_step_lbl.set_halign(Align::Start);
    editor_step_lbl.add_css_class("wizard-step");
    editor_outer.append(&editor_step_lbl);

    let editor_title_lbl = Label::new(Some(""));
    editor_title_lbl.set_halign(Align::Start);
    editor_title_lbl.add_css_class("wizard-title");
    editor_outer.append(&editor_title_lbl);

    let editor_sub_lbl = Label::new(Some(""));
    editor_sub_lbl.set_halign(Align::Start);
    editor_sub_lbl.add_css_class("wizard-subtitle");
    editor_outer.append(&editor_sub_lbl);

    let input_row = GtkBox::new(Orientation::Horizontal, 20);
    input_row.set_valign(Align::Center);
    let editor_avatar = AvatarWidget::new("icon", "●", 78, rgb, true);
    input_row.append(&editor_avatar.area);
    let editor_slots_box = GtkBox::new(Orientation::Horizontal, 10);
    editor_slots_box.set_valign(Align::Center);
    input_row.append(&editor_slots_box);
    let editor_text_lbl = Label::new(Some(""));
    editor_text_lbl.set_halign(Align::Start);
    editor_text_lbl.add_css_class("wizard-input-text");
    input_row.append(&editor_text_lbl);
    editor_outer.append(&input_row);
    stack.add_named(&editor_outer, Some("editor"));

    // 9. Files view
    let files_slot = ctrl_slot.clone();
    let files_wheel = CyclicMenuWheel::new(
        Vec::new(),
        0,
        rgb,
        Some(Rc::new(move |item| {
            if let Some(ref c) = *files_slot.borrow() {
                c.on_files_activate(&item);
            }
        })),
        None,
    );
    let (files_ov, files_header) = make_sysapp_overlay(
        &files_wheel,
        "FILES",
        "Wheel / ↑↓: scroll   Enter / →: open   ← / Backspace: up   Esc: back",
    );
    stack.add_named(&files_ov, Some("files"));

    // 10. Preview view
    let preview_box = GtkBox::new(Orientation::Horizontal, 0);
    preview_box.set_hexpand(true);
    preview_box.set_vexpand(true);
    stack.add_named(&preview_box, Some("preview"));

    let all_wheels = vec![
        menu_wheel.clone(),
        settings_wheel.clone(),
        profile_wheel.clone(),
        appearance_wheel.clone(),
        wallpaper_wheel.clone(),
        avatar_wheel.clone(),
        files_wheel.clone(),
    ];

    let ui = Rc::new(RefCell::new(ShellUi {
        stack,
        wallpaper_picture,
        wave_bg,
        all_wheels,
        login_rows_box,
        login_error_label,
        login_row_widgets: Vec::new(),
        menu_wheel,
        split_banner,
        settings_wheel,
        profile_wheel,
        appearance_wheel,
        avatar_wheel,
        avatar_header,
        avatar_preview_widget,
        wallpaper_wheel,
        wallpaper_header,
        editor_step_lbl,
        editor_title_lbl,
        editor_sub_lbl,
        editor_avatar,
        editor_slots_box,
        editor_text_lbl,
        files_wheel,
        files_header,
        preview_box,
    }));

    let prev_wp = cfg.wallpaper.clone();
    let setup_done = cfg.setup_completed;
    let req_login = cfg.require_login;

    let st = Rc::new(RefCell::new(ShellState {
        cfg,
        apps,
        split_first_app: None,
        volume_pct: get_volume_percent(),
        brightness_pct: get_brightness_percent(),
        dsi_rotation: get_dsi_rotation(),
        files_dir: home_dir(),
        files_pick_mode: None,
        prev_wallpaper_before_picker: prev_wp.clone(),
        login_user_idx: 0,
        login_buffer: String::new(),
        login_error_text: String::new(),
        wizard_active: false,
        wizard_step: 0,
        wizard_draft: WizardDraft::default(),
        editor_mode: None,
        editor_buffer: String::new(),
        editor_is_password: false,
    }));

    let ctrl = ShellController { ui, st };
    *ctrl_slot.borrow_mut() = Some(ctrl.clone());

    ctrl.apply_wallpaper(&prev_wp);

    if !setup_done {
        ctrl.start_setup_wizard();
    } else if start_login && req_login {
        ctrl.render_login();
        ctrl.ui.borrow().stack.set_visible_child_name("login");
    } else {
        ctrl.ui.borrow().stack.set_visible_child_name("menu");
    }

    let scroll_ctrl = EventControllerScroll::new(EventControllerScrollFlags::VERTICAL);
    let ctrl_scroll = ctrl.clone();
    scroll_ctrl.connect_scroll(move |_ctrl, _dx, dy| {
        if ctrl_scroll.handle_scroll(dy) {
            glib::Propagation::Stop
        } else {
            glib::Propagation::Proceed
        }
    });
    win.add_controller(scroll_ctrl);

    let key_ctrl = EventControllerKey::new();
    let ctrl_key = ctrl.clone();
    key_ctrl.connect_key_pressed(move |_ctrl, keyval, _keycode, state| {
        if ctrl_key.handle_key(keyval, state) {
            glib::Propagation::Stop
        } else {
            glib::Propagation::Proceed
        }
    });
    win.add_controller(key_ctrl);

    win.present();
}

fn main() {
    let raw_args: Vec<String> = env::args().collect();
    let no_login = raw_args.iter().any(|a| a == "--no-login");
    let windowed = raw_args.iter().any(|a| a == "--windowed");
    let gtk_args: Vec<String> = raw_args
        .into_iter()
        .filter(|a| a != "--no-login" && a != "--windowed")
        .collect();

    let app = Application::builder()
        .application_id("org.cyberdeck.shell")
        .flags(ApplicationFlags::FLAGS_NONE)
        .build();

    app.connect_activate(move |app| {
        build_and_present(app, !no_login, windowed);
    });

    app.run_with_args(&gtk_args);
}

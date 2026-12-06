use crate::config::MenuItem;
use gtk4::cairo::{Context, LinearGradient, RadialGradient};
use gtk4::gdk_pixbuf::{InterpType, Pixbuf};
use gtk4::glib::ControlFlow;
use gtk4::pango::{EllipsizeMode, FontDescription, Weight, SCALE};
use gtk4::prelude::*;
use gtk4::{DrawingArea, GestureClick};
use std::cell::{Cell, RefCell};
use std::f64::consts::{PI, TAU};
use std::path::Path;
use std::rc::Rc;

// ---------------- AvatarWidget ----------------

struct AvatarState {
    avatar_type: String,
    avatar_value: String,
    size: i32,
    accent: (f64, f64, f64),
    active: bool,
    pixbuf: Option<Pixbuf>,
}

impl AvatarState {
    fn load_pixbuf(&mut self) {
        self.pixbuf = None;
        if self.avatar_type == "image" && !self.avatar_value.is_empty() && Path::new(&self.avatar_value).is_file() {
            if let Ok(raw) = Pixbuf::from_file(&self.avatar_value) {
                let w = raw.width();
                let h = raw.height();
                if w > 0 && h > 0 {
                    let scale = (self.size as f64 / w as f64).max(self.size as f64 / h as f64);
                    let nw = (w as f64 * scale).round().max(1.0) as i32;
                    let nh = (h as f64 * scale).round().max(1.0) as i32;
                    self.pixbuf = raw.scale_simple(nw, nh, InterpType::Bilinear);
                }
            }
        }
    }
}

#[derive(Clone)]
pub struct AvatarWidget {
    pub area: DrawingArea,
    state: Rc<RefCell<AvatarState>>,
}

impl AvatarWidget {
    pub fn new(
        avatar_type: &str,
        avatar_value: &str,
        size: i32,
        accent: (f64, f64, f64),
        active: bool,
    ) -> Self {
        let mut st = AvatarState {
            avatar_type: avatar_type.to_string(),
            avatar_value: avatar_value.to_string(),
            size,
            accent,
            active,
            pixbuf: None,
        };
        st.load_pixbuf();
        let state = Rc::new(RefCell::new(st));

        let area = DrawingArea::new();
        area.set_content_width(size);
        area.set_content_height(size);

        let st_draw = state.clone();
        area.set_draw_func(move |_area, cr, width, height| {
            let st = st_draw.borrow();
            draw_avatar(&st, cr, width as f64, height as f64);
        });

        Self { area, state }
    }

    pub fn update(
        &self,
        avatar_type: &str,
        avatar_value: &str,
        accent: (f64, f64, f64),
        active: bool,
    ) {
        {
            let mut st = self.state.borrow_mut();
            st.avatar_type = avatar_type.to_string();
            st.avatar_value = avatar_value.to_string();
            st.accent = accent;
            st.active = active;
            st.load_pixbuf();
        }
        self.area.queue_draw();
    }
}

fn draw_avatar(st: &AvatarState, cr: &Context, width: f64, height: f64) {
    let cx = width / 2.0;
    let cy = height / 2.0;
    let r = width.min(height) / 2.0 - 3.0;
    let (ar, ag, ab) = st.accent;

    if st.active {
        let glow = RadialGradient::new(cx, cy, r * 0.7, cx, cy, r + 4.0);
        glow.add_color_stop_rgba(0.0, ar, ag, ab, 0.32);
        glow.add_color_stop_rgba(1.0, ar, ag, ab, 0.0);
        let _ = cr.set_source(&glow);
        cr.arc(cx, cy, r + 4.0, 0.0, TAU);
        let _ = cr.fill();
    }

    let _ = cr.save();
    cr.arc(cx, cy, r, 0.0, TAU);
    cr.clip();

    if let Some(ref pb) = st.pixbuf {
        let pw = pb.width() as f64;
        let ph = pb.height() as f64;
        cr.set_source_pixbuf(pb, cx - pw / 2.0, cy - ph / 2.0);
        let _ = cr.paint();
    } else {
        let pat = RadialGradient::new(cx - r * 0.3, cy - r * 0.3, r * 0.1, cx, cy, r * 1.2);
        if st.avatar_value == "●" {
            pat.add_color_stop_rgba(0.0, 0.82, 0.90, 0.98, 0.55);
            pat.add_color_stop_rgba(1.0, ar * 0.65, ag * 0.65, ab * 0.75, 0.32);
        } else {
            pat.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.18);
            pat.add_color_stop_rgba(1.0, ar * 0.4, ag * 0.4, ab * 0.5, 0.14);
        }
        let _ = cr.set_source(&pat);
        let _ = cr.paint();

        if !st.avatar_value.is_empty() && st.avatar_value != "●" {
            let layout = pangocairo::functions::create_layout(cr);
            let mut desc = FontDescription::new();
            desc.set_family("DejaVu Sans");
            desc.set_weight(Weight::Bold);
            desc.set_absolute_size(r * 0.92 * SCALE as f64);
            layout.set_font_description(Some(&desc));
            layout.set_text(&st.avatar_value);
            let (tw, th) = layout.pixel_size();
            cr.move_to(cx - tw as f64 / 2.0, cy - th as f64 / 2.0);
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.95);
            pangocairo::functions::show_layout(cr, &layout);
        }
    }

    let _ = cr.restore();

    cr.arc(cx, cy, r, 0.0, TAU);
    if st.active {
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.95);
        cr.set_line_width(2.2);
    } else {
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.55);
        cr.set_line_width(1.6);
    }
    let _ = cr.stroke();
}

// ---------------- XmbWaveBackground ----------------

#[derive(Clone)]
pub struct XmbWaveBackground {
    pub area: DrawingArea,
    accent: Rc<Cell<(f64, f64, f64)>>,
}

impl XmbWaveBackground {
    pub fn new(accent: (f64, f64, f64)) -> Self {
        let area = DrawingArea::new();
        area.set_hexpand(true);
        area.set_vexpand(true);
        area.set_can_target(false);

        let accent_rc = Rc::new(Cell::new(accent));
        let acc_draw = accent_rc.clone();
        area.set_draw_func(move |_area, cr, width, height| {
            draw_wave(acc_draw.get(), cr, width as f64, height as f64);
        });

        Self {
            area,
            accent: accent_rc,
        }
    }

    pub fn set_accent(&self, accent: (f64, f64, f64)) {
        self.accent.set(accent);
        self.area.queue_draw();
    }
}

fn draw_wave(accent: (f64, f64, f64), cr: &Context, width: f64, height: f64) {
    if width <= 0.0 || height <= 0.0 {
        return;
    }
    let t = 0.6_f64;
    let (ar, ag, ab) = accent;
    let ribbons = [
        (0.52, 0.085, 1.0, 0.0, (ar, ag, ab, 0.10)),
        (
            0.56,
            0.065,
            1.35,
            1.7,
            ((ar + 0.15).min(1.0), (ag + 0.10).min(1.0), (ab + 0.08).min(1.0), 0.07),
        ),
        (0.49, 0.050, 0.8, 3.1, (ar * 0.85, ag * 0.85, ab, 0.05)),
    ];
    let steps = 28usize;

    for (y_ratio, amp_ratio, freq, offset, rgba) in ribbons {
        let _ = cr.save();
        let base_y = height * y_ratio;
        let amp = height * amp_ratio;
        cr.move_to(0.0, height);
        for i in 0..=steps {
            let nx = i as f64 / steps as f64;
            let x = width * nx;
            let y = base_y
                + (nx * PI * 2.2 * freq + t + offset).sin() * amp
                + (nx * PI * 1.1 - t * 0.65 + offset).cos() * (amp * 0.45);
            cr.line_to(x, y);
        }
        cr.line_to(width, height);
        cr.close_path();

        let pat = LinearGradient::new(0.0, base_y - amp, 0.0, height);
        pat.add_color_stop_rgba(0.0, rgba.0, rgba.1, rgba.2, rgba.3);
        pat.add_color_stop_rgba(0.45, rgba.0, rgba.1, rgba.2, rgba.3 * 0.35);
        pat.add_color_stop_rgba(1.0, rgba.0, rgba.1, rgba.2, 0.0);
        let _ = cr.set_source(&pat);
        let _ = cr.fill();
        let _ = cr.restore();
    }
}

// ---------------- CyclicMenuWheel ----------------

type ItemCallback = Rc<dyn Fn(MenuItem)>;

struct WheelState {
    apps: Vec<MenuItem>,
    target_pos: f64,
    scroll_pos: f64,
    split_first_id: Option<String>,
    accent: (f64, f64, f64),
    launch_flash: f64,
    last_time_us: Option<i64>,
    ticking: bool,
    hitboxes: Vec<(isize, f64, f64)>,
    on_activate: Option<ItemCallback>,
    on_focus_change: Option<ItemCallback>,
}

#[derive(Clone)]
pub struct CyclicMenuWheel {
    pub area: DrawingArea,
    state: Rc<RefCell<WheelState>>,
}

impl CyclicMenuWheel {
    pub fn new(
        items: Vec<MenuItem>,
        initial_index: usize,
        accent: (f64, f64, f64),
        on_activate: Option<ItemCallback>,
        on_focus_change: Option<ItemCallback>,
    ) -> Self {
        let area = DrawingArea::new();
        area.set_hexpand(true);
        area.set_vexpand(true);

        let state = Rc::new(RefCell::new(WheelState {
            apps: items,
            target_pos: initial_index as f64,
            scroll_pos: initial_index as f64,
            split_first_id: None,
            accent,
            launch_flash: 0.0,
            last_time_us: None,
            ticking: false,
            hitboxes: Vec::new(),
            on_activate,
            on_focus_change,
        }));

        let st_draw = state.clone();
        area.set_draw_func(move |_area, cr, width, height| {
            let mut st = st_draw.borrow_mut();
            draw_wheel(&mut st, cr, width as f64, height as f64);
        });

        let click = GestureClick::new();
        let st_click = state.clone();
        let area_click = area.clone();
        click.connect_pressed(move |_gesture, _n, x, y| {
            let mut activate_cb: Option<(ItemCallback, MenuItem)> = None;
            let mut focus_cb: Option<(ItemCallback, MenuItem)> = None;
            let mut need_anim = false;

            {
                let mut st = st_click.borrow_mut();
                if st.apps.is_empty() || x > 640.0 {
                    return;
                }
                let hit = st
                    .hitboxes
                    .iter()
                    .find(|&&(_slot, top, bot)| y >= top && y <= bot)
                    .map(|&(slot, _, _)| slot);

                if let Some(slot) = hit {
                    let cur_slot = st.target_pos.round() as isize;
                    if slot == cur_slot {
                        if let Some(item) = current_item_in(&st) {
                            if let Some(cb) = st.on_activate.clone() {
                                st.launch_flash = 1.0;
                                need_anim = true;
                                activate_cb = Some((cb, item));
                            }
                        }
                    } else {
                        st.target_pos = slot as f64;
                        need_anim = true;
                        if let Some(cb) = st.on_focus_change.clone() {
                            if let Some(item) = current_item_in(&st) {
                                focus_cb = Some((cb, item));
                            }
                        }
                    }
                }
            }

            if need_anim {
                ensure_animating(&area_click, &st_click);
            }
            if let Some((cb, item)) = focus_cb {
                cb(item);
            }
            if let Some((cb, item)) = activate_cb {
                cb(item);
            }
        });
        area.add_controller(click);

        Self { area, state }
    }

    pub fn set_accent(&self, accent: (f64, f64, f64)) {
        self.state.borrow_mut().accent = accent;
        self.area.queue_draw();
    }

    pub fn set_split_first_id(&self, id: Option<String>) {
        self.state.borrow_mut().split_first_id = id;
        self.area.queue_draw();
    }

    pub fn set_items(&self, items: Vec<MenuItem>, reset_index: Option<usize>) {
        {
            let mut st = self.state.borrow_mut();
            st.apps = items;
            if st.apps.is_empty() {
                st.target_pos = 0.0;
                st.scroll_pos = 0.0;
            } else {
                let len = st.apps.len() as isize;
                let idx = match reset_index {
                    Some(i) => i.min(st.apps.len() - 1),
                    None => (st.target_pos.round() as isize).rem_euclid(len) as usize,
                };
                st.target_pos = idx as f64;
                st.scroll_pos = idx as f64;
            }
        }
        self.area.queue_draw();
    }

    pub fn move_by(&self, delta: isize) {
        let focus_cb = {
            let mut st = self.state.borrow_mut();
            if st.apps.is_empty() {
                return;
            }
            st.target_pos += delta as f64;
            st.on_focus_change
                .clone()
                .and_then(|cb| current_item_in(&st).map(|item| (cb, item)))
        };
        ensure_animating(&self.area, &self.state);
        if let Some((cb, item)) = focus_cb {
            cb(item);
        }
    }

    pub fn current_item(&self) -> Option<MenuItem> {
        let st = self.state.borrow();
        current_item_in(&st)
    }

    pub fn trigger_launch_flash(&self) {
        self.state.borrow_mut().launch_flash = 1.0;
        ensure_animating(&self.area, &self.state);
    }
}

fn current_item_in(st: &WheelState) -> Option<MenuItem> {
    if st.apps.is_empty() {
        return None;
    }
    let len = st.apps.len() as isize;
    let idx = (st.target_pos.round() as isize).rem_euclid(len) as usize;
    st.apps.get(idx).cloned()
}

fn ensure_animating(area: &DrawingArea, state: &Rc<RefCell<WheelState>>) {
    {
        let mut st = state.borrow_mut();
        if st.ticking {
            area.queue_draw();
            return;
        }
        st.ticking = true;
        st.last_time_us = None;
    }

    let st_tick = state.clone();
    area.add_tick_callback(move |widget, frame_clock| {
        if !widget.is_mapped() {
            let mut st = st_tick.borrow_mut();
            st.ticking = false;
            st.last_time_us = None;
            return ControlFlow::Break;
        }

        let now = frame_clock.frame_time();
        let mut st = st_tick.borrow_mut();
        let dt = match st.last_time_us {
            Some(prev) => ((now - prev) as f64 / 1_000_000.0).clamp(0.001, 0.05),
            None => 1.0 / 60.0,
        };
        st.last_time_us = Some(now);

        let mut still_moving = false;
        let diff = st.target_pos - st.scroll_pos;
        if diff.abs() > 0.002 {
            let factor = 1.0 - (-18.0 * dt).exp();
            st.scroll_pos += diff * factor;
            still_moving = true;
        } else {
            st.scroll_pos = st.target_pos;
            if !st.apps.is_empty() && st.target_pos.abs() > (st.apps.len() * 10) as f64 {
                let len = st.apps.len() as f64;
                let shift = len * (st.target_pos / len).trunc();
                st.target_pos -= shift;
                st.scroll_pos -= shift;
            }
        }

        if st.launch_flash > 0.005 {
            st.launch_flash = (st.launch_flash - dt * 4.5).max(0.0);
            still_moving = true;
        } else {
            st.launch_flash = 0.0;
        }

        widget.queue_draw();
        if !still_moving {
            st.ticking = false;
            st.last_time_us = None;
            ControlFlow::Break
        } else {
            ControlFlow::Continue
        }
    });
    area.queue_draw();
}

fn draw_wheel(st: &mut WheelState, cr: &Context, width: f64, height: f64) {
    st.hitboxes.clear();
    if st.apps.is_empty() || width <= 0.0 || height <= 0.0 {
        return;
    }

    let total = st.apps.len() as isize;
    let center_y = height * 0.48;
    let base_x = 76.0;
    let center_slot = st.scroll_pos.floor() as isize;
    let (ar, ag, ab) = st.accent;

    for slot in (center_slot - 5)..=(center_slot + 6) {
        let idx = slot.rem_euclid(total) as usize;
        let item = &st.apps[idx];
        let d = slot as f64 - st.scroll_pos;
        let abs_d = d.abs();
        if abs_d > 4.6 {
            continue;
        }

        let focus = (-(d * d) * 4.2).exp();
        let extra_gap = 16.0 * (1.0 - (-abs_d * 2.4).exp());
        let gap_sign = if d > 0.0 {
            extra_gap
        } else if d < 0.0 {
            -extra_gap
        } else {
            0.0
        };
        let y = center_y + d * 44.0 + gap_sign;

        let alpha = (1.0 - (abs_d / 4.4).powf(1.35)).max(0.0) * (0.28 + 0.72 * (-abs_d * 0.55).exp());
        if alpha <= 0.01 {
            continue;
        }

        let launch_boost = 3.5 * st.launch_flash * focus;
        let font_size = 15.0 + 21.0 * (-abs_d * 1.15).exp() + launch_boost;
        let x = base_x + 20.0 * focus;

        if focus > 0.04 {
            let bullet_x = base_x + 4.0;
            let bullet_r = (4.2 + 1.4 * st.launch_flash) * focus;

            let glow = RadialGradient::new(bullet_x, y, 0.5, bullet_x, y, bullet_r * 3.4);
            glow.add_color_stop_rgba(0.0, ar, ag, ab, 0.52 * focus);
            glow.add_color_stop_rgba(1.0, ar, ag, ab, 0.0);
            let _ = cr.set_source(&glow);
            cr.arc(bullet_x, y, bullet_r * 3.4, 0.0, TAU);
            let _ = cr.fill();

            cr.set_source_rgba(1.0, 1.0, 1.0, focus);
            cr.arc(bullet_x, y, bullet_r, 0.0, TAU);
            let _ = cr.fill();
        }

        let layout = pangocairo::functions::create_layout(cr);
        let mut desc = FontDescription::new();
        desc.set_family("DejaVu Sans");
        desc.set_weight(if focus > 0.45 {
            Weight::Semibold
        } else {
            Weight::Normal
        });
        desc.set_absolute_size(font_size * SCALE as f64);
        layout.set_font_description(Some(&desc));
        layout.set_text(&item.name);
        layout.set_ellipsize(EllipsizeMode::End);
        layout.set_width((width * 0.62).clamp(220.0, 580.0) as i32 * SCALE);

        let (ink_w, ink_h) = layout.pixel_size();
        let text_y = y - ink_h as f64 / 2.0;

        let _ = cr.save();
        cr.move_to(x + 1.5, text_y + 2.0);
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.52 * alpha);
        pangocairo::functions::show_layout(cr, &layout);

        cr.move_to(x, text_y);
        let brightness = 0.78 + 0.22 * focus;
        cr.set_source_rgba(brightness, brightness + 0.02 * (1.0 - focus), 1.0, alpha);
        pangocairo::functions::show_layout(cr, &layout);
        let _ = cr.restore();

        let badge_text = if st
            .split_first_id
            .as_deref()
            .map(|id| id == item.id && !id.is_empty())
            .unwrap_or(false)
        {
            "I".to_string()
        } else if !item.badge.is_empty() {
            item.badge.clone()
        } else if focus > 0.5 && matches!(item.category.as_str(), "x86" | "windows" | "android") {
            item.category.to_uppercase()
        } else {
            String::new()
        };

        if !badge_text.is_empty() {
            let b_alpha = if badge_text == "I" { alpha } else { focus };
            let b_layout = pangocairo::functions::create_layout(cr);
            let b_desc = FontDescription::from_string("DejaVu Sans Bold 9");
            b_layout.set_font_description(Some(&b_desc));
            b_layout.set_text(&badge_text);
            let (bw, bh) = b_layout.pixel_size();
            let bx = x + ink_w as f64 + 14.0;
            let by = y - bh as f64 / 2.0 - 3.0;
            let _ = cr.save();
            if badge_text == "I" {
                cr.set_source_rgba(ar, ag, ab, 0.30 * b_alpha);
            } else {
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.16 * b_alpha);
            }
            cr.rectangle(bx, by, bw as f64 + 14.0, bh as f64 + 6.0);
            let _ = cr.fill();
            cr.move_to(bx + 7.0, by + 3.0);
            cr.set_source_rgba(0.92, 0.97, 1.0, 0.95 * b_alpha);
            pangocairo::functions::show_layout(cr, &b_layout);
            let _ = cr.restore();
        }

        let half_h = (ink_h as f64 * 0.6).max(20.0);
        st.hitboxes.push((slot, y - half_h, y + half_h));
    }
}

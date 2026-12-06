#!/usr/bin/env python3
"""
Cyberdeck Shell (GTK4 + Cairo) — Phase 2 Graphical Shell for Cyberdeck OS.

Key capabilities:
  - First-Boot Setup Wizard (OOBE): sets User Name, User Avatar (icon or custom image),
    User Password, Root Password, and Wallpaper on first launch.
  - All system apps (Login, Main Menu, Settings, Profile, Appearance, Wallpaper Picker,
    Avatar Picker, Files) are 100% navigable via Mouse Wheel / Rotary Encoder OR Arrow Keys.
  - 60 FPS PS3 XMB-style cyclic wheel + subtle animated wave background.
  - Root account keeps fixed name "root" and "@" icon; only its password is customizable.
  - Zero-chrome Fullscreen & 50/50 Split-Screen via Sway + physical GPIO Close button.
"""

import argparse
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402


SHELL_DIR = Path(__file__).resolve().parent
CONFIG_DIR = Path.home() / ".config" / "cyberdeck"
CONFIG_FILE = CONFIG_DIR / "shell.json"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

ACCENTS: Dict[str, Tuple[str, Tuple[float, float, float]]] = {
    "ice": ("Ice Blue", (0.49, 0.83, 0.99)),
    "cyan": ("Cyber Cyan", (0.13, 0.83, 0.93)),
    "emerald": ("Matrix Green", (0.20, 0.83, 0.60)),
    "amber": ("Amber Deck", (0.98, 0.75, 0.14)),
    "crimson": ("Neon Red", (0.98, 0.44, 0.52)),
    "mono": ("Pure White", (0.96, 0.98, 1.00)),
}
ACCENT_ORDER = list(ACCENTS.keys())

AVATAR_PRESETS = [
    ("Solid Circle", "●"),
    ("Diamond", "◈"),
    ("Delta", "▲"),
    ("Bolt", "⚡"),
    ("Command", "⌘"),
    ("Star", "★"),
    ("Lambda", "λ"),
    ("Omega", "Ω"),
    ("Hex", "⬡"),
]

BUILTIN_ITEMS = [
    {"id": "builtin:settings", "name": "Settings", "category": "system", "runtime": "builtin", "exec": "__settings__"},
    {"id": "builtin:terminal", "name": "Terminal", "category": "linux", "runtime": "linux-arm64", "exec": "foot"},
    {"id": "builtin:browser", "name": "Browser", "category": "linux", "runtime": "linux-arm64", "exec": "chromium --ozone-platform=wayland"},
    {"id": "builtin:files", "name": "Files", "category": "system", "runtime": "builtin", "exec": "__files__"},
]


def hash_password(raw: str) -> str:
    if not raw:
        return ""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt, 100_000)
    return f"pbkdf2_sha256${salt.hex()}${dk.hex()}"


def verify_password(raw: str, stored_hash: str) -> bool:
    if not stored_hash:
        return True
    if stored_hash.startswith("pbkdf2_sha256$"):
        try:
            _, salt_hex, dk_hex = stored_hash.split("$", 2)
            dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
            return dk.hex() == dk_hex
        except Exception:
            return False
    # Backward compatibility with legacy unsalted sha256 configs
    return hashlib.sha256(raw.encode("utf-8")).hexdigest() == stored_hash


def default_config() -> Dict[str, Any]:
    return {
        "setup_completed": False,
        "require_login": True,
        "wallpaper": "",
        "accent": "ice",
        "wave_enabled": True,
        "user": {
            "name": "user",
            "avatar_type": "icon",
            "avatar_value": "●",
            "password_hash": "",
        },
        "root": {
            "password_hash": "",
        },
    }


def load_config() -> Dict[str, Any]:
    cfg = default_config()
    if CONFIG_FILE.is_file():
        try:
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            for key in ("setup_completed", "require_login", "wallpaper", "accent", "wave_enabled"):
                if key in loaded:
                    cfg[key] = loaded[key]
            if isinstance(loaded.get("user"), dict):
                cfg["user"].update(loaded["user"])
            if isinstance(loaded.get("root"), dict):
                cfg["root"].update(loaded["root"])
        except Exception:
            pass
    if cfg.get("accent") not in ACCENTS:
        cfg["accent"] = "ice"
    return cfg


def save_config(cfg: Dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def discover_apps() -> List[Dict[str, Any]]:
    items = list(BUILTIN_ITEMS)
    apps_bin = shutil.which("cyberdeck-apps")
    if not apps_bin:
        local_tool = SHELL_DIR.parent / "stage-cyberdeck/05-cyberdeck-tools/files/cyberdeck-apps"
        if local_tool.is_file():
            apps_bin = str(local_tool)

    if apps_bin:
        try:
            cmd = (
                [sys.executable, apps_bin, "list", "--json"]
                if not os.access(apps_bin, os.X_OK)
                else [apps_bin, "list", "--json"]
            )
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=4, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                discovered = json.loads(proc.stdout)
                existing_names = {i["name"].lower() for i in items}
                for app in discovered:
                    if app.get("name", "").lower() not in existing_names:
                        items.append(app)
        except Exception:
            pass
    return items


def discover_images(limit: int = 40) -> List[Path]:
    dirs = [
        Path.home() / "Pictures",
        Path.home() / "Wallpapers",
        Path("/usr/share/cyberdeck/wallpapers"),
        Path("/usr/share/backgrounds"),
    ]
    found: List[Path] = []
    seen = set()

    def scan_dir(path: Path, depth: int) -> None:
        if depth < 0 or len(found) >= limit:
            return
        try:
            entries = sorted(path.iterdir())
        except OSError:
            return
        for p in entries:
            if len(found) >= limit:
                return
            if p.name.startswith("."):
                continue
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                key = str(p)
                if key not in seen:
                    seen.add(key)
                    found.append(p)
            elif p.is_dir() and depth > 0:
                scan_dir(p, depth - 1)

    for d in dirs:
        if d.is_dir():
            scan_dir(d, depth=1)
            if len(found) >= limit:
                break
    return found


def get_volume_percent() -> int:
    if shutil.which("wpctl"):
        try:
            out = subprocess.check_output(
                ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                text=True,
                timeout=1.5,
            )
            for token in out.split():
                try:
                    val = float(token)
                    return max(0, min(100, int(round(val * 100))))
                except ValueError:
                    continue
        except Exception:
            pass
    return 75


def set_volume_delta(delta_pct: int) -> int:
    if shutil.which("wpctl"):
        sign = "+" if delta_pct >= 0 else "-"
        subprocess.run(
            ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{abs(delta_pct)}%{sign}"],
            check=False,
        )
        return get_volume_percent()
    return max(0, min(100, 75 + delta_pct))


def get_brightness_percent() -> int:
    bl_root = Path("/sys/class/backlight")
    if bl_root.is_dir():
        for dev in sorted(bl_root.iterdir()):
            try:
                cur = int((dev / "brightness").read_text(encoding="utf-8").strip())
                mx = int((dev / "max_brightness").read_text(encoding="utf-8").strip())
                if mx > 0:
                    return max(5, min(100, int(round(cur * 100.0 / mx))))
            except Exception:
                continue
    return 80


def set_brightness_delta(delta_pct: int, current_pct: int = 80) -> int:
    target = max(5, min(100, current_pct + delta_pct))
    if shutil.which("brightnessctl"):
        subprocess.run(["brightnessctl", "set", f"{target}%"], check=False, capture_output=True)
        return get_brightness_percent()
    bl_root = Path("/sys/class/backlight")
    if bl_root.is_dir():
        for dev in sorted(bl_root.iterdir()):
            try:
                mx = int((dev / "max_brightness").read_text(encoding="utf-8").strip())
                if mx > 0:
                    val = max(1, min(mx, int(round(mx * target / 100.0))))
                    (dev / "brightness").write_text(f"{val}\n", encoding="utf-8")
                    return target
            except Exception:
                continue
    return target


def get_dsi_rotation() -> int:
    conf = Path("/etc/cyberdeck/display.conf")
    if conf.is_file():
        for line in conf.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("DSI_ROTATION="):
                try:
                    val = int(line.split("=", 1)[1].strip())
                    if val in (0, 90, 180, 270):
                        return val
                except ValueError:
                    pass
    return 90


def set_dsi_rotation(deg: int) -> int:
    deg = deg if deg in (0, 90, 180, 270) else 90
    if shutil.which("cyberdeck-display-mode"):
        subprocess.run(["sudo", "-n", "cyberdeck-display-mode", "rotate", str(deg)], check=False, capture_output=True)
    if has_sway():
        subprocess.run(["swaymsg", f"output DSI-1 transform {deg}"], check=False, capture_output=True)
    return deg


def _lipo_1s_voltage_to_pct(volts: float) -> int:
    """Piecewise-linear 1S Li-Po state-of-charge estimate from BQ25895 voltage_now (no fuel gauge)."""
    curve = (
        (3.30, 0), (3.55, 10), (3.68, 20), (3.74, 30), (3.78, 40),
        (3.82, 50), (3.87, 60), (3.94, 70), (4.02, 80), (4.11, 90), (4.20, 100),
    )
    if volts <= curve[0][0]:
        return 0
    if volts >= curve[-1][0]:
        return 100
    for (v0, p0), (v1, p1) in zip(curve, curve[1:]):
        if v0 <= volts <= v1:
            return int(round(p0 + (volts - v0) / (v1 - v0) * (p1 - p0)))
    return 50


def get_rk3576_telemetry() -> str:
    parts: List[str] = []
    ps_root = Path("/sys/class/power_supply")
    if ps_root.is_dir():
        for psy in sorted(ps_root.iterdir()):
            cap_file = psy / "capacity"
            volt_file = psy / "voltage_now"
            status_f = psy / "status"
            st = status_f.read_text(encoding="utf-8").strip() if status_f.is_file() else ""
            bolt = "⚡" if st.lower() == "charging" else ""
            if cap_file.is_file():
                try:
                    cap = int(cap_file.read_text(encoding="utf-8").strip())
                    parts.append(f"BAT {cap}%{bolt}")
                    break
                except Exception:
                    pass
            elif volt_file.is_file():
                try:
                    volts = int(volt_file.read_text(encoding="utf-8").strip()) / 1_000_000.0
                    if 2.5 <= volts <= 4.5:
                        if st.lower() == "charging":
                            parts.append(f"BAT {volts:.2f}V{bolt}")
                        else:
                            cap = _lipo_1s_voltage_to_pct(volts)
                            parts.append(f"BAT ~{cap}% ({volts:.2f}V){bolt}")
                        break
                except Exception:
                    pass
    tz0 = Path("/sys/class/thermal/thermal_zone0/temp")
    if tz0.is_file():
        try:
            temp_c = int(tz0.read_text(encoding="utf-8").strip()) / 1000.0
            parts.append(f"RK3576 {temp_c:.0f}°C")
        except Exception:
            pass
    return "  •  ".join(parts) if parts else "BPi-CM5 Pro (RK3576)"


def has_sway() -> bool:
    return bool(os.environ.get("SWAYSOCK")) and shutil.which("swaymsg") is not None


def wm_helper() -> Optional[str]:
    found = shutil.which("cyberdeck-wm")
    if found:
        return found
    local = SHELL_DIR / "cyberdeck-wm"
    return str(local) if local.is_file() else None


class AvatarWidget(Gtk.DrawingArea):
    """Circular avatar widget supporting both icon symbols and clipped custom images."""

    def __init__(
        self,
        avatar_type: str = "icon",
        avatar_value: str = "●",
        size: int = 74,
        accent_rgb: Tuple[float, float, float] = (0.49, 0.83, 0.99),
        active: bool = False,
    ) -> None:
        super().__init__()
        self._type = avatar_type
        self._value = avatar_value
        self._size = size
        self._accent = accent_rgb
        self._active = active
        self._surface: Optional[cairo.ImageSurface] = None
        self.set_content_width(size)
        self.set_content_height(size)
        self._load_surface()
        self.set_draw_func(self._on_draw)

    def update_avatar(
        self,
        avatar_type: str,
        avatar_value: str,
        accent_rgb: Optional[Tuple[float, float, float]] = None,
        active: Optional[bool] = None,
    ) -> None:
        self._type = avatar_type
        self._value = avatar_value
        if accent_rgb is not None:
            self._accent = accent_rgb
        if active is not None:
            self._active = active
        self._load_surface()
        self.queue_draw()

    def _load_surface(self) -> None:
        self._surface = None
        if self._type == "image" and self._value and Path(self._value).is_file():
            try:
                raw = GdkPixbuf.Pixbuf.new_from_file(self._value)
                w, h = raw.get_width(), raw.get_height()
                if w > 0 and h > 0:
                    scale = max(self._size / w, self._size / h)
                    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
                    scaled = raw.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
                    ok, png_bytes = scaled.save_to_bufferv("png", [], [])
                    if ok:
                        self._surface = cairo.ImageSurface.create_from_png(io.BytesIO(png_bytes))
            except Exception:
                self._surface = None

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        cx, cy = width / 2.0, height / 2.0
        r = min(width, height) / 2.0 - 3.0
        ar, ag, ab = self._accent

        # Soft outer glow when active
        if self._active:
            glow = cairo.RadialGradient(cx, cy, r * 0.7, cx, cy, r + 4.0)
            glow.add_color_stop_rgba(0.0, ar, ag, ab, 0.32)
            glow.add_color_stop_rgba(1.0, ar, ag, ab, 0.0)
            cr.set_source(glow)
            cr.arc(cx, cy, r + 4.0, 0, math.tau)
            cr.fill()

        cr.save()
        cr.arc(cx, cy, r, 0, math.tau)
        cr.clip()

        if self._surface is not None:
            pw, ph = self._surface.get_width(), self._surface.get_height()
            cr.set_source_surface(self._surface, cx - pw / 2.0, cy - ph / 2.0)
            cr.paint()
        else:
            pat = cairo.RadialGradient(cx - r * 0.3, cy - r * 0.3, r * 0.1, cx, cy, r * 1.2)
            if self._value == "●":
                pat.add_color_stop_rgba(0.0, 0.82, 0.90, 0.98, 0.55)
                pat.add_color_stop_rgba(1.0, ar * 0.65, ag * 0.65, ab * 0.75, 0.32)
            else:
                pat.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.18)
                pat.add_color_stop_rgba(1.0, ar * 0.4, ag * 0.4, ab * 0.5, 0.14)
            cr.set_source(pat)
            cr.paint()

            if self._value and self._value != "●":
                layout = PangoCairo.create_layout(cr)
                desc = Pango.FontDescription()
                desc.set_family("DejaVu Sans")
                desc.set_weight(Pango.Weight.BOLD)
                desc.set_absolute_size(int(r * 0.92 * Pango.SCALE))
                layout.set_font_description(desc)
                layout.set_text(self._value, -1)
                tw, th = layout.get_pixel_size()
                cr.move_to(cx - tw / 2.0, cy - th / 2.0)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                PangoCairo.show_layout(cr, layout)

        cr.restore()

        # Crisp circular border
        cr.arc(cx, cy, r, 0, math.tau)
        if self._active:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
            cr.set_line_width(2.2)
        else:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
            cr.set_line_width(1.6)
        cr.stroke()


class XmbWaveBackground(Gtk.DrawingArea):
    """Lightweight static PS3 XMB-style light ribbon over the wallpaper (0% idle CPU)."""

    def __init__(self, accent_rgb: Tuple[float, float, float]) -> None:
        super().__init__()
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_can_target(False)
        self._accent = accent_rgb
        self._phase = 0.6
        self.set_draw_func(self._on_draw)

    def set_accent(self, accent_rgb: Tuple[float, float, float]) -> None:
        self._accent = accent_rgb
        self.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            return
        t = self._phase
        ar, ag, ab = self._accent
        ribbons = (
            (0.52, 0.085, 1.0, 0.0, (ar, ag, ab, 0.10)),
            (0.56, 0.065, 1.35, 1.7, (min(1.0, ar + 0.15), min(1.0, ag + 0.10), min(1.0, ab + 0.08), 0.07)),
            (0.49, 0.050, 0.8, 3.1, (ar * 0.85, ag * 0.85, ab, 0.05)),
        )
        steps = 28
        for y_ratio, amp_ratio, freq, offset, rgba in ribbons:
            cr.save()
            base_y = height * y_ratio
            amp = height * amp_ratio
            cr.move_to(0, height)
            for i in range(steps + 1):
                nx = i / steps
                x = width * nx
                y = (
                    base_y
                    + math.sin(nx * math.pi * 2.2 * freq + t + offset) * amp
                    + math.cos(nx * math.pi * 1.1 - t * 0.65 + offset) * (amp * 0.45)
                )
                cr.line_to(x, y)
            cr.line_to(width, height)
            cr.close_path()

            pat = cairo.LinearGradient(0, base_y - amp, 0, height)
            pat.add_color_stop_rgba(0.0, rgba[0], rgba[1], rgba[2], rgba[3])
            pat.add_color_stop_rgba(0.45, rgba[0], rgba[1], rgba[2], rgba[3] * 0.35)
            pat.add_color_stop_rgba(1.0, rgba[0], rgba[1], rgba[2], 0.0)
            cr.set_source(pat)
            cr.fill()
            cr.restore()


class CyclicMenuWheel(Gtk.DrawingArea):
    """Infinite cyclic vertical wheel (PS3 XMB style) rendered at 60 FPS with Cairo."""

    def __init__(
        self,
        items: List[Dict[str, Any]],
        initial_index: int = 0,
        accent_rgb: Tuple[float, float, float] = (0.49, 0.83, 0.99),
        on_activate: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_focus_change: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        super().__init__()
        self.set_hexpand(True)
        self.set_vexpand(True)

        self.apps = items
        self.target_pos: float = float(initial_index)
        self.scroll_pos: float = float(initial_index)
        self.split_first_id: Optional[str] = None
        self._accent = accent_rgb
        self.on_activate = on_activate
        self.on_focus_change = on_focus_change

        self._launch_flash = 0.0
        self._last_time_us: Optional[int] = None
        self._tick_id: int = 0
        self._hitboxes: List[Tuple[int, float, float]] = []

        self.set_draw_func(self._on_draw)

        click = Gtk.GestureClick.new()
        click.connect("pressed", self._on_clicked)
        self.add_controller(click)

    def _ensure_animating(self) -> None:
        if self._tick_id == 0:
            self._last_time_us = None
            self._tick_id = self.add_tick_callback(self._on_tick)
        self.queue_draw()

    def set_accent(self, accent_rgb: Tuple[float, float, float]) -> None:
        self._accent = accent_rgb
        self.queue_draw()

    def set_items(self, items: List[Dict[str, Any]], reset_index: Optional[int] = None) -> None:
        self.apps = items
        if self.apps:
            idx = reset_index if reset_index is not None else int(round(self.target_pos)) % len(self.apps)
            idx = max(0, min(len(self.apps) - 1, idx))
            self.target_pos = float(idx)
            self.scroll_pos = float(idx)
        else:
            self.target_pos = 0.0
            self.scroll_pos = 0.0
        self.queue_draw()

    def move(self, delta: int) -> None:
        if not self.apps:
            return
        self.target_pos += float(delta)
        self._ensure_animating()
        if self.on_focus_change:
            item = self.current_item()
            if item:
                self.on_focus_change(item)

    def current_item(self) -> Optional[Dict[str, Any]]:
        if not self.apps:
            return None
        idx = int(round(self.target_pos)) % len(self.apps)
        return self.apps[idx]

    def trigger_launch_flash(self) -> None:
        self._launch_flash = 1.0
        self._ensure_animating()

    def _on_tick(self, _widget: Gtk.Widget, frame_clock: Gdk.FrameClock) -> bool:
        if not self.get_mapped():
            self._tick_id = 0
            self._last_time_us = None
            return GLib.SOURCE_REMOVE

        now = frame_clock.get_frame_time()
        dt = 1.0 / 60.0
        if self._last_time_us is not None:
            dt = min(0.05, max(0.001, (now - self._last_time_us) / 1_000_000.0))
        self._last_time_us = now

        still_moving = False
        diff = self.target_pos - self.scroll_pos
        if abs(diff) > 0.002:
            factor = 1.0 - math.exp(-18.0 * dt)
            self.scroll_pos += diff * factor
            still_moving = True
        else:
            self.scroll_pos = self.target_pos
            if self.apps and abs(self.target_pos) > len(self.apps) * 10:
                shift = len(self.apps) * (int(self.target_pos) // len(self.apps))
                self.target_pos -= shift
                self.scroll_pos -= shift

        if self._launch_flash > 0.005:
            self._launch_flash = max(0.0, self._launch_flash - dt * 4.5)
            still_moving = True
        else:
            self._launch_flash = 0.0

        self.queue_draw()
        if not still_moving:
            self._tick_id = 0
            self._last_time_us = None
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _on_clicked(self, _gesture: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        if not self.apps or x > 640:
            return
        for slot, y_top, y_bottom in self._hitboxes:
            if y_top <= y <= y_bottom:
                if slot == int(round(self.target_pos)):
                    item = self.current_item()
                    if item and self.on_activate:
                        self.trigger_launch_flash()
                        self.on_activate(item)
                else:
                    self.target_pos = float(slot)
                    self._ensure_animating()
                    if self.on_focus_change:
                        item = self.current_item()
                        if item:
                            self.on_focus_change(item)
                return

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        self._hitboxes.clear()
        if not self.apps or width <= 0 or height <= 0:
            return

        total = len(self.apps)
        center_y = height * 0.48
        base_x = 76.0
        center_slot = int(math.floor(self.scroll_pos))
        ar, ag, ab = self._accent

        for slot in range(center_slot - 5, center_slot + 7):
            item = self.apps[slot % total]
            d = slot - self.scroll_pos
            abs_d = abs(d)
            if abs_d > 4.6:
                continue

            focus = math.exp(-(d * d) * 4.2)
            extra_gap = 16.0 * (1.0 - math.exp(-abs_d * 2.4))
            y = center_y + d * 44.0 + (extra_gap if d > 0 else -extra_gap if d < 0 else 0.0)

            alpha = max(0.0, 1.0 - (abs_d / 4.4) ** 1.35)
            alpha = alpha * (0.28 + 0.72 * math.exp(-abs_d * 0.55))
            if alpha <= 0.01:
                continue

            launch_boost = 3.5 * self._launch_flash * focus
            font_size = 15.0 + 21.0 * math.exp(-abs_d * 1.15) + launch_boost
            x = base_x + 20.0 * focus

            if focus > 0.04:
                bullet_x = base_x + 4.0
                bullet_r = (4.2 + 1.4 * self._launch_flash) * focus

                glow = cairo.RadialGradient(bullet_x, y, 0.5, bullet_x, y, bullet_r * 3.4)
                glow.add_color_stop_rgba(0.0, ar, ag, ab, 0.52 * focus)
                glow.add_color_stop_rgba(1.0, ar, ag, ab, 0.0)
                cr.set_source(glow)
                cr.arc(bullet_x, y, bullet_r * 3.4, 0, math.tau)
                cr.fill()

                cr.set_source_rgba(1.0, 1.0, 1.0, focus)
                cr.arc(bullet_x, y, bullet_r, 0, math.tau)
                cr.fill()

            layout = PangoCairo.create_layout(cr)
            desc = Pango.FontDescription()
            desc.set_family("DejaVu Sans")
            desc.set_weight(Pango.Weight.SEMIBOLD if focus > 0.45 else Pango.Weight.NORMAL)
            desc.set_absolute_size(int(font_size * Pango.SCALE))
            layout.set_font_description(desc)
            layout.set_text(item["name"], -1)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(int(max(220, min(580, width * 0.62)) * Pango.SCALE))

            ink_w, ink_h = layout.get_pixel_size()
            text_y = y - ink_h / 2.0

            cr.save()
            cr.move_to(x + 1.5, text_y + 2.0)
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.52 * alpha)
            PangoCairo.show_layout(cr, layout)

            cr.move_to(x, text_y)
            brightness = 0.78 + 0.22 * focus
            cr.set_source_rgba(brightness, brightness + 0.02 * (1.0 - focus), 1.0, alpha)
            PangoCairo.show_layout(cr, layout)
            cr.restore()

            badge_text = ""
            if self.split_first_id and item.get("id") == self.split_first_id:
                badge_text = "I"
            elif item.get("badge"):
                badge_text = str(item["badge"])
            elif focus > 0.5 and item.get("category") in ("x86", "windows", "android"):
                badge_text = item["category"].upper()

            if badge_text:
                b_alpha = alpha if badge_text == "I" else focus
                b_layout = PangoCairo.create_layout(cr)
                b_desc = Pango.FontDescription("DejaVu Sans Bold 9")
                b_layout.set_font_description(b_desc)
                b_layout.set_text(badge_text, -1)
                bw, bh = b_layout.get_pixel_size()
                bx = x + ink_w + 14.0
                by = y - bh / 2.0 - 3.0
                cr.save()
                if badge_text == "I":
                    cr.set_source_rgba(ar, ag, ab, 0.30 * b_alpha)
                else:
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.16 * b_alpha)
                cr.rectangle(bx, by, bw + 14.0, bh + 6.0)
                cr.fill()
                cr.move_to(bx + 7.0, by + 3.0)
                cr.set_source_rgba(0.92, 0.97, 1.0, 0.95 * b_alpha)
                PangoCairo.show_layout(cr, b_layout)
                cr.restore()

            self._hitboxes.append((slot, y - max(20.0, ink_h * 0.6), y + max(20.0, ink_h * 0.6)))


class CyberdeckWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, start_login: bool, windowed: bool):
        super().__init__(application=app, title="Cyberdeck Shell")
        self.add_css_class("cyberdeck-window")
        self.set_decorated(windowed)
        if windowed:
            # Native landscape aspect of the 3.5" ST7703 IPS HD panel (720x1280 rotated 90° -> 1280x720)
            self.set_default_size(1280, 720)
        else:
            self.fullscreen()

        self.cfg = load_config()
        self.apps = discover_apps()
        self.split_first_app: Optional[Dict[str, Any]] = None
        self.volume_pct = get_volume_percent()
        self.brightness_pct = get_brightness_percent()
        self.dsi_rotation = get_dsi_rotation()
        self.files_dir = Path.home()
        self.files_pick_mode: Optional[str] = None  # None | "wallpaper" | "avatar"
        self.prev_wallpaper_before_picker = self.cfg.get("wallpaper", "")

        # Login state
        self.login_user_idx = 0
        self.login_buffer = ""
        self.login_error_text = ""
        self.login_row_widgets: List[Gtk.Box] = []

        # Setup Wizard / Field Editor state
        self.wizard_active = False
        self.wizard_step = 0  # 0:name, 1:avatar, 2:user_pass, 3:root_pass, 4:wallpaper
        self.wizard_draft: Dict[str, Any] = {}
        self.editor_mode: Optional[str] = None  # "user_name" | "user_pass" | "root_pass"
        self.editor_return_view = "profile"
        self.editor_buffer = ""

        # Root overlay: wallpaper -> image -> subtle XMB wave -> scrim -> view stack
        self.root_overlay = Gtk.Overlay()
        self.set_child(self.root_overlay)

        self.wallpaper_bg = Gtk.Box()
        self.wallpaper_bg.add_css_class("wallpaper-layer")
        self.wallpaper_bg.set_hexpand(True)
        self.wallpaper_bg.set_vexpand(True)
        self.root_overlay.set_child(self.wallpaper_bg)

        self.wallpaper_picture = Gtk.Picture()
        self.wallpaper_picture.set_content_fit(Gtk.ContentFit.COVER)
        self.wallpaper_picture.set_hexpand(True)
        self.wallpaper_picture.set_vexpand(True)
        self.root_overlay.add_overlay(self.wallpaper_picture)

        self.wave_bg = XmbWaveBackground(self._accent_rgb())
        self.wave_bg.set_visible(bool(self.cfg.get("wave_enabled", True)))
        self.root_overlay.add_overlay(self.wave_bg)

        scrim = Gtk.Box()
        scrim.add_css_class("wallpaper-scrim")
        scrim.set_hexpand(True)
        scrim.set_vexpand(True)
        scrim.set_can_target(False)
        self.root_overlay.add_overlay(scrim)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(260)
        self.root_overlay.add_overlay(self.stack)

        self.all_wheels: List[CyclicMenuWheel] = []

        self._build_login_view()
        self._build_menu_view()
        self._build_settings_view()
        self._build_profile_view()
        self._build_appearance_view()
        self._build_wallpaper_view()
        self._build_avatar_view()
        self._build_editor_view()
        self._build_files_view()
        self._build_preview_view()

        self._apply_wallpaper(self.cfg.get("wallpaper", ""))

        # First-boot setup wizard if system hasn't been configured yet!
        if not self.cfg.get("setup_completed", False):
            self._start_setup_wizard()
        elif start_login and self.cfg.get("require_login", True):
            self._render_login()
            self.stack.set_visible_child_name("login")
        else:
            self.stack.set_visible_child_name("menu")

        scroll_ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll_ctrl.connect("scroll", self._on_scroll)
        self.add_controller(scroll_ctrl)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _accent_rgb(self) -> Tuple[float, float, float]:
        return ACCENTS.get(self.cfg.get("accent", "ice"), ACCENTS["ice"])[1]

    def _apply_theme(self) -> None:
        rgb = self._accent_rgb()
        self.wave_bg.set_accent(rgb)
        self.wave_bg.set_visible(bool(self.cfg.get("wave_enabled", True)))
        for wheel in self.all_wheels:
            wheel.set_accent(rgb)
        self._render_login()

    def _apply_wallpaper(self, path_str: str) -> None:
        if path_str and Path(path_str).is_file():
            self.wallpaper_picture.set_filename(path_str)
            self.wallpaper_picture.set_visible(True)
        else:
            self.wallpaper_picture.set_visible(False)

    def _login_accounts(self) -> List[Dict[str, Any]]:
        u = self.cfg["user"]
        return [
            {
                "role": "user",
                "name": u.get("name") or "user",
                "avatar_type": u.get("avatar_type", "icon"),
                "avatar_value": u.get("avatar_value", "●"),
                "password_hash": u.get("password_hash", ""),
            },
            {
                "role": "root",
                "name": "root",
                "avatar_type": "icon",
                "avatar_value": "@",
                "password_hash": self.cfg["root"].get("password_hash", ""),
            },
        ]

    # ---------------- First-Boot Setup Wizard (OOBE) ----------------
    def _start_setup_wizard(self) -> None:
        self.wizard_active = True
        self.wizard_step = 0
        self.wizard_draft = {
            "user_name": self.cfg["user"].get("name", "user") or "user",
            "avatar_type": self.cfg["user"].get("avatar_type", "icon"),
            "avatar_value": self.cfg["user"].get("avatar_value", "●"),
            "user_pass": "",
            "root_pass": "",
            "wallpaper": self.cfg.get("wallpaper", ""),
        }
        self._show_wizard_step(0)

    def _show_wizard_step(self, step: int) -> None:
        self.wizard_step = step
        if step == 0:
            self._open_editor(
                mode="wizard_user_name",
                step_label="FIRST-TIME SETUP  •  STEP 1 / 5",
                title="Choose your username",
                subtitle="Type your name and press Enter",
                initial_text=self.wizard_draft["user_name"],
                is_password=False,
                avatar=("icon", self.wizard_draft["avatar_value"]),
            )
        elif step == 1:
            self._open_avatar_picker(from_wizard=True)
        elif step == 2:
            self._open_editor(
                mode="wizard_user_pass",
                step_label="FIRST-TIME SETUP  •  STEP 3 / 5",
                title=f"Set password for {self.wizard_draft['user_name']}",
                subtitle="Enter PIN/password (or leave empty for quick login)",
                initial_text=self.wizard_draft["user_pass"],
                is_password=True,
                avatar=(self.wizard_draft["avatar_type"], self.wizard_draft["avatar_value"]),
            )
        elif step == 3:
            self._open_editor(
                mode="wizard_root_pass",
                step_label="FIRST-TIME SETUP  •  STEP 4 / 5",
                title="Set password for root",
                subtitle="Root name and @ icon are fixed; set its password",
                initial_text=self.wizard_draft["root_pass"],
                is_password=True,
                avatar=("icon", "@"),
            )
        elif step == 4:
            self._open_wallpaper_picker(from_wizard=True)

    def _finish_setup_wizard(self) -> None:
        self.cfg["user"]["name"] = self.wizard_draft["user_name"].strip() or "user"
        self.cfg["user"]["avatar_type"] = self.wizard_draft["avatar_type"]
        self.cfg["user"]["avatar_value"] = self.wizard_draft["avatar_value"]
        self.cfg["user"]["password_hash"] = hash_password(self.wizard_draft["user_pass"])
        self.cfg["root"]["password_hash"] = hash_password(self.wizard_draft["root_pass"])
        self.cfg["wallpaper"] = self.wizard_draft["wallpaper"]
        self.cfg["setup_completed"] = True
        save_config(self.cfg)
        self.wizard_active = False
        self._apply_wallpaper(self.cfg["wallpaper"])
        self._render_login()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_visible_child_name("menu")

    # ---------------- Login Screen ----------------
    def _build_login_view(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_halign(Gtk.Align.START)
        outer.add_css_class("login-container")

        self.login_rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        outer.append(self.login_rows_box)

        self.login_error_label = Gtk.Label(label="")
        self.login_error_label.set_halign(Gtk.Align.START)
        self.login_error_label.add_css_class("login-error")
        outer.append(self.login_error_label)

        self.stack.add_named(outer, "login")
        self._render_login()

    def _render_login(self) -> None:
        while (child := self.login_rows_box.get_first_child()) is not None:
            self.login_rows_box.remove(child)
        self.login_row_widgets.clear()

        accounts = self._login_accounts()
        self.login_user_idx %= len(accounts)
        rgb = self._accent_rgb()

        for idx, acc in enumerate(accounts):
            is_active = idx == self.login_user_idx
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            row.set_valign(Gtk.Align.CENTER)
            row.add_css_class("login-row")
            if is_active:
                row.add_css_class("active")

            avatar = AvatarWidget(
                avatar_type=acc["avatar_type"],
                avatar_value=acc["avatar_value"],
                size=74,
                accent_rgb=rgb,
                active=is_active,
            )
            row.append(avatar)

            name_lbl = Gtk.Label(label=f"{acc['name']}:")
            name_lbl.add_css_class("login-username")
            row.append(name_lbl)

            slots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            slots_box.set_valign(Gtk.Align.CENTER)
            typed = self.login_buffer if is_active else ""
            slot_count = max(4, len(typed))
            for i in range(slot_count):
                filled = i < len(typed)
                slot = Gtk.Label(label="•" if filled else " ")
                slot.add_css_class("login-slot")
                if filled:
                    slot.add_css_class("filled")
                slots_box.append(slot)
            row.append(slots_box)

            click = Gtk.GestureClick.new()
            click.connect("pressed", self._on_login_row_clicked, idx)
            row.add_controller(click)

            self.login_rows_box.append(row)
            self.login_row_widgets.append(row)

        self.login_error_label.set_text(self.login_error_text)

    def _shake_active_login_row(self) -> None:
        if not (0 <= self.login_user_idx < len(self.login_row_widgets)):
            return
        row = self.login_row_widgets[self.login_user_idx]
        steps = ["shake-left", "shake-right", "shake-left", "shake-right", ""]

        def apply_step(i: int) -> bool:
            row.remove_css_class("shake-left")
            row.remove_css_class("shake-right")
            if steps[i]:
                row.add_css_class(steps[i])
            if i + 1 < len(steps):
                GLib.timeout_add(55, apply_step, i + 1)
            return GLib.SOURCE_REMOVE

        apply_step(0)

    def _on_login_row_clicked(self, _gesture: Gtk.GestureClick, _n: int, _x: float, _y: float, idx: int) -> None:
        if idx != self.login_user_idx:
            self.login_user_idx = idx
            self.login_buffer = ""
            self.login_error_text = ""
            self._render_login()

    def _submit_login(self) -> None:
        acc = self._login_accounts()[self.login_user_idx]
        if verify_password(self.login_buffer, acc["password_hash"]):
            self.login_buffer = ""
            self.login_error_text = ""
            self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
            self.stack.set_visible_child_name("menu")
        else:
            self.login_error_text = f"Invalid password for {acc['name']}"
            self.login_buffer = ""
            self._render_login()
            self._shake_active_login_row()

    # ---------------- Main Menu ----------------
    def _build_menu_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        initial_idx = min(2, max(0, len(self.apps) - 1))
        self.menu_wheel = CyclicMenuWheel(
            items=self.apps,
            initial_index=initial_idx,
            accent_rgb=self._accent_rgb(),
            on_activate=lambda _item: self._activate_selected(split_trigger=False),
        )
        self.all_wheels.append(self.menu_wheel)
        overlay.set_child(self.menu_wheel)

        self.split_banner = Gtk.Label(label="")
        self.split_banner.set_halign(Gtk.Align.START)
        self.split_banner.set_valign(Gtk.Align.START)
        self.split_banner.add_css_class("split-banner")
        self.split_banner.set_visible(False)
        overlay.add_overlay(self.split_banner)

        self.stack.add_named(overlay, "menu")

    def _update_split_banner(self) -> None:
        if self.split_first_app:
            self.menu_wheel.split_first_id = self.split_first_app.get("id")
            self.split_banner.set_text(
                f"SPLIT I: {self.split_first_app['name']}  →  select Program II (Esc to cancel)"
            )
            self.split_banner.set_visible(True)
        else:
            self.menu_wheel.split_first_id = None
            self.split_banner.set_visible(False)
        self.menu_wheel.queue_draw()

    def _activate_selected(self, split_trigger: bool = False) -> None:
        item = self.menu_wheel.current_item()
        if not item:
            return

        if item.get("exec") == "__settings__":
            self.split_first_app = None
            self._update_split_banner()
            self._open_settings()
            return

        if item.get("exec") == "__files__":
            self.split_first_app = None
            self._update_split_banner()
            self.files_pick_mode = None
            self._open_files(self.files_dir)
            return

        if split_trigger and self.split_first_app is None:
            self.split_first_app = item
            self.menu_wheel.trigger_launch_flash()
            self._update_split_banner()
            return

        if self.split_first_app is not None:
            first = self.split_first_app
            second = item
            self.split_first_app = None
            self._update_split_banner()
            self.menu_wheel.trigger_launch_flash()
            GLib.timeout_add(110, self._launch_split_cb, first, second)
            return

        self.menu_wheel.trigger_launch_flash()
        GLib.timeout_add(110, self._launch_single_cb, item)

    def _launch_single_cb(self, item: Dict[str, Any]) -> bool:
        self._launch_single(item)
        return GLib.SOURCE_REMOVE

    def _launch_split_cb(self, first: Dict[str, Any], second: Dict[str, Any]) -> bool:
        self._launch_split(first, second)
        return GLib.SOURCE_REMOVE

    def _launch_single(self, item: Dict[str, Any]) -> None:
        cmd = item["exec"]
        if has_sway() and wm_helper():
            subprocess.Popen([wm_helper(), "launch", cmd])
        else:
            self._show_preview_single(item)

    def _launch_split(self, first: Dict[str, Any], second: Dict[str, Any]) -> None:
        if has_sway() and wm_helper():
            subprocess.Popen([wm_helper(), "launch-split", first["exec"], second["exec"]])
        else:
            self._show_preview_split(first, second)

    # ---------------- System App: Settings ----------------
    def _settings_items(self) -> List[Dict[str, Any]]:
        uname = self.cfg["user"].get("name", "user")
        hw_badge = get_rk3576_telemetry()
        return [
            {"id": "set:profile", "name": f"Profile ({uname} / root)", "action": "profile", "badge": hw_badge},
            {"id": "set:appearance", "name": "Appearance & Wallpaper", "action": "appearance"},
            {"id": "set:brightness", "name": f"Brightness: {self.brightness_pct}%", "action": "brightness", "badge": "← / →"},
            {"id": "set:volume", "name": f"Volume: {self.volume_pct}%", "action": "volume", "badge": "← / →"},
            {"id": "set:rotation", "name": f"Display Rotation: {self.dsi_rotation}°", "action": "rotation", "badge": "ST7703"},
            {"id": "set:refresh", "name": "Refresh Apps", "action": "refresh"},
            {"id": "set:wizard", "name": "Run Setup Wizard", "action": "wizard"},
            {"id": "set:lock", "name": "Lock Screen", "action": "lock"},
            {"id": "set:reboot", "name": "Reboot", "action": "reboot"},
            {"id": "set:poweroff", "name": "Power Off", "action": "poweroff"},
            {"id": "set:back", "name": "Back", "action": "back"},
        ]

    def _build_settings_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.settings_wheel = CyclicMenuWheel(
            items=self._settings_items(),
            initial_index=0,
            accent_rgb=self._accent_rgb(),
            on_activate=self._on_settings_activate,
        )
        self.all_wheels.append(self.settings_wheel)
        overlay.set_child(self.settings_wheel)

        hdr = Gtk.Label(label="SETTINGS")
        hdr.set_halign(Gtk.Align.START)
        hdr.set_valign(Gtk.Align.START)
        hdr.add_css_class("sysapp-header")
        overlay.add_overlay(hdr)

        hint = Gtk.Label(label="Wheel / ↑↓: navigate   Enter: select   ← / Esc: back")
        hint.set_halign(Gtk.Align.START)
        hint.set_valign(Gtk.Align.END)
        hint.add_css_class("sysapp-hint")
        overlay.add_overlay(hint)

        self.stack.add_named(overlay, "settings")

    def _open_settings(self, slide_right: bool = False) -> None:
        self.volume_pct = get_volume_percent()
        self.brightness_pct = get_brightness_percent()
        self.dsi_rotation = get_dsi_rotation()
        self.settings_wheel.set_items(self._settings_items(), reset_index=0 if not slide_right else None)
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_RIGHT if slide_right else Gtk.StackTransitionType.SLIDE_LEFT
        )
        self.stack.set_visible_child_name("settings")

    def _on_settings_activate(self, item: Dict[str, Any]) -> None:
        action = item.get("action")
        if action == "profile":
            self._open_profile()
        elif action == "appearance":
            self._open_appearance()
        elif action == "brightness":
            step = 10 if self.brightness_pct < 100 else -90
            self.brightness_pct = set_brightness_delta(step, self.brightness_pct)
            self.settings_wheel.set_items(self._settings_items())
        elif action == "volume":
            self.volume_pct = set_volume_delta(5 if self.volume_pct < 100 else -100)
            self.settings_wheel.set_items(self._settings_items())
        elif action == "rotation":
            order = (0, 90, 180, 270)
            nxt = order[(order.index(self.dsi_rotation) + 1) % len(order)] if self.dsi_rotation in order else 90
            self.dsi_rotation = set_dsi_rotation(nxt)
            self.settings_wheel.set_items(self._settings_items())
        elif action == "refresh":
            self.apps = discover_apps()
            self.menu_wheel.set_items(self.apps)
            self._go_menu(slide_right=True)
        elif action == "wizard":
            self._start_setup_wizard()
        elif action == "lock":
            self._go_login()
        elif action == "reboot":
            if has_sway():
                subprocess.Popen(["sh", "-c", "sudo -n systemctl reboot || systemctl reboot"])
            else:
                self._go_menu(slide_right=True)
        elif action == "poweroff":
            if has_sway():
                subprocess.Popen(["sh", "-c", "sudo -n systemctl poweroff || systemctl poweroff"])
            else:
                self._go_menu(slide_right=True)
        elif action == "back":
            self._go_menu(slide_right=True)

    # ---------------- System App: Profile Settings ----------------
    def _profile_items(self) -> List[Dict[str, Any]]:
        u = self.cfg["user"]
        avatar_lbl = Path(u["avatar_value"]).stem if u.get("avatar_type") == "image" else u.get("avatar_value", "●")
        return [
            {"id": "prof:name", "name": f"User Name: {u.get('name', 'user')}", "action": "user_name"},
            {"id": "prof:avatar", "name": f"User Avatar: {avatar_lbl}", "action": "user_avatar"},
            {"id": "prof:upass", "name": "Change User Password", "action": "user_pass"},
            {"id": "prof:rpass", "name": "Change Root Password", "action": "root_pass", "badge": "@ ROOT"},
            {"id": "prof:back", "name": "Back", "action": "back"},
        ]

    def _build_profile_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.profile_wheel = CyclicMenuWheel(
            items=self._profile_items(),
            initial_index=0,
            accent_rgb=self._accent_rgb(),
            on_activate=self._on_profile_activate,
        )
        self.all_wheels.append(self.profile_wheel)
        overlay.set_child(self.profile_wheel)

        hdr = Gtk.Label(label="SETTINGS  •  PROFILE")
        hdr.set_halign(Gtk.Align.START)
        hdr.set_valign(Gtk.Align.START)
        hdr.add_css_class("sysapp-header")
        overlay.add_overlay(hdr)

        hint = Gtk.Label(label="Wheel / ↑↓: navigate   Enter: edit   ← / Esc: back")
        hint.set_halign(Gtk.Align.START)
        hint.set_valign(Gtk.Align.END)
        hint.add_css_class("sysapp-hint")
        overlay.add_overlay(hint)

        self.stack.add_named(overlay, "profile")

    def _open_profile(self, slide_right: bool = False) -> None:
        self.profile_wheel.set_items(self._profile_items(), reset_index=0 if not slide_right else None)
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_RIGHT if slide_right else Gtk.StackTransitionType.SLIDE_LEFT
        )
        self.stack.set_visible_child_name("profile")

    def _on_profile_activate(self, item: Dict[str, Any]) -> None:
        action = item.get("action")
        u = self.cfg["user"]
        if action == "user_name":
            self._open_editor(
                mode="user_name",
                step_label="PROFILE  •  USERNAME",
                title="Change username",
                subtitle="Type new name and press Enter (Esc to cancel)",
                initial_text=u.get("name", "user"),
                is_password=False,
                avatar=(u.get("avatar_type", "icon"), u.get("avatar_value", "●")),
            )
        elif action == "user_avatar":
            self._open_avatar_picker(from_wizard=False)
        elif action == "user_pass":
            self._open_editor(
                mode="user_pass",
                step_label="PROFILE  •  USER PASSWORD",
                title=f"New password for {u.get('name', 'user')}",
                subtitle="Leave empty to disable password, press Enter to save",
                initial_text="",
                is_password=True,
                avatar=(u.get("avatar_type", "icon"), u.get("avatar_value", "●")),
            )
        elif action == "root_pass":
            self._open_editor(
                mode="root_pass",
                step_label="PROFILE  •  ROOT PASSWORD",
                title="New password for root",
                subtitle="Root account (@) password — press Enter to save",
                initial_text="",
                is_password=True,
                avatar=("icon", "@"),
            )
        elif action == "back":
            self._open_settings(slide_right=True)

    # ---------------- System App: Appearance Settings ----------------
    def _appearance_items(self) -> List[Dict[str, Any]]:
        accent_name = ACCENTS.get(self.cfg.get("accent", "ice"), ACCENTS["ice"])[0]
        wave_lbl = "ON" if self.cfg.get("wave_enabled", True) else "OFF"
        login_lbl = "ON" if self.cfg.get("require_login", True) else "OFF"
        return [
            {"id": "app:wallpaper", "name": "Wallpaper", "action": "wallpaper"},
            {"id": "app:accent", "name": f"Accent Color: {accent_name}", "action": "accent", "badge": "← / →"},
            {"id": "app:wave", "name": f"Background Wave: {wave_lbl}", "action": "wave"},
            {"id": "app:login", "name": f"Login Screen: {login_lbl}", "action": "login"},
            {"id": "app:back", "name": "Back", "action": "back"},
        ]

    def _build_appearance_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.appearance_wheel = CyclicMenuWheel(
            items=self._appearance_items(),
            initial_index=0,
            accent_rgb=self._accent_rgb(),
            on_activate=self._on_appearance_activate,
        )
        self.all_wheels.append(self.appearance_wheel)
        overlay.set_child(self.appearance_wheel)

        hdr = Gtk.Label(label="SETTINGS  •  APPEARANCE")
        hdr.set_halign(Gtk.Align.START)
        hdr.set_valign(Gtk.Align.START)
        hdr.add_css_class("sysapp-header")
        overlay.add_overlay(hdr)

        hint = Gtk.Label(label="Wheel / ↑↓: navigate   Enter / ←→: change   Esc: back")
        hint.set_halign(Gtk.Align.START)
        hint.set_valign(Gtk.Align.END)
        hint.add_css_class("sysapp-hint")
        overlay.add_overlay(hint)

        self.stack.add_named(overlay, "appearance")

    def _open_appearance(self, slide_right: bool = False) -> None:
        self.appearance_wheel.set_items(self._appearance_items(), reset_index=0 if not slide_right else None)
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_RIGHT if slide_right else Gtk.StackTransitionType.SLIDE_LEFT
        )
        self.stack.set_visible_child_name("appearance")

    def _cycle_accent(self, step: int = 1) -> None:
        cur = self.cfg.get("accent", "ice")
        idx = (ACCENT_ORDER.index(cur) + step) % len(ACCENT_ORDER) if cur in ACCENT_ORDER else 0
        self.cfg["accent"] = ACCENT_ORDER[idx]
        save_config(self.cfg)
        self._apply_theme()
        self.appearance_wheel.set_items(self._appearance_items())

    def _on_appearance_activate(self, item: Dict[str, Any]) -> None:
        action = item.get("action")
        if action == "wallpaper":
            self._open_wallpaper_picker(from_wizard=False)
        elif action == "accent":
            self._cycle_accent(1)
        elif action == "wave":
            self.cfg["wave_enabled"] = not self.cfg.get("wave_enabled", True)
            save_config(self.cfg)
            self._apply_theme()
            self.appearance_wheel.set_items(self._appearance_items())
        elif action == "login":
            self.cfg["require_login"] = not self.cfg.get("require_login", True)
            save_config(self.cfg)
            self.appearance_wheel.set_items(self._appearance_items())
        elif action == "back":
            self._open_settings(slide_right=True)

    # ---------------- System App: Avatar Picker (100% Wheel / Arrows + Live Circular Preview) ----------------
    def _build_avatar_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.avatar_wheel = CyclicMenuWheel(
            items=[],
            initial_index=0,
            accent_rgb=self._accent_rgb(),
            on_activate=self._on_avatar_activate,
            on_focus_change=self._on_avatar_focus,
        )
        self.all_wheels.append(self.avatar_wheel)
        overlay.set_child(self.avatar_wheel)

        self.avatar_header = Gtk.Label(label="USER AVATAR")
        self.avatar_header.set_halign(Gtk.Align.START)
        self.avatar_header.set_valign(Gtk.Align.START)
        self.avatar_header.add_css_class("sysapp-header")
        overlay.add_overlay(self.avatar_header)

        # Live circular avatar preview on the right side
        preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        preview_box.set_halign(Gtk.Align.END)
        preview_box.set_valign(Gtk.Align.CENTER)
        preview_box.set_margin_end(110)
        self.avatar_preview_widget = AvatarWidget(size=148, accent_rgb=self._accent_rgb(), active=True)
        preview_box.append(self.avatar_preview_widget)
        overlay.add_overlay(preview_box)

        hint = Gtk.Label(label="Wheel / ↑↓: preview avatar   Enter: select   ← / Esc: back")
        hint.set_halign(Gtk.Align.START)
        hint.set_valign(Gtk.Align.END)
        hint.add_css_class("sysapp-hint")
        overlay.add_overlay(hint)

        self.stack.add_named(overlay, "avatar")

    def _open_avatar_picker(self, from_wizard: bool = False) -> None:
        self.avatar_header.set_text(
            "FIRST-TIME SETUP  •  STEP 2 / 5  •  USER AVATAR" if from_wizard else "PROFILE  •  USER AVATAR"
        )
        items: List[Dict[str, Any]] = []
        for label, sym in AVATAR_PRESETS:
            items.append({"id": f"av:{sym}", "name": f"{sym}  {label}", "avatar_type": "icon", "avatar_value": sym})
        for p in discover_images(limit=25):
            items.append({
                "id": f"avimg:{p}",
                "name": p.stem,
                "avatar_type": "image",
                "avatar_value": str(p),
                "badge": "IMG",
            })
        items.append({"id": "av:browse", "name": "Browse Image in Files...", "action": "browse"})
        if not from_wizard:
            items.append({"id": "av:back", "name": "Back", "action": "back"})

        self.avatar_wheel.set_items(items, reset_index=0)
        if items:
            self._on_avatar_focus(items[0])
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_visible_child_name("avatar")

    def _on_avatar_focus(self, item: Dict[str, Any]) -> None:
        if "avatar_type" in item:
            self.avatar_preview_widget.update_avatar(
                item["avatar_type"], item["avatar_value"], accent_rgb=self._accent_rgb(), active=True
            )

    def _on_avatar_activate(self, item: Dict[str, Any]) -> None:
        if item.get("action") == "browse":
            self.files_pick_mode = "avatar"
            self._open_files(Path.home())
            return
        if item.get("action") == "back":
            self._open_profile(slide_right=True)
            return

        if self.wizard_active:
            self.wizard_draft["avatar_type"] = item["avatar_type"]
            self.wizard_draft["avatar_value"] = item["avatar_value"]
            self._show_wizard_step(2)
        else:
            self.cfg["user"]["avatar_type"] = item["avatar_type"]
            self.cfg["user"]["avatar_value"] = item["avatar_value"]
            save_config(self.cfg)
            self._render_login()
            self._open_profile(slide_right=True)

    # ---------------- System App: Wallpaper Picker ----------------
    def _build_wallpaper_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.wallpaper_wheel = CyclicMenuWheel(
            items=[],
            initial_index=0,
            accent_rgb=self._accent_rgb(),
            on_activate=self._on_wallpaper_activate,
            on_focus_change=self._on_wallpaper_focus,
        )
        self.all_wheels.append(self.wallpaper_wheel)
        overlay.set_child(self.wallpaper_wheel)

        self.wallpaper_header = Gtk.Label(label="WALLPAPER")
        self.wallpaper_header.set_halign(Gtk.Align.START)
        self.wallpaper_header.set_valign(Gtk.Align.START)
        self.wallpaper_header.add_css_class("sysapp-header")
        overlay.add_overlay(self.wallpaper_header)

        hint = Gtk.Label(label="Wheel / ↑↓: live preview   Enter: apply   ← / Esc: back")
        hint.set_halign(Gtk.Align.START)
        hint.set_valign(Gtk.Align.END)
        hint.add_css_class("sysapp-hint")
        overlay.add_overlay(hint)

        self.stack.add_named(overlay, "wallpaper")

    def _open_wallpaper_picker(self, from_wizard: bool = False) -> None:
        self.prev_wallpaper_before_picker = self.cfg.get("wallpaper", "")
        self.wallpaper_header.set_text(
            "FIRST-TIME SETUP  •  STEP 5 / 5  •  WALLPAPER" if from_wizard else "APPEARANCE  •  WALLPAPER"
        )
        items: List[Dict[str, Any]] = [
            {"id": "wp:default", "name": "Default Cyberdeck Wave", "path": ""},
        ]
        for p in discover_images(limit=50):
            items.append({"id": f"wp:{p}", "name": p.stem, "path": str(p), "badge": p.suffix.lstrip(".").upper()})
        items.append({"id": "wp:browse", "name": "Browse in Files...", "action": "browse"})
        if not from_wizard:
            items.append({"id": "wp:back", "name": "Back", "action": "back"})

        self.wallpaper_wheel.set_items(items, reset_index=0)
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_visible_child_name("wallpaper")

    def _on_wallpaper_focus(self, item: Dict[str, Any]) -> None:
        if "path" in item:
            self._apply_wallpaper(item["path"])

    def _on_wallpaper_activate(self, item: Dict[str, Any]) -> None:
        if item.get("action") == "browse":
            self._apply_wallpaper(self.prev_wallpaper_before_picker)
            self.files_pick_mode = "wallpaper"
            self._open_files(Path.home())
            return
        if item.get("action") == "back":
            self._apply_wallpaper(self.prev_wallpaper_before_picker)
            self._open_appearance(slide_right=True)
            return

        chosen = item.get("path", "")
        if self.wizard_active:
            self.wizard_draft["wallpaper"] = chosen
            self._finish_setup_wizard()
        else:
            self.cfg["wallpaper"] = chosen
            save_config(self.cfg)
            self._apply_wallpaper(chosen)
            self._open_appearance(slide_right=True)

    # ---------------- Inline Field Editor (Used by Setup Wizard & Profile Edit) ----------------
    def _build_editor_view(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_halign(Gtk.Align.START)
        outer.add_css_class("wizard-container")

        self.editor_step_lbl = Gtk.Label(label="")
        self.editor_step_lbl.set_halign(Gtk.Align.START)
        self.editor_step_lbl.add_css_class("wizard-step")
        outer.append(self.editor_step_lbl)

        self.editor_title_lbl = Gtk.Label(label="")
        self.editor_title_lbl.set_halign(Gtk.Align.START)
        self.editor_title_lbl.add_css_class("wizard-title")
        outer.append(self.editor_title_lbl)

        self.editor_sub_lbl = Gtk.Label(label="")
        self.editor_sub_lbl.set_halign(Gtk.Align.START)
        self.editor_sub_lbl.add_css_class("wizard-subtitle")
        outer.append(self.editor_sub_lbl)

        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        input_row.set_valign(Gtk.Align.CENTER)

        self.editor_avatar = AvatarWidget(size=78, accent_rgb=self._accent_rgb(), active=True)
        input_row.append(self.editor_avatar)

        self.editor_slots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.editor_slots_box.set_valign(Gtk.Align.CENTER)
        input_row.append(self.editor_slots_box)

        self.editor_text_lbl = Gtk.Label(label="")
        self.editor_text_lbl.set_halign(Gtk.Align.START)
        self.editor_text_lbl.add_css_class("wizard-input-text")
        input_row.append(self.editor_text_lbl)

        outer.append(input_row)
        self.stack.add_named(outer, "editor")

    def _open_editor(
        self,
        mode: str,
        step_label: str,
        title: str,
        subtitle: str,
        initial_text: str,
        is_password: bool,
        avatar: Tuple[str, str],
    ) -> None:
        self.editor_mode = mode
        self.editor_buffer = initial_text
        self.editor_is_password = is_password
        self.editor_step_lbl.set_text(step_label)
        self.editor_title_lbl.set_text(title)
        self.editor_sub_lbl.set_text(subtitle)
        self.editor_avatar.update_avatar(avatar[0], avatar[1], accent_rgb=self._accent_rgb(), active=True)
        self._render_editor_input()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_visible_child_name("editor")

    def _render_editor_input(self) -> None:
        if self.editor_is_password:
            self.editor_text_lbl.set_visible(False)
            self.editor_slots_box.set_visible(True)
            while (c := self.editor_slots_box.get_first_child()) is not None:
                self.editor_slots_box.remove(c)
            slot_count = max(4, len(self.editor_buffer))
            for i in range(slot_count):
                filled = i < len(self.editor_buffer)
                lbl = Gtk.Label(label="•" if filled else " ")
                lbl.add_css_class("login-slot")
                if filled:
                    lbl.add_css_class("filled")
                self.editor_slots_box.append(lbl)
        else:
            self.editor_slots_box.set_visible(False)
            self.editor_text_lbl.set_visible(True)
            self.editor_text_lbl.set_text((self.editor_buffer or "") + "▏")

    def _submit_editor(self) -> None:
        mode = self.editor_mode
        val = self.editor_buffer
        if mode == "wizard_user_name":
            self.wizard_draft["user_name"] = val.strip() or "user"
            self._show_wizard_step(1)
        elif mode == "wizard_user_pass":
            self.wizard_draft["user_pass"] = val
            self._show_wizard_step(3)
        elif mode == "wizard_root_pass":
            self.wizard_draft["root_pass"] = val
            self._show_wizard_step(4)
        elif mode == "user_name":
            self.cfg["user"]["name"] = val.strip() or "user"
            save_config(self.cfg)
            self._render_login()
            self._open_profile(slide_right=True)
        elif mode == "user_pass":
            self.cfg["user"]["password_hash"] = hash_password(val)
            save_config(self.cfg)
            self._open_profile(slide_right=True)
        elif mode == "root_pass":
            self.cfg["root"]["password_hash"] = hash_password(val)
            save_config(self.cfg)
            self._open_profile(slide_right=True)

    # ---------------- System App: Files ----------------
    def _build_files_view(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.files_wheel = CyclicMenuWheel(
            items=[],
            initial_index=0,
            accent_rgb=self._accent_rgb(),
            on_activate=self._on_files_activate,
        )
        self.all_wheels.append(self.files_wheel)
        overlay.set_child(self.files_wheel)

        self.files_header = Gtk.Label(label="FILES")
        self.files_header.set_halign(Gtk.Align.START)
        self.files_header.set_valign(Gtk.Align.START)
        self.files_header.add_css_class("sysapp-header")
        overlay.add_overlay(self.files_header)

        hint = Gtk.Label(label="Wheel / ↑↓: scroll   Enter / →: open   ← / Backspace: up   Esc: back")
        hint.set_halign(Gtk.Align.START)
        hint.set_valign(Gtk.Align.END)
        hint.add_css_class("sysapp-hint")
        overlay.add_overlay(hint)

        self.stack.add_named(overlay, "files")

    def _open_files(self, directory: Path) -> None:
        target = directory if directory.is_dir() else Path.home()
        self.files_dir = target.resolve()
        prefix = "PICK AVATAR" if self.files_pick_mode == "avatar" else "PICK WALLPAPER" if self.files_pick_mode == "wallpaper" else "FILES"
        self.files_header.set_text(f"{prefix}  •  {self.files_dir}")

        items: List[Dict[str, Any]] = []
        if self.files_dir.parent != self.files_dir:
            items.append({"id": "file:..", "name": "..", "path": str(self.files_dir.parent), "kind": "dir", "badge": "UP"})

        try:
            entries = sorted(self.files_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError:
            entries = []

        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                items.append({"id": f"file:{entry}", "name": f"{entry.name}/", "path": str(entry), "kind": "dir", "badge": "DIR"})
            else:
                ext = entry.suffix.lower()
                if self.files_pick_mode in ("avatar", "wallpaper") and ext not in IMAGE_EXTS:
                    continue
                badge = "EXE" if ext == ".exe" else "IMG" if ext in IMAGE_EXTS else ext.lstrip(".").upper()[:4]
                items.append({"id": f"file:{entry}", "name": entry.name, "path": str(entry), "kind": "file", "badge": badge})

        if not items:
            items.append({"id": "file:empty", "name": "(empty folder)", "kind": "none"})

        self.files_wheel.set_items(items, reset_index=0)
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
        self.stack.set_visible_child_name("files")

    def _on_files_activate(self, item: Dict[str, Any]) -> None:
        kind = item.get("kind")
        path_str = item.get("path", "")
        if kind == "dir" and path_str:
            self._open_files(Path(path_str))
            return
        if kind == "file" and path_str:
            p = Path(path_str)
            ext = p.suffix.lower()
            if self.files_pick_mode == "avatar" and ext in IMAGE_EXTS:
                self.files_pick_mode = None
                if self.wizard_active:
                    self.wizard_draft["avatar_type"] = "image"
                    self.wizard_draft["avatar_value"] = str(p)
                    self._show_wizard_step(2)
                else:
                    self.cfg["user"]["avatar_type"] = "image"
                    self.cfg["user"]["avatar_value"] = str(p)
                    save_config(self.cfg)
                    self._render_login()
                    self._open_profile(slide_right=True)
                return
            if self.files_pick_mode == "wallpaper" and ext in IMAGE_EXTS:
                self.files_pick_mode = None
                if self.wizard_active:
                    self.wizard_draft["wallpaper"] = str(p)
                    self._finish_setup_wizard()
                else:
                    self.cfg["wallpaper"] = str(p)
                    save_config(self.cfg)
                    self._apply_wallpaper(str(p))
                    self._open_appearance(slide_right=True)
                return

            if ext in IMAGE_EXTS:
                self.cfg["wallpaper"] = str(p)
                save_config(self.cfg)
                self._apply_wallpaper(str(p))
                self.files_wheel.trigger_launch_flash()
            elif ext == ".exe":
                self._launch_single({"name": p.stem, "exec": f"/usr/local/bin/cyberdeck-exe-runner \"{p}\""})
            elif os.access(p, os.X_OK):
                self._launch_single({"name": p.stem, "exec": f"\"{p}\""})
            else:
                self._launch_single({"name": p.name, "exec": f"xdg-open \"{p}\""})

    # ---------------- Navigation Helpers ----------------
    def _go_login(self) -> None:
        self.login_buffer = ""
        self.login_error_text = ""
        self._render_login()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_RIGHT)
        self.stack.set_visible_child_name("login")

    def _go_menu(self, slide_right: bool = False) -> None:
        self.stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_RIGHT if slide_right else Gtk.StackTransitionType.CROSSFADE
        )
        self.stack.set_visible_child_name("menu")

    # ---------------- Desktop Preview View ----------------
    def _build_preview_view(self) -> None:
        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.preview_box.set_hexpand(True)
        self.preview_box.set_vexpand(True)
        self.stack.add_named(self.preview_box, "preview")

    def _make_preview_pane(self, title: str, subtitle: str) -> Gtk.Box:
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        pane.set_hexpand(True)
        pane.set_vexpand(True)
        pane.set_valign(Gtk.Align.FILL)
        pane.set_halign(Gtk.Align.FILL)
        pane.add_css_class("preview-app-pane")

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        inner.set_valign(Gtk.Align.CENTER)
        inner.set_halign(Gtk.Align.CENTER)
        inner.set_vexpand(True)

        lbl = Gtk.Label(label=title)
        lbl.add_css_class("preview-app-title")
        sub = Gtk.Label(label=subtitle)
        sub.add_css_class("preview-app-sub")
        hint = Gtk.Label(label="Press F12 or Esc to simulate physical Close button")
        hint.add_css_class("preview-app-sub")

        inner.append(lbl)
        inner.append(sub)
        inner.append(hint)
        pane.append(inner)
        return pane

    def _show_preview_single(self, item: Dict[str, Any]) -> None:
        while (c := self.preview_box.get_first_child()) is not None:
            self.preview_box.remove(c)
        self.preview_box.append(
            self._make_preview_pane(item["name"], f"Fullscreen (0% chrome) • cmd: {item['exec']}")
        )
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_visible_child_name("preview")

    def _show_preview_split(self, first: Dict[str, Any], second: Dict[str, Any]) -> None:
        while (c := self.preview_box.get_first_child()) is not None:
            self.preview_box.remove(c)
        self.preview_box.append(self._make_preview_pane(f"Program I: {first['name']}", first["exec"]))
        div = Gtk.Box()
        div.add_css_class("preview-split-divider")
        self.preview_box.append(div)
        self.preview_box.append(self._make_preview_pane(f"Program II: {second['name']}", second["exec"]))
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_visible_child_name("preview")

    # ---------------- Unified Wheel / Rotary Encoder + Arrow Keys Input ----------------
    def _wheel_for_view(self, view: Optional[str]) -> Optional[CyclicMenuWheel]:
        return {
            "menu": self.menu_wheel,
            "settings": self.settings_wheel,
            "profile": self.profile_wheel,
            "appearance": self.appearance_wheel,
            "wallpaper": self.wallpaper_wheel,
            "avatar": self.avatar_wheel,
            "files": self.files_wheel,
        }.get(view or "")

    def _on_scroll(self, _ctrl: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        view = self.stack.get_visible_child_name()
        step = 1 if dy > 0 else -1
        wheel = self._wheel_for_view(view)
        if wheel is not None:
            wheel.move(step)
            return True
        if view == "login":
            accounts = self._login_accounts()
            self.login_user_idx = (self.login_user_idx + step) % len(accounts)
            self.login_buffer = ""
            self.login_error_text = ""
            self._render_login()
            return True
        return False

    def _on_key_pressed(self, _ctrl: Gtk.EventControllerKey, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        view = self.stack.get_visible_child_name()

        if view == "preview":
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_F12, Gdk.KEY_Close):
                self._go_menu()
                return True
            return False

        if view == "editor":
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self._submit_editor()
                return True
            if keyval == Gdk.KEY_BackSpace:
                self.editor_buffer = self.editor_buffer[:-1]
                self._render_editor_input()
                return True
            if keyval == Gdk.KEY_Escape:
                if self.wizard_active:
                    if self.wizard_step > 0:
                        self._show_wizard_step(self.wizard_step - 1)
                    elif self.cfg.get("setup_completed"):
                        self.wizard_active = False
                        self._open_settings(slide_right=True)
                else:
                    self._open_profile(slide_right=True)
                return True
            uni = Gdk.keyval_to_unicode(keyval)
            if uni and chr(uni).isprintable():
                self.editor_buffer += chr(uni)
                self._render_editor_input()
                return True
            return False

        if view == "settings":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.settings_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
                cur = self.settings_wheel.current_item()
                if cur and cur.get("action") == "brightness":
                    self.brightness_pct = set_brightness_delta(10 if keyval == Gdk.KEY_Right else -10, self.brightness_pct)
                    self.settings_wheel.set_items(self._settings_items())
                    return True
                if cur and cur.get("action") == "volume":
                    self.volume_pct = set_volume_delta(5 if keyval == Gdk.KEY_Right else -5)
                    self.settings_wheel.set_items(self._settings_items())
                    return True
                if cur and cur.get("action") == "rotation":
                    order = (0, 90, 180, 270)
                    step = 1 if keyval == Gdk.KEY_Right else -1
                    nxt = order[(order.index(self.dsi_rotation) + step) % len(order)] if self.dsi_rotation in order else 90
                    self.dsi_rotation = set_dsi_rotation(nxt)
                    self.settings_wheel.set_items(self._settings_items())
                    return True
                if keyval == Gdk.KEY_Left:
                    self._go_menu(slide_right=True)
                    return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                cur = self.settings_wheel.current_item()
                if cur:
                    self.settings_wheel.trigger_launch_flash()
                    self._on_settings_activate(cur)
                return True
            if keyval == Gdk.KEY_Escape:
                self._go_menu(slide_right=True)
                return True
            return False

        if view == "profile":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.profile_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Right):
                cur = self.profile_wheel.current_item()
                if cur:
                    self.profile_wheel.trigger_launch_flash()
                    self._on_profile_activate(cur)
                return True
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_Left):
                self._open_settings(slide_right=True)
                return True
            return False

        if view == "appearance":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.appearance_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
                cur = self.appearance_wheel.current_item()
                if cur and cur.get("action") == "accent":
                    self._cycle_accent(1 if keyval == Gdk.KEY_Right else -1)
                    return True
                if keyval == Gdk.KEY_Left:
                    self._open_settings(slide_right=True)
                    return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                cur = self.appearance_wheel.current_item()
                if cur:
                    self.appearance_wheel.trigger_launch_flash()
                    self._on_appearance_activate(cur)
                return True
            if keyval == Gdk.KEY_Escape:
                self._open_settings(slide_right=True)
                return True
            return False

        if view == "avatar":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.avatar_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                cur = self.avatar_wheel.current_item()
                if cur:
                    self._on_avatar_activate(cur)
                return True
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_Left):
                if self.wizard_active:
                    self._show_wizard_step(0)
                else:
                    self._open_profile(slide_right=True)
                return True
            return False

        if view == "wallpaper":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.wallpaper_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                cur = self.wallpaper_wheel.current_item()
                if cur:
                    self._on_wallpaper_activate(cur)
                return True
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_Left):
                self._apply_wallpaper(self.prev_wallpaper_before_picker)
                if self.wizard_active:
                    self._show_wizard_step(3)
                else:
                    self._open_appearance(slide_right=True)
                return True
            return False

        if view == "files":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.files_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Right):
                cur = self.files_wheel.current_item()
                if cur:
                    self.files_wheel.trigger_launch_flash()
                    self._on_files_activate(cur)
                return True
            if keyval in (Gdk.KEY_Left, Gdk.KEY_BackSpace):
                if self.files_dir.parent != self.files_dir:
                    self._open_files(self.files_dir.parent)
                else:
                    self._exit_files()
                return True
            if keyval == Gdk.KEY_Escape:
                self._exit_files()
                return True
            return False

        if view == "login":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Tab):
                step = -1 if keyval == Gdk.KEY_Up else 1
                accounts = self._login_accounts()
                self.login_user_idx = (self.login_user_idx + step) % len(accounts)
                self.login_buffer = ""
                self.login_error_text = ""
                self._render_login()
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self._submit_login()
                return True
            if keyval == Gdk.KEY_BackSpace:
                self.login_buffer = self.login_buffer[:-1]
                self._render_login()
                return True
            uni = Gdk.keyval_to_unicode(keyval)
            if uni and chr(uni).isprintable():
                self.login_buffer += chr(uni)
                self.login_error_text = ""
                self._render_login()
                return True
            return False

        if view == "menu":
            if keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                self.menu_wheel.move(-1 if keyval == Gdk.KEY_Up else 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                is_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
                self._activate_selected(split_trigger=is_shift)
                return True
            if keyval in (Gdk.KEY_Right, Gdk.KEY_s, Gdk.KEY_S):
                self._activate_selected(split_trigger=True)
                return True
            if keyval == Gdk.KEY_Escape:
                if self.split_first_app is not None:
                    self.split_first_app = None
                    self._update_split_banner()
                    return True
                return False
        return False

    def _exit_files(self) -> None:
        mode = self.files_pick_mode
        self.files_pick_mode = None
        if mode == "avatar":
            self._open_avatar_picker(from_wizard=self.wizard_active)
        elif mode == "wallpaper":
            self._open_wallpaper_picker(from_wizard=self.wizard_active)
        else:
            self._go_menu(slide_right=True)


class CyberdeckApp(Gtk.Application):
    def __init__(self, start_login: bool, windowed: bool):
        super().__init__(application_id="org.cyberdeck.shell", flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.start_login = start_login
        self.windowed = windowed

    def do_activate(self) -> None:
        css = Gtk.CssProvider()
        css.load_from_path(str(SHELL_DIR / "style.css"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        win = CyberdeckWindow(self, start_login=self.start_login, windowed=self.windowed)
        win.present()


def main() -> None:
    parser = argparse.ArgumentParser(description="Cyberdeck OS Graphical Shell")
    parser.add_argument("--no-login", action="store_true", help="Skip login screen and open menu directly")
    parser.add_argument("--windowed", action="store_true", help="Run in a 1280x720 window (ST7703 HD aspect preview)")
    args, unknown = parser.parse_known_args()

    app = CyberdeckApp(start_login=not args.no_login, windowed=args.windowed)
    sys.exit(app.run([sys.argv[0], *unknown]))


if __name__ == "__main__":
    main()

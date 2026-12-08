#!/usr/bin/env python3
"""
Cyberdeck Enclosure v4 — Parametric Multi-Part 3D CAD Generator (SolidCraft CLI)

Matches the routed 4-layer PCB (Cyberdeck-Board Rev 1.2, 85.0 x 105.0 x 1.0 mm)
and APTUS DBT035GEC20M043A 3.5" IPS display (87.01 x 51.32 x 3.37 mm).

Coordinate system (identical to generate_board.py & Case v2/v3):
  - X: [-47.0 .. +47.0] mm  (94.0 mm width)
  - Y: [-42.5 .. +72.5] mm  (115.0 mm height)
  - Z: [  0.0 .. +17.0] mm  (17.0 mm thickness; Z=0 is back face, Z=17 is front face)
  - PCB sits at Z = [8.4 .. 9.4] mm (B.Cu = 8.4, F.Cu = 9.4 = split plane)

Generates:
  - Cyberdeck_Case_v4_Assembly.{sc,step,3mf}
  - 01_Case_Top.{step,stl}
  - 02_Case_Bottom.{step,stl}
  - 03_Keycaps_55.{step,stl} + 03b_Keycaps_Tray.{step,stl}
  - 04_Bumpers_LMB_RMB.{step,stl}
  - 05_Scroll_Wheel.{step,stl}
  - 06_Side_Buttons_Close_Menu.{step,stl}
  - 07_PSP_Stick_Cap.{step,stl}
  - 08_GPIO_Cover.{step,stl}
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

OUT_DIR = Path(__file__).resolve().parent

# =============================================================================
# 1. Exact Mechanical Dimensions (verified against Cyberdeck-Board.kicad_pcb)
# =============================================================================
OUTER_X1, OUTER_X2 = -47.0, 47.0   # 94.0 mm
OUTER_Y1, OUTER_Y2 = -42.5, 72.5   # 115.0 mm
OUTER_R = 5.0

Z_BOTTOM = 0.0
Z_FLOOR = 1.6          # Back shell floor thickness
Z_PCB_BOT = 8.4        # B.Cu surface (6.8 mm cavity below PCB for CM5 / M.2 / LiPo)
Z_PCB_TOP = 9.4        # F.Cu surface = Top/Bottom shell split plane
Z_LIP_TOP = 10.6       # Mating alignment lip height (1.2 mm)
Z_DECK_BOT = 15.2      # Underside of front keyboard deck (1.8 mm deck)
Z_DISP_CEIL = 15.4     # Underside of front display bezel (1.6 mm bezel)
Z_TOP = 17.0           # Front face of case

# 4x M2 case closure screws (completely clear of 85x105 PCB, GPIO, USB-C, keys)
SCREW_HOLES = [
    (-32.0, 70.3),
    (32.0, 70.3),
    (-32.0, -40.3),
    (32.0, -40.3),
]

# Exact 55-key layout from Cyberdeck-Board/generate_board.py
KEY_ROWS: List[Tuple[float, float, List[Tuple[float, float]]]] = [
    (-7.8, -2.0, [(-40.0, -34.8)] + [(-34.0 + i * 6.0, -34.0 + i * 6.0 + 5.2) for i in range(10)] + [(26.0, 40.0)]),
    (-14.6, -8.8, [(-40.0, -33.3)] + [(-32.5 + i * 6.0, -32.5 + i * 6.0 + 5.2) for i in range(10)] + [(27.5, 40.0)]),
    (-21.4, -15.6, [(-40.0, -31.8)] + [(-31.0 + i * 6.0, -31.0 + i * 6.0 + 5.2) for i in range(10)] + [(29.0, 40.0)]),
    (-28.2, -22.4, [(-40.0, -32.0)] + [(-31.2 + i * 6.0, -31.2 + i * 6.0 + 5.2) for i in range(12)]),
    (-35.0, -29.2, [(-40.0, -33.3), (-32.5, -25.8), (-25.0, -18.3), (-17.5, -10.8), (-10.0, 28.8), (29.6, 40.0)]),
]

# Display APTUS DBT035GEC20M043A (87.01 x 51.32 x 3.37 mm, active 78.72 x 43.20 mm)
DISP_CY = 41.5
DISP_POCKET_W, DISP_POCKET_H = 87.6, 51.9
DISP_WIN_W, DISP_WIN_H = 79.6, 44.0

# Controls (exact PCB coordinates)
PSP_CX, PSP_CY = -34.0, 9.5
ENC_CY, ENC_CZ = 7.5, 13.0
LMB_CX, LMB_CY = -30.8, 43.0
RMB_CX, RMB_CY = 30.8, 43.0
CLOSE_CY, MENU_CY = 28.0, 36.0
SIDE_BTN_CZ = 11.1
USBC_CZ = 6.8


# =============================================================================
# 2. SolidCraft Command Builder Helpers
# =============================================================================
class ScriptBuilder:
    def __init__(self) -> None:
        self.steps: List[Dict[str, Any]] = []
        self._sk_idx = 0

    def cmd(self, command: str, **params: Any) -> None:
        self.steps.append({"command": command, "params": params})

    def next_sketch(self, prefix: str = "sk") -> str:
        self._sk_idx += 1
        return f"{prefix}_{self._sk_idx}"

    def sketch_xy(self, name: str, z: float = 0.0) -> str:
        if z == 0.0:
            self.cmd("sketch.create", plane="XY", name=name)
        else:
            self.cmd("sketch.create", plane="XY", offset=z, name=name)
        return name

    def sketch_xz(self, name: str, y: float = 0.0) -> str:
        # On XZ plane: sketch +x = world +X, sketch +y = world -Z, normal = world +Y
        if y == 0.0:
            self.cmd("sketch.create", plane="XZ", name=name)
        else:
            self.cmd("sketch.create", plane="XZ", offset=y, name=name)
        return name

    def sketch_yz(self, name: str, x: float = 0.0) -> str:
        # On YZ plane: sketch +x = world +Y, sketch +y = world +Z, normal = world +X
        if x == 0.0:
            self.cmd("sketch.create", plane="YZ", name=name)
        else:
            self.cmd("sketch.create", plane="YZ", offset=x, name=name)
        return name

    def rrect(self, x1: float, y1: float, x2: float, y2: float, r: float) -> None:
        r_safe = min(r, (x2 - x1) * 0.45, (y2 - y1) * 0.45)
        if r_safe < 0.05:
            self.cmd("sketch.rectangle.two_point", p0=[x1, y1], p1=[x2, y2])
        else:
            self.cmd("sketch.rectangle.rounded", p0=[x1, y1], p1=[x2, y2], radius=round(r_safe, 4))

    def rect(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.cmd("sketch.rectangle.two_point", p0=[x1, y1], p1=[x2, y2])

    def circle(self, cx: float, cy: float, d: float) -> None:
        self.cmd("sketch.circle.center", center=[cx, cy], diameter=d)

    def finish(self) -> None:
        self.cmd("sketch.finish")

    def extrude_new(self, sketch: str, dist: float, body_name: str, start_offset: float = 0.0) -> None:
        p: Dict[str, Any] = {"sketch": sketch, "distance": dist, "operation": "new", "body_name": body_name}
        if start_offset != 0.0:
            p["start_offset"] = start_offset
        self.cmd("solid.extrude", **p)

    def extrude_join(self, sketch: str, dist: float, target: str, start_offset: float = 0.0) -> None:
        p: Dict[str, Any] = {"sketch": sketch, "distance": dist, "operation": "join", "targets": [target]}
        if start_offset != 0.0:
            p["start_offset"] = start_offset
        self.cmd("solid.extrude", **p)

    def extrude_cut(self, sketch: str, dist: float, target: str, start_offset: float = 0.0) -> None:
        p: Dict[str, Any] = {"sketch": sketch, "distance": dist, "operation": "cut", "targets": [target]}
        if start_offset != 0.0:
            p["start_offset"] = start_offset
        self.cmd("solid.extrude", **p)

    def chamfer_loop(self, body: str, edge_pt: List[float], dist: float) -> None:
        self.cmd("solid.chamfer", body=body, edges=[edge_pt], distance=dist, tangent_chain=True)


# =============================================================================
# 3. Part Builders
# =============================================================================
def build_case_bottom(sb: ScriptBuilder) -> None:
    body = "Case_Bottom"

    # 1. Outer shell base: Z = 0.0 .. 9.4 mm
    sk = sb.sketch_xy(sb.next_sketch("bot_outer"), Z_BOTTOM)
    sb.rrect(OUTER_X1, OUTER_Y1, OUTER_X2, OUTER_Y2, OUTER_R)
    sb.finish()
    sb.extrude_new(sk, Z_PCB_TOP - Z_BOTTOM, body)

    # 2. Mating alignment lip: Z = 9.4 .. 10.6 mm (inset from walls so 4 screw bosses stay solid)
    sk = sb.sketch_xy(sb.next_sketch("bot_lip"), Z_PCB_TOP)
    sb.rrect(-44.3, -38.9, 44.3, 68.9, 2.2)
    sb.finish()
    sb.extrude_join(sk, Z_LIP_TOP - Z_PCB_TOP, body)

    # 3. PCB pocket cut: Z = 8.4 .. 11.2 mm (clears 85.0 x 105.0 mm PCB + hollows out mating lip)
    sk = sb.sketch_xy(sb.next_sketch("bot_pcb_pocket"), Z_PCB_BOT)
    sb.rrect(-42.9, -37.9, 42.9, 67.9, 1.0)
    sb.finish()
    sb.extrude_cut(sk, 3.0, body)

    # 4. Lower internal cavity: Z = 1.6 .. 8.4 mm (leaves 1.6 mm perimeter PCB support shelf!)
    sk = sb.sketch_xy(sb.next_sketch("bot_cav"), Z_FLOOR)
    sb.rrect(-41.2, -36.2, 41.2, 66.2, 2.0)
    sb.finish()
    sb.extrude_cut(sk, Z_PCB_BOT - Z_FLOOR + 0.1, body)

    # 5. Rear LMB / RMB bumper cutouts through back floor (SW_LMB / SW_RMB at ±30.8, 43.0)
    sk = sb.sketch_xy(sb.next_sketch("bot_bumpers"), -0.5)
    for cx in (LMB_CX, RMB_CX):
        sb.rrect(cx - 12.4, LMB_CY - 5.4, cx + 12.4, LMB_CY + 5.4, 3.0)
    sb.finish()
    sb.extrude_cut(sk, Z_FLOOR + 1.0, body)

    # 6. Cooling ventilation slots over BPi-CM5 Pro (RK3576 SoC)
    sk = sb.sketch_xy(sb.next_sketch("bot_vents"), -0.5)
    for i in range(6):
        vy = 30.0 + i * 4.5
        sb.rrect(-13.0, vy - 1.0, 13.0, vy + 1.0, 0.9)
    sb.finish()
    sb.extrude_cut(sk, Z_FLOOR + 1.0, body)

    # 7. 4x M2 screw clearance holes (Ø2.2 mm) + counterbores (Ø3.8 mm, depth 2.2 mm)
    sk = sb.sketch_xy(sb.next_sketch("bot_screw_clr"), -0.5)
    for sx, sy in SCREW_HOLES:
        sb.circle(sx, sy, 2.2)
    sb.finish()
    sb.extrude_cut(sk, Z_PCB_TOP + 1.0, body)

    sk = sb.sketch_xy(sb.next_sketch("bot_screw_cb"), -0.5)
    for sx, sy in SCREW_HOLES:
        sb.circle(sx, sy, 3.8)
    sb.finish()
    sb.extrude_cut(sk, 2.7, body)

    # 8. Bottom-edge USB-C cutout (XZ plane: sketch_x = X, sketch_y = -Z)
    #    Pill 10.4 x 4.4 mm centered at X = 0, Z = 6.8 (sketch_y = -6.8)
    sk = sb.sketch_xz(sb.next_sketch("bot_usbc"), OUTER_Y1 - 1.0)
    sb.rrect(-5.2, -(USBC_CZ + 2.2), 5.2, -(USBC_CZ - 2.2), 2.0)
    sb.finish()
    sb.extrude_cut(sk, 8.0, body)

    # 9. Top-edge GPIO 1x12 header cutout (XZ plane at Y = 64.0 .. 73.5)
    #    X = [-16.3 .. +16.3], Z = [5.0 .. 11.0] (clears lip too)
    sk = sb.sketch_xz(sb.next_sketch("bot_gpio"), 64.0)
    sb.rrect(-16.3, -11.0, 16.3, -5.0, 0.8)
    sb.finish()
    sb.extrude_cut(sk, 10.0, body)

    # 10. Right-edge Scroll Wheel lower cutout (YZ plane: sketch_x = Y, sketch_y = Z)
    sk = sb.sketch_yz(sb.next_sketch("bot_scroll"), 39.5)
    sb.rrect(ENC_CY - 8.3, 5.2, ENC_CY + 8.3, 11.2, 1.0)
    sb.finish()
    sb.extrude_cut(sk, 9.0, body)

    # 11. Left-edge relief in mating lip for Close / Menu buttons
    sk = sb.sketch_yz(sb.next_sketch("bot_side_lip"), -45.5)
    sb.rect(CLOSE_CY - 3.5, Z_PCB_TOP - 0.1, MENU_CY + 3.5, Z_LIP_TOP + 0.5)
    sb.finish()
    sb.extrude_cut(sk, 4.0, body)

    # 12. Outer bottom edge chamfer (0.8 mm)
    sb.chamfer_loop(body, [0.0, OUTER_Y1, Z_BOTTOM], 0.8)


def build_case_top(sb: ScriptBuilder) -> None:
    body = "Case_Top"

    # 1. Outer shell top half: Z = 9.4 .. 17.0 mm
    sk = sb.sketch_xy(sb.next_sketch("top_outer"), Z_PCB_TOP)
    sb.rrect(OUTER_X1, OUTER_Y1, OUTER_X2, OUTER_Y2, OUTER_R)
    sb.finish()
    sb.extrude_new(sk, Z_TOP - Z_PCB_TOP, body)

    # 2. Mating rabbet groove (receives Case_Bottom lip with 0.2 mm radial clearance)
    sk = sb.sketch_xy(sb.next_sketch("top_rabbet"), Z_PCB_TOP - 0.1)
    sb.rrect(-44.5, -39.1, 44.5, 69.1, 2.3)
    sb.finish()
    sb.extrude_cut(sk, (Z_LIP_TOP - Z_PCB_TOP) + 0.3, body)

    # 3. Keyboard & lower electronics cavity: Z = 9.4 .. 15.2 mm
    sk = sb.sketch_xy(sb.next_sketch("top_kbd_cav"), Z_PCB_TOP - 0.1)
    sb.rrect(-42.9, -37.9, 42.9, 15.6, 1.0)
    sb.finish()
    sb.extrude_cut(sk, (Z_DECK_BOT - Z_PCB_TOP) + 0.1, body)

    # 4. Display internal pocket (87.6 x 51.9 mm centered at Y = 41.5, Z = 9.4 .. 15.4 mm)
    sk = sb.sketch_xy(sb.next_sketch("top_disp_pocket"), Z_PCB_TOP - 0.1)
    sb.rrect(
        -DISP_POCKET_W / 2.0,
        DISP_CY - DISP_POCKET_H / 2.0,
        DISP_POCKET_W / 2.0,
        DISP_CY + DISP_POCKET_H / 2.0,
        1.2,
    )
    sb.finish()
    sb.extrude_cut(sk, (Z_DISP_CEIL - Z_PCB_TOP) + 0.1, body)

    # 5. Display front viewing window (79.6 x 44.0 mm centered at Y = 41.5)
    sk = sb.sketch_xy(sb.next_sketch("top_disp_win"), Z_DISP_CEIL - 0.5)
    sb.rrect(
        -DISP_WIN_W / 2.0,
        DISP_CY - DISP_WIN_H / 2.0,
        DISP_WIN_W / 2.0,
        DISP_CY + DISP_WIN_H / 2.0,
        1.2,
    )
    sb.finish()
    sb.extrude_cut(sk, (Z_TOP - Z_DISP_CEIL) + 1.0, body)

    # 6. 55 precision keycap cutouts through front deck (exact generate_board.py layout)
    sk = sb.sketch_xy(sb.next_sketch("top_keys"), Z_DECK_BOT - 0.5)
    for y1, y2, keys in KEY_ROWS:
        for x1, x2 in keys:
            sb.rrect(x1, y1, x2, y2, 0.8)
    sb.finish()
    sb.extrude_cut(sk, (Z_TOP - Z_DECK_BOT) + 1.0, body)

    # 7. PSP 2000 stick circular cutout (Ø16.5 mm at X = -34.0, Y = 9.5)
    sk = sb.sketch_xy(sb.next_sketch("top_psp"), Z_DECK_BOT - 0.5)
    sb.circle(PSP_CX, PSP_CY, 16.5)
    sb.finish()
    sb.extrude_cut(sk, (Z_TOP - Z_DECK_BOT) + 1.0, body)

    # 8. Right-edge Scroll Wheel cutout (Y = 7.5, Z = 9.0 .. 17.5)
    sk = sb.sketch_yz(sb.next_sketch("top_scroll"), 39.5)
    sb.rrect(ENC_CY - 8.3, Z_PCB_TOP - 0.5, ENC_CY + 8.3, Z_TOP + 0.5, 1.0)
    sb.finish()
    sb.extrude_cut(sk, 9.0, body)

    # 9. Left-edge Close & Menu side button cutouts (Y = 28.0 & 36.0, Z = 9.6 .. 12.6)
    sk = sb.sketch_yz(sb.next_sketch("top_side_btns"), OUTER_X1 - 1.0)
    for cy in (CLOSE_CY, MENU_CY):
        sb.rrect(cy - 2.8, SIDE_BTN_CZ - 1.5, cy + 2.8, SIDE_BTN_CZ + 1.5, 0.7)
    sb.finish()
    sb.extrude_cut(sk, 6.0, body)

    # 10. 4x M2 pilot holes in top shell screw bosses (Ø1.8 mm, Z = 9.4 .. 15.2 mm)
    sk = sb.sketch_xy(sb.next_sketch("top_screw_pilot"), Z_PCB_TOP - 0.2)
    for sx, sy in SCREW_HOLES:
        sb.circle(sx, sy, 1.8)
    sb.finish()
    sb.extrude_cut(sk, 5.8, body)

    # 11. Outer top edge chamfer (0.45 mm) + display window inner bevel (0.4 mm)
    sb.chamfer_loop(body, [0.0, OUTER_Y1, Z_TOP], 0.45)
    sb.chamfer_loop(body, [0.0, DISP_CY - DISP_WIN_H / 2.0, Z_TOP], 0.4)


def build_keycaps(sb: ScriptBuilder, with_tray: bool = False) -> None:
    """
    Build all 55 keycaps as a single multi-key body (or connected print tray).
    Each keycap has:
      - Plunger stem:  Z = 11.1 .. 14.3 mm (hits B3U-1000P dome at Z = 11.0 mm)
      - Retention flange: Z = 14.3 .. 15.0 mm (0.35 mm wider than cutout so key stays captured)
      - Keycap body:   Z = 15.0 .. 18.2 mm (protrudes 1.2 mm above Z_TOP = 17.0 mm, 0.25 mm clearance)
      - Homing bumps on F (row 2, col 4 = SW29) and J (row 2, col 7 = SW32)
    """
    # Collect all 55 key rectangles
    all_keys: List[Tuple[int, int, int, float, float, float, float]] = []
    idx = 0
    for r_idx, (y1, y2, keys) in enumerate(KEY_ROWS):
        for c_idx, (x1, x2) in enumerate(keys):
            idx += 1
            all_keys.append((idx, r_idx, c_idx, x1, x2, y1, y2))

    # 1. Keycap tops (Z = 15.0 .. 18.2 mm) — 0.25 mm radial clearance inside cutout
    sk_top = sb.sketch_xy(sb.next_sketch("kc_top"), 15.0)
    for _, _, _, x1, x2, y1, y2 in all_keys:
        sb.rrect(x1 + 0.25, y1 + 0.25, x2 - 0.25, y2 - 0.25, 0.6)
    sb.finish()
    sb.extrude_new(sk_top, 3.2, "Keycaps")

    all_kc_targets = ["Keycaps"] + [f"Keycaps ({i})" for i in range(2, len(all_keys) + 1)]

    # 2. Retention flanges (Z = 14.3 .. 15.0 mm) — 0.25 mm wider on Y (top/bottom) so they cannot fall out
    #    and never collide with adjacent keys (horizontal gap is 0.8 mm, vertical gap is 1.0 mm)
    sk_fl = sb.sketch_xy(sb.next_sketch("kc_flange"), 14.3)
    for _, _, _, x1, x2, y1, y2 in all_keys:
        sb.rrect(x1 - 0.20, y1 - 0.25, x2 + 0.20, y2 + 0.25, 0.5)
    sb.finish()
    sb.cmd("solid.extrude", sketch=sk_fl, distance=0.75, operation="join", targets=all_kc_targets)

    # 3. Plunger stems (Z = 11.1 .. 14.35 mm, Ø2.4 mm centered on switch dome)
    sk_st = sb.sketch_xy(sb.next_sketch("kc_stem"), 11.1)
    for _, _, _, x1, x2, y1, y2 in all_keys:
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        sb.circle(cx, cy, 2.4)
    sb.finish()
    sb.cmd("solid.extrude", sketch=sk_st, distance=3.25, operation="join", targets=all_kc_targets)

    # 4. Tactile homing bars on F (SW29: row 2, col 4) and J (SW32: row 2, col 7)
    sk_hm = sb.sketch_xy(sb.next_sketch("kc_homing"), 18.15)
    for k_idx, _, _, x1, x2, y1, y2 in all_keys:
        if k_idx in (29, 32):
            cx = (x1 + x2) / 2.0
            cy = y1 + 1.3
            sb.rrect(cx - 1.1, cy - 0.25, cx + 1.1, cy + 0.25, 0.2)
    sb.finish()
    sb.cmd("solid.extrude", sketch=sk_hm, distance=0.35, operation="join", targets=all_kc_targets)

    # 5. Optional print tray: thin 0.45 mm breakaway runner web connecting retention flanges
    if with_tray:
        sk_tr = sb.sketch_xy(sb.next_sketch("kc_tray"), 14.3)
        # 5 horizontal runner bars connecting each row
        for y1, y2, _ in KEY_ROWS:
            cy = (y1 + y2) / 2.0
            sb.rect(-40.2, cy - 0.45, 40.2, cy + 0.45)
        # 2 vertical runner rails on left & right edges
        sb.rect(-40.6, -35.2, -39.8, -1.8)
        sb.rect(39.8, -35.2, 40.6, -1.8)
        sb.finish()
        sb.cmd("solid.extrude", sketch=sk_tr, distance=0.45, operation="join", targets=all_kc_targets)


def build_bumpers(sb: ScriptBuilder) -> None:
    """
    Build Bumper_LMB and Bumper_RMB actuating SW_LMB (-30.8, 43.0) and SW_RMB (+30.8, 43.0).
      - External finger pad: Z = -1.0 .. 1.6 mm (protrudes 1.0 mm from back face Z = 0.0)
      - Internal retention flange: Z = 1.6 .. 2.4 mm (larger than cutout so it stays captured)
      - Actuator plunger post: Z = 2.4 .. 6.7 mm (0.1 mm clearance to B3U-1000P at Z = 6.8 mm)
    """
    for name, cx in (("Bumper_LMB", LMB_CX), ("Bumper_RMB", RMB_CX)):
        # External button cap (24.0 x 10.0 mm, 0.4 mm clearance inside 24.8 x 10.8 cutout)
        sk = sb.sketch_xy(sb.next_sketch("bmp_cap"), -1.0)
        sb.rrect(cx - 12.0, LMB_CY - 5.0, cx + 12.0, LMB_CY + 5.0, 2.6)
        sb.finish()
        sb.extrude_new(sk, 2.65, name)

        # Internal retention flange (27.2 x 13.2 mm, Z = 1.6 .. 2.4 mm)
        sk = sb.sketch_xy(sb.next_sketch("bmp_fl"), Z_FLOOR)
        sb.rrect(cx - 13.6, LMB_CY - 6.6, cx + 13.6, LMB_CY + 6.6, 3.0)
        sb.finish()
        sb.extrude_join(sk, 0.8, name)

        # Actuator post (Ø3.6 mm reaching Z = 6.7 mm)
        sk = sb.sketch_xy(sb.next_sketch("bmp_post"), Z_FLOOR + 0.75)
        sb.circle(cx, LMB_CY, 3.6)
        sb.finish()
        sb.extrude_join(sk, 6.7 - (Z_FLOOR + 0.75), name)

        # Smooth chamfer on outer face
        sb.chamfer_loop(name, [cx, LMB_CY - 5.0, -1.0], 0.5)


def build_scroll_wheel(sb: ScriptBuilder) -> None:
    """
    Knurled Scroll_Wheel (Ø15.0 mm x 4.2 mm) with D-shaft bore for horizontal EC11 (SW_ENC).
    Axis along X at Y = 7.5, Z = 13.0; X = [42.0 .. 46.2] (protrudes ~1.2 mm outside case X=47?
    Wait: case outer wall is X = 47.0, so wheel X = [43.5 .. 47.7] protrudes 0.7..1.5 mm cleanly!
    Let's place wheel X = [44.2 .. 48.4] -> protrudes 1.4 mm outside X = 47.0 for easy thumb scroll).
    """
    body = "Scroll_Wheel"
    wx1 = 44.2
    ww = 4.2

    # Main wheel cylinder (YZ plane: sketch_x = Y, sketch_y = Z)
    sk = sb.sketch_yz(sb.next_sketch("sw_wheel"), wx1)
    sb.circle(ENC_CY, ENC_CZ, 15.0)
    sb.finish()
    sb.extrude_new(sk, ww, body)

    # 18 tactile grip notches around the perimeter
    sk = sb.sketch_yz(sb.next_sketch("sw_knurl"), wx1 - 0.1)
    for i in range(18):
        ang = 2.0 * math.pi * i / 18.0
        ny = ENC_CY + 7.65 * math.cos(ang)
        nz = ENC_CZ + 7.65 * math.sin(ang)
        sb.circle(ny, nz, 1.0)
    sb.finish()
    sb.extrude_cut(sk, ww + 0.2, body)

    # D-shaft bore (Ø6.1 mm circular bore + flat key on one side, from inner face X=44.2 depth 3.4 mm)
    sk = sb.sketch_yz(sb.next_sketch("sw_bore"), wx1 - 0.1)
    sb.circle(ENC_CY, ENC_CZ, 6.1)
    sb.finish()
    sb.extrude_cut(sk, 3.5, body)

    # D-flat key tab inside bore (gives 4.6 mm across flat for standard 6mm D-shaft)
    sk = sb.sketch_yz(sb.next_sketch("sw_dflat"), wx1)
    sb.rect(ENC_CY - 2.6, ENC_CZ + 1.55, ENC_CY + 2.6, ENC_CZ + 3.2)
    sb.finish()
    sb.extrude_join(sk, 3.3, body)


def build_side_buttons(sb: ScriptBuilder) -> None:
    """
    Left-edge side buttons Btn_Close (Y = 28.0) and Btn_Menu (Y = 36.0)
    actuating ALPS SKRTLAE010 horizontal switches at X = -40.2, Z = 11.1.
    """
    for name, cy in (("Btn_Close", CLOSE_CY), ("Btn_Menu", MENU_CY)):
        # Outer button cap: X = -48.0 .. -44.2 (protrudes 1.0 mm past X = -47.0)
        # 5.0 x 2.4 mm (0.3 mm clearance inside 5.6 x 3.0 mm slot)
        sk = sb.sketch_yz(sb.next_sketch("sb_cap"), OUTER_X1 - 1.0)
        sb.rrect(cy - 2.5, SIDE_BTN_CZ - 1.2, cy + 2.5, SIDE_BTN_CZ + 1.2, 0.5)
        sb.finish()
        sb.extrude_new(sk, 3.85, name)

        # Internal retention flange: X = -44.2 .. -43.4 (6.8 x 4.0 mm)
        sk = sb.sketch_yz(sb.next_sketch("sb_fl"), -44.2)
        sb.rrect(cy - 3.4, SIDE_BTN_CZ - 2.0, cy + 3.4, SIDE_BTN_CZ + 2.0, 0.6)
        sb.finish()
        sb.extrude_join(sk, 0.85, name)

        # Actuator tip reaching X = -42.3 (contacting SKRTLAE010 plunger)
        sk = sb.sketch_yz(sb.next_sketch("sb_tip"), -43.4)
        sb.circle(cy, SIDE_BTN_CZ, 2.0)
        sb.finish()
        sb.extrude_join(sk, 1.1, name)


def build_psp_stick_cap(sb: ScriptBuilder) -> None:
    """
    Optional printable PSP 2000 thumbstick cap at (-34.0, 9.5).
      - Stem: Z = 13.5 .. 17.6 mm (Ø4.2 mm with 2.0 x 1.2 mm rectangular socket for PSP post)
      - Thumb pad: Z = 17.6 .. 19.6 mm (Ø12.5 mm) with subtle concave top
    """
    body = "PSP_Stick_Cap"

    # Thumb pad disc
    sk = sb.sketch_xy(sb.next_sketch("psp_pad"), 17.6)
    sb.circle(PSP_CX, PSP_CY, 12.5)
    sb.finish()
    sb.extrude_new(sk, 2.0, body)

    # Stem
    sk = sb.sketch_xy(sb.next_sketch("psp_stem"), 13.5)
    sb.circle(PSP_CX, PSP_CY, 4.4)
    sb.finish()
    sb.extrude_join(sk, 4.2, body)

    # Concave thumb dish (shallow stepped recess on top)
    sk = sb.sketch_xy(sb.next_sketch("psp_dish"), 19.1)
    sb.circle(PSP_CX, PSP_CY, 9.6)
    sb.finish()
    sb.extrude_cut(sk, 0.6, body)

    # Rectangular mounting socket on underside of stem
    sk = sb.sketch_xy(sb.next_sketch("psp_sock"), 13.4)
    sb.rect(PSP_CX - 1.1, PSP_CY - 0.65, PSP_CX + 1.1, PSP_CY + 0.65)
    sb.finish()
    sb.extrude_cut(sk, 3.2, body)

    sb.chamfer_loop(body, [PSP_CX + 6.25, PSP_CY, 19.6], 0.5)


def build_gpio_cover(sb: ScriptBuilder) -> None:
    """
    Snap-in dust cover for the top 1x12 GPIO header cutout (X = [-16.3..+16.3], Z = [5.0..9.2]).
    """
    body = "GPIO_Cover"

    # Outer flush faceplate (Y = 72.5 .. 73.5, slightly proud 1.0 mm with chamfer)
    sk = sb.sketch_xz(sb.next_sketch("gpio_face"), OUTER_Y2)
    sb.rrect(-16.8, -9.5, 16.8, -4.7, 0.8)
    sb.finish()
    sb.extrude_new(sk, 1.0, body)

    # Plug body inserting into cutout (Y = 70.0 .. 72.6, 0.2 mm clearance per side)
    sk = sb.sketch_xz(sb.next_sketch("gpio_plug"), OUTER_Y2 - 2.5)
    sb.rrect(-16.1, -9.0, 16.1, -5.2, 0.6)
    sb.finish()
    sb.extrude_join(sk, 2.6, body)


# =============================================================================
# 4. Runner & Exporter
# =============================================================================
def run_solidcraft(steps: List[Dict[str, Any]], outs: List[Path], save_sc: Path | None = None) -> Dict[str, Any]:
    cmd = ["solidcraft-cli", "run", "-", "--quality", "fine"]
    for o in outs:
        cmd.extend(["--out", str(o)])
    if save_sc is not None:
        cmd.extend(["--save", str(save_sc)])

    proc = subprocess.run(
        cmd,
        input=json.dumps(steps),
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        print("SOLIDCRAFT ERROR:", proc.stderr, file=sys.stderr)
        print("STDOUT:", proc.stdout, file=sys.stderr)
        sys.exit(proc.returncode)
    return json.loads(proc.stdout)


def summarize(label: str, res: Dict[str, Any]) -> None:
    open_cnt = res.get("total", {}).get("open_bodies_skipped", 0)
    print(f"\n=== {label} ({res.get('body_count', 0)} bodies, open={open_cnt}) ===")
    for b in res.get("bodies", []):
        mn = [round(v, 2) for v in b["bbox"]["min"]]
        mx = [round(v, 2) for v in b["bbox"]["max"]]
        sz = [round(mx[i] - mn[i], 2) for i in range(3)]
        vol = b.get("volume_mm3") or 0.0
        print(f"  {b['name']:18s} closed={b['closed']} size={sz} vol={vol:.1f} mm³")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stl_dir = OUT_DIR / "stl"
    step_dir = OUT_DIR / "step"
    stl_dir.mkdir(exist_ok=True)
    step_dir.mkdir(exist_ok=True)

    # 1. Full Assembly (STEP + 3MF + native .sc)
    sb_all = ScriptBuilder()
    build_case_bottom(sb_all)
    build_case_top(sb_all)
    build_keycaps(sb_all, with_tray=False)
    build_bumpers(sb_all)
    build_scroll_wheel(sb_all)
    build_side_buttons(sb_all)
    build_psp_stick_cap(sb_all)
    build_gpio_cover(sb_all)
    res_all = run_solidcraft(
        sb_all.steps,
        outs=[
            OUT_DIR / "Cyberdeck_Case_v4_Assembly.step",
            OUT_DIR / "Cyberdeck_Case_v4_Assembly.3mf",
        ],
        save_sc=OUT_DIR / "Cyberdeck_Case_v4_Assembly.sc",
    )
    summarize("Full Assembly", res_all)

    # 2. Individual Print-Ready Parts (STEP + STL)
    parts = [
        ("01_Case_Top", lambda s: build_case_top(s)),
        ("02_Case_Bottom", lambda s: build_case_bottom(s)),
        ("03_Keycaps_55", lambda s: build_keycaps(s, with_tray=False)),
        ("03b_Keycaps_Tray", lambda s: build_keycaps(s, with_tray=True)),
        ("04_Bumpers_LMB_RMB", lambda s: build_bumpers(s)),
        ("05_Scroll_Wheel", lambda s: build_scroll_wheel(s)),
        ("06_Side_Buttons_Close_Menu", lambda s: build_side_buttons(s)),
        ("07_PSP_Stick_Cap", lambda s: build_psp_stick_cap(s)),
        ("08_GPIO_Cover", lambda s: build_gpio_cover(s)),
    ]

    for fname, fn in parts:
        sb = ScriptBuilder()
        fn(sb)
        res = run_solidcraft(
            sb.steps,
            outs=[
                step_dir / f"{fname}.step",
                stl_dir / f"{fname}.stl",
            ],
        )
        summarize(fname, res)

    print("\nAll Cyberdeck Case v4 files generated successfully!")


if __name__ == "__main__":
    main()

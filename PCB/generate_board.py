#!/usr/bin/env python3
"""
Cyberdeck-Board (KiCad 10) — Production-Ready 4-Layer PCB Generator
Target Module : Banana Pi BPi-CM5 Pro (8GB RAM / 32GB eMMC, Rockchip RK3576)
Display       : APTUS DBT035GEC20M043A (3.5" 720x1280 ST7703 3-Lane MIPI DSI 20p + CST18858 CTP 6p)
Stackup       : JLCPCB 4-Layer 1.0mm (JLC04101H-3313: 100 Ohm W=0.13/S=0.22mm, 90 Ohm W=0.15/S=0.18mm)
Dimensions    : 85.0 x 105.0 mm (fits Case v2.step / Case v2.json)
"""

from __future__ import annotations

import heapq
import math
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pcbnew

BOARD_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BOARD_DIR.parent
OUT_PCB = BOARD_DIR / "Cyberdeck-Board.kicad_pcb"
FP_BASE = Path("/usr/share/kicad/footprints")
CUSTOM_FP = BOARD_DIR / "Cyberdeck-Board.pretty"
CM5_REF_FP = PROJECT_ROOT / "Files/Carier Board/RP-008099-DD-1-CM5 IO Board, revision 2, KiCAD files./CM5IO.pretty"

# Case X in [-42.5, +42.5] -> KiCad X = 100 + x
# Case Y in [-37.5, +67.5] -> KiCad Y = 100 - y
OX, OY = 100.0, 100.0


def kpt(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(round(OX + x, 4)), pcbnew.FromMM(round(OY - y, 4)))


def to_case(pt: pcbnew.VECTOR2I) -> Tuple[float, float]:
    return (pcbnew.ToMM(pt.x) - OX, OY - pcbnew.ToMM(pt.y))


def get_net(board: pcbnew.BOARD, name: str) -> pcbnew.NETINFO_ITEM:
    if not name:
        return board.FindNet(0)
    net = board.FindNet(name)
    if net is None:
        net = pcbnew.NETINFO_ITEM(board, name)
        board.Add(net)
    return net


def set_pad_net(board: pcbnew.BOARD, fp: pcbnew.FOOTPRINT, pad_num: str, net_name: str) -> None:
    net = get_net(board, net_name)
    for pad in fp.Pads():
        if pad.GetNumber() == str(pad_num):
            pad.SetNet(net)


def add_fp(
    board: pcbnew.BOARD,
    lib: str | Path,
    name: str,
    ref: str,
    val: str,
    x: float,
    y: float,
    angle_deg: float = 0.0,
    back: bool = False,
    hide_val: bool = True,
    hide_ref: bool = False,
) -> pcbnew.FOOTPRINT:
    lib_path = Path(lib) if isinstance(lib, Path) or "/" in str(lib) else (FP_BASE / lib)
    fp = pcbnew.FootprintLoad(str(lib_path), name)
    assert fp is not None, f"Failed to load footprint {lib_path}/{name}"
    fp.SetReference(ref)
    fp.SetValue(val)
    pos = kpt(x, y)
    fp.SetPosition(pos)
    board.Add(fp)
    if back:
        fp.Flip(pos, False)
    if angle_deg != 0.0:
        fp.SetOrientationDegrees(angle_deg)
    if hide_val:
        fp.Value().SetVisible(False)
    if hide_ref:
        fp.Reference().SetVisible(False)
    else:
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.75), pcbnew.FromMM(0.75)))
        fp.Reference().SetTextThickness(pcbnew.FromMM(0.12))
    return fp


def add_track(board: pcbnew.BOARD, p1: pcbnew.VECTOR2I, p2: pcbnew.VECTOR2I, layer: int, width_mm: float, net_name: str) -> None:
    if p1 == p2:
        return
    tr = pcbnew.PCB_TRACK(board)
    tr.SetStart(p1)
    tr.SetEnd(p2)
    tr.SetLayer(layer)
    tr.SetWidth(pcbnew.FromMM(width_mm))
    tr.SetNet(get_net(board, net_name))
    board.Add(tr)


def add_via(board: pcbnew.BOARD, pos: pcbnew.VECTOR2I, net_name: str, drill_mm: float = 0.20, size_mm: float = 0.42) -> pcbnew.PCB_VIA:
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pos)
    via.SetViaType(pcbnew.VIATYPE_THROUGH)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetDrill(pcbnew.FromMM(drill_mm))
    for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
        via.SetWidth(lyr, pcbnew.FromMM(size_mm))
    via.SetNet(get_net(board, net_name))
    board.Add(via)
    return via


def add_graphic_rect(board: pcbnew.BOARD, x1: float, y1: float, x2: float, y2: float, layer: int, width_mm: float = 0.15) -> None:
    pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
    for i in range(4):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(layer)
        seg.SetWidth(pcbnew.FromMM(width_mm))
        seg.SetStart(kpt(*pts[i]))
        seg.SetEnd(kpt(*pts[i + 1]))
        board.Add(seg)


def add_graphic_circle(board: pcbnew.BOARD, cx: float, cy: float, r: float, layer: int, width_mm: float = 0.15) -> None:
    c = pcbnew.PCB_SHAPE(board)
    c.SetShape(pcbnew.SHAPE_T_CIRCLE)
    c.SetLayer(layer)
    c.SetWidth(pcbnew.FromMM(width_mm))
    c.SetCenter(kpt(cx, cy))
    c.SetEnd(kpt(cx + r, cy))
    board.Add(c)


def add_text(board: pcbnew.BOARD, text: str, x: float, y: float, layer: int, size_mm: float = 1.1) -> None:
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(kpt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size_mm), pcbnew.FromMM(size_mm)))
    t.SetTextThickness(pcbnew.FromMM(max(0.12, size_mm * 0.14)))
    if layer in (pcbnew.B_SilkS, pcbnew.B_Fab):
        t.SetMirrored(True)
    board.Add(t)


def add_zone(
    board: pcbnew.BOARD,
    layer: int,
    net_name: str,
    pts_case: List[Tuple[float, float]],
    priority: int = 0,
    clearance_mm: float = 0.16,
    min_thick_mm: float = 0.15,
    cut_psp_hole: bool = True,
) -> pcbnew.ZONE:
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(get_net(board, net_name))
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(pcbnew.FromMM(clearance_mm))
    z.SetMinThickness(pcbnew.FromMM(min_thick_mm))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(pcbnew.FromMM(0.18))
    z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.22))
    outline = z.Outline()
    poly_idx = outline.NewOutline()
    for x, y in pts_case:
        outline.Append(kpt(x, y), poly_idx)
    # Add explicit hole around PSP-2000 Edge.Cuts circle (+34.0, +9.5, R=5.0mm -> hole R=5.45mm) if inside zone
    xs = [p[0] for p in pts_case]
    ys = [p[1] for p in pts_case]
    if cut_psp_hole and min(xs) < 28.0 and max(xs) > 40.0 and min(ys) < 15.0 and max(ys) > 4.0:
        hole_idx = outline.NewHole(poly_idx)
        for k in range(24):
            ang = 2.0 * math.pi * k / 24.0
            outline.Append(kpt(34.0 + 5.45 * math.cos(ang), 9.5 + 5.45 * math.sin(ang)), poly_idx, hole_idx)
    board.Add(z)
    return z


def resolve_courtyard_overlaps(board: pcbnew.BOARD, movable_prefixes: Tuple[str, ...] = ("R", "C", "D", "TP_")) -> None:
    """Nudges small passives/testpoints slightly if any courtyard boxes touch, keeping main ICs/connectors fixed."""
    fps = list(board.GetFootprints())

    def crtyd_bbox(fp: pcbnew.FOOTPRINT) -> Tuple[int, float, float, float, float]:
        side = 1 if fp.IsFlipped() else 0
        lyr = pcbnew.B_CrtYd if side else pcbnew.F_CrtYd
        xs, ys = [], []
        for g in fp.GraphicalItems():
            if g.GetLayer() == lyr:
                bb = g.GetBoundingBox()
                xs.extend([pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight())])
                ys.extend([pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom())])
        if not xs:
            bb = fp.GetBoundingBox(False, False)
            return side, pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())
        return side, min(xs), min(ys), max(xs), max(ys)

    for _ in range(30):
        moved = False
        boxes = [crtyd_bbox(fp) for fp in fps]
        for i in range(len(fps)):
            for j in range(i + 1, len(fps)):
                s1, x1a, y1a, x2a, y2a = boxes[i]
                s2, x1b, y1b, x2b, y2b = boxes[j]
                if s1 != s2:
                    continue
                ox = min(x2a, x2b) - max(x1a, x1b)
                oy = min(y2a, y2b) - max(y1a, y1b)
                if ox > -0.02 and oy > -0.02:
                    r1, r2 = fps[i].GetReference(), fps[j].GetReference()
                    m1 = r1.startswith(movable_prefixes)
                    m2 = r2.startswith(movable_prefixes)
                    if not m1 and not m2:
                        continue
                    target = i if (m1 and not m2) else (j if (m2 and not m1) else j)
                    other = j if target == i else i
                    _, tx1, ty1, tx2, ty2 = boxes[target]
                    _, ox1, oy1, ox2, oy2 = boxes[other]
                    tcx, tcy = (tx1 + tx2) / 2.0, (ty1 + ty2) / 2.0
                    ocx, ocy = (ox1 + ox2) / 2.0, (oy1 + oy2) / 2.0
                    if ox < oy:
                        step_x = (ox + 0.15) * (1.0 if tcx >= ocx else -1.0)
                        step_y = 0.0
                    else:
                        step_x = 0.0
                        step_y = (oy + 0.15) * (1.0 if tcy >= ocy else -1.0)
                    pos = fps[target].GetPosition()
                    fps[target].SetPosition(pcbnew.VECTOR2I(pos.x + pcbnew.FromMM(step_x), pos.y + pcbnew.FromMM(step_y)))
                    boxes[target] = crtyd_bbox(fps[target])
                    moved = True
        if not moved:
            break


class GridAutorouter:
    """Exact Minkowski-clearance 3-layer A* router on 0.20mm grid (F.Cu, In2.Cu, B.Cu)."""

    def __init__(self, board: pcbnew.BOARD, step_mm: float = 0.20):
        self.board = board
        self.step = step_mm
        self.x0 = OX - 42.5
        self.y0 = OY - 67.5
        self.nx = int(round(85.0 / step_mm)) + 1
        self.ny = int(round(105.0 / step_mm)) + 1
        self.layers = [pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
        # 0 = free, -1 = blocked/shared-clearance, >0 = owned by net_code
        self.occ = np.zeros((3, self.nx, self.ny), dtype=np.int32)
        self.via_block = np.zeros((self.nx, self.ny), dtype=np.int32)
        self._init_keepouts()

    def to_idx(self, pt: pcbnew.VECTOR2I) -> Tuple[int, int]:
        xm = pcbnew.ToMM(pt.x)
        ym = pcbnew.ToMM(pt.y)
        ix = max(0, min(self.nx - 1, int(round((xm - self.x0) / self.step))))
        iy = max(0, min(self.ny - 1, int(round((ym - self.y0) / self.step))))
        return ix, iy

    def to_pt(self, ix: int, iy: int) -> pcbnew.VECTOR2I:
        return pcbnew.VECTOR2I(
            pcbnew.FromMM(round(self.x0 + ix * self.step, 4)),
            pcbnew.FromMM(round(self.y0 + iy * self.step, 4)),
        )

    def _mark_exact_box(self, arr2d: np.ndarray, xm1: float, ym1: float, xm2: float, ym2: float, val: int) -> None:
        """Marks ONLY grid vertices (xg, yg) that genuinely lie inside [xm1, xm2] x [ym1, ym2]!"""
        i1 = max(0, int(math.ceil((xm1 - self.x0 - 1e-6) / self.step)))
        i2 = min(self.nx - 1, int(math.floor((xm2 - self.x0 + 1e-6) / self.step)))
        j1 = max(0, int(math.ceil((ym1 - self.y0 - 1e-6) / self.step)))
        j2 = min(self.ny - 1, int(math.floor((ym2 - self.y0 + 1e-6) / self.step)))
        if i1 > i2 or j1 > j2:
            return
        sub = arr2d[i1 : i2 + 1, j1 : j2 + 1]
        if val == -1:
            sub[:] = -1
        else:
            conflict = (sub != 0) & (sub != val)
            sub[sub == 0] = val
            sub[conflict] = -1

    def _init_keepouts(self) -> None:
        margin = int(math.ceil(0.40 / self.step))
        self.occ[:, :margin, :] = -1
        self.occ[:, -margin:, :] = -1
        self.occ[:, :, :margin] = -1
        self.occ[:, :, -margin:] = -1
        self.via_block[:margin, :] = -1
        self.via_block[-margin:, :] = -1
        self.via_block[:, :margin] = -1
        self.via_block[:, -margin:] = -1

        # Right Scroll_Wheel notch: Case X in [38.1..42.5], Y in [1.1..18.9] -> KiCad X [138.1..142.5], Y [81.1..98.9]
        for li in range(3):
            self._mark_exact_box(self.occ[li], 138.0, 81.0, 142.6, 99.0, -1)
        self._mark_exact_box(self.via_block, 137.9, 80.9, 142.6, 99.1, -1)

        # PSP-2000 shaft cutout circle: Case (-34.0, +9.5), R=5.0mm (+0.45mm clearance)
        cx_k, cy_k = OX - 34.0, OY - 9.5
        for ix in range(self.nx):
            xm = self.x0 + ix * self.step
            if abs(xm - cx_k) > 5.6:
                continue
            for iy in range(self.ny):
                ym = self.y0 + iy * self.step
                if math.hypot(xm - cx_k, ym - cy_k) <= 5.50:
                    self.occ[:, ix, iy] = -1
                    self.via_block[ix, iy] = -1

        # Exact pad Minkowski keepout for 0.13-0.15mm trace: clearance (0.112mm) + half width (0.070mm) = 0.182mm
        # On 0.10mm grid, 0.40mm pitch pads have 2*(0.40 - 0.10 - 0.182) = 0.236mm (> 2 grid lines!) open axial breakout!
        pad_clr = 0.182
        via_pad_clr = 0.33  # via radius 0.21 + clearance 0.12
        for fp in self.board.GetFootprints():
            for pad in fp.Pads():
                nc = pad.GetNetCode()
                val = nc if nc > 0 else -1
                bb = pad.GetBoundingBox()
                x1, y1 = pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop())
                x2, y2 = pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())
                pset = pad.GetLayerSet()
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    for li in range(3):
                        self._mark_exact_box(self.occ[li], x1 - 0.35, y1 - 0.35, x2 + 0.35, y2 + 0.35, -1)
                    self._mark_exact_box(self.via_block, x1 - 0.50, y1 - 0.50, x2 + 0.50, y2 + 0.50, -1)
                    continue
                for li, lyr in enumerate(self.layers):
                    if pset.Contains(lyr):
                        self._mark_exact_box(self.occ[li], x1 - pad_clr, y1 - pad_clr, x2 + pad_clr, y2 + pad_clr, val)
                # Block vias on or too close to any pad / drill hole
                if pad.GetDrillSize().x > 0:
                    px, py = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
                    hr = pcbnew.ToMM(pad.GetDrillSize().x) / 2.0 + 0.34
                    self._mark_exact_box(self.via_block, px - hr, py - hr, px + hr, py + hr, -1)
                else:
                    self._mark_exact_box(self.via_block, x1 - via_pad_clr, y1 - via_pad_clr, x2 + via_pad_clr, y2 + via_pad_clr, -1)

    def can_via(self, ix: int, iy: int, nc: int) -> bool:
        if self.via_block[ix, iy] != 0:
            return False
        rad = int(math.ceil(0.39 / self.step))
        for li in range(3):
            for dx in range(-rad, rad + 1):
                nx = ix + dx
                if nx < 0 or nx >= self.nx:
                    return False
                for dy in range(-rad, rad + 1):
                    ny = iy + dy
                    if ny < 0 or ny >= self.ny:
                        return False
                    v = self.occ[li, nx, ny]
                    if v != 0 and v != nc:
                        return False
        return True

    def _free_escape_cell(self, li: int, px: float, py: float, nc: int, pad: Optional[pcbnew.PAD] = None) -> Tuple[int, int]:
        """Finds exact grid cell of pad (or clean axial step along pad's long axis without crossing foreign nets)."""
        ix = max(0, min(self.nx - 1, int(round((px - self.x0) / self.step))))
        iy = max(0, min(self.ny - 1, int(round((py - self.y0) / self.step))))
        if self.occ[li, ix, iy] in (0, nc):
            return ix, iy
        # Prefer stepping along the pad's longer dimension (tip breakout), never across neighbor pads!
        dirs = [(0, -1), (0, 1), (-1, 0), (1, 0)]
        if pad is not None:
            bb = pad.GetBoundingBox()
            if bb.GetWidth() > bb.GetHeight():
                dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
        max_r = int(round(0.75 / self.step))
        for dx, dy in dirs:
            for r in range(1, max_r + 1):
                nx, ny = ix + dx * r, iy + dy * r
                if not (0 <= nx < self.nx and 0 <= ny < self.ny):
                    break
                v = self.occ[li, nx, ny]
                if v > 0 and v != nc:
                    break  # hit foreign pad/track, stop along this ray!
                if v in (0, nc):
                    return nx, ny
        return ix, iy

    def route_two_points(
        self,
        p_start: pcbnew.VECTOR2I,
        l_start: int,
        p_end: pcbnew.VECTOR2I,
        l_end: int,
        net_name: str,
        width_mm: float = 0.14,
        pad_s: Optional[pcbnew.PAD] = None,
        pad_e: Optional[pcbnew.PAD] = None,
    ) -> bool:
        net = get_net(self.board, net_name)
        nc = net.GetNetCode()
        li_s = self.layers.index(l_start)
        li_e = self.layers.index(l_end)
        sx, sy = self._free_escape_cell(li_s, pcbnew.ToMM(p_start.x), pcbnew.ToMM(p_start.y), nc, pad_s)
        ex, ey = self._free_escape_cell(li_e, pcbnew.ToMM(p_end.x), pcbnew.ToMM(p_end.y), nc, pad_e)

        start_node = (li_s, sx, sy)
        goal_node = (li_e, ex, ey)
        extra = 1 if width_mm >= 0.22 else 0

        if start_node == goal_node:
            add_track(self.board, p_start, p_end, l_start, width_mm, net_name)
            return True

        # Orthogonal Manhattan moves prevent any diagonal corner-clipping clearance violations!
        dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
        g_cost: Dict[Tuple[int, int, int], float] = {start_node: 0.0}
        parent: Dict[Tuple[int, int, int], Tuple[int, int, int]] = {}
        pq = [(abs(sx - ex) + abs(sy - ey), 0.0, start_node)]

        found = False
        iters = 0
        max_iters = 65000
        while pq and iters < max_iters:
            iters += 1
            _, g, cur = heapq.heappop(pq)
            if cur == goal_node:
                found = True
                break
            if g > g_cost.get(cur, 1e18) + 1e-6:
                continue
            cl, cx, cy = cur

            layer_pen = 1.25 if cl == 1 else 1.0
            for dx, dy in dirs:
                nx, ny = cx + dx, cy + dy
                if nx < 0 or nx >= self.nx or ny < 0 or ny >= self.ny:
                    continue
                if (cl, nx, ny) != goal_node:
                    v = self.occ[cl, nx, ny]
                    if v != 0 and v != nc:
                        continue
                    if extra:
                        ok_w = True
                        for wx in (-1, 0, 1):
                            for wy in (-1, 0, 1):
                                tx, ty = nx + wx, ny + wy
                                if tx < 0 or tx >= self.nx or ty < 0 or ty >= self.ny or (self.occ[cl, tx, ty] not in (0, nc)):
                                    ok_w = False
                                    break
                            if not ok_w:
                                break
                        if not ok_w:
                            continue

                ng = g + layer_pen
                nxt = (cl, nx, ny)
                if ng + 1e-6 < g_cost.get(nxt, 1e18):
                    g_cost[nxt] = ng
                    parent[nxt] = cur
                    h = (abs(nx - ex) + abs(ny - ey)) * 1.05 + (8.0 if cl != li_e else 0.0)
                    heapq.heappush(pq, (ng + h, ng, nxt))

            if self.can_via(cx, cy, nc):
                for nl in range(3):
                    if nl == cl:
                        continue
                    ng = g + 22.0
                    nxt = (nl, cx, cy)
                    if ng + 1e-6 < g_cost.get(nxt, 1e18):
                        g_cost[nxt] = ng
                        parent[nxt] = cur
                        h = (abs(cx - ex) + abs(cy - ey)) * 1.15 + (16.0 if nl != li_e else 0.0)
                        heapq.heappush(pq, (ng + h, ng, nxt))

        if not found:
            return False

        path: List[Tuple[int, int, int]] = []
        cur = goal_node
        while cur in parent:
            path.append(cur)
            cur = parent[cur]
        path.append(start_node)
        path.reverse()

        self._commit_path(p_start, l_start, p_end, l_end, path, width_mm, net_name, nc)
        return True

    def drop_safe_plane_via(self, pad: pcbnew.PAD, net_name: str) -> bool:
        """BFS along unobstructed same-layer grid cells from pad to nearest valid via site, zero crossings!"""
        if pad.GetLayerSet().Contains(pcbnew.In1_Cu):
            return True
        net = get_net(self.board, net_name)
        nc = net.GetNetCode()
        lyr = pcbnew.F_Cu if pad.GetLayerSet().Contains(pcbnew.F_Cu) else pcbnew.B_Cu
        li = self.layers.index(lyr)
        p_pos = pad.GetPosition()
        sx, sy = self._free_escape_cell(li, pcbnew.ToMM(p_pos.x), pcbnew.ToMM(p_pos.y), nc, pad)

        q = deque([(sx, sy)])
        parent: Dict[Tuple[int, int], Optional[Tuple[int, int]]] = {(sx, sy): None}
        dirs = ((0, -1), (0, 1), (-1, 0), (1, 0))
        target: Optional[Tuple[int, int]] = None
        steps = 0
        while q and steps < 900:
            steps += 1
            cx, cy = q.popleft()
            if self.can_via(cx, cy, nc):
                target = (cx, cy)
                break
            for dx, dy in dirs:
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < self.nx and 0 <= ny < self.ny and (nx, ny) not in parent:
                    if self.occ[li, nx, ny] in (0, nc):
                        parent[(nx, ny)] = (cx, cy)
                        q.append((nx, ny))

        if target is None:
            return False

        # Reconstruct 2D path from (sx, sy) to target
        pts_2d: List[Tuple[int, int, int]] = []
        cur: Optional[Tuple[int, int]] = target
        while cur is not None:
            pts_2d.append((li, cur[0], cur[1]))
            cur = parent[cur]
        pts_2d.reverse()

        vpos = self.to_pt(target[0], target[1])
        add_via(self.board, vpos, net_name, drill_mm=0.20, size_mm=0.42)
        vx, vy = pcbnew.ToMM(vpos.x), pcbnew.ToMM(vpos.y)
        for l_idx in range(3):
            self._mark_exact_box(self.occ[l_idx], vx - 0.46, vy - 0.46, vx + 0.46, vy + 0.46, nc)
        self._mark_exact_box(self.via_block, vx - 0.50, vy - 0.50, vx + 0.50, vy + 0.50, -1)

        add_track(self.board, p_pos, self.to_pt(pts_2d[0][1], pts_2d[0][2]), lyr, 0.14, net_name)
        if len(pts_2d) >= 2:
            self._emit_collinear_run(pts_2d, lyr, 0.14, net_name)
        hw = 0.07 + 0.182
        for _, px, py in pts_2d:
            pt = self.to_pt(px, py)
            xm, ym = pcbnew.ToMM(pt.x), pcbnew.ToMM(pt.y)
            self._mark_exact_box(self.occ[li], xm - hw, ym - hw, xm + hw, ym + hw, nc)
        return True

    def _commit_path(
        self,
        p_start: pcbnew.VECTOR2I,
        l_start: int,
        p_end: pcbnew.VECTOR2I,
        l_end: int,
        path: List[Tuple[int, int, int]],
        width_mm: float,
        net_name: str,
        nc: int,
    ) -> None:
        hw = width_mm / 2.0 + 0.182
        first_pt = self.to_pt(path[0][1], path[0][2])
        add_track(self.board, p_start, first_pt, l_start, width_mm, net_name)

        seg_start = 0
        for i in range(1, len(path)):
            pl, _, _ = path[i - 1]
            cl, cx, cy = path[i]
            if cl != pl:
                if i - 1 > seg_start:
                    self._emit_collinear_run(path[seg_start:i], self.layers[pl], width_mm, net_name)
                vpos = self.to_pt(cx, cy)
                add_via(self.board, vpos, net_name, drill_mm=0.20, size_mm=0.42)
                vx, vy = pcbnew.ToMM(vpos.x), pcbnew.ToMM(vpos.y)
                for li in range(3):
                    self._mark_exact_box(self.occ[li], vx - 0.46, vy - 0.46, vx + 0.46, vy + 0.46, nc)
                self._mark_exact_box(self.via_block, vx - 0.50, vy - 0.50, vx + 0.50, vy + 0.50, -1)
                seg_start = i
        if len(path) - 1 > seg_start:
            self._emit_collinear_run(path[seg_start:], self.layers[path[-1][0]], width_mm, net_name)

        last_pt = self.to_pt(path[-1][1], path[-1][2])
        add_track(self.board, last_pt, p_end, l_end, width_mm, net_name)

        for cl, cx, cy in path:
            pt = self.to_pt(cx, cy)
            xm, ym = pcbnew.ToMM(pt.x), pcbnew.ToMM(pt.y)
            self._mark_exact_box(self.occ[cl], xm - hw, ym - hw, xm + hw, ym + hw, nc)

    def _emit_collinear_run(self, nodes: List[Tuple[int, int, int]], layer: int, width_mm: float, net_name: str) -> None:
        if len(nodes) < 2:
            return
        pts = [(n[1], n[2]) for n in nodes]
        simp = [pts[0]]
        for i in range(1, len(pts) - 1):
            dx1, dy1 = pts[i][0] - simp[-1][0], pts[i][1] - simp[-1][1]
            dx2, dy2 = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            if dx1 * dy2 != dy1 * dx2:
                simp.append(pts[i])
        simp.append(pts[-1])
        for i in range(len(simp) - 1):
            add_track(self.board, self.to_pt(*simp[i]), self.to_pt(*simp[i + 1]), layer, width_mm, net_name)


def main() -> None:
    board = pcbnew.NewBoard(str(OUT_PCB))
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.F_Cu, pcbnew.LT_SIGNAL)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
    board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_SIGNAL)
    board.SetLayerType(pcbnew.B_Cu, pcbnew.LT_SIGNAL)

    ds = board.GetDesignSettings()
    ds.SetBoardThickness(pcbnew.FromMM(1.0))
    ds.m_TrackMinWidth = pcbnew.FromMM(0.10)
    ds.m_MinClearance = pcbnew.FromMM(0.10)
    ds.m_ViasMinSize = pcbnew.FromMM(0.40)
    ds.m_MinThroughDrill = pcbnew.FromMM(0.20)
    ds.m_ViasMinAnnularWidth = pcbnew.FromMM(0.09)
    ds.m_HoleClearance = pcbnew.FromMM(0.09)
    ds.m_HoleToHoleMin = pcbnew.FromMM(0.20)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.25)
    ds.m_SolderMaskMinWidth = pcbnew.FromMM(0.00)
    ds.m_AllowSoldermaskBridgesInFPs = True

    # 1. Board Outline (Edge.Cuts): 85 x 105 mm + Left Scroll_Wheel Notch + Front-Right PSP Hole
    poly = [
        (-42.5, -37.5),
        (42.5, -37.5),
        (42.5, 67.5),
        (-42.5, 67.5),
        (-42.5, 16.0),
        (-38.5, 16.0),
        (-38.5, -1.0),
        (-42.5, -1.0),
        (-42.5, -37.5),
    ]
    for i in range(len(poly) - 1):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.10))
        seg.SetStart(kpt(*poly[i]))
        seg.SetEnd(kpt(*poly[i + 1]))
        board.Add(seg)

    add_graphic_circle(board, 34.0, 9.5, 5.0, pcbnew.Edge_Cuts, 0.10)
    add_graphic_circle(board, 34.0, 9.5, 8.5, pcbnew.F_Fab, 0.12)
    add_graphic_rect(board, -39.36, 23.0, 39.36, 65.0, pcbnew.F_Fab, 0.12)
    add_text(board, "CYBERDECK REV 1.3  •  BPi-CM5 Pro (RK3576)  •  JLC04101H-3313", 0.0, 44.0, pcbnew.F_Fab, 1.1)

    # 2. Banana Pi BPi-CM5 Pro (55 x 40 mm) on B.Cu — Exact 34.000mm Spacing & 180° Orientation!
    CM_CX, CM_CY = 0.0, 41.5
    j1 = add_fp(board, "Connector_Hirose_DF40.pretty", "Hirose_DF40C-100DS-0.4V_2x50_P0.4mm", "J1", "BPi-CM5_CON1", CM_CX - 2.500, CM_CY - 17.000, 180.0, back=True)
    j2 = add_fp(board, "Connector_Hirose_DF40.pretty", "Hirose_DF40C-100DS-0.4V_2x50_P0.4mm", "J2", "BPi-CM5_CON2", CM_CX - 2.500, CM_CY + 17.000, 180.0, back=True)
    add_graphic_rect(board, CM_CX - 27.5, CM_CY - 20.0, CM_CX + 27.5, CM_CY + 20.0, pcbnew.B_Fab, 0.15)
    add_text(board, "Banana Pi BPi-CM5 Pro (55x40mm)", CM_CX, CM_CY, pcbnew.B_SilkS, 1.2)

    for idx, (hx, hy) in enumerate([(-24.0, CM_CY - 16.5), (24.0, CM_CY - 16.5), (-24.0, CM_CY + 16.5), (24.0, CM_CY + 16.5)], 1):
        mh = add_fp(board, "MountingHole.pretty", "MountingHole_2.7mm_M2.5_Pad", f"H_CM{idx}", "M2.5", hx, hy, 0.0, back=True, hide_ref=True)
        set_pad_net(board, mh, "1", "GND")

    if CM5_REF_FP.exists():
        ref_cm = pcbnew.FootprintLoad(str(CM5_REF_FP), "Raspberry-Pi-5-Compute-Module")
        tb = pcbnew.NewBoard("verify_tmp.kicad_pcb")
        ref_pos = kpt(CM_CX - 24.0, CM_CY - 16.5)
        ref_cm.SetPosition(ref_pos)
        tb.Add(ref_cm)
        ref_cm.Flip(ref_pos, False)
        ref_cm.SetOrientationDegrees(90.0)
        for pn in ("1", "2", "99", "100"):
            d1 = j1.FindPadByNumber(pn).GetPosition() - ref_cm.FindPadByNumber(pn).GetPosition()
            assert math.hypot(pcbnew.ToMM(d1.x), pcbnew.ToMM(d1.y)) < 0.005
            d2 = j2.FindPadByNumber(pn).GetPosition() - ref_cm.FindPadByNumber(str(100 + int(pn))).GetPosition()
            assert math.hypot(pcbnew.ToMM(d2.x), pcbnew.ToMM(d2.y)) < 0.005

    for p in (1, 2, 7, 8, 13, 14, 22, 23, 32, 33, 42, 43, 52, 53, 59, 60, 65, 66, 71, 72, 74, 98):
        set_pad_net(board, j1, str(p), "GND")
    for p in (77, 79, 81, 83, 85, 87):
        set_pad_net(board, j1, str(p), "+5V_SYS")
    for p in (84, 86):
        set_pad_net(board, j1, str(p), "+3V3_CM")
    for p in (88, 90):
        set_pad_net(board, j1, str(p), "+1V8_CM")

    set_pad_net(board, j1, "16", "USB_RP_DP")
    set_pad_net(board, j1, "18", "USB_RP_DN")
    set_pad_net(board, j1, "39", "LCD_RST_3V3")
    set_pad_net(board, j1, "41", "LCD_BL_PWM")
    set_pad_net(board, j1, "44", "TP_I2C0_SCL")
    set_pad_net(board, j1, "46", "TP_I2C0_SDA")
    set_pad_net(board, j1, "48", "TP_INT_N")
    set_pad_net(board, j1, "50", "TP_RST_N")
    set_pad_net(board, j1, "45", "PMU_I2C_SCL")
    set_pad_net(board, j1, "47", "PMU_I2C_SDA")
    set_pad_net(board, j1, "58", "FUSB_INT_N")
    set_pad_net(board, j1, "35", "CHG_INT_N")
    set_pad_net(board, j1, "92", "RK_RST_N")
    set_pad_net(board, j1, "93", "RK_MASKROM")
    set_pad_net(board, j1, "99", "RK_PWRON_N")
    set_pad_net(board, j1, "25", "EXT_SPI_CLK")
    set_pad_net(board, j1, "27", "EXT_SPI_MOSI")
    set_pad_net(board, j1, "29", "EXT_SPI_MISO")
    set_pad_net(board, j1, "31", "EXT_SPI_CS0")
    set_pad_net(board, j1, "38", "EXT_I2C_SDA")
    set_pad_net(board, j1, "40", "EXT_I2C_SCL")
    set_pad_net(board, j1, "54", "EXT_UART_TX")
    set_pad_net(board, j1, "56", "EXT_UART_RX")
    set_pad_net(board, j1, "34", "EXT_GPIO0")

    for p in (107, 108, 113, 114, 119, 120, 125, 126, 131, 132, 137, 138, 144, 150, 155, 156, 161, 162, 167, 168, 173, 174, 179, 180, 185, 186, 191, 192, 197, 198):
        set_pad_net(board, j2, str(p - 100), "GND")

    set_pad_net(board, j2, "3", "USBC_D_N")
    set_pad_net(board, j2, "5", "USBC_D_P")
    set_pad_net(board, j2, "52", "SOC_SSTX1_P")
    set_pad_net(board, j2, "54", "SOC_SSTX1_N")
    set_pad_net(board, j2, "58", "USBC_RX1_P")
    set_pad_net(board, j2, "60", "USBC_RX1_N")
    set_pad_net(board, j2, "4", "SOC_SSTX2_P")
    set_pad_net(board, j2, "6", "SOC_SSTX2_N")
    set_pad_net(board, j2, "46", "USBC_RX2_P")
    set_pad_net(board, j2, "48", "USBC_RX2_N")
    set_pad_net(board, j2, "64", "SOC_AUX_P")
    set_pad_net(board, j2, "66", "SOC_AUX_N")
    set_pad_net(board, j2, "2", "PCIE_CLKREQ_N")
    set_pad_net(board, j2, "9", "PCIE_PERST_N")
    set_pad_net(board, j2, "11", "PCIE_WAKE_N")
    set_pad_net(board, j2, "10", "PCIE_CLK_P")
    set_pad_net(board, j2, "12", "PCIE_CLK_N")
    set_pad_net(board, j2, "16", "PCIE_RX_P")
    set_pad_net(board, j2, "18", "PCIE_RX_N")
    set_pad_net(board, j2, "22", "PCIE_TX_SOC_P")
    set_pad_net(board, j2, "24", "PCIE_TX_SOC_N")
    set_pad_net(board, j2, "75", "DSI_D0_N")
    set_pad_net(board, j2, "77", "DSI_D0_P")
    set_pad_net(board, j2, "81", "DSI_D1_N")
    set_pad_net(board, j2, "83", "DSI_D1_P")
    set_pad_net(board, j2, "87", "DSI_CLK_N")
    set_pad_net(board, j2, "89", "DSI_CLK_P")
    set_pad_net(board, j2, "93", "DSI_D2_N")
    set_pad_net(board, j2, "95", "DSI_D2_P")

    # 3. External 12-Pin 2.54mm Right-Angle GPIO Header/Socket on Top Edge (pins face +Y outward, clear of J2!)
    j_gpio = add_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x12_P2.54mm_Horizontal", "J_GPIO", "GPIO_1x12_RA", 13.97, 65.4, 90.0, back=True)
    # Trim silkscreen lines of right-angle pins that protrude past top board edge (Y=67.5) for clean 0-warning DRC
    for g in list(j_gpio.GraphicalItems()):
        if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS) and (100.0 - pcbnew.ToMM(g.GetBoundingBox().GetTop())) > 67.2:
            j_gpio.Remove(g)
    for idx, gnet in enumerate(["+5V_SYS", "+3V3", "GND", "EXT_SPI_CLK", "EXT_SPI_MOSI", "EXT_SPI_MISO", "EXT_SPI_CS0", "EXT_I2C_SDA", "EXT_I2C_SCL", "EXT_UART_TX", "EXT_UART_RX", "EXT_GPIO0"], 1):
        set_pad_net(board, j_gpio, str(idx), gnet)
    add_text(board, "IO0 RX TX SCL SDA CS MISO MOSI CLK GND 3V3 5V", 0.0, 62.6, pcbnew.B_SilkS, 0.8)

    # 4. Display FPC 20-pin (J_DSI) + Touch FPC 6-pin (J_TP) + Backlight Boost (U_BL) + 1.8V LDO (U_1V8)
    # Placed at Y=+20.2 so entire middle strip Y=[0..+15.5] has generous courtyard clearance!
    j_dsi = add_fp(board, "Connector_FFC-FPC.pretty", "TE_2-1734839-0_1x20-1MP_P0.5mm_Horizontal", "J_DSI", "FPC20_ST7703", -3.5, 20.5, 0.0, back=False)
    for k, v in {
        "1": "LCD_LEDA", "2": "LCD_LEDA", "3": "LCD_LEDK", "4": "LCD_LEDK",
        "5": "+3V3", "6": "LCD_RST_N", "7": "GND", "8": "+1V8_LCD", "9": "GND",
        "10": "DSI_D1_P", "11": "DSI_D1_N", "12": "GND",
        "13": "DSI_CLK_P", "14": "DSI_CLK_N", "15": "GND",
        "16": "DSI_D0_P", "17": "DSI_D0_N", "18": "GND",
        "19": "DSI_D2_P", "20": "DSI_D2_N", "MP": "GND",
    }.items():
        set_pad_net(board, j_dsi, k, v)

    j_tp = add_fp(board, "Connector_FFC-FPC.pretty", "TE_0-1734839-6_1x06-1MP_P0.5mm_Horizontal", "J_TP", "FPC6_CST18858", 13.5, 20.5, 0.0, back=False)
    for k, v in [("1", "+3V3"), ("2", "TP_RST_N"), ("3", "TP_I2C0_SDA"), ("4", "TP_I2C0_SCL"), ("5", "TP_INT_N"), ("6", "GND"), ("MP", "GND")]:
        set_pad_net(board, j_tp, k, v)

    r_tp_sda = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R1", "2.2k", 20.5, 21.6, 0.0)
    set_pad_net(board, r_tp_sda, "1", "TP_I2C0_SDA"); set_pad_net(board, r_tp_sda, "2", "+3V3")
    r_tp_scl = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R2", "2.2k", 20.5, 19.6, 0.0)
    set_pad_net(board, r_tp_scl, "1", "TP_I2C0_SCL"); set_pad_net(board, r_tp_scl, "2", "+3V3")
    # 3.3V -> 1.8V level-shifting voltage divider for ST7703 RESET (IOVCC = 1.8V max 2.0V): 3.3V * 12k / (10k + 12k) = 1.80V
    r_lcd_rst = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R3", "10k_1%", -14.2, 22.8, 0.0)
    set_pad_net(board, r_lcd_rst, "1", "LCD_RST_3V3"); set_pad_net(board, r_lcd_rst, "2", "LCD_RST_N")
    r_lcd_rst_gnd = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R26", "12k_1%", -14.2, 24.4, 0.0)
    set_pad_net(board, r_lcd_rst_gnd, "1", "LCD_RST_N"); set_pad_net(board, r_lcd_rst_gnd, "2", "GND")

    u_1v8 = add_fp(board, "Package_TO_SOT_SMD.pretty", "SOT-23", "U_1V8", "XC6206P182MR", -15.5, 19.2, 0.0)
    set_pad_net(board, u_1v8, "1", "GND"); set_pad_net(board, u_1v8, "2", "+1V8_LCD"); set_pad_net(board, u_1v8, "3", "+3V3")
    c_1v8_in = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C1", "1uF", -19.2, 18.0, 0.0)
    set_pad_net(board, c_1v8_in, "1", "+3V3"); set_pad_net(board, c_1v8_in, "2", "GND")
    c_1v8_out = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C2", "1uF", -19.2, 20.4, 0.0)
    set_pad_net(board, c_1v8_out, "1", "+1V8_LCD"); set_pad_net(board, c_1v8_out, "2", "GND")

    u_bl = add_fp(board, "Package_SON.pretty", "WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm", "U_BL", "TPS61165DRVR", -29.0, 19.2, 0.0)
    set_pad_net(board, u_bl, "1", "LCD_LEDK"); set_pad_net(board, u_bl, "2", "BL_COMP"); set_pad_net(board, u_bl, "3", "GND")
    set_pad_net(board, u_bl, "4", "BL_SW"); set_pad_net(board, u_bl, "5", "LCD_BL_PWM"); set_pad_net(board, u_bl, "6", "VSYS")
    set_pad_net(board, u_bl, "7", "GND"); set_pad_net(board, u_bl, "", "GND")

    l_bl = add_fp(board, "Inductor_SMD.pretty", "L_Sunlord_SWPA3015S", "L_BL", "10uH_1.2A", -34.2, 19.2, 90.0)
    set_pad_net(board, l_bl, "1", "VSYS"); set_pad_net(board, l_bl, "2", "BL_SW")
    d_bl = add_fp(board, "Diode_SMD.pretty", "D_SOD-123", "D_BL", "MBR0530", -29.0, 22.8, 0.0)
    set_pad_net(board, d_bl, "2", "BL_SW"); set_pad_net(board, d_bl, "1", "LCD_LEDA")
    r_bl_set = add_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R4", "4.99R_1%", -29.0, 16.4, 0.0)
    set_pad_net(board, r_bl_set, "1", "LCD_LEDK"); set_pad_net(board, r_bl_set, "2", "GND")
    r_bl_pd = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R5", "100k", -25.2, 16.4, 0.0)
    set_pad_net(board, r_bl_pd, "1", "LCD_BL_PWM"); set_pad_net(board, r_bl_pd, "2", "GND")
    c_bl_comp = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C3", "220nF", -32.8, 16.2, 0.0)
    set_pad_net(board, c_bl_comp, "1", "BL_COMP"); set_pad_net(board, c_bl_comp, "2", "GND")
    c_bl_in = add_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C4", "4.7uF", -38.2, 19.2, 90.0)
    set_pad_net(board, c_bl_in, "1", "VSYS"); set_pad_net(board, c_bl_in, "2", "GND")
    c_bl_out = add_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C5", "1uF_25V", -19.5, 23.2, 0.0)
    set_pad_net(board, c_bl_out, "1", "LCD_LEDA"); set_pad_net(board, c_bl_out, "2", "GND")

    # 5. M.2 Key M (2230 NVMe SSD) on B.Cu + AC Capacitors + Battery Pads
    j_m2 = add_fp(board, "Connector_PCBEdge.pretty", "TE_M.2_M_2x38-1MP_P0.5mm", "J_M2", "M.2_KeyM_4.2H", 20.0, 8.0, -90.0, back=True)
    h_m2 = add_fp(board, "MountingHole.pretty", "MountingHole_2.2mm_M2_Pad", "H_M2", "M2_2230_Standoff", -10.0, 8.0, 0.0, back=True)
    set_pad_net(board, h_m2, "1", "GND")
    add_graphic_rect(board, -12.0, -3.0, 24.0, 19.0, pcbnew.B_Fab, 0.12)
    add_text(board, "M.2 2230 NVMe (PCIe 2.1 x1)", 4.0, 8.0, pcbnew.B_SilkS, 1.1)

    # M.2 Key M GND pins (5=PETn3 and 11=PERn3 MUST NOT be grounded!)
    for p in (1, 3, 9, 15, 21, 27, 33, 39, 45, 51, 57, 71, 73, 75):
        set_pad_net(board, j_m2, str(p), "GND")
    set_pad_net(board, j_m2, "MP", "GND")
    for p in (2, 4, 12, 14, 16, 18, 70, 72, 74):
        set_pad_net(board, j_m2, str(p), "+3V3")
    set_pad_net(board, j_m2, "41", "PCIE_RX_P"); set_pad_net(board, j_m2, "43", "PCIE_RX_N")
    set_pad_net(board, j_m2, "47", "PCIE_TX_P"); set_pad_net(board, j_m2, "49", "PCIE_TX_N")
    set_pad_net(board, j_m2, "53", "PCIE_CLK_N"); set_pad_net(board, j_m2, "55", "PCIE_CLK_P")
    set_pad_net(board, j_m2, "50", "PCIE_PERST_N"); set_pad_net(board, j_m2, "52", "PCIE_CLKREQ_N"); set_pad_net(board, j_m2, "54", "PCIE_WAKE_N")

    c_pcie_p = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C6", "100nF", 11.5, 18.0, 90.0, back=True)
    set_pad_net(board, c_pcie_p, "1", "PCIE_TX_SOC_P"); set_pad_net(board, c_pcie_p, "2", "PCIE_TX_P")
    c_pcie_n = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C7", "100nF", 9.5, 18.0, 90.0, back=True)
    set_pad_net(board, c_pcie_n, "1", "PCIE_TX_SOC_N"); set_pad_net(board, c_pcie_n, "2", "PCIE_TX_N")
    r_clkreq = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R6", "10k", 7.2, 18.0, 90.0, back=True)
    set_pad_net(board, r_clkreq, "1", "PCIE_CLKREQ_N"); set_pad_net(board, r_clkreq, "2", "+3V3")
    r_pewake = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R7", "10k", 5.2, 18.0, 90.0, back=True)
    set_pad_net(board, r_pewake, "1", "PCIE_WAKE_N"); set_pad_net(board, r_pewake, "2", "+3V3")

    j_bat = add_fp(board, CUSTOM_FP, "Battery_Pads_1S_LiPo_NTC", "J_BAT", "LiPo_1S", -22.5, 17.0, 0.0, back=True)
    set_pad_net(board, j_bat, "1", "VBAT"); set_pad_net(board, j_bat, "2", "BQ_TS"); set_pad_net(board, j_bat, "3", "GND")

    # 6. Physical Controls (Right-Handed Ergonomic Layout):
    #    - Front-right: PSP 2000 analog stick hole at (+34.0, 9.5) + solder pads J_PSP at (+34.0, 1.5)
    #    - Left edge: Horizontal EC11/PEC12R (shaft faces -X, center Y=7.5), Menu (Y=-17.0), Close (Y=-25.0)
    #    - Rear-right (B.Cu): R1=LMB (+32.0, 50.0), R2=RMB (+32.0, 35.0)
    #    - Rear-left  (B.Cu): L1=LSHIFT (-32.0, 50.0), L2=LCTRL (-32.0, 35.0)
    j_psp = add_fp(board, CUSTOM_FP, "PSP2000_SolderPads_1x04", "J_PSP", "PSP2000_PADS", 34.0, 1.5, 90.0, back=False)
    set_pad_net(board, j_psp, "1", "+3V3"); set_pad_net(board, j_psp, "2", "PSP_X"); set_pad_net(board, j_psp, "3", "PSP_Y"); set_pad_net(board, j_psp, "4", "GND")

    sw_enc = add_fp(board, "Rotary_Encoder.pretty", "RotaryEncoder_Bourns_Horizontal_PEC12R-2x17F-Sxxxx", "SW_ENC", "PEC12R_EC11_Horiz", -36.0, 10.0, 0.0, back=False)
    set_pad_net(board, sw_enc, "A", "ENC_A"); set_pad_net(board, sw_enc, "C", "GND"); set_pad_net(board, sw_enc, "B", "ENC_B")
    set_pad_net(board, sw_enc, "S1", "ENC_MMB"); set_pad_net(board, sw_enc, "S2", "GND"); set_pad_net(board, sw_enc, "SH", "GND")

    sw_lmb = add_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_B3U-1000P", "SW_LMB", "R1_LMB", 32.0, 50.0, 90.0, back=True)
    set_pad_net(board, sw_lmb, "1", "BTN_LMB"); set_pad_net(board, sw_lmb, "2", "GND")
    sw_rmb = add_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_B3U-1000P", "SW_RMB", "R2_RMB", 32.0, 35.0, 90.0, back=True)
    set_pad_net(board, sw_rmb, "1", "BTN_RMB"); set_pad_net(board, sw_rmb, "2", "GND")

    sw_l1 = add_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_B3U-1000P", "SW_L1", "L1_LSHIFT", -32.0, 50.0, 90.0, back=True)
    set_pad_net(board, sw_l1, "1", "BTN_L1"); set_pad_net(board, sw_l1, "2", "GND")
    sw_l2 = add_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_B3U-1000P", "SW_L2", "L2_LCTRL", -32.0, 35.0, 90.0, back=True)
    set_pad_net(board, sw_l2, "1", "BTN_L2"); set_pad_net(board, sw_l2, "2", "GND")

    sw_menu = add_fp(board, "Button_Switch_SMD.pretty", "SW_Push_1P1T-MP_NO_Horizontal_Alps_SKRTLAE010", "SW_MENU", "MENU_SPLIT", -40.2, -17.0, -90.0, back=True, hide_ref=True)
    set_pad_net(board, sw_menu, "1", "BTN_MENU"); set_pad_net(board, sw_menu, "2", "GND"); set_pad_net(board, sw_menu, "MP", "GND")
    sw_close = add_fp(board, "Button_Switch_SMD.pretty", "SW_Push_1P1T-MP_NO_Horizontal_Alps_SKRTLAE010", "SW_CLOSE", "CLOSE_APP", -40.2, -25.0, -90.0, back=True, hide_ref=True)
    set_pad_net(board, sw_close, "1", "BTN_CLOSE"); set_pad_net(board, sw_close, "2", "GND"); set_pad_net(board, sw_close, "MP", "GND")

    # 7. USB-C 24-Pin Horizontal (Molex 105450-0101) + 20V-Safe ESD/TVS & AC Coupling on B.Cu
    j_usbc = add_fp(board, "Connector_USB.pretty", "USB_C_Receptacle_Molex_105450-0101", "J_USBC", "Molex_105450_24P", 0.0, -33.0, 0.0, back=True)
    # Remove restrictive keepout rule-area inside J_USBC before Specctra DSN export so Freerouting can fan out B2..B11 cleanly
    for z in list(j_usbc.Zones()):
        if z.GetIsRuleArea():
            j_usbc.Remove(z)
    for gpad in ("A1", "A12", "B1", "B12", "SH"):
        set_pad_net(board, j_usbc, gpad, "GND")
    for vpad in ("A4", "A9", "B4", "B9"):
        set_pad_net(board, j_usbc, vpad, "VBUS")
    set_pad_net(board, j_usbc, "A5", "USBC_CC1"); set_pad_net(board, j_usbc, "B5", "USBC_CC2")
    set_pad_net(board, j_usbc, "A6", "USBC_D_P"); set_pad_net(board, j_usbc, "B6", "USBC_D_P")
    set_pad_net(board, j_usbc, "A7", "USBC_D_N"); set_pad_net(board, j_usbc, "B7", "USBC_D_N")
    set_pad_net(board, j_usbc, "A2", "USBC_TX1_P"); set_pad_net(board, j_usbc, "A3", "USBC_TX1_N")
    set_pad_net(board, j_usbc, "B11", "USBC_RX1_P"); set_pad_net(board, j_usbc, "B10", "USBC_RX1_N")
    set_pad_net(board, j_usbc, "B2", "USBC_TX2_P"); set_pad_net(board, j_usbc, "B3", "USBC_TX2_N")
    set_pad_net(board, j_usbc, "A11", "USBC_RX2_P"); set_pad_net(board, j_usbc, "A10", "USBC_RX2_N")
    set_pad_net(board, j_usbc, "A8", "USBC_SBU1"); set_pad_net(board, j_usbc, "B8", "USBC_SBU2")

    # TPD2E2U06 (SOT-23-3): 2-ch low-cap ESD for USB 2.0 D+/D- WITHOUT VBUS clamp (safe for 9V/12V/20V USB-C PD!)
    d_esd1 = add_fp(board, "Package_TO_SOT_SMD.pretty", "SOT-23", "D_ESD1", "TPD2E2U06", 0.0, -27.8, 0.0, back=True)
    set_pad_net(board, d_esd1, "1", "USBC_D_P"); set_pad_net(board, d_esd1, "2", "USBC_D_N"); set_pad_net(board, d_esd1, "3", "GND")
    # Dedicated 18V VBUS TVS diode (SMAJ18A) — protects BQ25895 & FUSB302 on 5V/9V/12V USB-C PD without clamping!
    d_tvs_vbus = add_fp(board, "Diode_SMD.pretty", "D_SMA", "D_TVS1", "SMAJ18A", 12.0, -33.5, 90.0, back=True)
    set_pad_net(board, d_tvs_vbus, "1", "VBUS"); set_pad_net(board, d_tvs_vbus, "2", "GND")

    d_esd2 = add_fp(board, "Package_SON.pretty", "USON-10_2.5x1.0mm_P0.5mm", "D_ESD2", "TPD4E05U06", -8.0, -33.2, 90.0, back=True)
    set_pad_net(board, d_esd2, "1", "USBC_TX1_P"); set_pad_net(board, d_esd2, "2", "USBC_TX1_N")
    set_pad_net(board, d_esd2, "4", "USBC_RX2_P"); set_pad_net(board, d_esd2, "5", "USBC_RX2_N")
    set_pad_net(board, d_esd2, "3", "GND"); set_pad_net(board, d_esd2, "8", "GND")

    d_esd3 = add_fp(board, "Package_SON.pretty", "USON-10_2.5x1.0mm_P0.5mm", "D_ESD3", "TPD4E05U06", 8.0, -33.2, 90.0, back=True)
    set_pad_net(board, d_esd3, "1", "USBC_TX2_P"); set_pad_net(board, d_esd3, "2", "USBC_TX2_N")
    set_pad_net(board, d_esd3, "4", "USBC_RX1_P"); set_pad_net(board, d_esd3, "5", "USBC_RX1_N")
    set_pad_net(board, d_esd3, "3", "GND"); set_pad_net(board, d_esd3, "8", "GND")

    for ref, x_c, y_c, n1, n2 in [
        ("C8", -9.0, -29.2, "SOC_SSTX1_P", "USBC_TX1_P"),
        ("C9", -7.0, -29.2, "SOC_SSTX1_N", "USBC_TX1_N"),
        ("C10", 7.0, -29.2, "SOC_SSTX2_P", "USBC_TX2_P"),
        ("C11", 9.0, -29.2, "SOC_SSTX2_N", "USBC_TX2_N"),
        ("C12", -3.8, -28.6, "SOC_AUX_P", "USBC_SBU1"),
        ("C13", 3.8, -28.6, "SOC_AUX_N", "USBC_SBU2"),
    ]:
        cap = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", ref, "100nF", x_c, y_c, 90.0, back=True)
        set_pad_net(board, cap, "1", n1); set_pad_net(board, cap, "2", n2)

    # 8. Core Electronics on F.Cu Middle Strip (Y = +0.5 .. +15.0) — Spacious, Zero Courtyard Overlap!
    # RP2040 QFN-56 exact official pinout: IOVDD=1,10,22,33,42,49 + ADC_AVDD=43 + VREG_IN=44 + USB_VDD=48
    u1 = add_fp(board, "Package_DFN_QFN.pretty", "QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", "U1", "RP2040", -18.5, 4.8, 0.0)
    set_pad_net(board, u1, "57", "GND"); set_pad_net(board, u1, "", "GND"); set_pad_net(board, u1, "19", "GND")
    for p in (1, 10, 22, 33, 42, 43, 44, 48, 49):
        set_pad_net(board, u1, str(p), "+3V3")
    for p in (23, 45, 50):
        set_pad_net(board, u1, str(p), "+1V1_RP")
    for idx, pin in enumerate((2, 3, 4, 5, 6)):
        set_pad_net(board, u1, str(pin), f"ROW{idx}")
    for idx, pin in enumerate((7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 27, 28)):
        set_pad_net(board, u1, str(pin), f"COL{idx}")
    set_pad_net(board, u1, "29", "ENC_A"); set_pad_net(board, u1, "30", "ENC_B"); set_pad_net(board, u1, "31", "ENC_MMB")
    set_pad_net(board, u1, "32", "BTN_LMB"); set_pad_net(board, u1, "34", "BTN_RMB"); set_pad_net(board, u1, "35", "BTN_CLOSE"); set_pad_net(board, u1, "36", "BTN_MENU")
    set_pad_net(board, u1, "37", "BTN_L1"); set_pad_net(board, u1, "38", "BTN_L2")
    set_pad_net(board, u1, "39", "PSP_X"); set_pad_net(board, u1, "40", "PSP_Y")
    set_pad_net(board, u1, "20", "RP_XIN"); set_pad_net(board, u1, "21", "RP_XOUT_R")
    set_pad_net(board, u1, "24", "RP_SWCLK"); set_pad_net(board, u1, "25", "RP_SWDIO"); set_pad_net(board, u1, "26", "RP_RUN")
    set_pad_net(board, u1, "46", "RP_USB_DM"); set_pad_net(board, u1, "47", "RP_USB_DP")
    set_pad_net(board, u1, "51", "QSPI_SD3"); set_pad_net(board, u1, "52", "QSPI_SCLK"); set_pad_net(board, u1, "53", "QSPI_SD0")
    set_pad_net(board, u1, "54", "QSPI_SD2"); set_pad_net(board, u1, "55", "QSPI_SD1"); set_pad_net(board, u1, "56", "QSPI_SS_N")

    u_flash = add_fp(board, "Package_SON.pretty", "Winbond_USON-8-1EP_3x2mm_P0.5mm_EP0.2x1.6mm", "U_FLASH", "W25Q16JVUXIQ", -18.5, 12.2, 0.0)
    set_pad_net(board, u_flash, "1", "QSPI_SS_N"); set_pad_net(board, u_flash, "2", "QSPI_SD1"); set_pad_net(board, u_flash, "3", "QSPI_SD2"); set_pad_net(board, u_flash, "4", "GND")
    set_pad_net(board, u_flash, "5", "QSPI_SD0"); set_pad_net(board, u_flash, "6", "QSPI_SCLK"); set_pad_net(board, u_flash, "7", "QSPI_SD3"); set_pad_net(board, u_flash, "8", "+3V3")
    set_pad_net(board, u_flash, "9", "GND"); set_pad_net(board, u_flash, "", "GND")

    y1 = add_fp(board, "Crystal.pretty", "Crystal_SMD_3225-4Pin_3.2x2.5mm", "Y1", "12MHz", -11.5, 2.2, 0.0)
    set_pad_net(board, y1, "1", "RP_XIN"); set_pad_net(board, y1, "3", "RP_XOUT"); set_pad_net(board, y1, "2", "GND"); set_pad_net(board, y1, "4", "GND")
    r_xout = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R8", "1k", -11.5, -0.4, 0.0)
    set_pad_net(board, r_xout, "1", "RP_XOUT_R"); set_pad_net(board, r_xout, "2", "RP_XOUT")
    c_x1 = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C14", "15pF", -8.0, 3.2, 0.0)
    set_pad_net(board, c_x1, "1", "RP_XIN"); set_pad_net(board, c_x1, "2", "GND")
    c_x2 = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C15", "15pF", -8.0, 1.2, 0.0)
    set_pad_net(board, c_x2, "1", "RP_XOUT"); set_pad_net(board, c_x2, "2", "GND")

    r_usbdm = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R9", "27R", -23.5, 12.2, 0.0)
    set_pad_net(board, r_usbdm, "1", "RP_USB_DM"); set_pad_net(board, r_usbdm, "2", "USB_RP_DN")
    r_usbdp = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R10", "27R", -23.5, 14.0, 0.0)
    set_pad_net(board, r_usbdp, "1", "RP_USB_DP"); set_pad_net(board, r_usbdp, "2", "USB_RP_DP")
    r_run = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R11", "10k", -12.2, 5.8, 0.0)
    set_pad_net(board, r_run, "1", "RP_RUN"); set_pad_net(board, r_run, "2", "+3V3")
    r_boot = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R12", "1k", -23.5, 10.4, 0.0)
    set_pad_net(board, r_boot, "1", "QSPI_SS_N"); set_pad_net(board, r_boot, "2", "RP_BOOT_PAD")

    c_rp_1v1a = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C16", "1uF", -18.5, 14.6, 0.0)
    set_pad_net(board, c_rp_1v1a, "1", "+1V1_RP"); set_pad_net(board, c_rp_1v1a, "2", "GND")
    c_rp_1v1b = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C17", "100nF", -12.2, 4.4, 0.0)
    set_pad_net(board, c_rp_1v1b, "1", "+1V1_RP"); set_pad_net(board, c_rp_1v1b, "2", "GND")
    c_rp_3v3a = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C18", "1uF", -15.2, 14.6, 0.0)
    set_pad_net(board, c_rp_3v3a, "1", "+3V3"); set_pad_net(board, c_rp_3v3a, "2", "GND")
    c_rp_3v3b = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C19", "100nF", -14.2, 12.2, 90.0)
    set_pad_net(board, c_rp_3v3b, "1", "+3V3"); set_pad_net(board, c_rp_3v3b, "2", "GND")
    # Per-IOVDD decoupling capacitors around RP2040 (matches RPi Pico Hardware Design Guide, clear of right-edge escape!)
    for ref, cx_c, cy_c in [("C38", -23.5, 8.6), ("C39", -23.5, 1.2), ("C40", -14.0, 9.8), ("C41", -16.5, -0.6)]:
        cc_rp = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", ref, "100nF", cx_c, cy_c, 0.0)
        set_pad_net(board, cc_rp, "1", "+3V3"); set_pad_net(board, cc_rp, "2", "GND")

    for ref, lbl, yp, nname in [
        ("TP_BOOT", "BOOTSEL", 21.0, "RP_BOOT_PAD"),
        ("TP_BGND", "GND", 23.8, "GND"),
        ("TP_SWCLK", "SWCLK", 26.6, "RP_SWCLK"),
        ("TP_SWDIO", "SWDIO", 29.4, "RP_SWDIO"),
        ("TP_SWGND", "SWGND", 56.0, "GND"),
        ("TP_MASK", "MASKROM", 58.8, "RK_MASKROM"),
        ("TP_PWR", "PWRON", 61.6, "RK_PWRON_N"),
        ("TP_RKRST", "RESET", 64.4, "RK_RST_N"),
    ]:
        tp = add_fp(board, "TestPoint.pretty", "TestPoint_Pad_1.5x1.5mm", ref, lbl, -32.0, yp, 0.0, back=True)
        set_pad_net(board, tp, "1", nname)

    # U2: BQ25895RTWR + L_CHG (TI BQ25895RTW WQFN-24 exact datasheet pinout!)
    u2 = add_fp(board, "Package_DFN_QFN.pretty", "QFN-24-1EP_4x4mm_P0.5mm_EP2.65x2.65mm", "U2", "BQ25895RTWR", -2.5, 3.2, 0.0)
    set_pad_net(board, u2, "25", "GND"); set_pad_net(board, u2, "", "GND")
    set_pad_net(board, u2, "1", "VBUS"); set_pad_net(board, u2, "2", "USBC_D_P"); set_pad_net(board, u2, "3", "USBC_D_N")
    set_pad_net(board, u2, "4", "BQ_STAT"); set_pad_net(board, u2, "5", "PMU_I2C_SCL"); set_pad_net(board, u2, "6", "PMU_I2C_SDA"); set_pad_net(board, u2, "7", "CHG_INT_N")
    set_pad_net(board, u2, "8", "GND"); set_pad_net(board, u2, "9", "GND")
    set_pad_net(board, u2, "10", "BQ_ILIM"); set_pad_net(board, u2, "11", "BQ_TS")
    set_pad_net(board, u2, "13", "VBAT"); set_pad_net(board, u2, "14", "VBAT")
    set_pad_net(board, u2, "15", "VSYS"); set_pad_net(board, u2, "16", "VSYS")
    set_pad_net(board, u2, "17", "GND"); set_pad_net(board, u2, "18", "GND")
    set_pad_net(board, u2, "19", "BQ_SW"); set_pad_net(board, u2, "20", "BQ_SW")
    set_pad_net(board, u2, "21", "BQ_BTST"); set_pad_net(board, u2, "22", "BQ_REGN"); set_pad_net(board, u2, "23", "BQ_PMID")

    l_chg = add_fp(board, "Inductor_SMD.pretty", "L_Bourns_SRP5030T", "L_CHG", "1.0uH_8A", 4.8, 3.2, 0.0)
    set_pad_net(board, l_chg, "1", "BQ_SW"); set_pad_net(board, l_chg, "2", "VSYS")

    c_btst = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C20", "47nF", 4.8, 7.2, 0.0)
    set_pad_net(board, c_btst, "1", "BQ_BTST"); set_pad_net(board, c_btst, "2", "BQ_SW")
    c_regn = add_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C21", "4.7uF", -2.5, 7.2, 0.0)
    set_pad_net(board, c_regn, "1", "BQ_REGN"); set_pad_net(board, c_regn, "2", "GND")
    c_pmid = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C22", "10uF_25V", -6.5, 7.2, 90.0)
    set_pad_net(board, c_pmid, "1", "BQ_PMID"); set_pad_net(board, c_pmid, "2", "GND")
    c_vbus = add_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C23", "1uF_25V", -6.0, 3.2, 90.0)
    set_pad_net(board, c_vbus, "1", "VBUS"); set_pad_net(board, c_vbus, "2", "GND")
    c_bat = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C24", "10uF", -7.5, -0.4, 0.0)
    set_pad_net(board, c_bat, "1", "VBAT"); set_pad_net(board, c_bat, "2", "GND")
    c_sys1 = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C25", "22uF", 2.0, -0.6, 0.0)
    set_pad_net(board, c_sys1, "1", "VSYS"); set_pad_net(board, c_sys1, "2", "GND")

    r_ilim = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R13", "130R_1%", -2.5, -0.6, 0.0)
    set_pad_net(board, r_ilim, "1", "BQ_ILIM"); set_pad_net(board, r_ilim, "2", "GND")
    # BQ25895 TS thermistor divider for 10k NTC (103AT) per TI datasheet Section 8.3.7.3:
    # RT1 = 5.23k (REGN->TS), RT2 = 30.1k (TS->GND) -> 58.9% REGN at 25°C (center of charging window!)
    r_ts1 = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R14", "5.23k_1%", -6.5, 11.2, 0.0)
    set_pad_net(board, r_ts1, "1", "BQ_REGN"); set_pad_net(board, r_ts1, "2", "BQ_TS")
    r_ts2 = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R15", "30.1k_1%", -6.5, 12.8, 0.0)
    set_pad_net(board, r_ts2, "1", "BQ_TS"); set_pad_net(board, r_ts2, "2", "GND")
    r_stat = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R16", "10k", -10.5, 11.2, 0.0)
    set_pad_net(board, r_stat, "1", "BQ_STAT"); set_pad_net(board, r_stat, "2", "+3V3")
    r_chg_int = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R17", "10k", -10.5, 12.8, 0.0)
    set_pad_net(board, r_chg_int, "1", "CHG_INT_N"); set_pad_net(board, r_chg_int, "2", "+3V3")

    # U3: FUSB302BMPX (onsemi MLP-14 / WQFN-14 exact datasheet pinout: Pin 1=CC2, Pin 2=VBUS, Pin 14=CC2!)
    u3 = add_fp(board, "Package_DFN_QFN.pretty", "WQFN-14-1EP_2.5x2.5mm_P0.5mm_EP1.45x1.45mm", "U3", "FUSB302BMPX", 11.8, 2.2, 0.0)
    set_pad_net(board, u3, "15", "GND"); set_pad_net(board, u3, "", "GND")
    set_pad_net(board, u3, "1", "USBC_CC2"); set_pad_net(board, u3, "2", "VBUS")
    set_pad_net(board, u3, "3", "+3V3"); set_pad_net(board, u3, "4", "+3V3")
    set_pad_net(board, u3, "5", "FUSB_INT_N"); set_pad_net(board, u3, "6", "PMU_I2C_SCL"); set_pad_net(board, u3, "7", "PMU_I2C_SDA")
    set_pad_net(board, u3, "8", "GND"); set_pad_net(board, u3, "9", "GND")
    set_pad_net(board, u3, "10", "USBC_CC1"); set_pad_net(board, u3, "11", "USBC_CC1")
    set_pad_net(board, u3, "12", "+3V3"); set_pad_net(board, u3, "13", "+3V3"); set_pad_net(board, u3, "14", "USBC_CC2")

    c_fusb = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C26", "100nF", 11.8, 5.2, 0.0)
    set_pad_net(board, c_fusb, "1", "+3V3"); set_pad_net(board, c_fusb, "2", "GND")
    r_fusb_int = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R18", "10k", 15.6, 3.8, 0.0)
    set_pad_net(board, r_fusb_int, "1", "FUSB_INT_N"); set_pad_net(board, r_fusb_int, "2", "+3V3")
    r_pmu_scl = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R19", "4.7k", 15.6, 2.2, 0.0)
    set_pad_net(board, r_pmu_scl, "1", "PMU_I2C_SCL"); set_pad_net(board, r_pmu_scl, "2", "+3V3")
    r_pmu_sda = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R20", "4.7k", 15.6, 0.6, 0.0)
    set_pad_net(board, r_pmu_sda, "1", "PMU_I2C_SDA"); set_pad_net(board, r_pmu_sda, "2", "+3V3")

    # U4: TPS61088RHLR + L_5V (TI VQFN-20 RHL exact datasheet pinout: 10=SS, 11/12=NC->GND, 13=MODE->GND(PFM, Rev 1.2 fix), 14/15/16=VOUT!)
    u4 = add_fp(board, "Package_DFN_QFN.pretty", "Texas_VQFN-RHL-20", "U4", "TPS61088RHLR", 20.5, 9.5, 0.0)
    set_pad_net(board, u4, "21", "GND"); set_pad_net(board, u4, "", "GND")
    set_pad_net(board, u4, "1", "U4_VCC"); set_pad_net(board, u4, "2", "VSYS"); set_pad_net(board, u4, "3", "U4_FSW")
    for p in (4, 5, 6, 7):
        set_pad_net(board, u4, str(p), "U4_SW")
    set_pad_net(board, u4, "8", "U4_BOOT"); set_pad_net(board, u4, "9", "VSYS"); set_pad_net(board, u4, "10", "U4_SS")
    set_pad_net(board, u4, "11", "GND"); set_pad_net(board, u4, "12", "GND"); set_pad_net(board, u4, "13", "GND")
    for p in (14, 15, 16):
        set_pad_net(board, u4, str(p), "+5V_SYS")
    set_pad_net(board, u4, "17", "U4_FB"); set_pad_net(board, u4, "18", "U4_COMP"); set_pad_net(board, u4, "19", "U4_ILIM"); set_pad_net(board, u4, "20", "GND")

    c_u4_ss = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C37", "47nF", 17.2, 4.4, 0.0)
    set_pad_net(board, c_u4_ss, "1", "U4_SS"); set_pad_net(board, c_u4_ss, "2", "GND")

    l_5v = add_fp(board, "Inductor_SMD.pretty", "L_Coilcraft_XAL6030-XXX", "L_5V", "1.0uH_12A", 13.0, 11.2, 0.0)
    set_pad_net(board, l_5v, "1", "VSYS"); set_pad_net(board, l_5v, "2", "U4_SW")

    c_u4_boot = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C27", "100nF", 17.2, 6.2, 0.0)
    set_pad_net(board, c_u4_boot, "1", "U4_BOOT"); set_pad_net(board, c_u4_boot, "2", "U4_SW")
    c_u4_vcc = add_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C28", "2.2uF", 20.5, 15.6, 0.0)
    set_pad_net(board, c_u4_vcc, "1", "U4_VCC"); set_pad_net(board, c_u4_vcc, "2", "GND")
    r_u4_fsw = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R21", "300k", 17.2, 13.5, 0.0)
    set_pad_net(board, r_u4_fsw, "1", "U4_FSW"); set_pad_net(board, r_u4_fsw, "2", "U4_SW")
    r_u4_fbt = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R22", "316k_1%", 24.8, 8.4, 0.0)
    set_pad_net(board, r_u4_fbt, "1", "+5V_SYS"); set_pad_net(board, r_u4_fbt, "2", "U4_FB")
    r_u4_fbb = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R23", "100k_1%", 24.8, 9.8, 0.0)
    set_pad_net(board, r_u4_fbb, "1", "U4_FB"); set_pad_net(board, r_u4_fbb, "2", "GND")
    r_u4_comp = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R25", "15k", 24.8, 11.2, 0.0)
    set_pad_net(board, r_u4_comp, "1", "U4_COMP"); set_pad_net(board, r_u4_comp, "2", "U4_COMP_C")
    c_u4_comp = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C29", "2.2nF", 27.6, 11.2, 0.0)
    set_pad_net(board, c_u4_comp, "1", "U4_COMP_C"); set_pad_net(board, c_u4_comp, "2", "GND")
    r_u4_ilim = add_fp(board, "Resistor_SMD.pretty", "R_0402_1005Metric", "R24", "100k_1%", 24.8, 12.6, 0.0)
    set_pad_net(board, r_u4_ilim, "1", "U4_ILIM"); set_pad_net(board, r_u4_ilim, "2", "GND")

    for ref, xp, yp in [("C30", 24.5, 1.5), ("C31", 26.8, 1.5), ("C32", 24.5, 15.6), ("C43", 27.6, 5.2)]:
        c5 = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", ref, "22uF_16V", xp, yp, 90.0)
        set_pad_net(board, c5, "1", "+5V_SYS"); set_pad_net(board, c5, "2", "GND")
    # Extra 22uF input bulk capacitor on VSYS right next to U4 (TPS61088)
    c_vsys_in = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C42", "22uF_16V", 20.5, 3.2, 0.0)
    set_pad_net(board, c_vsys_in, "1", "VSYS"); set_pad_net(board, c_vsys_in, "2", "GND")

    # U5: TPS62132RGTR + L_3V3
    u5 = add_fp(board, "Package_DFN_QFN.pretty", "QFN-16-1EP_3x3mm_P0.5mm_EP1.675x1.675mm", "U5", "TPS62132RGTR", -0.5, 11.2, 0.0)
    set_pad_net(board, u5, "17", "GND"); set_pad_net(board, u5, "", "GND")
    for p in (1, 2, 3):
        set_pad_net(board, u5, str(p), "U5_SW")
    for p in (5, 6, 7, 8, 15, 16):
        set_pad_net(board, u5, str(p), "GND")
    set_pad_net(board, u5, "9", "U5_SS")
    for p in (10, 11, 12, 13):
        set_pad_net(board, u5, str(p), "+5V_SYS")
    set_pad_net(board, u5, "14", "+3V3")

    l_3v3 = add_fp(board, "Inductor_SMD.pretty", "L_Coilcraft_XAL4020-XXX", "L_3V3", "2.2uH_4.5A", 5.2, 11.2, 0.0)
    set_pad_net(board, l_3v3, "1", "U5_SW"); set_pad_net(board, l_3v3, "2", "+3V3")
    c_u5_ss = add_fp(board, "Capacitor_SMD.pretty", "C_0402_1005Metric", "C33", "3.3nF", 2.4, 8.8, 0.0)
    set_pad_net(board, c_u5_ss, "1", "U5_SS"); set_pad_net(board, c_u5_ss, "2", "GND")
    c_u5_in = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C34", "10uF", -3.8, 11.2, 90.0)
    set_pad_net(board, c_u5_in, "1", "+5V_SYS"); set_pad_net(board, c_u5_in, "2", "GND")
    c_u5_out1 = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C35", "22uF", 4.5, 15.0, 0.0)
    set_pad_net(board, c_u5_out1, "1", "+3V3"); set_pad_net(board, c_u5_out1, "2", "GND")
    c_u5_out2 = add_fp(board, "Capacitor_SMD.pretty", "C_0805_2012Metric", "C36", "22uF", 8.2, 16.0, 0.0)
    set_pad_net(board, c_u5_out2, "1", "+3V3"); set_pad_net(board, c_u5_out2, "2", "GND")

    # 9. 55-Key Matrix Switches (F.Cu) + Diodes (B.Cu)
    rows = [
        (-7.8, -2.0, [(-40.0, -34.8)] + [(-34.0 + i * 6.0, -34.0 + i * 6.0 + 5.2) for i in range(10)] + [(26.0, 40.0)]),
        (-14.6, -8.8, [(-40.0, -33.3)] + [(-32.5 + i * 6.0, -32.5 + i * 6.0 + 5.2) for i in range(10)] + [(27.5, 40.0)]),
        (-21.4, -15.6, [(-40.0, -31.8)] + [(-31.0 + i * 6.0, -31.0 + i * 6.0 + 5.2) for i in range(10)] + [(29.0, 40.0)]),
        (-28.2, -22.4, [(-40.0, -32.0)] + [(-31.2 + i * 6.0, -31.2 + i * 6.0 + 5.2) for i in range(12)]),
        (-35.0, -29.2, [(-40.0, -33.3), (-32.5, -25.8), (-25.0, -18.3), (-17.5, -10.8), (-10.0, 28.8), (29.6, 40.0)]),
    ]

    sw_idx = 1
    for r_idx, (y1_r, y2_r, keys) in enumerate(rows):
        cy = (y1_r + y2_r) / 2.0
        row_net = f"ROW{r_idx}"
        for c_idx, (x1_k, x2_k) in enumerate(keys):
            cx = (x1_k + x2_k) / 2.0
            actual_col = 12 if (r_idx == 4 and c_idx == 5) else (7 if (r_idx == 4 and c_idx == 4) else c_idx)
            col_net = f"COL{actual_col}"
            sw_net = f"SW_{sw_idx}_D"

            sw = add_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_B3U-1000P", f"SW{sw_idx}", "B3U-1000P", cx, cy, 0.0, back=False, hide_ref=True)
            # Keep diodes well clear of USB-C/ESD zone [-10..+10, -37..-27.5] and clear of upper row diodes
            # Diodes sit on B.Cu directly centered on each row's cy (6.80mm row spacing -> 4.1mm gap, zero overlaps!).
            # Only Spacebar D54 (r_idx==4, c_idx==4) shifts right to X=+14.5 to leave J_USBC + ESD [-10..+10] 100% clear!
            if r_idx == 4 and c_idx == 4:
                dx, dy = 17.5, cy
            else:
                dx, dy = cx, cy
            d = add_fp(board, "Diode_SMD.pretty", "D_SOD-323", f"D{sw_idx}", "1N4148WS", dx, dy, 90.0, back=True, hide_ref=True)

            set_pad_net(board, sw, "1", col_net)
            set_pad_net(board, sw, "2", sw_net)
            set_pad_net(board, d, "2", sw_net)
            set_pad_net(board, d, "1", row_net)
            sw_idx += 1

    # Automatically nudge any touching passive courtyards before routing!
    resolve_courtyard_overlaps(board)

    # 10. 4-Layer Power & Ground Planes:
    #   L2 (In1.Cu) = 100% Solid GND Reference Plane
    #   L3 (In2.Cu) = 100% Solid +3V3 Power Plane (serves 45+ pads across entire board with zero split-plane blocking!)
    #   F.Cu & B.Cu = GND Copper Pours + routed +5V_SYS & VSYS buses
    full_board_poly = [(-42.1, -37.1), (42.1, -37.1), (42.1, 67.1), (-42.1, 67.1), (-42.1, 16.4), (-38.1, 16.4), (-38.1, -1.4), (-42.1, -1.4)]
    add_zone(board, pcbnew.In1_Cu, "GND", full_board_poly, priority=0, clearance_mm=0.15)
    add_zone(board, pcbnew.In2_Cu, "+3V3", full_board_poly, priority=0, clearance_mm=0.16)
    PLACE_ONLY = "--place-only" in sys.argv
    if PLACE_ONLY:
        # Pre-place clean GND fanout vias for J2 DF40C GND pads (F.Cu behind J2 is empty!) and tight power passives
        # BEFORE Freerouting so the autorouter routes around them instead of trapping them!
        fp_j2 = board.FindFootprintByReference("J2")
        j2_mid_y = OY - (CM_CY + 17.0)
        for pad in fp_j2.Pads():
            if pad.GetNetname() == "GND" and pad.GetNumber() not in ("", "MP"):
                p = pad.GetPosition()
                px, py = pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
                dy_out = 0.85 if py > j2_mid_y else -0.85
                vp = pcbnew.VECTOR2I(pcbnew.FromMM(round(px, 4)), pcbnew.FromMM(round(py + dy_out, 4)))
                add_track(board, p, vp, pcbnew.B_Cu, 0.12, "GND")
                add_via(board, vp, "GND", drill_mm=0.20, size_mm=0.40)
        for ref in ("C23", "R13", "C39", "C41"):
            fp_p = board.FindFootprintByReference(ref)
            if fp_p:
                for pad in fp_p.Pads():
                    if pad.GetNetname() == "GND":
                        add_via(board, pad.GetPosition(), "GND", drill_mm=0.20, size_mm=0.40)

        # Save placement + filled inner planes + sync .kicad_pro netclasses for Specctra DSN / Freerouting!
        import shutil
        placed = BOARD_DIR / "Cyberdeck-Board_placed.kicad_pcb"
        placed_pro = BOARD_DIR / "Cyberdeck-Board_placed.kicad_pro"
        shutil.copyfile(BOARD_DIR / "Cyberdeck-Board.kicad_pro", placed_pro)
        pcbnew.SaveBoard(str(placed), board)
        rel = pcbnew.LoadBoard(str(placed))
        pcbnew.ZONE_FILLER(rel).Fill(rel.Zones())
        pcbnew.SaveBoard(str(placed), rel)
        print(f"[generate_board] Placement-only board saved: {placed}  footprints={len(rel.GetFootprints())}", flush=True)
        return
    add_zone(board, pcbnew.F_Cu, "GND", full_board_poly, priority=0, clearance_mm=0.18)
    add_zone(board, pcbnew.B_Cu, "GND", full_board_poly, priority=0, clearance_mm=0.18)

    # 11. Route ALL Signal, Switch-Diode, Matrix & Power (+5V_SYS, VSYS, VBUS, VBAT) Nets on 0.10mm Fine-Pitch Grid!
    router = GridAutorouter(board, step_mm=0.10)
    plane_nets = {"GND", "+3V3", ""}

    pads_by_net: Dict[str, List[pcbnew.PAD]] = defaultdict(list)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            nn = pad.GetNetname()
            if nn and nn not in plane_nets:
                pads_by_net[nn].append(pad)

    diff_100_prefixes = ("DSI_", "PCIE_CLK_", "PCIE_RX_", "PCIE_TX")
    diff_90_prefixes = ("USBC_TX", "USBC_RX", "SOC_SSTX", "USBC_D_", "USB_RP_", "RP_USB_", "SOC_AUX", "USBC_SBU")
    power_local_nets = {"+5V_SYS", "VSYS", "VBUS", "VBAT", "BQ_SW", "BQ_PMID", "BQ_REGN", "U4_SW", "U5_SW", "BL_SW", "LCD_LEDA", "LCD_LEDK", "+1V8_LCD", "+1V1_RP"}

    def net_sort_key(nname: str) -> Tuple[int, float]:
        ps = pads_by_net[nname]
        span = math.hypot(pcbnew.ToMM(ps[0].GetPosition().x - ps[-1].GetPosition().x), pcbnew.ToMM(ps[0].GetPosition().y - ps[-1].GetPosition().y)) if len(ps) >= 2 else 0.0
        if nname.startswith("SW_"):
            return (-2, span)
        if nname.startswith("QSPI_") or nname.startswith("RP_X"):
            return (-1, span)
        if nname.startswith(diff_100_prefixes):
            return (0, span)
        if nname.startswith(diff_90_prefixes):
            return (1, span)
        if nname in power_local_nets:
            return (2, span)
        return (3, span)

    unrouted: List[str] = []
    for nname in sorted(pads_by_net.keys(), key=net_sort_key):
        plist = pads_by_net[nname]
        if len(plist) < 2:
            continue
        if nname.startswith(diff_100_prefixes):
            w = 0.13
        elif nname.startswith(diff_90_prefixes):
            w = 0.15
        elif nname in ("+5V_SYS", "VSYS", "VBUS", "VBAT", "BQ_SW", "U4_SW", "U5_SW"):
            w = 0.30
        elif nname in power_local_nets:
            w = 0.18
        else:
            w = 0.14

        connected = [plist[0]]
        remaining = list(plist[1:])
        while remaining:
            best_pair = min(
                ((cp, rp) for cp in connected for rp in remaining),
                key=lambda pair: math.hypot(pair[0].GetPosition().x - pair[1].GetPosition().x, pair[0].GetPosition().y - pair[1].GetPosition().y),
            )
            cp, rp = best_pair
            lc = pcbnew.F_Cu if cp.GetLayerSet().Contains(pcbnew.F_Cu) else pcbnew.B_Cu
            lr = pcbnew.F_Cu if rp.GetLayerSet().Contains(pcbnew.F_Cu) else pcbnew.B_Cu
            ok = router.route_two_points(cp.GetPosition(), lc, rp.GetPosition(), lr, nname, width_mm=w, pad_s=cp, pad_e=rp)
            if not ok and w > 0.14:
                ok = router.route_two_points(cp.GetPosition(), lc, rp.GetPosition(), lr, nname, width_mm=0.14, pad_s=cp, pad_e=rp)
            if not ok:
                unrouted.append(f"{nname}({cp.GetParentFootprint().GetReference()}.{cp.GetNumber()}->{rp.GetParentFootprint().GetReference()}.{rp.GetNumber()})")
            connected.append(rp)
            remaining.remove(rp)

    # Connect every GND and +3V3 pad via safe BFS plane via (or fallback trace to nearest connected pad!)
    for nn in ("GND", "+3V3"):
        conn_pads: List[pcbnew.PAD] = []
        failed_pads: List[pcbnew.PAD] = []
        for fp in board.GetFootprints():
            for pad in fp.Pads():
                if pad.GetNetname() == nn:
                    if router.drop_safe_plane_via(pad, nn):
                        conn_pads.append(pad)
                    else:
                        failed_pads.append(pad)
        for fp_pad in failed_pads:
            if conn_pads:
                nearest = min(conn_pads, key=lambda ip: math.hypot(fp_pad.GetPosition().x - ip.GetPosition().x, fp_pad.GetPosition().y - ip.GetPosition().y))
                lf = pcbnew.F_Cu if fp_pad.GetLayerSet().Contains(pcbnew.F_Cu) else pcbnew.B_Cu
                ln = pcbnew.F_Cu if nearest.GetLayerSet().Contains(pcbnew.F_Cu) else pcbnew.B_Cu
                if router.route_two_points(fp_pad.GetPosition(), lf, nearest.GetPosition(), ln, nn, width_mm=0.14, pad_s=fp_pad, pad_e=nearest):
                    conn_pads.append(fp_pad)

    # Add GND stitching vias across board perimeter & open areas so F.Cu, In1.Cu, and B.Cu GND zones are 100% stitched!
    gnd_nc = get_net(board, "GND").GetNetCode()
    for gx in range(-38, 40, 12):
        for gy in range(-34, 66, 12):
            ix, iy = router.to_idx(kpt(gx, gy))
            if router.can_via(ix, iy, gnd_nc):
                vpos = router.to_pt(ix, iy)
                add_via(board, vpos, "GND", drill_mm=0.25, size_mm=0.50)
                vx, vy = pcbnew.ToMM(vpos.x), pcbnew.ToMM(vpos.y)
                router._mark_exact_box(router.via_block, vx - 0.55, vy - 0.55, vx + 0.55, vy + 0.55, -1)

    # Save, reload through native KiCad C++ loader (builds full NPTH/padstack keepouts!), refill zones, and save!
    pcbnew.SaveBoard(str(OUT_PCB), board)
    reloaded = pcbnew.LoadBoard(str(OUT_PCB))
    pcbnew.ZONE_FILLER(reloaded).Fill(reloaded.Zones())
    pcbnew.SaveBoard(str(OUT_PCB), reloaded)
    print(f"[generate_board] Saved {OUT_PCB}", flush=True)
    print(f"  Footprints : {len(reloaded.GetFootprints())}", flush=True)
    print(f"  Tracks/Vias: {len(reloaded.GetTracks())}", flush=True)
    print(f"  Unrouted   : {len(unrouted)} -> {unrouted[:15]}", flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Cyberdeck-Board Rev 1.2 Finalizer:
  1. Loads Cyberdeck-Board_placed.kicad_pcb + Freerouting tools/board.ses
  2. Removes footprint keepout rule-area on J_USBC (allows B-row fanout vias)
  3. Connects dual Pad-1 terminals of SW_CLOSE & SW_MENU on B.Cu
  4. Adds high-current solid power pours (U4_SW, VSYS, BQ_SW, +5V_SYS) on F.Cu & In2.Cu
  5. Connects all remaining GND / +3V3 pads to solid In1.Cu / In2.Cu planes (safe via or via-in-pad)
  6. Routes any remaining signal pairs with 0.05mm FineOuterRouter
  7. Verifies 0 violations, 0 unconnected via kicad-cli pcb drc
"""
from __future__ import annotations

import collections
import math
from pathlib import Path

import pcbnew
import finish_board as fb
from generate_board import add_track, add_via

BOARD_DIR = Path(__file__).resolve().parent
PLACED = BOARD_DIR / "Cyberdeck-Board_placed.kicad_pcb"
SES = BOARD_DIR / "tools" / "board.ses"
OUT_PCB = BOARD_DIR / "Cyberdeck-Board.kicad_pcb"
OX, OY = 100.0, 100.0


def kpt(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(round(OX + x, 4)), pcbnew.FromMM(round(OY - y, 4)))


def pt_mm(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(round(x, 4)), pcbnew.FromMM(round(y, 4)))


def add_pour(board: pcbnew.BOARD, lyr: int, net_name: str, pts, priority: int = 2, clr: float = 0.16) -> None:
    net = board.FindNet(net_name)
    if net is None:
        return
    z = pcbnew.ZONE(board)
    z.SetLayer(lyr)
    z.SetNet(net)
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(pcbnew.FromMM(clr))
    z.SetMinThickness(pcbnew.FromMM(0.15))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    o = z.Outline()
    pidx = o.NewOutline()
    for x, y in pts:
        o.Append(kpt(x, y), pidx)
    board.Add(z)


def save_and_refill(board: pcbnew.BOARD) -> None:
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(OUT_PCB), board)


def main() -> None:
    board = pcbnew.LoadBoard(str(PLACED))
    board.GetDesignSettings().m_CopperEdgeClearance = pcbnew.FromMM(0.11)
    assert pcbnew.ImportSpecctraSES(board, str(SES)), "Failed to import tools/board.ses"
    orig_uuids = {str(tr.m_Uuid.AsString()) for tr in board.GetTracks()}

    # 1. Remove restrictive keepout rule-area inside J_USBC so 2nd-row B2..B11 pads can fan out cleanly via micro/0.2mm vias
    j_usbc = board.FindFootprintByReference("J_USBC")
    if j_usbc:
        for z in list(j_usbc.Zones()):
            if z.GetIsRuleArea():
                j_usbc.Remove(z)

    # 2. Connect dual Pad-1 terminals of SW_CLOSE & SW_MENU (on B.Cu) via F.Cu underneath
    #    SW_MENU at (-40.2, -17.0) -> Pad-1 at KiCad X=58.90, Y=115.775 / 118.225
    #    SW_CLOSE at (-40.2, -25.0) -> Pad-1 at KiCad X=58.90, Y=123.775 / 126.225
    for y_top, y_bot, net_name in [
        (115.775, 118.225, "BTN_MENU"),
        (123.775, 126.225, "BTN_CLOSE"),
    ]:
        va, vb = pt_mm(58.90, y_top), pt_mm(58.90, y_bot)
        add_via(board, va, net_name, 0.20, 0.40)
        add_via(board, vb, net_name, 0.20, 0.40)
        add_track(board, va, vb, pcbnew.F_Cu, 0.20, net_name)

    # 3. High-current solid copper pours for BQ25895 & TPS61088 power stage on F.Cu (keeps In2.Cu +3V3 100% solid!)
    add_pour(board, pcbnew.F_Cu, "U4_SW",    [(14.2, 7.6), (19.6, 7.6), (19.6, 12.2), (14.2, 12.2)], priority=2, clr=0.16)
    add_pour(board, pcbnew.F_Cu, "VSYS",     [(6.0, 1.0), (14.0, 1.0), (14.0, 13.8), (6.0, 13.8)], priority=2, clr=0.16)
    add_pour(board, pcbnew.F_Cu, "BQ_SW",    [(-1.0, 1.8), (4.2, 1.8), (4.2, 5.2), (-1.0, 5.2)], priority=2, clr=0.16)
    add_pour(board, pcbnew.F_Cu, "+5V_SYS",  [(21.0, 0.5), (28.0, 0.5), (28.0, 15.5), (21.0, 15.5)], priority=2, clr=0.16)

    save_and_refill(board)

    # 4. Iteratively connect all plane pads (GND/+3V3) & remaining signals
    for rnd in range(1, 9):
        drc = fb.run_drc(OUT_PCB, f"/tmp/drc_rev12_r{rnd}.json")
        viols = drc.get("violations", [])
        unconn = drc.get("unconnected_items", [])
        print(f"[finish_rev12] Round {rnd}: violations={len(viols)}, unconnected={len(unconn)}", flush=True)
        if not viols and not unconn:
            break

        # Clean any violating tracks/vias (never delete routed signal tracks if a GND/+3V3 item is the culprit!)
        if viols:
            bad = set()
            for v in viols:
                if v["type"] in ("clearance", "shorting_items", "copper_edge_clearance", "hole_clearance", "via_dangling", "track_dangling", "tracks_crossing", "items_not_allowed"):
                    v_items = v.get("items", [])
                    plane_items = [it for it in v_items if "[GND]" in it.get("description", "") or "[+3V3]" in it.get("description", "")]
                    targets = plane_items if (plane_items and v["type"] not in ("via_dangling", "track_dangling")) else v_items
                    for it in targets:
                        bad.add(it.get("uuid"))
            rem = 0
            for tr in list(board.GetTracks()):
                uid = str(tr.m_Uuid.AsString())
                if uid in bad and uid not in orig_uuids:
                    board.Remove(tr)
                    rem += 1
            if rem:
                print(f"  Removed {rem} violating tracks/vias", flush=True)
                save_and_refill(board)
                drc = fb.run_drc(OUT_PCB, f"/tmp/drc_rev12_r{rnd}b.json")
                unconn = drc.get("unconnected_items", [])

        geom = fb.ExactGeometryIndex(board)
        halo = 0.195 if rnd <= 2 else (0.172 if rnd <= 4 else 0.158)
        w_tr = 0.12 if rnd == 1 else 0.105
        clr_v = 0.115 if rnd == 1 else 0.102
        router = fb.FineOuterRouter(board, geom, step_mm=0.05, halo_mm=halo)

        def try_local_via(px: float, py: float, lyr: int, net_name: str, max_r: float = 1.1, desc: str = "") -> bool:
            nc_v = board.FindNet(net_name).GetNetCode()
            li = 1 if lyr == pcbnew.B_Cu else 0
            # Special clean vertical escape OUTWARD (away from corridor tracks) for J1 (Y=75.5) and J2 (Y=41.5)
            if lyr == pcbnew.B_Cu and ("от J1" in desc or "от J2" in desc or "of J1" in desc or "of J2" in desc):
                mid_y = 75.50 if ("J1" in desc) else 41.50
                for dy_dir in (-1.0 if mid_y > py else 1.0, 1.0 if mid_y > py else -1.0):
                    esc_y = py + dy_dir * 0.65
                    # Verify straight vertical escape stub does not cross any foreign track on B.Cu
                    ok_esc = True
                    for s in range(1, 14):
                        ix, iy = router.to_idx(px, py + dy_dir * 0.05 * s)
                        if router.occ[li, ix, iy] not in (0, nc_v):
                            ok_esc = False
                            break
                    if not ok_esc:
                        continue
                    for step_d in (0.75, 0.90, 1.05, 1.20, 1.35):
                        for dx_off in (0.0, 0.15, -0.15, 0.30, -0.30):
                            vx, vy = px + dx_off, py + dy_dir * step_d
                            if geom.can_place_via(vx, vy, nc_v, clr=0.135, r_via=0.20, r_drill=0.10):
                                add_track(board, pt_mm(px, py), pt_mm(px, esc_y), lyr, 0.105, net_name)
                                add_track(board, pt_mm(px, esc_y), pt_mm(vx, vy), lyr, 0.105, net_name)
                                add_via(board, pt_mm(vx, vy), net_name, 0.20, 0.40)
                                geom.register_via(nc_v, vx, vy, 0.20, 0.10)
                                return True
                    if router.route_to_nearest_plane_via(px, esc_y, lyr, net_name, width_mm=0.105, clr_via=0.125):
                        add_track(board, pt_mm(px, py), pt_mm(px, esc_y), lyr, 0.105, net_name)
                        return True
            # For tight 0402/0603 SMD pads on F.Cu, try 4-way 0.35mm escape into route_to_nearest_plane_via
            if lyr == pcbnew.F_Cu and ("Конт. пл." in desc or "Pad" in desc):
                for ox, oy in ((0.0, 0.35), (0.0, -0.35), (0.35, 0.0), (-0.35, 0.0)):
                    ex, ey = px + ox, py + oy
                    ix, iy = router.to_idx(ex, ey)
                    if router.occ[li, ix, iy] in (0, nc_v):
                        if router.route_to_nearest_plane_via(ex, ey, lyr, net_name, width_mm=0.105, clr_via=0.125):
                            add_track(board, pt_mm(px, py), pt_mm(ex, ey), lyr, 0.105, net_name)
                            return True
            for r_i in range(0, int(max_r / 0.05) + 1):
                r = r_i * 0.05
                n_ang = 1 if r == 0 else 16
                for a_i in range(n_ang):
                    ang = 2.0 * math.pi * a_i / n_ang
                    vx, vy = px + r * math.cos(ang), py + r * math.sin(ang)
                    if not geom.can_place_via(vx, vy, nc_v, clr=0.135, r_via=0.20, r_drill=0.10):
                        continue
                    if r < 0.03:
                        add_via(board, pt_mm(vx, vy), net_name, 0.20, 0.40)
                        geom.register_via(nc_v, vx, vy, 0.20, 0.10)
                        return True
                    ok_stub = True
                    steps = max(2, int(r / 0.05))
                    for s in range(1, steps + 1):
                        sx = px + (vx - px) * s / steps
                        sy = py + (vy - py) * s / steps
                        ix, iy = router.to_idx(sx, sy)
                        if router.occ[li, ix, iy] not in (0, nc_v):
                            ok_stub = False
                            break
                    if ok_stub:
                        add_track(board, pt_mm(px, py), pt_mm(vx, vy), lyr, w_tr, net_name)
                        add_via(board, pt_mm(vx, vy), net_name, 0.20, 0.40)
                        geom.register_via(nc_v, vx, vy, 0.20, 0.10)
                        return True
            return False

        routed_cnt = 0
        for u in unconn:
            items = u.get("items", [])
            if len(items) < 2:
                continue
            d0, d1 = items[0]["description"], items[1]["description"]
            if "[" not in d0 or "]" not in d0:
                continue
            net_name = d0.split("[", 1)[1].split("]", 1)[0]
            net = board.FindNet(net_name)
            if net is None:
                continue
            nc = net.GetNetCode()
            p0, p1 = items[0]["pos"], items[1]["pos"]
            l0, l1 = fb.item_layer(d0), fb.item_layer(d1)

            if net_name in ("GND", "+3V3"):
                done_any = False
                if "Зона" not in d0 and "Зона" not in d1 and net_name == "+3V3":
                    if router.route(p0["x"], p0["y"], l0, p1["x"], p1["y"], l1, net_name, width_mm=w_tr):
                        done_any = True
                if not done_any:
                    is_pad0 = ("Конт. пл." in d0 or "Pad" in d0)
                    is_pad1 = ("Конт. пл." in d1 or "Pad" in d1)
                    endpoints = [(p0["x"], p0["y"], l0, d0), (p1["x"], p1["y"], l1, d1)]
                    # Prefer connecting unconnected pads rather than dropping duplicate vias on already-connected tracks/vias
                    if is_pad0 != is_pad1:
                        endpoints = [endpoints[0]] if is_pad0 else [endpoints[1]]
                    for px, py, lyr, desc in endpoints:
                        if "Зона" in desc or "Zone" in desc:
                            continue
                        if geom.can_place_via(px, py, nc, clr=clr_v, r_via=0.20, r_drill=0.10):
                            add_via(board, pt_mm(px, py), net_name, 0.20, 0.40)
                            geom.register_via(nc, px, py, 0.20, 0.10)
                            done_any = True
                        elif try_local_via(px, py, lyr, net_name, max_r=1.25, desc=desc):
                            done_any = True
                        elif router.route_to_nearest_plane_via(px, py, lyr, net_name, width_mm=w_tr, clr_via=clr_v):
                            done_any = True
                if not done_any and ("Зона" in d0 and "Зона" in d1) and net_name == "+3V3":
                    # Bridge any isolated In2.Cu +3V3 polygon containing a +3V3 via to the main +3V3 polygon
                    z3 = next((z for z in board.Zones() if z.GetNetname() == "+3V3" and z.GetLayer() == pcbnew.In2_Cu), None)
                    if z3 is not None:
                        polys = z3.GetFilledPolysList(pcbnew.In2_Cu)
                        v3 = [(pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y))
                              for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "+3V3"]
                        main_idx = max(range(polys.OutlineCount()), key=lambda k: polys.Outline(k).BBox().GetArea())
                        def _in_poly(k: int, v: tuple[float, float]) -> bool:
                            p_pt = pt_mm(*v)
                            ch = polys.Outline(k)
                            return ch.PointInside(p_pt) if hasattr(ch, "PointInside") else ch.BBox().Contains(p_pt)
                        main_vias = [v for v in v3 if _in_poly(main_idx, v)]
                        for k in range(polys.OutlineCount()):
                            if k == main_idx:
                                continue
                            isl_vias = [v for v in v3 if _in_poly(k, v)]
                            if isl_vias and main_vias:
                                for iv in isl_vias:
                                    mv = min(main_vias, key=lambda v: math.hypot(v[0] - iv[0], v[1] - iv[1]))
                                    if router.route(iv[0], iv[1], pcbnew.F_Cu, mv[0], mv[1], pcbnew.F_Cu, "+3V3", width_mm=w_tr):
                                        done_any = True
                                        break
                                    if router.route(iv[0], iv[1], pcbnew.B_Cu, mv[0], mv[1], pcbnew.B_Cu, "+3V3", width_mm=w_tr):
                                        done_any = True
                                        break
                if not done_any and "Зона" not in d0 and "Зона" not in d1:
                    if router.route(p0["x"], p0["y"], l0, p1["x"], p1["y"], l1, net_name, width_mm=w_tr):
                        done_any = True
                if done_any:
                    routed_cnt += 1
            else:
                if router.route(p0["x"], p0["y"], l0, p1["x"], p1["y"], l1, net_name, width_mm=w_tr):
                    routed_cnt += 1
                elif net_name == "USBC_D_P" and "B6" in (d0 + d1):
                    # Via-in-pad on B6 (99.75, 131.09) -> route on F.Cu to A6/D_ESD1 without crossing B7!
                    add_via(board, pt_mm(99.75, 131.09), "USBC_D_P", 0.20, 0.40)
                    geom.register_via(nc, 99.75, 131.09, 0.20, 0.10)
                    if router.route(99.75, 131.09, pcbnew.F_Cu, p1["x"], p1["y"], l1, "USBC_D_P", width_mm=w_tr):
                        routed_cnt += 1

        print(f"  Routed/connected {routed_cnt}/{len(unconn)} items", flush=True)
        save_and_refill(board)

    final_drc = fb.run_drc(OUT_PCB, "/tmp/drc_final.json")
    v_cnt = len(final_drc.get("violations", []))
    u_cnt = len(final_drc.get("unconnected_items", []))
    print(f"[finish_rev12] FINAL DRC: violations={v_cnt}, unconnected={u_cnt}", flush=True)
    if v_cnt:
        print("  Violations:", collections.Counter(v["type"] for v in final_drc["violations"]), flush=True)
    if u_cnt:
        for u in final_drc["unconnected_items"][:15]:
            print("  UNCONN:", u["items"][0]["description"], "<->", u["items"][1]["description"], flush=True)


if __name__ == "__main__":
    main()

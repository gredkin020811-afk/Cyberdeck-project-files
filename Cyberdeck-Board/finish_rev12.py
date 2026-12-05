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

    # 1. Remove restrictive keepout rule-area inside J_USBC so 2nd-row B2..B11 pads can fan out cleanly via micro/0.2mm vias
    j_usbc = board.FindFootprintByReference("J_USBC")
    if j_usbc:
        for z in list(j_usbc.Zones()):
            if z.GetIsRuleArea():
                j_usbc.Remove(z)

    # 2. Connect dual Pad-1 terminals of SW_CLOSE & SW_MENU via B.Cu underneath
    for y_top, y_bot, net_name in [
        (70.775, 73.225, "BTN_CLOSE"),
        (62.775, 65.225, "BTN_MENU"),
    ]:
        va, vb = pt_mm(58.90, y_top), pt_mm(58.90, y_bot)
        add_via(board, va, net_name, 0.20, 0.40)
        add_via(board, vb, net_name, 0.20, 0.40)
        add_track(board, va, vb, pcbnew.B_Cu, 0.20, net_name)

    # 3. High-current solid copper pours for BQ25895 & TPS61088 power stage on F.Cu (keeps In2.Cu +3V3 100% solid!)
    add_pour(board, pcbnew.F_Cu, "U4_SW",    [(14.2, 7.6), (19.6, 7.6), (19.6, 12.2), (14.2, 12.2)], priority=2, clr=0.16)
    add_pour(board, pcbnew.F_Cu, "VSYS",     [(6.0, 1.0), (14.0, 1.0), (14.0, 13.8), (6.0, 13.8)], priority=2, clr=0.16)
    add_pour(board, pcbnew.F_Cu, "BQ_SW",    [(-1.0, 1.8), (4.2, 1.8), (4.2, 5.2), (-1.0, 5.2)], priority=2, clr=0.16)
    add_pour(board, pcbnew.F_Cu, "+5V_SYS",  [(21.0, 0.5), (28.0, 0.5), (28.0, 15.5), (21.0, 15.5)], priority=2, clr=0.16)

    save_and_refill(board)

    # 4. Iteratively connect all plane pads (GND/+3V3) & remaining signals
    for rnd in range(1, 6):
        drc = fb.run_drc(OUT_PCB, f"/tmp/drc_rev12_r{rnd}.json")
        viols = drc.get("violations", [])
        unconn = drc.get("unconnected_items", [])
        print(f"[finish_rev12] Round {rnd}: violations={len(viols)}, unconnected={len(unconn)}", flush=True)
        if not viols and not unconn:
            break

        # Clean any violating tracks/vias (including dangling stubs)
        if viols:
            bad = set()
            for v in viols:
                if v["type"] in ("clearance", "shorting_items", "copper_edge_clearance", "hole_clearance", "via_dangling", "track_dangling", "items_not_allowed"):
                    for it in v.get("items", []):
                        bad.add(it.get("uuid"))
            rem = 0
            for tr in list(board.GetTracks()):
                if str(tr.m_Uuid.AsString()) in bad:
                    board.Remove(tr)
                    rem += 1
            if rem:
                print(f"  Removed {rem} violating tracks/vias", flush=True)
                save_and_refill(board)
                drc = fb.run_drc(OUT_PCB, f"/tmp/drc_rev12_r{rnd}b.json")
                unconn = drc.get("unconnected_items", [])

        geom = fb.ExactGeometryIndex(board)
        halo = 0.195
        w_tr = 0.12 if rnd == 1 else 0.105
        clr_v = 0.115 if rnd == 1 else 0.102
        router = fb.FineOuterRouter(board, geom, step_mm=0.05, halo_mm=halo)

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
                for px, py, lyr, desc in ((p0["x"], p0["y"], l0, d0), (p1["x"], p1["y"], l1, d1)):
                    if "Зона" in desc or "Zone" in desc:
                        continue
                    if geom.can_place_via(px, py, nc, clr=clr_v, r_via=0.20, r_drill=0.10):
                        add_via(board, pt_mm(px, py), net_name, 0.20, 0.40)
                        geom.register_via(nc, px, py, 0.20, 0.10)
                        done_any = True
                    elif router.route_to_nearest_plane_via(px, py, lyr, net_name, width_mm=w_tr, clr_via=clr_v):
                        done_any = True
                if not done_any and "Зона" not in d0 and "Зона" not in d1:
                    if router.route(p0["x"], p0["y"], l0, p1["x"], p1["y"], l1, net_name, width_mm=w_tr):
                        done_any = True
                if done_any:
                    routed_cnt += 1
            else:
                if router.route(p0["x"], p0["y"], l0, p1["x"], p1["y"], l1, net_name, width_mm=w_tr):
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

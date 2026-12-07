#!/usr/bin/env python3
"""Routes Cyberdeck-Board_placed.kicad_pcb with headless Freerouting v2.0.1 and writes Cyberdeck-Board.kicad_pcb."""
import math
import subprocess
import sys
from pathlib import Path

import pcbnew

D = Path(__file__).resolve().parent
PLACED = D / "Cyberdeck-Board_placed.kicad_pcb"
DSN = D / "tools" / "board.dsn"
SES = D / "tools" / "board.ses"
OUT = D / "Cyberdeck-Board.kicad_pcb"
JAR = D / "tools" / "freerouting.jar"
PASSES = sys.argv[1] if len(sys.argv) > 1 else "20"

OX, OY = 100.0, 100.0


def kpt(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(round(OX + x, 4)), pcbnew.FromMM(round(OY - y, 4)))


print(f"[route] Exporting Specctra DSN from {PLACED}...", flush=True)
board = pcbnew.LoadBoard(str(PLACED))
assert pcbnew.ExportSpecctraDSN(board, str(DSN)), "DSN export failed"

SES.unlink(missing_ok=True)
cmd = [
    "java",
    "-Djava.awt.headless=true",
    "-Xmx4g",
    "-jar",
    str(JAR),
    "-de",
    str(DSN),
    "-do",
    str(SES),
    "-mp",
    str(PASSES),
    "--gui.enabled=false",
]
print(f"[route] Running headless Freerouting ({PASSES} max passes)...", flush=True)
subprocess.run(cmd, check=True)
assert SES.exists(), "Freerouting produced no .ses file!"

print("[route] Importing routed Specctra SES into KiCad 10...", flush=True)
board = pcbnew.LoadBoard(str(PLACED))
assert pcbnew.ImportSpecctraSES(board, str(SES)), "SES import failed"

# Add high-current power copper pours (priority=2) on F.Cu for U2/U4 switching & bus nodes,
# and outer-layer GND pours (priority=0, with PSP-2000 cutout hole!), then refill all 4 layers!
def _add_pour(board, lyr, net_name, pts, priority=0, clr=0.18, cut_psp=False):
    z = pcbnew.ZONE(board)
    z.SetLayer(lyr)
    z.SetNet(board.FindNet(net_name))
    z.SetAssignedPriority(priority)
    z.SetLocalClearance(pcbnew.FromMM(clr))
    z.SetMinThickness(pcbnew.FromMM(0.15))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL if priority > 0 else pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(pcbnew.FromMM(0.18))
    z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.22))
    o = z.Outline()
    pidx = o.NewOutline()
    for x, y in pts:
        o.Append(kpt(x, y), pidx)
    if cut_psp:
        hidx = o.NewHole(pidx)
        for k in range(24):
            ang = 2.0 * math.pi * k / 24.0
            o.Append(kpt(34.0 + 5.45 * math.cos(ang), 9.5 + 5.45 * math.sin(ang)), pidx, hidx)
    board.Add(z)

# High-current local copper pours around BQ25895 (U2/L_CHG) and TPS61088 (U4/L_5V) on F.Cu + wide +5V_SYS bus on In2.Cu
_add_pour(board, pcbnew.F_Cu, "U4_SW",   [(14.2, 7.6), (19.6, 7.6), (19.6, 12.2), (14.2, 12.2)], priority=2, clr=0.16)
_add_pour(board, pcbnew.F_Cu, "VSYS",    [(6.0, 1.0), (14.0, 1.0), (14.0, 13.8), (6.0, 13.8)], priority=2, clr=0.16)
_add_pour(board, pcbnew.F_Cu, "BQ_SW",   [(-1.0, 1.8), (4.2, 1.8), (4.2, 5.2), (-1.0, 5.2)], priority=2, clr=0.16)
_add_pour(board, pcbnew.F_Cu, "+5V_SYS", [(21.0, 0.5), (28.0, 0.5), (28.0, 15.5), (21.0, 15.5)], priority=2, clr=0.16)
_add_pour(board, pcbnew.In2_Cu, "+5V_SYS", [(-12.0, 10.0), (26.0, 10.0), (26.0, 26.5), (-12.0, 26.5)], priority=2, clr=0.16)

outline_pts = [(-42.1, -37.1), (42.1, -37.1), (42.1, 67.1), (-42.1, 67.1), (-42.1, 16.4), (-38.1, 16.4), (-38.1, -1.4), (-42.1, -1.4)]
for lyr in (pcbnew.F_Cu, pcbnew.B_Cu):
    _add_pour(board, lyr, "GND", outline_pts, priority=0, clr=0.18, cut_psp=True)

pcbnew.SaveBoard(str(OUT), board)
reloaded = pcbnew.LoadBoard(str(OUT))
pcbnew.ZONE_FILLER(reloaded).Fill(reloaded.Zones())
pcbnew.SaveBoard(str(OUT), reloaded)
print(f"[route] Saved routed & zone-filled board: {OUT} (tracks+vias={len(reloaded.GetTracks())})", flush=True)

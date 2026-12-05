#!/usr/bin/env bash
# Exports JLCPCB-ready Gerbers, Excellon Drills, Stencil Paste, Pick&Place CPL, and BOM CSV
set -euo pipefail

BOARD_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PCB_FILE="${BOARD_DIR}/Cyberdeck-Board.kicad_pcb"
FAB_DIR="${BOARD_DIR}/fab"
GERBER_DIR="${FAB_DIR}/gerbers"

rm -rf "${FAB_DIR}"
mkdir -p "${GERBER_DIR}"

echo "[fab] Exporting 4-Layer Gerbers (JLC04101H-3313) + Stencil Paste layers..."
kicad-cli pcb export gerbers \
    --output "${GERBER_DIR}/" \
    --layers "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts" \
    --subtract-soldermask \
    --use-drill-file-origin \
    "${PCB_FILE}"

echo "[fab] Exporting Excellon Drill files (PTH + NPTH)..."
kicad-cli pcb export drill \
    --output "${GERBER_DIR}/" \
    --format excellon \
    --drill-origin absolute \
    --excellon-units mm \
    --generate-map \
    --map-format gerberx2 \
    "${PCB_FILE}"

echo "[fab] Exporting Pick & Place (POS / CPL) files for SMD assembly..."
kicad-cli pcb export pos \
    --output "${FAB_DIR}/Cyberdeck-Board-top-pos.csv" \
    --side front \
    --format csv \
    --units mm \
    "${PCB_FILE}"

kicad-cli pcb export pos \
    --output "${FAB_DIR}/Cyberdeck-Board-bottom-pos.csv" \
    --side back \
    --format csv \
    --units mm \
    "${PCB_FILE}"

echo "[fab] Packaging JLCPCB ZIP archive..."
(
    cd "${GERBER_DIR}"
    python3 -c '
import zipfile
from pathlib import Path
with zipfile.ZipFile("../Cyberdeck-Board-JLCPCB-Gerbers.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(Path(".").iterdir()):
        if f.is_file():
            z.write(f, f.name)
'
)

echo "[fab] Done! Ready-to-order archive: ${FAB_DIR}/Cyberdeck-Board-JLCPCB-Gerbers.zip"

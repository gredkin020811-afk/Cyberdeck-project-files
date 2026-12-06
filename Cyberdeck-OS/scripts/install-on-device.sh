#!/usr/bin/env bash
# Live installer: provisions Cyberdeck OS directly onto a running Banana Pi BPi-CM5 Pro
# (Armbian or Banana Pi Debian 12 Bookworm/Trixie ARM64, e.g. on BPI-CM5 Pro IO Board).
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run as root: sudo ./scripts/install-on-device.sh" >&2
    exit 1
fi

ARCH="$(uname -m)"
if [ "${ARCH}" != "aarch64" ]; then
    echo "[cyberdeck] ERROR: Expected aarch64 target board (RK3576), detected '${ARCH}'." >&2
    echo "To cross-build an .img on an x86_64 PC, run: make build" >&2
    exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_OVERLAY="/tmp/cyberdeck-live-overlay"

cleanup() {
    rm -rf "${TMP_OVERLAY}"
}
trap cleanup EXIT

rm -rf "${TMP_OVERLAY}"
mkdir -p "${TMP_OVERLAY}"
cp "${ROOT_DIR}/config/armbian.config" "${TMP_OVERLAY}/armbian.config"
cp -a "${ROOT_DIR}/stage-cyberdeck" "${TMP_OVERLAY}/stage-cyberdeck"
rm -rf "${TMP_OVERLAY}/stage-cyberdeck/05-cyberdeck-tools/files/shell"
mkdir -p "${TMP_OVERLAY}/stage-cyberdeck/05-cyberdeck-tools/files/shell"
tar --exclude=target -cf - -C "${ROOT_DIR}/shell" . | tar -xf - -C "${TMP_OVERLAY}/stage-cyberdeck/05-cyberdeck-tools/files/shell"

echo "[cyberdeck] Applying Cyberdeck OS stages to live RK3576 system..."
CYBERDECK_OVERLAY_SRC="${TMP_OVERLAY}" bash "${ROOT_DIR}/armbian/customize-image.sh" \
    "$(. /etc/os-release && echo "${VERSION_CODENAME:-bookworm}")" \
    "rk35xx" \
    "bpi-cm5-pro" \
    "no"

echo "[cyberdeck] Live installation complete! Reboot to launch Cyberdeck Shell."

#!/usr/bin/env bash
# Builds the flashable Cyberdeck OS Armbian image (.img.xz) for Banana Pi BPi-CM5 Pro (RK3576)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARMBIAN_DIR="${ROOT_DIR}/build/armbian"
CONFIG_FILE="${ARMBIAN_CONFIG:-${ROOT_DIR}/config/armbian.config}"

if [ ! -f "${CONFIG_FILE}" ]; then
    echo "[cyberdeck] ERROR: Config file not found: ${CONFIG_FILE}" >&2
    exit 1
fi

# shellcheck source=/dev/null
source "${CONFIG_FILE}"

if [ ! -d "${ARMBIAN_DIR}/.git" ]; then
    echo "[cyberdeck] Armbian build framework not found. Running setup-armbian.sh first..."
    "${ROOT_DIR}/scripts/setup-armbian.sh"
fi

OVERLAY_DIR="${ARMBIAN_DIR}/userpatches/overlay"
EXT_DIR="${ARMBIAN_DIR}/userpatches/extensions"

echo "[cyberdeck] Staging userpatches, RK3576 kernel extension, stage-cyberdeck, and GTK4 shell..."
rm -rf "${OVERLAY_DIR}"
mkdir -p "${OVERLAY_DIR}" "${EXT_DIR}"

cp "${CONFIG_FILE}" "${OVERLAY_DIR}/armbian.config"
cp -a "${ROOT_DIR}/stage-cyberdeck" "${OVERLAY_DIR}/stage-cyberdeck"
rm -rf "${OVERLAY_DIR}/stage-cyberdeck/05-cyberdeck-tools/files/shell"
mkdir -p "${OVERLAY_DIR}/stage-cyberdeck/05-cyberdeck-tools/files/shell"
tar --exclude=target -cf - -C "${ROOT_DIR}/shell" . | tar -xf - -C "${OVERLAY_DIR}/stage-cyberdeck/05-cyberdeck-tools/files/shell"

install -m 755 "${ROOT_DIR}/armbian/customize-image.sh" "${ARMBIAN_DIR}/userpatches/customize-image.sh"
install -m 644 "${ROOT_DIR}/armbian/extensions/cyberdeck-kernel.sh" "${EXT_DIR}/cyberdeck-kernel.sh"

find "${OVERLAY_DIR}/stage-cyberdeck" -type f -name "*.sh" -exec chmod +x {} +

echo "[cyberdeck] Starting Armbian build for BOARD=${BOARD} (RK3576 / BPi-CM5 Pro, ${RELEASE}/${BRANCH})..."
cd "${ARMBIAN_DIR}"
./compile.sh \
    BOARD="${BOARD}" \
    BRANCH="${BRANCH}" \
    RELEASE="${RELEASE}" \
    BUILD_MINIMAL="${BUILD_MINIMAL}" \
    BUILD_DESKTOP="${BUILD_DESKTOP}" \
    KERNEL_CONFIGURE="${KERNEL_CONFIGURE}" \
    COMPRESS_OUTPUTIMAGE="${COMPRESS_OUTPUTIMAGE}" \
    ENABLE_EXTENSIONS="${ENABLE_EXTENSIONS}" \
    "$@"

echo "[cyberdeck] Build finished! Flashable RK3576 image files are in: ${ARMBIAN_DIR}/output/images/"

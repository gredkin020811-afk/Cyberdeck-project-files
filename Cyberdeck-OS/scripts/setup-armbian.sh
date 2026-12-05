#!/usr/bin/env bash
# Clones or updates the official Armbian build framework for RK3576 (BPi-CM5 Pro)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARMBIAN_DIR="${ROOT_DIR}/build/armbian"
ARMBIAN_REPO="https://github.com/armbian/build.git"
ARMBIAN_BRANCH="${ARMBIAN_GIT_BRANCH:-main}"

mkdir -p "${ROOT_DIR}/build"

if [ -d "${ARMBIAN_DIR}/.git" ]; then
    echo "[cyberdeck] Armbian build framework already present at ${ARMBIAN_DIR}, updating..."
    git -C "${ARMBIAN_DIR}" fetch origin "${ARMBIAN_BRANCH}"
    git -C "${ARMBIAN_DIR}" checkout "${ARMBIAN_BRANCH}"
    git -C "${ARMBIAN_DIR}" pull --ff-only origin "${ARMBIAN_BRANCH}"
else
    echo "[cyberdeck] Cloning armbian/build (branch: ${ARMBIAN_BRANCH}) for RK3576 / BPi-CM5 Pro..."
    git clone --branch "${ARMBIAN_BRANCH}" --depth 1 "${ARMBIAN_REPO}" "${ARMBIAN_DIR}"
fi

mkdir -p "${ARMBIAN_DIR}/userpatches/extensions" "${ARMBIAN_DIR}/userpatches/overlay"
echo "[cyberdeck] Armbian build framework is ready at ${ARMBIAN_DIR}."

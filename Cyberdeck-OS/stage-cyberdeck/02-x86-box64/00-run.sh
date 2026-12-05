#!/bin/bash -e
# Stage 02: Box64 for Rockchip RK3576 (4x Cortex-A72 + 4x Cortex-A53, 4KB page size)

install -m 644 files/box64.env "${ROOTFS_DIR}/etc/profile.d/box64.sh"

on_chroot << 'EOF'
set -e

mkdir -p /usr/share/keyrings
rm -f /etc/apt/sources.list.d/box64.list /etc/apt/sources.list.d/box64.sources

curl -fsSL https://pi-apps-coders.github.io/box64-debs/KEY.gpg \
    | gpg --dearmor --yes -o /usr/share/keyrings/box64-archive-keyring.gpg

cat > /etc/apt/sources.list.d/box64.list << 'REPO'
deb [signed-by=/usr/share/keyrings/box64-archive-keyring.gpg] https://Pi-Apps-Coders.github.io/box64-debs/debian ./
REPO

apt-get update
# Install generic ARM64 build for Rockchip RK3576 (not box64-rpi4arm64)
if apt-cache show box64-generic-arm >/dev/null 2>&1; then
    apt-get install -y box64-generic-arm
else
    apt-get install -y box64
fi

systemctl enable systemd-binfmt.service 2>/dev/null || true
EOF

#!/bin/bash -e
# Stage 04: Waydroid Android Runtime for Rockchip RK3576 (Mali-G52 + BinderFS)

install -m 755 files/cyberdeck-android-init "${ROOTFS_DIR}/usr/local/bin/cyberdeck-android-init"
install -m 755 files/cyberdeck-firstboot "${ROOTFS_DIR}/usr/local/bin/cyberdeck-firstboot"
install -d "${ROOTFS_DIR}/etc/systemd/system"
install -m 644 files/cyberdeck-firstboot.service "${ROOTFS_DIR}/etc/systemd/system/cyberdeck-firstboot.service"

install -d "${ROOTFS_DIR}/etc/modules-load.d"
cat > "${ROOTFS_DIR}/etc/modules-load.d/waydroid.conf" << 'EOF'
binder_linux
EOF

on_chroot << 'EOF'
set -e

CODENAME="$(. /etc/os-release && echo "${VERSION_CODENAME:-bookworm}")"
case "${CODENAME}" in
    bookworm|trixie|sid|noble|jammy) ;;
    *) CODENAME="bookworm" ;;
esac

mkdir -p /usr/share/keyrings
curl -fsSL https://repo.waydro.id/waydroid.gpg -o /usr/share/keyrings/waydroid.gpg
echo "deb [signed-by=/usr/share/keyrings/waydroid.gpg] https://repo.waydro.id/ ${CODENAME} main" \
    > /etc/apt/sources.list.d/waydroid.list

apt-get update
apt-get install -y waydroid

systemctl enable cyberdeck-firstboot.service
EOF

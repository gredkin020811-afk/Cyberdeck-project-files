#!/bin/bash -e
# Stage 00: Rockchip RK3576 (Banana Pi BPi-CM5 Pro) Boot, Kernel Params & ST7703 MIPI DSI Overlay

install -d "${ROOTFS_DIR}/etc/cyberdeck/dts"
install -m 644 files/rk3576-cyberdeck-dsi-st7703.dts "${ROOTFS_DIR}/etc/cyberdeck/dts/rk3576-cyberdeck-dsi-st7703.dts"
install -m 755 files/cyberdeck-display-mode "${ROOTFS_DIR}/usr/local/bin/cyberdeck-display-mode"

install -d "${ROOTFS_DIR}/etc/modules-load.d"
install -m 644 files/90-cyberdeck-rk3576.conf "${ROOTFS_DIR}/etc/modules-load.d/90-cyberdeck-rk3576.conf"

install -d "${ROOTFS_DIR}/etc/cyberdeck"
cat > "${ROOTFS_DIR}/etc/cyberdeck/display.conf" << EOF
DSI_ROTATION=${CYBERDECK_DSI_ROTATION:-90}
EOF

on_chroot << 'EOF'
set -e

DTS_SRC="/etc/cyberdeck/dts/rk3576-cyberdeck-dsi-st7703.dts"
DTBO_NAME="rk3576-cyberdeck-dsi-st7703.dtbo"

# Compile DT overlay into all active Rockchip overlay directories (/boot/dtb/rockchip/overlay and /boot/overlay-user)
mkdir -p /boot/overlay-user /boot/dtb/rockchip/overlay
dtc -@ -Wno-unit_address_vs_reg -I dts -O dtb -o "/boot/overlay-user/${DTBO_NAME}" "${DTS_SRC}"
cp -f "/boot/overlay-user/${DTBO_NAME}" "/boot/dtb/rockchip/overlay/${DTBO_NAME}"

for d in /boot/dtb-*/rockchip/overlay; do
    if [ -d "${d}" ]; then
        cp -f "/boot/overlay-user/${DTBO_NAME}" "${d}/${DTBO_NAME}"
    fi
done

# Configure /boot/armbianEnv.txt (Waydroid psi=1 + unified cgroups + optional ST7703 user_overlay)
ENV_FILE="/boot/armbianEnv.txt"
if [ -f "${ENV_FILE}" ]; then
    EXTRA_REQ="psi=1 systemd.unified_cgroup_hierarchy=1"
    if grep -q "^extraargs=" "${ENV_FILE}"; then
        grep -q "psi=1" "${ENV_FILE}" || sed -i "s/^extraargs=\(.*\)/extraargs=\1 ${EXTRA_REQ}/" "${ENV_FILE}"
    else
        echo "extraargs=${EXTRA_REQ}" >> "${ENV_FILE}"
    fi

    if [ "${CYBERDECK_ENABLE_DSI_OVERLAY:-1}" = "1" ]; then
        /usr/local/bin/cyberdeck-display-mode enable-dsi || true
    fi
fi

# Fallback for vendor extlinux images (/boot/extlinux/extlinux.conf)
EXTLINUX_CONF="/boot/extlinux/extlinux.conf"
if [ -f "${EXTLINUX_CONF}" ] && ! grep -q "psi=1" "${EXTLINUX_CONF}"; then
    sed -i '/^\s*append / s/$/ psi=1 systemd.unified_cgroup_hierarchy=1/' "${EXTLINUX_CONF}"
fi
EOF

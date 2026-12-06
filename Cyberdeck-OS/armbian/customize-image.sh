#!/bin/bash
# Armbian userpatches/customize-image.sh — runs inside ARM64 rootfs chroot
set -euo pipefail

RELEASE="${1:-bookworm}"
LINUXFAMILY="${2:-rk35xx}"
BOARD="${3:-armsom-cm5-rpi-cm4-io}"
BUILD_DESKTOP="${4:-no}"

OVERLAY_SRC="${CYBERDECK_OVERLAY_SRC:-/tmp/overlay}"
# Preserve caller-provided overrides across armbian.config sourcing
_OVR_DSI_OVERLAY="${CYBERDECK_ENABLE_DSI_OVERLAY:-}"
_OVR_DSI_ROTATION="${CYBERDECK_DSI_ROTATION:-}"
if [ -f "${OVERLAY_SRC}/armbian.config" ]; then
    # shellcheck source=/dev/null
    source "${OVERLAY_SRC}/armbian.config"
fi
[ -n "${_OVR_DSI_OVERLAY}" ] && CYBERDECK_ENABLE_DSI_OVERLAY="${_OVR_DSI_OVERLAY}"
[ -n "${_OVR_DSI_ROTATION}" ] && CYBERDECK_DSI_ROTATION="${_OVR_DSI_ROTATION}"

export DEBIAN_FRONTEND=noninteractive
export ROOTFS_DIR=""
export RELEASE LINUXFAMILY BOARD BUILD_DESKTOP
export FIRST_USER_NAME="${FIRST_USER_NAME:-deck}"
export FIRST_USER_PASS="${FIRST_USER_PASS:-cyberdeck}"
export TARGET_HOSTNAME="${TARGET_HOSTNAME:-cyberdeck}"
export LOCALE_DEFAULT="${LOCALE_DEFAULT:-ru_RU.UTF-8}"
export TIMEZONE_DEFAULT="${TIMEZONE_DEFAULT:-UTC}"
export CYBERDECK_ENABLE_DSI_OVERLAY="${CYBERDECK_ENABLE_DSI_OVERLAY:-1}"
export CYBERDECK_DSI_ROTATION="${CYBERDECK_DSI_ROTATION:-90}"

# Compatibility shim so modular stage scripts run identically in chroot or live device
on_chroot() {
    bash -e
}
export -f on_chroot

echo "[cyberdeck] Provisioning Cyberdeck OS for ${BOARD} (${LINUXFAMILY} / ${RELEASE})..."

# 1. Hostname, timezone, locale, and primary user ('deck')
echo "${TARGET_HOSTNAME}" > /etc/hostname
sed -i "/127\.0\.1\.1/d" /etc/hosts || true
echo "127.0.1.1	${TARGET_HOSTNAME}" >> /etc/hosts
ln -sf "/usr/share/zoneinfo/${TIMEZONE_DEFAULT}" /etc/localtime

apt-get update
apt-get install -y --no-install-recommends locales sudo

sed -i 's/^# *\(en_US.UTF-8 UTF-8\)/\1/' /etc/locale.gen || true
sed -i "s/^# *\(${LOCALE_DEFAULT} UTF-8\)/\1/" /etc/locale.gen || true
locale-gen || true
update-locale "LANG=${LOCALE_DEFAULT}" || true

if ! id -u "${FIRST_USER_NAME}" >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G sudo "${FIRST_USER_NAME}"
    echo "${FIRST_USER_NAME}:${FIRST_USER_PASS}" | chpasswd
elif [ "${CYBERDECK_LIVE_INSTALL:-0}" != "1" ]; then
    echo "${FIRST_USER_NAME}:${FIRST_USER_PASS}" | chpasswd
fi
# Lock root password and forbid SSH root login on fresh image builds (avoid locking out live-install admins)
if [ "${CYBERDECK_LIVE_INSTALL:-0}" != "1" ]; then
    passwd -l root || true
fi
mkdir -p /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/99-cyberdeck-hardening.conf << 'EOF'
PermitRootLogin no
EOF
# Do not force password expiry here: tty1 uses autologin and a forced change can block
# first-boot kiosk startup. Prompt for password change in OOBE/manual setup instead.
# chage -d 0 "${FIRST_USER_NAME}" || true

cat > "/etc/sudoers.d/90-cyberdeck-${FIRST_USER_NAME}" << EOF
${FIRST_USER_NAME} ALL=(ALL) NOPASSWD: /sbin/reboot, /sbin/poweroff, /usr/sbin/reboot, /usr/sbin/poweroff, /bin/systemctl reboot, /bin/systemctl poweroff, /usr/bin/systemctl reboot, /usr/bin/systemctl poweroff, /usr/local/bin/cyberdeck-display-mode, /usr/local/bin/cyberdeck-android-init
EOF
chmod 440 "/etc/sudoers.d/90-cyberdeck-${FIRST_USER_NAME}"

# Suppress Armbian's interactive text first-login prompt on tty1 so Sway + Cyberdeck Shell OOBE starts directly
rm -f /root/.not_logged_in_yet
systemctl disable armbian-firstrun-config.service 2>/dev/null || true

# 2. Execute modular Cyberdeck stages in order
for stage_dir in "${OVERLAY_SRC}"/stage-cyberdeck/[0-9][0-9]-*; do
    [ -d "${stage_dir}" ] || continue
    stage_name="$(basename "${stage_dir}")"
    echo "[cyberdeck] === Stage: ${stage_name} ==="

    if [ -f "${stage_dir}/00-packages" ]; then
        mapfile -t pkgs < <(grep -Ev '^\s*(#|$)' "${stage_dir}/00-packages" | tr -s '[:space:]' '\n')
        if [ "${#pkgs[@]}" -gt 0 ]; then
            apt-get install -y --no-install-recommends "${pkgs[@]}"
        fi
    fi

    if [ -f "${stage_dir}/00-run.sh" ]; then
        (
            cd "${stage_dir}"
            bash -e ./00-run.sh
        )
    fi
done

apt-get clean
rm -rf /var/lib/apt/lists/*
echo "[cyberdeck] Rootfs customization complete."

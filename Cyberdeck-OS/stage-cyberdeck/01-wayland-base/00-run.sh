#!/bin/bash -e
# Stage 01: Wayland (Sway) + ARM Mali-G52 (Panfrost/KMS) + Autologin for BPi-CM5 Pro (RK3576)

install -d "${ROOTFS_DIR}/etc/cyberdeck/sway"
install -m 755 files/cyberdeck-session "${ROOTFS_DIR}/usr/local/bin/cyberdeck-session"
install -m 644 files/sway-config "${ROOTFS_DIR}/etc/cyberdeck/sway/config"

# Configure tty1 autologin for FIRST_USER_NAME (deck)
install -d "${ROOTFS_DIR}/etc/systemd/system/getty@tty1.service.d"
cat > "${ROOTFS_DIR}/etc/systemd/system/getty@tty1.service.d/autologin.conf" << EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin ${FIRST_USER_NAME} --noclear %I \$TERM
EOF

# Auto-start Wayland session on tty1 login
cat > "${ROOTFS_DIR}/etc/profile.d/cyberdeck-autostart.sh" << 'EOF'
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ]; then
    exec /usr/local/bin/cyberdeck-session
fi
EOF
chmod 644 "${ROOTFS_DIR}/etc/profile.d/cyberdeck-autostart.sh"

on_chroot << EOF
systemctl enable seatd NetworkManager
for grp in video render input audio plugdev netdev i2c _seatd seat; do
    if getent group "\${grp}" >/dev/null 2>&1; then
        usermod -aG "\${grp}" "${FIRST_USER_NAME}" || true
    fi
done
EOF

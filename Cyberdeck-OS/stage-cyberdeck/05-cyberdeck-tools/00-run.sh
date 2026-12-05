#!/bin/bash -e

install -m 755 files/cyberdeck-apps "${ROOTFS_DIR}/usr/local/bin/cyberdeck-apps"
install -d "${ROOTFS_DIR}/etc/udev/rules.d"
install -m 644 files/99-cyberdeck-input.rules "${ROOTFS_DIR}/etc/udev/rules.d/99-cyberdeck-input.rules"

# Install Phase 2 Cyberdeck Shell + Sway WM controller
if [ -d files/shell ]; then
    install -d "${ROOTFS_DIR}/opt/cyberdeck/shell"
    install -m 755 files/shell/cyberdeck_shell.py "${ROOTFS_DIR}/opt/cyberdeck/shell/cyberdeck_shell.py"
    install -m 644 files/shell/style.css "${ROOTFS_DIR}/opt/cyberdeck/shell/style.css"
    install -m 755 files/shell/cyberdeck-wm "${ROOTFS_DIR}/usr/local/bin/cyberdeck-wm"
    ln -sf /opt/cyberdeck/shell/cyberdeck_shell.py "${ROOTFS_DIR}/usr/local/bin/cyberdeck-shell"
fi

# Create standard directories for user-installed x86 Linux and Windows apps
install -d -m 775 "${ROOTFS_DIR}/opt/cyberdeck/apps/linux-x86"
install -d -m 775 "${ROOTFS_DIR}/opt/cyberdeck/apps/windows"

on_chroot << EOF
chown -R "${FIRST_USER_NAME}:${FIRST_USER_NAME}" /opt/cyberdeck
EOF

#!/bin/bash -e

install -d "${ROOTFS_DIR}/etc/udev/rules.d"
install -m 644 files/99-cyberdeck-input.rules "${ROOTFS_DIR}/etc/udev/rules.d/99-cyberdeck-input.rules"

# Build and install Rust Cyberdeck Shell, Sway WM controller, and App Registry
if [ -d files/shell ]; then
    install -d "${ROOTFS_DIR}/opt/cyberdeck/shell"
    install -m 644 files/shell/style.css "${ROOTFS_DIR}/opt/cyberdeck/shell/style.css"

    if [ -x files/shell/bin/aarch64/cyberdeck-shell ] && \
       [ -x files/shell/bin/aarch64/cyberdeck-wm ] && \
       [ -x files/shell/bin/aarch64/cyberdeck-apps ]; then
        install -m 755 files/shell/bin/aarch64/cyberdeck-shell "${ROOTFS_DIR}/opt/cyberdeck/shell/cyberdeck-shell"
        install -m 755 files/shell/bin/aarch64/cyberdeck-wm "${ROOTFS_DIR}/usr/local/bin/cyberdeck-wm"
        install -m 755 files/shell/bin/aarch64/cyberdeck-apps "${ROOTFS_DIR}/usr/local/bin/cyberdeck-apps"
    else
        # Copy Rust sources into rootfs /tmp and compile natively inside ARM64 chroot/device
        rm -rf "${ROOTFS_DIR}/tmp/cyberdeck-shell-src"
        mkdir -p "${ROOTFS_DIR}/tmp/cyberdeck-shell-src"
        tar --exclude=target -cf - -C files/shell . | tar -xf - -C "${ROOTFS_DIR}/tmp/cyberdeck-shell-src"

        on_chroot << 'EOF'
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends cargo rustc libgtk-4-dev pkg-config ca-certificates
cargo build --release --manifest-path /tmp/cyberdeck-shell-src/Cargo.toml
install -m 755 /tmp/cyberdeck-shell-src/target/release/cyberdeck-shell /opt/cyberdeck/shell/cyberdeck-shell
install -m 755 /tmp/cyberdeck-shell-src/target/release/cyberdeck-wm /usr/local/bin/cyberdeck-wm
install -m 755 /tmp/cyberdeck-shell-src/target/release/cyberdeck-apps /usr/local/bin/cyberdeck-apps
rm -rf /tmp/cyberdeck-shell-src
EOF
    fi

    ln -sf /opt/cyberdeck/shell/cyberdeck-shell "${ROOTFS_DIR}/usr/local/bin/cyberdeck-shell"
fi

# Create standard directories for user-installed x86 Linux and Windows apps
install -d -m 775 "${ROOTFS_DIR}/opt/cyberdeck/apps/linux-x86"
install -d -m 775 "${ROOTFS_DIR}/opt/cyberdeck/apps/windows"

on_chroot << EOF
chown -R "${FIRST_USER_NAME}:${FIRST_USER_NAME}" /opt/cyberdeck
EOF

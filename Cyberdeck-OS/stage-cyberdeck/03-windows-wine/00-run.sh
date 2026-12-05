#!/bin/bash -e

install -m 755 files/cyberdeck-exe-runner "${ROOTFS_DIR}/usr/local/bin/cyberdeck-exe-runner"
install -d "${ROOTFS_DIR}/etc/binfmt.d"
install -m 644 files/cyberdeck-pe.conf "${ROOTFS_DIR}/etc/binfmt.d/cyberdeck-pe.conf"

# Download and install portable Wine WoW64 (x86 + x86_64) into /opt/wine-x64
# Paired with Box64, this runs both 32-bit and 64-bit Windows apps on ARM64.
on_chroot << 'EOF'
set -e

WINE_VERSION="9.22"
WINE_TARBALL="wine-${WINE_VERSION}-amd64-wow64.tar.xz"
WINE_URL="https://github.com/Kron4ek/Wine-Builds/releases/download/${WINE_VERSION}/${WINE_TARBALL}"

mkdir -p /opt/wine-x64
if [ ! -x /opt/wine-x64/bin/wine ]; then
    echo "[cyberdeck] Downloading Wine WoW64 ${WINE_VERSION} (amd64-wow64)..."
    curl -fsSL -o "/tmp/${WINE_TARBALL}" "${WINE_URL}"
    tar -xJf "/tmp/${WINE_TARBALL}" -C /opt/wine-x64 --strip-components=1
    rm -f "/tmp/${WINE_TARBALL}"
fi

# Convenience wrappers in /usr/local/bin
cat > /usr/local/bin/wine-x64 << 'WRAP'
#!/usr/bin/env bash
export WINEPREFIX="${WINEPREFIX:-${HOME}/.wine-x64}"
exec box64 /opt/wine-x64/bin/wine "$@"
WRAP
chmod 755 /usr/local/bin/wine-x64

cat > /usr/local/bin/wine-arm64 << 'WRAP'
#!/usr/bin/env bash
export WINEPREFIX="${WINEPREFIX:-${HOME}/.wine-arm64}"
exec /usr/bin/wine "$@"
WRAP
chmod 755 /usr/local/bin/wine-arm64
EOF

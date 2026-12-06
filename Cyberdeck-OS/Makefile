.PHONY: setup build install-device check preview clean

setup:
	./scripts/setup-armbian.sh

build:
	./scripts/build.sh

install-device:
	sudo ./scripts/install-on-device.sh

preview:
	cargo run --release --manifest-path shell/Cargo.toml --bin cyberdeck-shell -- --windowed

check:
	@echo "Checking shell script syntax..."
	@bash -n scripts/setup-armbian.sh \
		scripts/build.sh \
		scripts/install-on-device.sh \
		armbian/customize-image.sh \
		armbian/extensions/cyberdeck-kernel.sh \
		stage-cyberdeck/*/00-run.sh \
		stage-cyberdeck/00-boot-hardware/files/cyberdeck-display-mode \
		stage-cyberdeck/01-wayland-base/files/cyberdeck-session \
		stage-cyberdeck/03-windows-wine/files/cyberdeck-exe-runner \
		stage-cyberdeck/04-android-waydroid/files/cyberdeck-android-init \
		stage-cyberdeck/04-android-waydroid/files/cyberdeck-firstboot
	@echo "Checking RK3576 Device Tree Overlay..."
	@if command -v dtc >/dev/null 2>&1; then \
		dtc -@ -Wno-unit_address_vs_reg -I dts -O dtb -o /dev/null stage-cyberdeck/00-boot-hardware/files/rk3576-cyberdeck-dsi-st7703.dts; \
	else \
		grep -q "/plugin/;" stage-cyberdeck/00-boot-hardware/files/rk3576-cyberdeck-dsi-st7703.dts; \
	fi
	@echo "Checking Rust shell, WM controller, and app registry..."
	@cargo check --manifest-path shell/Cargo.toml
	@echo "All checks passed!"

clean:
	rm -rf build/armbian/output build/armbian/.tmp

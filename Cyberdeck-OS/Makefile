.PHONY: setup build install-device check preview clean

setup:
	./scripts/setup-armbian.sh

build:
	./scripts/build.sh

install-device:
	sudo ./scripts/install-on-device.sh

preview:
	python3 shell/cyberdeck_shell.py --windowed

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
	@echo "Checking Python scripts..."
	@python3 -m py_compile \
		stage-cyberdeck/05-cyberdeck-tools/files/cyberdeck-apps \
		shell/cyberdeck_shell.py \
		shell/cyberdeck-wm
	@echo "All checks passed!"

clean:
	rm -rf build/armbian/output build/armbian/.tmp

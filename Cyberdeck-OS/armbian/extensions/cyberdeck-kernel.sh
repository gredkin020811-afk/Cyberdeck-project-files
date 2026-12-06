# Armbian Extension: Cyberdeck RK3576 Kernel Configuration
# Enables Android BinderFS + PSI (Waydroid), Sitronix ST7703 MIPI DSI, PWM Backlight,
# USB-C PD (FUSB302), 1S Charger (BQ25895 via bq25890_charger), NVMe M.2, and RP2040 USB HID.

function custom_kernel_config__cyberdeck_rk3576() {
    kernel_config_modifying_hashes+=("cyberdeck-rk3576-bpicm5pro-v1")

    if [[ -f .config ]]; then
        display_alert "Applying Cyberdeck OS kernel config" "RK3576 (ST7703, Waydroid, FUSB302, BQ25895, NVMe)" "info"

        # Waydroid / LXC requirements
        ./scripts/config --enable CONFIG_PSI
        ./scripts/config --disable CONFIG_PSI_DEFAULT_DISABLED
        ./scripts/config --enable CONFIG_ANDROID
        ./scripts/config --enable CONFIG_ANDROID_BINDER_IPC
        ./scripts/config --enable CONFIG_ANDROID_BINDERFS
        ./scripts/config --set-str CONFIG_ANDROID_BINDER_DEVICES "binder,hwbinder,vndbinder"

        # 3.5" 720x1280 ST7703 MIPI DSI panel + PWM1 backlight + CST18858/CST340 I2C touch
        ./scripts/config --enable CONFIG_DRM_PANEL_SIMPLE
        ./scripts/config --enable CONFIG_DRM_PANEL_SITRONIX_ST7703
        ./scripts/config --enable CONFIG_BACKLIGHT_CLASS_DEVICE
        ./scripts/config --enable CONFIG_BACKLIGHT_PWM
        ./scripts/config --enable CONFIG_INPUT_TOUCHSCREEN
        ./scripts/config --module CONFIG_TOUCHSCREEN_HYNITRON_CSTXXX

        # USB-C PD / DP AltMode (FUSB302) & 1S Li-Po Power-Path Charger (BQ25895)
        ./scripts/config --enable CONFIG_TYPEC
        ./scripts/config --enable CONFIG_TYPEC_TCPM
        ./scripts/config --module CONFIG_TYPEC_FUSB302
        ./scripts/config --module CONFIG_CHARGER_BQ25890

        # M.2 2230 NVMe SSD (PCIe 2.1 x1) & RP2040 USB HID controller
        ./scripts/config --enable CONFIG_BLK_DEV_NVME
        ./scripts/config --enable CONFIG_USB_HID
        ./scripts/config --enable CONFIG_HID_GENERIC
        ./scripts/config --enable CONFIG_INPUT_UINPUT
        ./scripts/config --enable CONFIG_INPUT_EVDEV
    fi
}

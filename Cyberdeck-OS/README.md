# Cyberdeck OS — Banana Pi BPi-CM5 Pro (Rockchip RK3576 / Armbian)

Кастомная Linux OS на базе **Armbian (Debian 12 Bookworm ARM64)** для кибердеки на вычислительном модуле **Banana Pi BPi-CM5 Pro (8 ГБ RAM / 32 ГБ eMMC, Rockchip RK3576)**.

## Аппаратная поддержка (BPi-CM5 Pro + кастомная плата)

- **Вычислительный модуль (`RK3576`)**:
  - 8 ядер (`4× Cortex-A72 + 4× Cortex-A53`), нативное ядро ARM64 с размером страницы **4 KB** (идеальная совместимость с `Box64`, `Wine WoW64` и `Waydroid` без костылей).
  - Графика **ARM Mali-G52 MC3** (Wayland `Sway` + KMS/DRM + Mesa `Panfrost` / `PanVK`).
- **Дисплей (`APTUS DBT035GEC20M043A`, `ST7703` MIPI DSI + тач `CST18858`)**:
  - Device Tree Overlay [`rk3576-cyberdeck-dsi-st7703.dts`](stage-cyberdeck/00-boot-hardware/files/rk3576-cyberdeck-dsi-st7703.dts) под `720×1280@60Hz` (4 линии MIPI DSI на `CON2 175–196`, подсветка `PWM1` на пине `41`, шина тача `I2C0_M1` на пинах `44/46`).
  - Автоматический разворот `DSI-1` на `90°` в альбомные **`1280×720` (16:9)** с привязкой емкостного тача к экрану и сохранением нативного режима для внешних мониторов по HDMI / USB-C DisplayPort Alt Mode.
  - Утилита `cyberdeck-display-mode` для мгновенного переключения между кастомной платой (`enable-dsi`) и отладкой по HDMI на официальной `BPI-CM5 Pro IO Board` (`disable-dsi`).
- **Питание, USB-C PD и накопитель**:
  - Включены модули ядра для USB-C PD / DP Alt Mode (`fusb302`), 1S Li-Po зарядки с Power Path (`bq25890_charger` для `BQ25895`) и `NVMe` SSD (`M.2 2230` по PCIe 2.1 x1).
  - В меню `Settings` оболочки выведены управление яркостью (`PWM`), поворот экрана `ST7703`, заряд батареи `BQ25895` и температура `RK3576`.
- **Контроллер ввода (`RP2040` USB HID)**:
  - Поддержка 55-клавишной матрицы с раскладками `US / RU` и физической клавишей `Lang`, аналогового стика `PSP 2000`, бокового энкодера `EC11` (`REL_WHEEL` + `СКМ`) и физических кнопок `Close` (`XF86Close`) и `Menu` (`Menu`).
- **Мультиплатформенный запуск программ**:
  - **Linux ARM64**: нативно (`apt`).
  - **Linux x86 / x86_64**: `Box64` (`box64-generic-arm` с `DYNAREC` под Cortex-A72/A53) + `binfmt_misc`.
  - **Windows x86 / x86_64 и ARM64**: умный PE-диспетчер `cyberdeck-exe-runner` (`Wine WoW64` + `Box64` или нативный `Wine ARM64`).
  - **Android**: `Waydroid` (`BinderFS` + `psi=1` + автонастройка `gbm/mesa` для Mali-G52) с фоновой авто-инициализацией на первом запуске (`cyberdeck-firstboot.service`).

## Структура проекта

```text
.
├── Makefile                        # setup, build, install-device, preview, check, clean
├── config/armbian.config           # Профиль сборки Armbian (RK3576 / BPi-CM5 Pro)
├── armbian/
│   ├── customize-image.sh          # Chroot-хук Armbian, запускающий слои 00..05
│   └── extensions/
│       └── cyberdeck-kernel.sh     # Конфиг ядра RK3576 (ST7703, BinderFS, FUSB302, BQ25895, NVMe)
├── scripts/
│   ├── setup-armbian.sh            # Клонирует официальный armbian/build
│   ├── build.sh                    # Собирает прошиваемый образ .img.xz (SD / eMMC / NVMe)
│   └── install-on-device.sh        # Живая установка поверх запущенной Armbian/Debian 12 на плате
├── stage-cyberdeck/
│   ├── 00-boot-hardware/           # armbianEnv.txt, rk3576-cyberdeck-dsi-st7703.dts, cyberdeck-display-mode
│   ├── 01-wayland-base/            # Sway, Mali-G52 Mesa/Panfrost, US/RU раскладка, автологин
│   ├── 02-x86-box64/               # Box64 (generic-arm под RK3576) + binfmt_misc
│   ├── 03-windows-wine/            # Wine WoW64 + Wine ARM64 + cyberdeck-exe-runner
│   ├── 04-android-waydroid/        # Waydroid + авто-инициализация при первом подключении к сети
│   └── 05-cyberdeck-tools/         # udev-правила ввода, подсветка и установка Rust-оболочки
└── shell/                          # Нативная оболочка на Rust (cyberdeck-shell, cyberdeck-wm, cyberdeck-apps; GTK4 + Cairo)
```

## Сборка прошиваемого образа (`.img.xz`) на ПК

Требуется Linux-хост с установленным **Docker**:

```bash
# 1. Скачать сборочный фреймворк Armbian
make setup

# 2. Проверить синтаксис всех скриптов, оверлея и Python-модулей
make check

# 3. Собрать образ для BPi-CM5 Pro (.img.xz появится в build/armbian/output/images/)
make build
```

## Быстрая накатка на живую плату (например, на BPI-CM5 Pro IO Board)

Если на модуль уже залита базовая Armbian или официальный Debian 12 от Banana Pi, превратить её в Cyberdeck OS без пересборки образа можно одной командой прямо на плате:

```bash
make install-device
```

Для переключения видеовыхода при отладке на IO-плате по HDMI:
```bash
sudo cyberdeck-display-mode disable-dsi   # Только HDMI / USB-C DP (отладка на IO Board)
sudo cyberdeck-display-mode enable-dsi    # Включить ST7703 MIPI DSI (кастомная плата кибердеки)
```

# Cyberdeck Project Files

Карманный кибердек-терминал на базе вычислительного модуля **Banana Pi BPi-CM5 Pro (Rockchip RK3576, 8 ГБ RAM / 32 ГБ eMMC)** с 3.5" IPS HD дисплеем (`ST7703`, `1280×720`), встроенным `M.2 2230 NVMe SSD`, универсальным портом `USB-C` (USB 3.2 + DisplayPort Alt Mode + PD зарядка 1S Li-Po) и интегрированной 55-клавишной клавиатурой, аналоговым стиком PSP 2000 и боковым колесом прокрутки на базе `RP2040`.

## Структура проекта

| Раздел | Описание | Документация |
| :--- | :--- | :--- |
| **`PCB/`** | 4-слойная печатная плата (`85 × 105 мм`, `JLC04101H-3313`), KiCad 10, Gerber-архив для JLCPCB, Pick & Place (`0` ошибок DRC, `0` неподключённых) | [PCB/README.md](PCB/README.md) |
| **`Cyberdeck-OS/`** | Образ Armbian (Debian 12 Bookworm ARM64, RK3576), Device Tree Overlay `ST7703` + `CST18858` + `BQ25895` + `FUSB302`, Wayland Sway + GTK4 Shell, Box64 / Wine / Waydroid | [Cyberdeck-OS/README.md](Cyberdeck-OS/README.md) |
| **`Cyberdeck-Firmware/`** | Прошивка микроконтроллера ввода `RP2040` (CircuitPython USB HID: 55 клавиш + `Fn` + `Lang`, стик PSP 2000 справа, энкодер `EC11` слева, `R1/R2 = LMB/RMB`, `L1/L2 = Shift/Ctrl`, `Close/Menu`) | [Cyberdeck-Firmware/README.md](Cyberdeck-Firmware/README.md) |
| **`BOM/`** | Полный список компонентов для закупки (микросхемы, пассивная обвязка, разъёмы, параметры заказа JLCPCB) | [BOM/README.md](BOM/README.md) |
| **`3D-Model/`** | 3D-модель корпуса и элементов управления (актуальная `v5/` со `step/` и `stl/` + сборка, также архивная `v4/`) | [3D-Model/README.md](3D-Model/README.md) |

## Быстрый старт

1. **Заказ платы**: загрузить [PCB/fab/Cyberdeck-Board-JLCPCB-Gerbers.zip](PCB/fab/Cyberdeck-Board-JLCPCB-Gerbers.zip) на JLCPCB (4 слоя, `1.0 мм`, стек `JLC04101H-3313`, `ENIG` + `Laser Stencil`).
2. **Закупка деталей**: список и номиналы в [BOM/](BOM/README.md).
3. **Сборка ОС**: инструкции в [Cyberdeck-OS/README.md](Cyberdeck-OS/README.md).
4. **Прошивка клавиатуры**: инструкции в [Cyberdeck-Firmware/README.md](Cyberdeck-Firmware/README.md).

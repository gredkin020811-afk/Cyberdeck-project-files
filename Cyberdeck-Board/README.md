# Cyberdeck-Board (`Banana Pi BPi-CM5 Pro` + `ST7703` + `Case v2`)

Готовая к заказу 4-слойная печатная плата (`85 × 105 мм`, толщина `1.0 мм`, стек JLCPCB **`JLC04101H-3313`**) под вычислительный модуль **Banana Pi BPi-CM5 Pro (`RK3576`)** и корпус [Case v2.step](file:///home/bulki228/Projects/Cyberdeck/Files/3D%20models/Case%20v2.step).

> ✅ **Статус: плата разведена, прошла `kicad-cli pcb drc` с `0 ошибок, 0 предупреждений, 0 неподключённых цепей`, производственные файлы для JLCPCB выгружены.**

## Файлы для заказа на JLCPCB (готовы к загрузке)
- **Архив Gerber + Drill + трафарет (`Paste`)**: [Cyberdeck-Board-JLCPCB-Gerbers.zip](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/fab/Cyberdeck-Board-JLCPCB-Gerbers.zip)
- **Координаты компонентов (Pick & Place / CPL)**: [Cyberdeck-Board-top-pos.csv](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/fab/Cyberdeck-Board-top-pos.csv), [Cyberdeck-Board-bottom-pos.csv](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/fab/Cyberdeck-Board-bottom-pos.csv)
- **Полный BOM обвязки (номиналы R/C/L/Y/ESD и параметры заказа JLCPCB)**: [BOM_PASSIVES_AND_ICS.md](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/BOM_PASSIVES_AND_ICS.md)
- **Исходники KiCad 10**: [Cyberdeck-Board.kicad_pro](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/Cyberdeck-Board.kicad_pro), [Cyberdeck-Board.kicad_pcb](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/Cyberdeck-Board.kicad_pcb), [generate_board.py](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/generate_board.py), [finish_board.py](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/finish_board.py), [export_fab.sh](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/export_fab.sh)

## Архитектура 4 слоёв (`JLC04101H-3313`, 1.0 мм)
- **`L1 (F.Cu)`**: 55 клавиш `Omron B3U-1000P`, `J_DSI` (`20-pin 0.5mm`), `J_TP` (`6-pin 0.5mm`), пады стика `PSP 2000`, угловой `EC11` (`15mm D-shaft`), боковые `ALPS SKRTLAE010`, `RP2040` + `W25Q16` + `12MHz`, `BQ25895`, `FUSB302`, `TPS61088` (`5V 4.5A`), `TPS62132` (`3.3V 3A`), `TPS61165` (`16V 40mA`), `XC6206` (`1.8V`), полигон `GND`.
- **`L2 (In1.Cu)`**: Сплошной непрерывный опорный экран `GND` для контроля импеданса дифф-пар (`100 Ом` `0.13/0.22 мм` для `MIPI DSI` и `PCIe`, `90 Ом` `0.15/0.18 мм` для `USB 3.2 / DP 1.4 / USB 2.0`).
- **`L3 (In2.Cu)`**: Силовые полигоны `+5V_SYS`, `VSYS`, `+3V3` и `GND`.
- **`L4 (B.Cu)`**: 2× `Hirose DF40C-100DS-0.4V` (`34.00 мм` база, `180°`) + 4 крепёжных отверстия `M2.5` под `BPi-CM5 Pro`, слот `M.2 Key M (2230 NVMe)` с AC-развязкой `100 нФ`, `USB-C 24-pin` + ESD (`USBLC6-2SC6` + 2× `TPD4E05U06`), пады батареи `Li-Po 1S` (`BAT+, NTC, BAT-`), внешняя гребёнка `J_GPIO` (`1×12, 2.54 мм`), кнопки `LMB/RMB`, 55 диодов `1N4148WS`, тест-пады `BOOTSEL`, `SWD` и `MASKROM`.

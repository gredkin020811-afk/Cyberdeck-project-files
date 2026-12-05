# Cyberdeck-Board (`Banana Pi BPi-CM5 Pro` + `ST7703` + `Case v2`)

Готовая к заказу 4-слойная печатная плата (`85 × 105 мм`, толщина `1.0 мм`, стек JLCPCB **`JLC04101H-3313`**) под вычислительный модуль **Banana Pi BPi-CM5 Pro (`RK3576`)** и корпус [Case v2.step](file:///home/bulki228/Projects/Cyberdeck/Files/3D%20models/Case%20v2.step).

> ✅ **Статус: плата разведена, прошла `kicad-cli pcb drc --severity-all` с `0 нарушений, 0 неподключённых элементов`, производственные файлы для JLCPCB выгружены.**

## Файлы для заказа на JLCPCB (готовы к загрузке)
- **Архив Gerber + Drill + трафарет (`Paste`)**: [Cyberdeck-Board-JLCPCB-Gerbers.zip](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/fab/Cyberdeck-Board-JLCPCB-Gerbers.zip)
- **Координаты компонентов (Pick & Place / CPL)**: [Cyberdeck-Board-top-pos.csv](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/fab/Cyberdeck-Board-top-pos.csv), [Cyberdeck-Board-bottom-pos.csv](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/fab/Cyberdeck-Board-bottom-pos.csv)
- **Полный BOM обвязки (номиналы R/C/L/Y/ESD и параметры заказа JLCPCB)**: [BOM_PASSIVES_AND_ICS.md](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/BOM_PASSIVES_AND_ICS.md)
- **Исходники KiCad 10**: [Cyberdeck-Board.kicad_pro](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/Cyberdeck-Board.kicad_pro), [Cyberdeck-Board.kicad_pcb](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/Cyberdeck-Board.kicad_pcb), [generate_board.py](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/generate_board.py), [finish_board.py](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/finish_board.py), [export_fab.sh](file:///home/bulki228/Projects/Cyberdeck/Cyberdeck-Board/export_fab.sh)

## Архитектура 4 слоёв (`JLC04101H-3313`, 1.0 мм, Rev 1.2)
- **`L1 (F.Cu)`**: 55 клавиш `Omron B3U-1000P`, `J_DSI` (`20-pin 0.5mm`, 3-Lane), `J_TP` (`6-pin 0.5mm`), пады стика `PSP 2000`, стандартный угловой `Bourns PEC12R / EC11`, боковые `ALPS SKRTLAE010`, `RP2040` (с индивидуальной развязкой 6× `IOVDD`) + `W25Q16` + `12MHz`, `BQ25895` (`TS` делитель `5.23k / 30.1k`, sink-only зарядка `OTG=GND`), `FUSB302BMPX`, `TPS61088` (`5.01V 4.5A`, все 3 выхода `VOUT` + `47nF SS`), `TPS62132` (`3.3V 3A`), `TPS61165` (`16V 40mA`), `XC6206` (`1.8V`) + делитель `LCD_RST_N` (`3.3В → 1.80В`), силовые полигоны `VSYS`/`U4_SW`/`BQ_SW`/`+5V_SYS` и экран `GND`.
- **`L2 (In1.Cu)`**: Сплошной непрерывный опорный экран `GND` для контроля импеданса дифф-пар (`100 Ом` `0.13/0.22 мм` для `MIPI DSI` и `PCIe`, `90 Ом` `0.15/0.18 мм` для `USB 3.2 / DP 1.4 / USB 2.0`).
- **`L3 (In2.Cu)`**: Силовые полигоны `+3V3` и `+5V_SYS`.
- **`L4 (B.Cu)`**: 2× `Hirose DF40C-100DS-0.4V` (`34.00 мм` база, `180°`) + 4 крепёжных отверстия `M2.5` под `BPi-CM5 Pro`, слот `M.2 Key M (2230 NVMe)` с AC-развязкой `100 нФ`, горизонтальный `USB-C 24-pin` (`Molex 105450-0101`) + 20V-безопасная ESD/TVS защита (`TPD2E2U06` + `SMAJ18A` + 2× `TPD4E05U06`), пады батареи `Li-Po 1S` (`BAT+, NTC, BAT-`), внешняя угловая гребёнка `J_GPIO` (`1×12, 2.54 мм`), кнопки `LMB/RMB`, 55 диодов `1N4148WS`, тест-пады `BOOTSEL`, `SWD` и `MASKROM`.

> **Примечания Rev 1.2**:
> - Зарядка по USB-C работает в режиме **Sink** (приём 5/9/12 В, вывод `OTG` у `BQ25895` на `GND`).
> - Линии `SBU1/SBU2` идут напрямую на `DP AUX` без внешнего SBU-мультиплексора (DisplayPort по USB-C работает в одной ориентации кабеля).

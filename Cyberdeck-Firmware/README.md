# Cyberdeck-Firmware (`RP2040` USB HID)

Готовая прошивка на **CircuitPython** для микроконтроллера `U1 (RP2040)` на плате `Cyberdeck-Board`.
Распиновка полностью соответствует [generate_board.py](../Cyberdeck-Board/generate_board.py):

- **Матрица 5×13 (55 клавиш)**: `ROW0..ROW4 = GP0..GP4`, `COL0..COL12 = GP5..GP17` (диод `1N4148WS` катодом к `ROW`).
- **Стик PSP 2000**: `PSP_X = GP27 (ADC1)`, `PSP_Y = GP28 (ADC2)` — автокалибровка центра при включении.
- **Энкодер колёсика**: `ENC_A = GP18`, `ENC_B = GP19`, нажатие `ENC_MMB = GP20`.
- **Кнопки мыши и системные**: `LMB = GP21`, `RMB = GP22`, `Close = GP23` (`F14` → `XF86Launch5` → `cyberdeck-wm close`, без конфликта с `F12`), `Menu = GP24` (`Menu` → `cyberdeck-wm toggle-menu`).
- **Клавиша `Lang`**: отправляет `F13` (`XF86Tools` в Linux evdev), привязанный в `sway-config` к переключению раскладки `US / RU`.
- **Слой `Fn`**: `Fn+C/V/B` — Mute / Громкость − / +, `Fn+,/.` — Яркость − / + (через USB HID `ConsumerControl`), `Fn+1..0/Z/X` — `F1..F12`, `Fn+WASD/IJKL` — стрелки.

## Прошивка (без программатора, по USB UF2)

1. Замкните тест-пады `TP_BOOT` и `TP_BGND` на обратной стороне платы и подайте питание (или перезагрузите `RP2040`).
2. На `BPi-CM5 Pro` появится USB-накопитель `RPI-RP2`. Скопируйте на него свежий образ **CircuitPython для Raspberry Pi Pico (RP2040)** (`.uf2`).
3. После перезагрузки появится диск `CIRCUITPY`.
4. Скопируйте библиотеку `adafruit_hid` (из официального CircuitPython Library Bundle) в `CIRCUITPY/lib/adafruit_hid/`.
5. Скопируйте [`code.py`](code.py) в корень диска `CIRCUITPY/code.py`.

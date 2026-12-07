"""
Cyberdeck RP2040 USB HID Firmware (CircuitPython)
Matches Cyberdeck-Board Rev 1.3 (Right-Handed Ergonomic Layout) RP2040 QFN-56 pinout:
  - 5x13 55-key matrix (COL -> switch -> diode -> ROW, diode cathode on ROW)
  - Front-right PSP 2000 analog stick (ADC1=GPIO27 X, ADC2=GPIO28 Y) -> USB Mouse pointer
  - Left-edge EC11/PEC12R rotary encoder (GPIO18/19) + MMB (GPIO20) -> Scroll wheel + Middle click
  - Left-edge system buttons below scroll wheel: Menu (GPIO24 -> Application/Menu), Close (GPIO23 -> F14 / Sway close)
  - Rear-right stacked mouse triggers: R1=LMB (GPIO21, upper), R2=RMB (GPIO22, lower)
  - Rear-left stacked modifier triggers: L1=Left Shift (GPIO25, upper), L2=Left Ctrl (GPIO26, lower)
"""

import time
import board
import analogio
import keypad
import rotaryio
import usb_hid
from adafruit_hid.keyboard import Keyboard
from adafruit_hid.keycode import Keycode
from adafruit_hid.mouse import Mouse
from adafruit_hid.consumer_control import ConsumerControl
from adafruit_hid.consumer_control_code import ConsumerControlCode

# ---------------------------------------------------------------------------
# 1. Hardware Pin Mapping (1:1 with Cyberdeck-Board/generate_board.py)
# ---------------------------------------------------------------------------
ROW_PINS = (board.GP0, board.GP1, board.GP2, board.GP3, board.GP4)
COL_PINS = (
    board.GP5, board.GP6, board.GP7, board.GP8, board.GP9, board.GP10,
    board.GP11, board.GP12, board.GP13, board.GP14, board.GP15, board.GP16, board.GP17,
)

ENC_A_PIN = board.GP18      # RP2040 Pin 29 (Left-edge EC11/PEC12R, rot=0°, shaft faces -X)
ENC_B_PIN = board.GP19      # RP2040 Pin 30
ENC_MMB_PIN = board.GP20    # RP2040 Pin 31 (Encoder push -> Middle Mouse Button)

BTN_LMB_PIN = board.GP21    # RP2040 Pin 32 (R1: upper rear-right trigger -> LMB)
BTN_RMB_PIN = board.GP22    # RP2040 Pin 34 (R2: lower rear-right trigger -> RMB)
BTN_CLOSE_PIN = board.GP23  # RP2040 Pin 35 (Left-edge lower button -> Close / F14)
BTN_MENU_PIN = board.GP24   # RP2040 Pin 36 (Left-edge upper button -> Menu / Application)
BTN_L1_PIN = board.GP25     # RP2040 Pin 37 (L1: upper rear-left trigger -> Left Shift)
BTN_L2_PIN = board.GP26     # RP2040 Pin 38 (L2: lower rear-left trigger -> Left Ctrl)

PSP_X_PIN = board.GP27      # RP2040 Pin 39 (ADC1, front-right PSP 2000 stick)
PSP_Y_PIN = board.GP28      # RP2040 Pin 40 (ADC2, front-right PSP 2000 stick)

# Orientation calibration for Rev 1.3 layout:
# - SW_ENC is rotated 180° relative to Rev 1.2 (moved from right edge +X to left edge -X),
#   so invert delta (-1) so rolling the wheel downward scrolls down in menus/pages.
# - PSP 2000 stick is translated from front-left to front-right without flipping (same F.Cu side).
ENC_SCROLL_SIGN = -1
PSP_INVERT_X = False
PSP_INVERT_Y = False

# ---------------------------------------------------------------------------
# 2. Keymap (5 rows x 13 columns, 55 physical keys)
#    Special sentinel FN_KEY = -1 activates Layer 1 (arrows, F-keys, media/brightness)
# ---------------------------------------------------------------------------
FN_KEY = -1
NONE = None

# Layer 0: Base QWERTY + Lang (F13 -> Sway xkb_switch_layout next)
LAYER_BASE = [
    # Row 0 (12 keys: Col 0..11)
    [
        Keycode.ESCAPE, Keycode.ONE, Keycode.TWO, Keycode.THREE, Keycode.FOUR, Keycode.FIVE,
        Keycode.SIX, Keycode.SEVEN, Keycode.EIGHT, Keycode.NINE, Keycode.ZERO, Keycode.BACKSPACE, NONE,
    ],
    # Row 1 (12 keys: Col 0..11)
    [
        Keycode.TAB, Keycode.Q, Keycode.W, Keycode.E, Keycode.R, Keycode.T,
        Keycode.Y, Keycode.U, Keycode.I, Keycode.O, Keycode.P, Keycode.MINUS, NONE,
    ],
    # Row 2 (12 keys: Col 0..11)
    [
        Keycode.CAPS_LOCK, Keycode.A, Keycode.S, Keycode.D, Keycode.F, Keycode.G,
        Keycode.H, Keycode.J, Keycode.K, Keycode.L, Keycode.SEMICOLON, Keycode.ENTER, NONE,
    ],
    # Row 3 (13 keys: Col 0..12)
    [
        Keycode.LEFT_SHIFT, Keycode.Z, Keycode.X, Keycode.C, Keycode.V, Keycode.B,
        Keycode.N, Keycode.M, Keycode.COMMA, Keycode.PERIOD, Keycode.FORWARD_SLASH, Keycode.QUOTE, Keycode.RIGHT_BRACKET,
    ],
    # Row 4 (6 keys: Col 0..3, Col 7=Space, Col 12=Lang)
    [
        Keycode.LEFT_CONTROL, Keycode.GUI, Keycode.LEFT_ALT, FN_KEY, NONE, NONE,
        NONE, Keycode.SPACE, NONE, NONE, NONE, NONE, Keycode.F13,
    ],
]

# Layer 1 (Fn held): Arrows (WASD / IJKL), brackets, equals, tilde, F1..F12, and ConsumerControl (Mute/Vol/Bright)
# Tuple ("cc", ConsumerControlCode.*) sends a USB HID Consumer Control event
CC_MUTE = ("cc", ConsumerControlCode.MUTE)
CC_VOLDN = ("cc", ConsumerControlCode.VOLUME_DECREMENT)
CC_VOLUP = ("cc", ConsumerControlCode.VOLUME_INCREMENT)
CC_BRDN = ("cc", ConsumerControlCode.BRIGHTNESS_DECREMENT)
CC_BRUP = ("cc", ConsumerControlCode.BRIGHTNESS_INCREMENT)

LAYER_FN = [
    [
        Keycode.GRAVE_ACCENT, Keycode.F1, Keycode.F2, Keycode.F3, Keycode.F4, Keycode.F5,
        Keycode.F6, Keycode.F7, Keycode.F8, Keycode.F9, Keycode.F10, Keycode.DELETE, NONE,
    ],
    [
        Keycode.TAB, NONE, Keycode.UP_ARROW, NONE, NONE, NONE,
        NONE, Keycode.HOME, Keycode.UP_ARROW, Keycode.END, Keycode.LEFT_BRACKET, Keycode.EQUALS, NONE,
    ],
    [
        Keycode.CAPS_LOCK, Keycode.LEFT_ARROW, Keycode.DOWN_ARROW, Keycode.RIGHT_ARROW, NONE, NONE,
        NONE, Keycode.LEFT_ARROW, Keycode.DOWN_ARROW, Keycode.RIGHT_ARROW, Keycode.BACKSLASH, Keycode.ENTER, NONE,
    ],
    [
        Keycode.LEFT_SHIFT, Keycode.F11, Keycode.F12, CC_MUTE, CC_VOLDN, CC_VOLUP,
        Keycode.PAGE_DOWN, Keycode.PAGE_UP, CC_BRDN, CC_BRUP, NONE, NONE, NONE,
    ],
    [
        Keycode.LEFT_CONTROL, Keycode.GUI, Keycode.LEFT_ALT, FN_KEY, NONE, NONE,
        NONE, Keycode.SPACE, NONE, NONE, NONE, NONE, Keycode.F13,
    ],
]

# ---------------------------------------------------------------------------
# 3. Initialize HID & Hardware Peripherals
# ---------------------------------------------------------------------------
kbd = Keyboard(usb_hid.devices)
mouse = Mouse(usb_hid.devices)
cc = ConsumerControl(usb_hid.devices)

matrix = keypad.KeyMatrix(
    row_pins=ROW_PINS,
    column_pins=COL_PINS,
    columns_to_anodes=True,  # COL -> Switch -> Diode Anode -> Diode Cathode -> ROW
    interval=0.005,
)

encoder = rotaryio.IncrementalEncoder(ENC_A_PIN, ENC_B_PIN)
last_enc_pos = encoder.position

direct_btns = keypad.Keys(
    (
        BTN_LMB_PIN,    # 0: R1 (LMB)
        BTN_RMB_PIN,    # 1: R2 (RMB)
        ENC_MMB_PIN,    # 2: Encoder push (MMB)
        BTN_CLOSE_PIN,  # 3: Left-edge Close (F14)
        BTN_MENU_PIN,   # 4: Left-edge Menu (Application)
        BTN_L1_PIN,     # 5: L1 (Left Shift)
        BTN_L2_PIN,     # 6: L2 (Left Ctrl)
    ),
    value_when_pressed=False,
    pull=True,
    interval=0.005,
)

adc_x = analogio.AnalogIn(PSP_X_PIN)
adc_y = analogio.AnalogIn(PSP_Y_PIN)

# Auto-calibrate PSP 2000 center on boot (average 16 samples)
center_x = sum(adc_x.value for _ in range(16)) // 16
center_y = sum(adc_y.value for _ in range(16)) // 16

DEADZONE = 2800
MAX_SPEED = 14
fn_held = False
pressed_codes = {}
key_refcount = {}
last_mouse_ts = time.monotonic()


def press_hid_key(code):
    cnt = key_refcount.get(code, 0)
    if cnt == 0:
        kbd.press(code)
    key_refcount[code] = cnt + 1


def release_hid_key(code):
    cnt = key_refcount.get(code, 0)
    if cnt <= 1:
        key_refcount.pop(code, None)
        kbd.release(code)
    else:
        key_refcount[code] = cnt - 1


while True:
    # --- A. 55-Key Matrix ---
    event = matrix.events.get()
    while event is not None:
        r = event.key_number // len(COL_PINS)
        c = event.key_number % len(COL_PINS)
        base_code = LAYER_BASE[r][c]

        if base_code == FN_KEY:
            fn_held = event.pressed
        elif event.pressed:
            code = LAYER_FN[r][c] if (fn_held and LAYER_FN[r][c] is not None) else base_code
            if isinstance(code, tuple) and code[0] == "cc":
                cc.send(code[1])
            elif code is not None and code != FN_KEY:
                press_hid_key(code)
                pressed_codes[event.key_number] = code
        else:
            code = pressed_codes.pop(event.key_number, None)
            if code is not None:
                release_hid_key(code)
        event = matrix.events.get()

    # --- B. Direct Buttons (R1=LMB, R2=RMB, MMB, Close, Menu, L1=LShift, L2=LCtrl) ---
    bevt = direct_btns.events.get()
    while bevt is not None:
        idx = bevt.key_number
        if idx == 0:  # R1 -> LMB
            mouse.press(Mouse.LEFT_BUTTON) if bevt.pressed else mouse.release(Mouse.LEFT_BUTTON)
        elif idx == 1:  # R2 -> RMB
            mouse.press(Mouse.RIGHT_BUTTON) if bevt.pressed else mouse.release(Mouse.RIGHT_BUTTON)
        elif idx == 2:  # MMB (Encoder click)
            mouse.press(Mouse.MIDDLE_BUTTON) if bevt.pressed else mouse.release(Mouse.MIDDLE_BUTTON)
        elif idx == 3:  # Close button -> F14 (Linux evdev maps F14 to XF86Launch5 -> cyberdeck-wm close)
            press_hid_key(Keycode.F14) if bevt.pressed else release_hid_key(Keycode.F14)
        elif idx == 4:  # Menu button -> Application/Menu (bound in sway-config to toggle-menu)
            press_hid_key(Keycode.APPLICATION) if bevt.pressed else release_hid_key(Keycode.APPLICATION)
        elif idx == 5:  # L1 -> Left Shift (hold/release modifier)
            press_hid_key(Keycode.LEFT_SHIFT) if bevt.pressed else release_hid_key(Keycode.LEFT_SHIFT)
        elif idx == 6:  # L2 -> Left Ctrl (hold/release modifier)
            press_hid_key(Keycode.LEFT_CONTROL) if bevt.pressed else release_hid_key(Keycode.LEFT_CONTROL)
        bevt = direct_btns.events.get()

    # --- C. Left-Edge Scroll Wheel (EC11 / PEC12R) ---
    enc_pos = encoder.position
    if enc_pos != last_enc_pos:
        mouse.move(wheel=ENC_SCROLL_SIGN * (enc_pos - last_enc_pos))
        last_enc_pos = enc_pos

    # --- D. Front-Right PSP 2000 Analog Stick -> Smooth Mouse Pointer (100 Hz) ---
    now = time.monotonic()
    if now - last_mouse_ts >= 0.01:
        last_mouse_ts = now
        dx_raw = adc_x.value - center_x
        dy_raw = adc_y.value - center_y
        if PSP_INVERT_X:
            dx_raw = -dx_raw
        if PSP_INVERT_Y:
            dy_raw = -dy_raw
        mx = 0
        my = 0
        if abs(dx_raw) > DEADZONE:
            norm = (abs(dx_raw) - DEADZONE) / (32768 - DEADZONE)
            mx = int((norm * norm) * MAX_SPEED) * (1 if dx_raw > 0 else -1)
        if abs(dy_raw) > DEADZONE:
            norm = (abs(dy_raw) - DEADZONE) / (32768 - DEADZONE)
            my = int((norm * norm) * MAX_SPEED) * (1 if dy_raw > 0 else -1)
        if mx or my:
            mouse.move(x=mx, y=my)

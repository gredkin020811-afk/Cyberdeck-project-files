"""
Cyberdeck RP2040 USB HID Firmware (CircuitPython)
Matches Cyberdeck-Board Rev 1.2 exact RP2040 QFN-56 pinout:
  - 5x13 55-key matrix (COL -> switch -> diode -> ROW, diode cathode on ROW)
  - PSP 2000 analog stick (ADC1=GPIO27 X, ADC2=GPIO28 Y) -> USB Mouse pointer
  - Side EC11/PEC12R rotary encoder (GPIO18/19) + MMB (GPIO20) -> Scroll wheel + Middle click
  - Rear mouse triggers: LMB (GPIO21), RMB (GPIO22)
  - Left-edge system buttons: Close (GPIO23 -> F14 / XF86Launch5 / Sway close), Menu (GPIO24 -> Application/Menu / F13)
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

ENC_A_PIN = board.GP18
ENC_B_PIN = board.GP19
ENC_MMB_PIN = board.GP20

BTN_LMB_PIN = board.GP21
BTN_RMB_PIN = board.GP22
BTN_CLOSE_PIN = board.GP23
BTN_MENU_PIN = board.GP24

PSP_X_PIN = board.GP27  # RP2040 Pin 39 (ADC1)
PSP_Y_PIN = board.GP28  # RP2040 Pin 40 (ADC2)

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
    (BTN_LMB_PIN, BTN_RMB_PIN, ENC_MMB_PIN, BTN_CLOSE_PIN, BTN_MENU_PIN),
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
last_mouse_ts = time.monotonic()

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
                kbd.press(code)
                pressed_codes[event.key_number] = code
        else:
            code = pressed_codes.pop(event.key_number, None)
            if code is not None:
                kbd.release(code)
        event = matrix.events.get()

    # --- B. Direct Buttons (LMB, RMB, MMB, Close, Menu) ---
    bevt = direct_btns.events.get()
    while bevt is not None:
        idx = bevt.key_number
        if idx == 0:  # LMB
            mouse.press(Mouse.LEFT_BUTTON) if bevt.pressed else mouse.release(Mouse.LEFT_BUTTON)
        elif idx == 1:  # RMB
            mouse.press(Mouse.RIGHT_BUTTON) if bevt.pressed else mouse.release(Mouse.RIGHT_BUTTON)
        elif idx == 2:  # MMB (Encoder click)
            mouse.press(Mouse.MIDDLE_BUTTON) if bevt.pressed else mouse.release(Mouse.MIDDLE_BUTTON)
        elif idx == 3:  # Close button -> F14 (Linux evdev maps F14 to XF86Launch5 -> cyberdeck-wm close)
            kbd.press(Keycode.F14) if bevt.pressed else kbd.release(Keycode.F14)
        elif idx == 4:  # Menu button -> Application/Menu (bound in sway-config to toggle-menu)
            kbd.press(Keycode.APPLICATION) if bevt.pressed else kbd.release(Keycode.APPLICATION)
        bevt = direct_btns.events.get()

    # --- C. Side Scroll Wheel (EC11 / PEC12R) ---
    enc_pos = encoder.position
    if enc_pos != last_enc_pos:
        mouse.move(wheel=enc_pos - last_enc_pos)
        last_enc_pos = enc_pos

    # --- D. PSP 2000 Analog Stick -> Smooth Mouse Pointer (100 Hz) ---
    now = time.monotonic()
    if now - last_mouse_ts >= 0.01:
        last_mouse_ts = now
        dx_raw = adc_x.value - center_x
        dy_raw = adc_y.value - center_y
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

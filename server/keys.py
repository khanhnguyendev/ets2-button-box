"""Key simulation with SendInput (scan codes) and held-key tracking.

Standard library only (ctypes).
"""
import ctypes
import re
import threading
import time
from ctypes import wintypes

# ---------------------------------------------------------------- scan codes
# Key names (as used in config.json) -> (set-1 scan code, extended?)
# Scan codes are layout independent: they always mean the physical key
# position on a standard US keyboard.
_BASIC = {
    "Esc": 0x01, "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06,
    "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B, "-": 0x0C,
    "=": 0x0D, "Backspace": 0x0E, "Tab": 0x0F,
    "Q": 0x10, "W": 0x11, "E": 0x12, "R": 0x13, "T": 0x14, "Y": 0x15,
    "U": 0x16, "I": 0x17, "O": 0x18, "P": 0x19, "[": 0x1A, "]": 0x1B,
    "Enter": 0x1C, "LCtrl": 0x1D,
    "A": 0x1E, "S": 0x1F, "D": 0x20, "F": 0x21, "G": 0x22, "H": 0x23,
    "J": 0x24, "K": 0x25, "L": 0x26, ";": 0x27, "'": 0x28, "`": 0x29,
    "LShift": 0x2A, "\\": 0x2B,
    "Z": 0x2C, "X": 0x2D, "C": 0x2E, "V": 0x2F, "B": 0x30, "N": 0x31,
    "M": 0x32, ",": 0x33, ".": 0x34, "/": 0x35, "RShift": 0x36,
    "Num*": 0x37, "LAlt": 0x38, "Space": 0x39, "CapsLock": 0x3A,
    "F1": 0x3B, "F2": 0x3C, "F3": 0x3D, "F4": 0x3E, "F5": 0x3F,
    "F6": 0x40, "F7": 0x41, "F8": 0x42, "F9": 0x43, "F10": 0x44,
    "NumLock": 0x45, "ScrollLock": 0x46,
    "Num7": 0x47, "Num8": 0x48, "Num9": 0x49, "Num-": 0x4A,
    "Num4": 0x4B, "Num5": 0x4C, "Num6": 0x4D, "Num+": 0x4E,
    "Num1": 0x4F, "Num2": 0x50, "Num3": 0x51, "Num0": 0x52, "Num.": 0x53,
    "F11": 0x57, "F12": 0x58,
}
_EXTENDED = {
    "NumEnter": 0x1C, "RCtrl": 0x1D, "Num/": 0x35, "RAlt": 0x38,
    "Home": 0x47, "Up": 0x48, "PageUp": 0x49, "Left": 0x4B, "Right": 0x4D,
    "End": 0x4F, "Down": 0x50, "PageDown": 0x51, "Insert": 0x52,
    "Delete": 0x53,
}

KEYS = {name.upper(): (code, False) for name, code in _BASIC.items()}
KEYS.update({name.upper(): (code, True) for name, code in _EXTENDED.items()})
# Pause has no plain scan code (it sends E1 1D 45), so it is sent as a virtual
# key. Marked by extended = "vk" and the VK code in place of the scan code.
VK_KEYS = {"Pause": 0x13}
KEYS.update({name.upper(): (vk, "vk") for name, vk in VK_KEYS.items()})


def parse_key(name):
    """'Space' / 'space' / '[' -> (scan, extended). Raises ValueError if unknown."""
    key = KEYS.get(str(name).strip().upper())
    if key is None:
        raise ValueError(name)
    return key


def parse_chord(text):
    """'P' or 'LShift+P' or 'LShift+Num+' -> tuple of (scan, extended), pressed in order.

    Only a '+' followed by more text separates keys, so 'Num+' stays one key.
    Raises ValueError for unknown names.
    """
    parts = re.split(r"\+(?=.)", str(text).strip())
    if not parts or not parts[0]:
        raise ValueError(text)
    return tuple(parse_key(p) for p in parts)


def key_names():
    return sorted(list(_BASIC) + list(_EXTENDED) + list(VK_KEYS))


# ---------------------------------------------------------------- SendInput
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT


class KeySender:
    """Sends key events as scan codes. A chord is a tuple of keys: pressed in
    order, released in reverse order."""

    def __init__(self, dry_run=False, log=print):
        self.dry_run = dry_run
        self.log = log

    def send(self, chord, down):
        for key in (chord if down else reversed(chord)):
            self._send_one(key, down)

    def _send_one(self, key, down):
        scan, extended = key
        if self.dry_run:
            kind = "vk" if extended == "vk" else "scan"
            self.log(f"[dry-run] {'DOWN' if down else 'UP  '} {kind}=0x{scan:02X}{' ext' if extended is True else ''}")
            return
        inp = INPUT(type=INPUT_KEYBOARD)
        if extended == "vk":
            inp.ki = KEYBDINPUT(scan, 0, 0 if down else KEYEVENTF_KEYUP, 0, 0)
        else:
            flags = KEYEVENTF_SCANCODE
            if extended:
                flags |= KEYEVENTF_EXTENDEDKEY
            if not down:
                flags |= KEYEVENTF_KEYUP
            inp.ki = KEYBDINPUT(0, scan, flags, 0, 0)
        if _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
            self.log(f"SendInput failed, error {ctypes.get_last_error()}")


# ---------------------------------------------------------------- key manager
class KeyManager:
    """Tracks who holds which key so keys are always released safely.

    - Each hold belongs to a (client, button) pair. The client must send
      'hold' periodically; after hold_timeout seconds without one, the key
      is released.
    - Several buttons/clients may hold the same key: it is released only
      when the last holder lets go.
    - No key stays down longer than max_hold seconds, even while 'hold'
      messages keep coming (last-resort guard against a stuck client).
    - A key stays down at least min_press seconds so the game sees a short
      tap.
    - Each (client, button) carries an increasing sequence number; late,
      out-of-order messages are dropped.
    """

    def __init__(self, sender, hold_timeout=1.0, min_press=0.06, max_hold=15.0, log=print):
        self.sender = sender
        self.hold_timeout = hold_timeout
        self.min_press = min_press
        self.max_hold = max_hold
        self.log = log
        self.lock = threading.Lock()
        self.holders = {}   # (client, btn) -> {"key":(scan,ext), "last":t}
        self.pressed = {}   # key -> {"count":n, "t0":t}
        self.last_seq = {}  # (client, btn) -> seq
        self._stop = threading.Event()
        threading.Thread(target=self._watchdog, daemon=True).start()

    # -- public
    def command(self, client, btn, action, seq, key):
        now = time.monotonic()
        with self.lock:
            k = (client, btn)
            if seq <= self.last_seq.get(k, -1):
                return False
            self.last_seq[k] = seq
            if action == "down":
                if k in self.holders:
                    self.holders[k]["last"] = now
                else:
                    self.holders[k] = {"key": key, "last": now, "t0": now}
                    self._press(key, now)
                    self.log(f"↓ {btn}")
            elif action == "hold":
                if k in self.holders:
                    self.holders[k]["last"] = now
            elif action == "up":
                h = self.holders.pop(k, None)
                if h:
                    self._release(h["key"], now)
                    self.log(f"↑ {btn}")
            return True

    def tap(self, key):
        """Press and release once (used by macros); respects min_press."""
        now = time.monotonic()
        with self.lock:
            self._press(key, now)
        time.sleep(self.min_press)
        with self.lock:
            self._release(key, time.monotonic())

    def release_client(self, client, reason):
        now = time.monotonic()
        with self.lock:
            for k in [k for k in self.holders if k[0] == client]:
                h = self.holders.pop(k)
                self._release(h["key"], now)
                self.log(f"↑ {k[1]} (auto-release: {reason})")

    def release_all(self):
        with self.lock:
            self._stop.set()
            self.holders.clear()
            for key in list(self.pressed):
                self.sender.send(key, False)
            self.pressed.clear()

    # -- internals (call with self.lock held)
    def _press(self, key, now):
        p = self.pressed.get(key)
        if p is None:
            self.pressed[key] = {"count": 1, "t0": now}
            self.sender.send(key, True)
        else:
            p["count"] += 1  # held, or pending deferred release: key is still down

    def _release(self, key, now):
        p = self.pressed.get(key)
        if p is None:
            return
        p["count"] -= 1
        if p["count"] > 0:
            return
        wait = self.min_press - (now - p["t0"])
        if wait > 0:
            threading.Timer(wait, self._deferred_up, args=(key,)).start()
        else:
            del self.pressed[key]
            self.sender.send(key, False)

    def _deferred_up(self, key):
        with self.lock:
            p = self.pressed.get(key)
            if p is not None and p["count"] <= 0:
                del self.pressed[key]
                self.sender.send(key, False)

    def _watchdog(self):
        while not self._stop.wait(0.1):
            now = time.monotonic()
            with self.lock:
                for k, h in list(self.holders.items()):
                    if now - h["last"] > self.hold_timeout:
                        reason = "hold timed out"
                    elif now - h["t0"] > self.max_hold:
                        reason = f"held longer than {self.max_hold:.0f}s"
                    else:
                        continue
                    del self.holders[k]
                    self._release(h["key"], now)
                    self.log(f"↑ {k[1]} (auto-release: {reason})")

"""Reads the player's key bindings from ETS2's controls.sii.

The game stores bindings per profile in
    Documents\\Euro Truck Simulator 2\\(steam_)profiles\\<id>\\controls.sii
as lines like:
    config_lines[358]: "mix horn `keyboard.g?0 | semantical.horn?0`"
We take the first alternative made only of keyboard keys (a single key or a
chord such as `keyboard.lalt?0 & keyboard.d?0`) and translate the key names
to the names used by keys.py.
"""
import ctypes
import re
from pathlib import Path

# Button command -> ETS2 input action name (from controls.sii).
ACTIONS = {
    "blinker_left": "lblinker",
    "blinker_right": "rblinker",
    "hazard": "flasher4way",
    "beacon": "beacon",
    "lights": "light",
    "high_beam": "hblight",
    "wipers": "wipers",
    "wipers_back": "wipersback",   # internal: used by the wiper button to step down/off
    "cruise": "cruiectrl",
    "engine": "engine",
    "parking_brake": "parkingbrake",
    "horn": "horn",
    "air_horn": "airhorn",
    "cam_cabin": "cam1",
    "cam_chase": "cam2",
    "map": "navmap",
    "trailer": "attach",
    "activate": "activate",
    # Vehicle
    "light_horn": "lighthorn",
    "cabin_light": "cabinlight",
    "emergency_brake": "embrake",
    "diff_lock": "diflock",
    "lift_axle": "liftaxle",
    # Driving assistance
    "cruise_down": "cruiectrldec",
    "cruise_up": "cruiectrlinc",
    "lane_assist": "laneassist",
    "lane_assist_mode": "laneassmode",
    "acc": "accmode",
    "motor_brake": "motorbrake",
    "retarder_down": "retarderdown",
    "retarder_up": "retarderup",
    # Camera and display
    "cam3": "cam3", "cam4": "cam4", "cam5": "cam5", "cam6": "cam6", "cam7": "cam7", "cam8": "cam8",
    "cam_cycle": "camcycle",
    "mirrors": "showmirrors",
    "hud": "showhud",
    "head_reset": "headreset",
    # Navigation and other
    "nav_mouse": "advmouse",
    "nav_zoom": "advzoomout",
    "nav_options": "advoptions",
    "services": "services",
    "adjuster": "adjuster",
    "radio": "radio",
    "quicksave": "quicksave",
    "screenshot": "screenshot",
    "pause": "pause",
    "menu": "menu",
}

# controls.sii keyboard names -> keys.py names
SII_KEYS = {
    "space": "Space", "enter": "Enter", "numenter": "NumEnter", "esc": "Esc", "tab": "Tab",
    "backspace": "Backspace", "lbracket": "[", "rbracket": "]", "bslash": "\\", "semicolon": ";",
    "apostrophe": "'", "grave": "`", "comma": ",", "period": ".", "slash": "/", "minus": "-",
    "equal": "=", "lshift": "LShift", "rshift": "RShift", "lctrl": "LCtrl", "rctrl": "RCtrl",
    "lalt": "LAlt", "ralt": "RAlt", "uarrow": "Up", "darrow": "Down", "larrow": "Left",
    "rarrow": "Right", "home": "Home", "end": "End", "pgup": "PageUp", "pgdn": "PageDown",
    "ins": "Insert", "del": "Delete", "numplus": "Num+", "numminus": "Num-", "nummultiply": "Num*",
    "numslash": "Num/", "numperiod": "Num.", "numlock": "NumLock", "scrollock": "ScrollLock",
    "caps": "CapsLock", "pause": "Pause",
}
SII_KEYS.update({c: c.upper() for c in "abcdefghijklmnopqrstuvwxyz"})
SII_KEYS.update({f"key{d}": str(d) for d in range(10)})
SII_KEYS.update({f"num{d}": f"Num{d}" for d in range(10)})
SII_KEYS.update({f"f{n}": f"F{n}" for n in range(1, 13)})

LINE_RE = re.compile(r'config_lines\[\d+\]:\s*"mix\s+(\w+)\s+`([^`]*)`"')
TOKEN_RE = re.compile(r"^keyboard\.([a-z0-9_]+)\?0$")


def documents_dir():
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:  # CSIDL_PERSONAL
        return Path(buf.value)
    return Path.home() / "Documents"


def find_controls_file():
    """controls.sii of the most recently used profile, or None."""
    base = documents_dir() / "Euro Truck Simulator 2"
    files = [p for d in ("steam_profiles", "profiles") for p in base.glob(f"{d}/*/controls.sii")]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def parse_controls(path):
    """{action: "Key" or "Mod+Key"} for actions bound to keyboard keys.

    Raises ValueError if the file is not plain text (e.g. encrypted save format).
    """
    raw = Path(path).read_bytes()
    if not raw.startswith(b"SiiNunit"):
        raise ValueError("controls.sii is not in plain-text format")
    result = {}
    for action, expr in LINE_RE.findall(raw.decode("utf-8", errors="replace")):
        for alt in expr.split("|"):
            names = []
            for tok in (t.strip() for t in alt.split("&")):
                m = TOKEN_RE.match(tok)
                if not m or m.group(1) not in SII_KEYS:
                    names = None
                    break
                names.append(SII_KEYS[m.group(1)])
            if names:
                result[action] = "+".join(names)
                break
    return result


def game_bindings(path=None):
    """(path, {command: "Key" or None}) using the player's ETS2 bindings."""
    path = Path(path) if path else find_controls_file()
    if path is None:
        raise FileNotFoundError("no ETS2 profile with controls.sii found")
    actions = parse_controls(path)
    return path, {cmd: actions.get(action) for cmd, action in ACTIONS.items()}

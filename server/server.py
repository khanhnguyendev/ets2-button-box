"""ETS2 Button Box server.

Serves the iPad page, streams telemetry with Server-Sent Events and turns
button presses into key presses (SendInput). Standard library only.

Usage:
    python server.py            # real telemetry from the plugin
    python server.py --mock     # simulated telemetry (UI test)
    python server.py --dry-run  # log key events instead of sending them
"""
import argparse
import atexit
import hmac
import json
import re
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import bindings
from keys import KeyManager, KeySender, parse_chord
from mock import MockSource
from stats import PERIODS, FeeLog
from telemetry import TelemetrySource

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE = ROOT / "config.example.json"
PAGE_PATH = ROOT / "web" / "index.html"
DATA_DIR = ROOT / "data"

# The only commands the server accepts. Keys come from the game's own bindings
# (controls.sii), optionally overridden in config.json.
COMMANDS = tuple(c for c in bindings.ACTIONS if c != "wipers_back")
ACTIONS = ("down", "up", "hold")
CLIENT_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SSE_INTERVAL = 0.1     # seconds between telemetry frames
HOLD_TIMEOUT = 1.0     # release a held key after this long without 'hold'
BINDINGS_POLL = 3.0    # seconds between checks for changed game bindings


LOG_PATH = ROOT / "logs" / "server.log"
LOG_MAX_BYTES = 2_000_000
_log_lock = threading.Lock()


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    # Mirror to a file so the session can be inspected after the console is closed.
    with _log_lock:
        try:
            LOG_PATH.parent.mkdir(exist_ok=True)
            if LOG_PATH.exists() and LOG_PATH.stat().st_size > LOG_MAX_BYTES:
                LOG_PATH.replace(LOG_PATH.with_suffix(".old.log"))
            with LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d')} {line}\n")
        except OSError:
            pass


def foreground_exe():
    """Executable name of the window that will receive SendInput keys."""
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = u32.GetForegroundWindow()
    if not hwnd:
        return "(none)"
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = k32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return f"pid {pid.value}"
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(len(buf))
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name
        return f"pid {pid.value}"
    finally:
        k32.CloseHandle(h)


GAME_EXES = ("eurotrucks2.exe", "amtrucks.exe")

# Game states worth logging when they change, to see whether a key had an effect.
WATCHED_STATES = (
    "blinkerL", "blinkerR", "hazard", "beacon", "parkingLights", "lowBeam", "highBeam",
    "wipers", "parkBrake", "engineOn", "trailer", "motorBrake", "diffLock", "liftAxle",
)


def watch_states(source, feelog):
    """Logs state changes, records gameplay events and counts kilometres driven."""
    last = {}
    had_data = None
    last_odo = None
    while True:
        try:
            d = source.snapshot()
        except Exception:
            d = None
        if d:
            try:
                ev = source.events()
                if ev:
                    feelog.ingest(*ev)
            except Exception as e:
                log(f"Event read error: {e}")
            odo = d.get("odometer")
            if odo is not None and last_odo is not None and not d.get("paused"):
                feelog.add_km(odo - last_odo)
            last_odo = odo
        else:
            last_odo = None
        if (d is not None) != had_data:
            had_data = d is not None
            log("Game telemetry: " + ("available" if had_data else "not available"))
        if d:
            changes = []
            for k in WATCHED_STATES:
                v = d.get(k)
                if k in last and v != last[k]:
                    changes.append(f"{k}={'?' if v is None else ('on' if v else 'off')}")
                last[k] = v
            if changes:
                log("Game state: " + ", ".join(changes))
        else:
            last.clear()
        time.sleep(0.2)


def load_config():
    if not CONFIG_PATH.exists() and CONFIG_EXAMPLE.exists():
        # First run: start from the template (config.json is not in the repository).
        CONFIG_PATH.write_text(CONFIG_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        log("Created config.json from config.example.json")
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read {CONFIG_PATH}: {e}")
    if not cfg.get("token"):
        cfg["token"] = secrets.token_urlsafe(16)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")
        log("Generated a new access token in config.json")
    return cfg


class Keymap:
    """Button -> key chord, from the game's controls.sii plus config overrides.

    Reloads automatically when controls.sii changes (the game rewrites it when
    the player edits bindings).
    """

    def __init__(self, cfg):
        self.use_game = bool(cfg.get("use_game_bindings", True))
        self.controls_file = cfg.get("controls_file") or None
        self.overrides = dict(cfg.get("key_overrides") or {})
        self.lock = threading.Lock()
        self.labels = {}      # cmd -> "Key" / "Mod+Key" / None (unbound)
        self.chords = {}      # cmd -> tuple of (scan, ext) / None
        self.version = 0
        self.watched = None   # (path, mtime) of the controls file in use
        self.reload()
        threading.Thread(target=self._watch, daemon=True).start()

    def chord(self, cmd):
        with self.lock:
            return self.chords.get(cmd)

    def snapshot(self):
        with self.lock:
            return self.version, {c: self.labels.get(c) for c in COMMANDS}

    def _source(self):
        path = Path(self.controls_file) if self.controls_file else bindings.find_controls_file()
        return path

    def reload(self):
        labels = {cmd: None for cmd in bindings.ACTIONS}
        path = None
        if self.use_game:
            try:
                path, game = bindings.game_bindings(self._source())
                labels.update(game)
            except (OSError, ValueError) as e:
                log(f"Could not read game key bindings: {e}")
        for cmd, name in self.overrides.items():
            if cmd in labels:
                labels[cmd] = str(name) if name else None
            else:
                log(f"config.json key_overrides: unknown button '{cmd}' ignored")
        chords = {}
        for cmd, name in labels.items():
            try:
                chords[cmd] = parse_chord(name) if name else None
            except ValueError:
                log(f"Key '{name}' for '{cmd}' is not supported; button disabled")
                labels[cmd], chords[cmd] = None, None
        with self.lock:
            changed = labels != self.labels
            self.labels, self.chords = labels, chords
            if changed:
                self.version += 1
            try:
                self.watched = (path, path.stat().st_mtime) if path else None
            except OSError:
                self.watched = None
        if changed:
            src = f"from {path}" if path else "from config.json only"
            log(f"Key bindings {src}:")
            for cmd in COMMANDS + ("wipers_back",):
                log(f"   {cmd:14} {labels.get(cmd) or '-- not bound in game --'}")

    def _watch(self):
        while True:
            time.sleep(BINDINGS_POLL)
            if not self.use_game:
                continue
            try:
                path = self._source()
                current = (path, path.stat().st_mtime) if path else None
            except OSError:
                current = None
            if current != self.watched:
                log("Game key bindings changed; reloading")
                self.reload()


class Wipers:
    """Wiper button: each tap raises the wiper level; at the top level the next
    tap steps back down to off. The SDK only reports on/off, so the level is
    counted here and re-synced whenever the game reports the wipers off."""

    def __init__(self, app, levels):
        self.app = app
        self.levels = max(1, int(levels))
        self.level = 0
        self.busy = threading.Lock()

    def _on(self):
        d = self.app.source.snapshot()
        return d.get("wipers") if d else None

    def step(self):
        if not self.busy.acquire(blocking=False):
            return  # previous tap still running
        try:
            on = self._on()
            if on is False:
                self.level = 0
            elif on and self.level == 0:
                self.level = 1  # switched on outside the button box; assume lowest level
            fwd, back = self.app.keymap.chord("wipers"), self.app.keymap.chord("wipers_back")
            if self.level < self.levels:
                self.app.keyman.tap(fwd)
                self.level += 1
                log(f"wipers -> level {self.level}/{self.levels}")
                return
            if back is None:
                log("wipers: the game has no 'wipers back' key bound, cannot turn them off")
                return
            for _ in range(self.levels):
                self.app.keyman.tap(back)
                time.sleep(0.25)
                if self._on() is False:
                    break
            self.level = 0
            log("wipers -> off")
        finally:
            self.busy.release()


def lan_addresses():
    addrs = set()
    try:
        addrs.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:  # UDP connect sends no packets; it only selects the outgoing interface
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.255.255", 9))
            addrs.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in addrs if not a.startswith("127."))


class App:
    def __init__(self, cfg, keymap, source, keyman, feelog, dry_run=False):
        self.token = cfg["token"]
        self.feelog = feelog
        self.dry_run = dry_run
        self.keymap = keymap
        self.source = source
        self.keyman = keyman
        self.wipers = Wipers(self, cfg.get("wiper_levels", 4))
        self.clients = {}  # client id -> number of open SSE streams
        self.clients_lock = threading.Lock()

    def token_ok(self, value):
        return isinstance(value, str) and hmac.compare_digest(value, self.token)

    def frame(self):
        try:
            data = self.source.snapshot()
        except Exception as e:  # never let a bad read kill the stream
            log(f"Telemetry read error: {e}")
            data = None
        if data is None:
            return {"src": "none"}
        return {"src": self.source.name, "d": data}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ETS2ButtonBox"
    app: App = None

    def log_message(self, fmt, *args):  # silence default access log
        pass

    # -- helpers
    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _forbidden(self):
        self._send(403, "Sai hoặc thiếu mã truy cập (token).".encode("utf-8"))

    # -- routes
    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        token = q.get("t", [None])[0]
        if url.path in ("/", "/index.html"):
            if not self.app.token_ok(token):
                return self._forbidden()
            try:
                page = PAGE_PATH.read_text(encoding="utf-8")
            except OSError:
                return self._send(500, b"index.html missing")
            page = page.replace("/*__KEYS__*/null",
                                json.dumps(self.app.keymap.snapshot()[1], ensure_ascii=False))
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        if url.path == "/events":
            if not self.app.token_ok(token):
                return self._forbidden()
            client = q.get("c", [""])[0]
            if not CLIENT_RE.match(client):
                return self._send(400, b"bad client id")
            return self._events(client)
        if url.path == "/stats":
            if not self.app.token_ok(token):
                return self._forbidden()
            period = q.get("p", ["session"])[0]
            if period not in PERIODS:
                return self._send(400, b"bad period")
            body = json.dumps(self.app.feelog.summary(period), ensure_ascii=False).encode("utf-8")
            return self._send(200, body, "application/json; charset=utf-8")
        self._send(404, b"not found")

    def do_POST(self):
        if urlparse(self.path).path != "/cmd":
            return self._send(404, b"not found")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= 1024:
            log(f"Rejected command from {self.client_address[0]}: bad length {length}")
            return self._send(400, b"bad length")
        try:
            msg = json.loads(self.rfile.read(length))
        except ValueError:
            log(f"Rejected command from {self.client_address[0]}: bad JSON")
            return self._send(400, b"bad json")
        if not isinstance(msg, dict) or not self.app.token_ok(msg.get("t")):
            log(f"Rejected command from {self.client_address[0]}: wrong or missing token")
            return self._forbidden()
        cmd, action, client, seq = msg.get("id"), msg.get("a"), msg.get("c"), msg.get("s")
        if (cmd not in COMMANDS or action not in ACTIONS
                or not isinstance(client, str) or not CLIENT_RE.match(client)
                or not isinstance(seq, int) or isinstance(seq, bool)):
            log(f"Rejected command: id={str(cmd)[:32]!r} a={str(action)[:8]!r}")
            return self._send(400, b"bad command")
        chord = self.app.keymap.chord(cmd)
        if chord is None:
            if action == "down":
                log(f"Ignored '{cmd}': no key bound in the game")
            return self._send(409, "Chưa gán phím trong game".encode("utf-8"))
        if action == "down" and not self.app.dry_run:
            fg = foreground_exe()
            if fg.lower() not in GAME_EXES:
                log(f"WARNING: '{cmd}' pressed while the foreground window is {fg}; "
                    "the game only receives keys when its window is focused")
        if cmd == "wipers":
            # Tap-only macro: act on touch down, ignore hold/up.
            if action == "down":
                threading.Thread(target=self.app.wipers.step, daemon=True).start()
            return self._send(204)
        self.app.keyman.command(client, cmd, action, seq, chord)
        self._send(204)

    def _events(self, client):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        app = self.app
        with app.clients_lock:
            app.clients[client] = app.clients.get(client, 0) + 1
        log(f"iPad connected ({self.client_address[0]}, {client[:6]})")
        sent_keys = -1
        last_ev = app.feelog.last_id()  # only events that happen while connected
        try:
            self.wfile.write(b"retry: 1000\n\n")
            while True:
                frame = app.frame()
                version, labels = app.keymap.snapshot()
                if version != sent_keys:  # key labels: on connect and when bindings change
                    frame["keys"] = labels
                    sent_keys = version
                frame["fees"] = app.feelog.session_fees()
                new = app.feelog.since(last_ev)
                if new:
                    last_ev = new[-1][0]
                    frame["ev"] = [e for _, e in new]
                payload = json.dumps(frame, ensure_ascii=False, separators=(",", ":"))
                self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                self.wfile.flush()
                time.sleep(SSE_INTERVAL)
        except (OSError, ValueError):
            pass
        finally:
            with app.clients_lock:
                app.clients[client] -= 1
                last = app.clients[client] == 0
                if last:
                    del app.clients[client]
            if last:
                app.keyman.release_client(client, "connection closed")
            log(f"iPad disconnected ({client[:6]})")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # A client vanishing mid-request (closed tab, Wi-Fi drop) is normal; keep the console clean.
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def main():
    ap = argparse.ArgumentParser(description="ETS2 Button Box server")
    ap.add_argument("--mock", action="store_true", help="use simulated telemetry")
    ap.add_argument("--dry-run", action="store_true", help="log keys instead of sending them")
    ap.add_argument("--port", type=int, help="override port from config.json")
    args = ap.parse_args()

    cfg = load_config()
    keymap = Keymap(cfg)
    port = args.port or int(cfg.get("port", 8765))
    keyman = KeyManager(KeySender(dry_run=args.dry_run, log=log),
                        hold_timeout=HOLD_TIMEOUT, log=log)
    atexit.register(keyman.release_all)
    source = MockSource() if args.mock else TelemetrySource(log=log)
    feelog = FeeLog(None if args.mock else DATA_DIR, log=log)  # mock events stay in memory
    Handler.app = App(cfg, keymap, source, keyman, feelog, dry_run=args.dry_run)
    threading.Thread(target=watch_states, args=(source, feelog), daemon=True).start()

    try:
        httpd = Server(("0.0.0.0", port), Handler)
    except OSError as e:
        keyman.release_all()
        sys.exit(f"Cannot listen on port {port} ({e.strerror}). "
                 "Is the server already running in another window?")
    httpd.daemon_threads = True
    log(f"ETS2 Button Box running on port {port}"
        f"{' [MOCK telemetry]' if args.mock else ''}{' [DRY RUN]' if args.dry_run else ''}")
    log("Open on the iPad:")
    for ip in lan_addresses() or ["<PC-IP>"]:
        log(f"   http://{ip}:{port}/?t={cfg['token']}")
    log("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        keyman.release_all()
        feelog.flush()
        httpd.server_close()
        log("Stopped; all keys released.")


if __name__ == "__main__":
    main()

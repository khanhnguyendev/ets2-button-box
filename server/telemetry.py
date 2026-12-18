"""Reads telemetry from the plugin's shared memory (see plugin/shared_layout.h).

The block is opened read-only with OpenFileMappingW. We never create it
(mmap(tagname=...) would), so a missing plugin simply means "no data".
"""
import ctypes
import struct
import threading
import time
from ctypes import wintypes

SHM_NAME = "Local\\ETS2ButtonBox"
MAGIC = 0x58424245
LAYOUT_VERSION = 3
STALE_MS = 2000          # heartbeat older than this -> game not running / hung

# Must match ebb_shared_t in plugin/shared_layout.h (packed, little endian).
FIELDS = [
    ("magic", "I"), ("layout_version", "I"), ("size", "I"), ("seq", "I"),
    ("heartbeat_ms", "Q"), ("game_version", "I"),
    ("paused", "B"), ("game_id", "B"), ("shifter", "B"), ("job_active", "B"),
    ("valid", "Q"), ("bools", "I"), ("bools_valid", "I"),
    ("speed", "f"), ("rpm", "f"), ("gear", "i"), ("cruise", "f"), ("retarder", "I"),
    ("speed_limit", "f"), ("fuel", "f"), ("adblue", "f"), ("oil_temp", "f"), ("water_temp", "f"),
    ("wear_engine", "f"), ("wear_transmission", "f"), ("wear_cabin", "f"),
    ("wear_chassis", "f"), ("wear_wheels", "f"),
    ("nav_distance", "f"), ("nav_time", "f"), ("game_time", "I"), ("rest_stop", "i"),
    ("cargo_damage", "f"), ("fuel_capacity", "f"), ("adblue_capacity", "f"), ("rpm_limit", "f"),
    ("retarder_steps", "I"), ("cargo_mass", "f"), ("delivery_time", "I"),
    ("cargo", "64s"), ("source_city", "64s"), ("destination_city", "64s"),
    # v3
    ("brake_temp", "f"), ("air_pressure", "f"), ("air_warn_level", "f"), ("fuel_range", "f"),
    ("steering", "f"), ("odometer", "f"), ("accel_x", "f"), ("accel_y", "f"), ("accel_z", "f"),
    ("truck_heading", "f"), ("trailer_heading", "f"), ("planned_km", "I"), ("income", "Q"),
    ("plugin_session", "I"), ("event_serial", "I"),
]
HEAD = struct.Struct("<" + "".join(f for _, f in FIELDS))
NAMES = [n for n, _ in FIELDS]
assert HEAD.size == 408
EVENT_SLOTS = 16
EVENT = struct.Struct("<IB3xIiqff48s48s")   # ebb_event_t
assert EVENT.size == 128
SIZE = HEAD.size + EVENT_SLOTS * EVENT.size
assert SIZE == 2456
EVENT_KINDS = {1: "fine", 2: "toll", 3: "ferry", 4: "train", 5: "delivered", 6: "cancelled"}

# ebb_valid_bit (same order as the enum)
(V_SPEED, V_RPM, V_GEAR, V_SHIFTER, V_CRUISE, V_RETARDER, V_SPEED_LIMIT, V_FUEL, V_ADBLUE,
 V_OIL_TEMP, V_WATER_TEMP, V_WEAR_ENGINE, V_WEAR_TRANSMISSION, V_WEAR_CABIN, V_WEAR_CHASSIS,
 V_WEAR_WHEELS, V_NAV_DISTANCE, V_NAV_TIME, V_GAME_TIME, V_REST_STOP, V_CARGO_DAMAGE,
 V_FUEL_CAPACITY, V_ADBLUE_CAPACITY, V_RPM_LIMIT, V_RETARDER_STEPS, V_JOB, V_CARGO_MASS,
 V_DELIVERY_TIME, V_CARGO, V_SOURCE_CITY, V_DESTINATION_CITY,
 V_BRAKE_TEMP, V_AIR_PRESSURE, V_AIR_WARN_LEVEL, V_FUEL_RANGE, V_STEERING, V_ODOMETER, V_ACCEL,
 V_TRUCK_HEADING, V_TRAILER_HEADING, V_PLANNED_KM, V_INCOME) = range(42)

# ebb_bool_bit -> JSON name
BOOLS = ["blinkerL", "blinkerR", "blinkL", "blinkR", "hazard", "beacon", "parkingLights",
         "lowBeam", "highBeam", "wipers", "parkBrake", "engineOn", "airWarn",
         "oilPressureWarn", "waterTempWarn", "batteryWarn", "trailer",
         "motorBrake", "diffLock", "liftAxle", "trailerLiftAxle", "fuelWarn", "airEmergency"]
SHIFTERS = {1: "arcade", 2: "automatic", 3: "manual", 4: "hshifter"}
MS_TO_KMH = 3.6
PSI_TO_BAR = 0.0689476
GAMES = {1: "ets2", 2: "ats"}


def _text(raw):
    return raw.split(b"\0", 1)[0].decode("utf-8", errors="ignore")


FILE_MAP_READ = 0x0004
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_k32.OpenFileMappingW.restype = wintypes.HANDLE
_k32.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
_k32.MapViewOfFile.restype = ctypes.c_void_p
_k32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_k32.GetTickCount64.restype = ctypes.c_uint64


class TelemetrySource:
    name = "game"

    def __init__(self, log=print):
        self.log = log
        self.lock = threading.Lock()
        self.handle = None
        self.view = None
        self.cache = (0.0, None)
        self.last_problem = None
        self.last_events = None   # (plugin_session, [event dicts]) from the latest read

    # -- mapping management
    def _open(self):
        h = _k32.OpenFileMappingW(FILE_MAP_READ, False, SHM_NAME)
        if not h:
            return False
        v = _k32.MapViewOfFile(h, FILE_MAP_READ, 0, 0, 0)
        if not v:
            _k32.CloseHandle(h)
            return False
        self.handle, self.view = h, v
        return True

    def _close(self):
        if self.view:
            _k32.UnmapViewOfFile(self.view)
        if self.handle:
            _k32.CloseHandle(self.handle)
        self.handle = self.view = None

    def _problem(self, msg):
        if msg != self.last_problem:
            self.last_problem = msg
            if msg:
                self.log(f"Telemetry: {msg}")

    # -- reading
    def _read_raw(self):
        for _ in range(5):
            raw = ctypes.string_at(self.view, SIZE)
            seq1 = struct.unpack_from("<I", raw, 12)[0]
            if seq1 & 1:
                time.sleep(0.0005)
                continue
            seq2 = struct.unpack_from("<I", ctypes.string_at(self.view + 12, 4))[0]
            if seq1 == seq2:
                return raw
        return None

    def _snapshot(self):
        if not self.view and not self._open():
            self._problem("plugin not running (no shared memory)")
            return None
        raw = self._read_raw()
        if raw is None:
            return None
        f = dict(zip(NAMES, HEAD.unpack_from(raw)))
        magic, version, size, heartbeat = f["magic"], f["layout_version"], f["size"], f["heartbeat_ms"]
        if magic != MAGIC or version != LAYOUT_VERSION or size != SIZE:
            self._problem(f"unexpected layout (magic={magic:#x} version={version} size={size}); "
                          "rebuild/redeploy the plugin")
            self._close()
            return None
        if heartbeat == 0 or _k32.GetTickCount64() - heartbeat > STALE_MS:
            self._problem("game not running (stale heartbeat)")
            # Release our handle so a restarted game gets a fresh block.
            self._close()
            return None
        self._problem(None)
        self.last_events = (f["plugin_session"], self._events(raw, f["event_serial"]))
        return self._convert(f)

    @staticmethod
    def _events(raw, newest):
        out = []
        for i in range(EVENT_SLOTS):
            serial, kind, gt, xp, amount, va, vb, ta, tb = EVENT.unpack_from(raw, HEAD.size + i * EVENT.size)
            if serial == 0 or serial > newest or kind not in EVENT_KINDS:
                continue
            e = {"serial": serial, "kind": EVENT_KINDS[kind], "amount": amount}
            if gt:
                e["gt"] = gt
            if kind == 1:
                e["offence"] = _text(ta)
            elif kind in (3, 4):
                e["src"], e["dst"] = _text(ta), _text(tb)
            else:
                e["src"], e["dst"] = _text(ta), _text(tb)
                if kind == 5:
                    e["xp"] = xp
                    e["km"] = round(va, 1)
                    e["cargoDamage"] = round(vb, 4)
            out.append(e)
        out.sort(key=lambda e: e["serial"])
        return out

    def events(self):
        """(plugin_session, events in the ring) from the latest read, or None."""
        with self.lock:
            return self.last_events

    @staticmethod
    def _convert(f):
        valid = f["valid"]
        has = lambda bit: bool(valid >> bit & 1)  # noqa: E731
        d = {"paused": bool(f["paused"])}
        if f["game_id"] in GAMES:
            d["game"] = GAMES[f["game_id"]]

        def put(key, bit, value):
            if has(bit):
                d[key] = value

        put("speed", V_SPEED, round(f["speed"] * MS_TO_KMH, 1))
        put("rpm", V_RPM, round(f["rpm"]))
        put("gear", V_GEAR, f["gear"])
        if has(V_SHIFTER) and f["shifter"] in SHIFTERS:
            d["shifter"] = SHIFTERS[f["shifter"]]
        put("cruise", V_CRUISE, round(f["cruise"] * MS_TO_KMH))
        put("retarder", V_RETARDER, f["retarder"])
        put("retarderSteps", V_RETARDER_STEPS, f["retarder_steps"])
        put("speedLimit", V_SPEED_LIMIT, round(f["speed_limit"] * MS_TO_KMH))
        put("rpmLimit", V_RPM_LIMIT, round(f["rpm_limit"]))
        put("fuel", V_FUEL, round(f["fuel"], 1))
        put("fuelCap", V_FUEL_CAPACITY, round(f["fuel_capacity"], 1))
        put("adblue", V_ADBLUE, round(f["adblue"], 1))
        put("adblueCap", V_ADBLUE_CAPACITY, round(f["adblue_capacity"], 1))
        put("oilTemp", V_OIL_TEMP, round(f["oil_temp"], 1))
        put("waterTemp", V_WATER_TEMP, round(f["water_temp"], 1))
        put("navDist", V_NAV_DISTANCE, round(f["nav_distance"]))
        put("navTime", V_NAV_TIME, round(f["nav_time"]))
        put("gameTime", V_GAME_TIME, f["game_time"])
        put("restStop", V_REST_STOP, f["rest_stop"])
        put("cargoDamage", V_CARGO_DAMAGE, round(f["cargo_damage"], 4))
        put("brakeTemp", V_BRAKE_TEMP, round(f["brake_temp"], 1))
        put("airPressure", V_AIR_PRESSURE, round(f["air_pressure"] * PSI_TO_BAR, 2))
        put("airWarnLevel", V_AIR_WARN_LEVEL, round(f["air_warn_level"] * PSI_TO_BAR, 2))
        put("fuelRange", V_FUEL_RANGE, round(f["fuel_range"]))
        put("steer", V_STEERING, round(f["steering"], 3))
        put("odometer", V_ODOMETER, round(f["odometer"], 2))
        if has(V_ACCEL):
            # Vehicle space: x right, y up, z backward (m/s^2).
            d["accel"] = [round(f["accel_x"], 2), round(f["accel_y"], 2), round(f["accel_z"], 2)]
        if has(V_TRUCK_HEADING) and has(V_TRAILER_HEADING) and (f["bools_valid"] >> 16 & 1) and (f["bools"] >> 16 & 1):
            # Hitch angle in degrees, positive = trailer tail swung to the driver's left.
            # Headings grow counterclockwise; a trailer nose turned left (CCW) puts its tail right.
            diff = (f["trailer_heading"] - f["truck_heading"] + 0.5) % 1.0 - 0.5
            d["hitch"] = round(-diff * 360, 1)

        # "Truck damage": the SDK has no single value; show the worst component.
        wears = [f[k] for k, bit in (("wear_engine", V_WEAR_ENGINE), ("wear_transmission", V_WEAR_TRANSMISSION),
                                     ("wear_cabin", V_WEAR_CABIN), ("wear_chassis", V_WEAR_CHASSIS),
                                     ("wear_wheels", V_WEAR_WHEELS)) if has(bit)]
        if wears:
            d["truckDamage"] = round(max(wears), 4)

        bv, bb = f["bools_valid"], f["bools"]
        for i, name in enumerate(BOOLS):
            if bv >> i & 1:
                d[name] = bool(bb >> i & 1)
        # "Engine" lamp: the SDK has no check-engine light; use its real warnings.
        warns = [d[k] for k in ("oilPressureWarn", "waterTempWarn", "batteryWarn") if k in d]
        if warns:
            d["engineWarn"] = any(warns)

        # Job: absent = unknown, None = no job, dict = active job.
        if has(V_JOB):
            if f["job_active"]:
                job = {}
                if has(V_SOURCE_CITY):
                    job["src"] = _text(f["source_city"])
                if has(V_DESTINATION_CITY):
                    job["dst"] = _text(f["destination_city"])
                if has(V_CARGO):
                    job["cargo"] = _text(f["cargo"])
                if has(V_CARGO_MASS):
                    job["mass"] = round(f["cargo_mass"])
                if has(V_DELIVERY_TIME):
                    job["deadline"] = f["delivery_time"]
                if has(V_PLANNED_KM):
                    job["plannedKm"] = f["planned_km"]
                if has(V_INCOME):
                    job["income"] = f["income"]
                d["job"] = job
            else:
                d["job"] = None
        return d

    def snapshot(self):
        """Return a dict holding only fields with real values, or None."""
        with self.lock:
            now = time.monotonic()
            if now - self.cache[0] < 0.04:  # several SSE clients share one read
                return self.cache[1]
            try:
                d = self._snapshot()
            except OSError as e:
                self._problem(f"read error: {e}")
                self._close()
                d = None
            self.cache = (now, d)
            return d

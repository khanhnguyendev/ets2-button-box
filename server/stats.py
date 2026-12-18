"""Fee statistics: gameplay events (fines, tolls, ferries, trains, deliveries,
cancelled jobs) and distance driven, kept on the PC.

Files (in buttonbox/data/, real mode only; mock mode keeps everything in memory):
    events.jsonl    one JSON object per event, append only
    odometer.json   {"days": {"YYYY-MM-DD": km}}, km driven per real day
    state.json      {"session": plugin session id, "serial": last event serial seen}
"""
import json
import threading
import time
from collections import Counter, deque
from pathlib import Path

FEE_KINDS = ("fine", "toll", "ferry", "train", "cancelled")
PERIODS = ("session", "today", "7d", "all")
MAX_ODO_STEP_KM = 2.0   # larger jumps (profile load, teleport) are not driving


def _day(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts))


class FeeLog:
    def __init__(self, data_dir=None, log=print):
        self.dir = Path(data_dir) if data_dir else None
        self.log = log
        self.lock = threading.Lock()
        self.events = []            # all recorded events, oldest first
        self.days = {}              # "YYYY-MM-DD" -> km
        self.session_km = 0.0
        self.started = int(time.time())  # whole seconds, like event "ts"
        self.seen = {"session": None, "serial": 0}
        self.recent = deque(maxlen=50)   # (id, event) for live notifications
        self.next_id = 1
        self._odo_dirty = 0.0
        if self.dir:
            self._load()

    # -- persistence
    def _path(self, name):
        return self.dir / name

    def _load(self):
        try:
            with self._path("events.jsonl").open(encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            self.events.append(json.loads(line))
                        except ValueError:
                            pass
        except OSError:
            pass
        for name in ("odometer.json", "state.json"):
            try:
                data = json.loads(self._path(name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if name == "odometer.json":
                self.days = {k: float(v) for k, v in (data.get("days") or {}).items()}
            else:
                self.seen.update(data)
        if self.events:
            self.log(f"Fee log: {len(self.events)} events loaded from {self.dir}")

    def _write_json(self, name, obj):
        if not self.dir:
            return
        try:
            self.dir.mkdir(exist_ok=True)
            tmp = self._path(name + ".tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._path(name))
        except OSError as e:
            self.log(f"Fee log: cannot write {name}: {e}")

    def _append(self, ev):
        if not self.dir:
            return
        try:
            self.dir.mkdir(exist_ok=True)
            with self._path("events.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except OSError as e:
            self.log(f"Fee log: cannot write events.jsonl: {e}")

    # -- input
    def ingest(self, session, ring):
        """New events from the plugin's ring buffer (list sorted by serial)."""
        with self.lock:
            if session != self.seen.get("session"):
                # New game run: every event in the ring is new.
                self.seen = {"session": session, "serial": 0}
            fresh = [e for e in ring if e["serial"] > self.seen["serial"]]
            if not fresh:
                return []
            out = []
            for e in fresh:
                ev = {k: v for k, v in e.items() if k != "serial"}
                ev["ts"] = round(time.time())
                self._record(ev)
                out.append(ev)
                self.seen["serial"] = e["serial"]
            self._write_json("state.json", self.seen)
            return out

    def record(self, ev):
        """Record one event (used by the mock source)."""
        with self.lock:
            ev = dict(ev, ts=round(time.time()))
            self._record(ev)
            return ev

    def _record(self, ev):
        self.events.append(ev)
        self._append(ev)
        self.recent.append((self.next_id, ev))
        self.next_id += 1
        self.log(f"Game event: {ev['kind']} {ev.get('amount', 0)}"
                 f"{' ' + ev['offence'] if ev.get('offence') else ''}")

    def add_km(self, km):
        if not 0 < km <= MAX_ODO_STEP_KM:
            return
        with self.lock:
            day = _day(time.time())
            self.days[day] = self.days.get(day, 0.0) + km
            self.session_km += km
            self._odo_dirty += km
            if self._odo_dirty >= 0.5:
                self._odo_dirty = 0.0
                self._write_json("odometer.json", {"days": {k: round(v, 2) for k, v in self.days.items()}})

    def flush(self):
        with self.lock:
            if self._odo_dirty:
                self._odo_dirty = 0.0
                self._write_json("odometer.json", {"days": {k: round(v, 2) for k, v in self.days.items()}})

    # -- output
    def since(self, last_id):
        with self.lock:
            return [(i, e) for i, e in self.recent if i > last_id]

    def last_id(self):
        with self.lock:
            return self.next_id - 1

    def session_fees(self):
        with self.lock:
            return sum(e.get("amount", 0) for e in self.events
                       if e["ts"] >= self.started and e["kind"] in FEE_KINDS)

    def summary(self, period):
        now = time.time()
        today = _day(now)
        with self.lock:
            if period == "session":
                start = self.started
                km = self.session_km
            elif period == "today":
                start = time.mktime(time.strptime(today, "%Y-%m-%d"))
                km = self.days.get(today, 0.0)
            elif period == "7d":
                start = time.mktime(time.strptime(today, "%Y-%m-%d")) - 6 * 86400
                first = _day(start)
                km = sum(v for k, v in self.days.items() if k >= first)
            else:
                start = 0
                km = sum(self.days.values())
            evs = [e for e in self.events if e["ts"] >= start]
            first_day = min([e["ts"] for e in self.events] +
                            [time.mktime(time.strptime(k, "%Y-%m-%d")) for k in self.days] or [now])

        cats = {k: {"n": 0, "amount": 0} for k in FEE_KINDS}
        income = {"n": 0, "amount": 0, "xp": 0}
        offences = Counter()
        offence_amount = Counter()
        for e in evs:
            k, amt = e["kind"], e.get("amount", 0)
            if k in cats:
                cats[k]["n"] += 1
                cats[k]["amount"] += amt
                if k == "fine":
                    off = e.get("offence") or "generic"
                    offences[off] += 1
                    offence_amount[off] += amt
            elif k == "delivered":
                income["n"] += 1
                income["amount"] += amt
                income["xp"] += e.get("xp", 0)
        fines = [{"offence": o, "n": n, "amount": offence_amount[o]} for o, n in offences.most_common()]
        return {
            "period": period,
            "cats": cats,
            "income": income,
            "km": round(km, 1),
            "fines": fines,
            "history": list(reversed(evs[-40:])),
            "since": round(first_day),
        }

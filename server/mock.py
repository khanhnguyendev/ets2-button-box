"""Simulated telemetry for testing the UI without the game (--mock).

The UI always shows a MOCK badge when this source is active, and mock events
are never written to the fee statistics on disk.

Timeline (repeats every 60 s): 45 s of driving (with short over-speed peaks
and hot brakes), then 15 s of reversing with the trailer swinging.
A gameplay event (fine, toll, ferry, delivery...) is generated every 20 s.
"""
import math
import time

MOCK_EVENTS = [
    {"kind": "fine", "amount": 250, "offence": "speeding"},
    {"kind": "toll", "amount": 25},
    {"kind": "delivered", "amount": 4820, "xp": 465, "km": 351.0, "cargoDamage": 0.0,
     "src": "Berlin", "dst": "Praha"},
    {"kind": "ferry", "amount": 160, "src": "Rostock", "dst": "Trelleborg"},
    {"kind": "fine", "amount": 150, "offence": "red_signal"},
    {"kind": "train", "amount": 210, "src": "Calais", "dst": "Folkestone"},
    {"kind": "cancelled", "amount": 900, "src": "Dresden", "dst": "Wien"},
]


class MockSource:
    name = "mock"

    def __init__(self):
        self.t0 = time.monotonic()

    def events(self):
        t = time.monotonic() - self.t0
        n = int(t // 20)
        ring = []
        for serial in range(max(1, n - 15), n + 1):
            if serial < 1:
                continue
            e = dict(MOCK_EVENTS[(serial - 1) % len(MOCK_EVENTS)], serial=serial)
            e["gt"] = self._game_minutes(serial * 20)
            ring.append(e)
        return 4242, ring

    @staticmethod
    def _game_minutes(t):
        return 1 * 1440 + 14 * 60 + 20 + int(t / 2)  # Tuesday 14:20, 1 game minute per 2 s

    def snapshot(self):
        t = time.monotonic() - self.t0
        phase = t % 60
        reversing = phase >= 45
        if reversing:
            speed = -4.0
            gear = -1
            rpm = 900
            hitch = 55 * math.sin((phase - 45) / 15 * 2 * math.pi)
            steer = -0.6 * math.cos((phase - 45) / 15 * 2 * math.pi)
        else:
            speed = 66 + 22 * math.sin(t / 6)
            gear = max(6, min(12, 4 + int(speed // 10)))
            rpm = 1000 + 900 * (0.5 + 0.5 * math.sin(t / 2.3))
            hitch = 4 * math.sin(t / 5)
            steer = 0.08 * math.sin(t / 3)
        cycle = int(t // 8) % 4  # change light states every 8 s
        blink_on = (t % 0.8) < 0.4
        left = cycle == 0 and not reversing
        right = cycle == 2 and not reversing
        hazard = cycle == 3 or reversing
        fuel = 640.0 - (t % 600) * 0.05
        return {
            "game": "ets2",
            "paused": False,
            "speed": round(speed, 1),
            "rpm": round(rpm),
            "rpmLimit": 2500,
            "gear": gear,
            "shifter": "manual",
            "cruise": 80 if cycle in (1, 2) and not reversing else 0,
            "retarder": int(t // 5) % 4,
            "retarderSteps": 3,
            "speedLimit": 80,
            "blinkerL": left or hazard,
            "blinkerR": right or hazard,
            "blinkL": (left or hazard) and blink_on,
            "blinkR": (right or hazard) and blink_on,
            "hazard": hazard,
            "beacon": cycle == 1,
            "parkingLights": True,
            "lowBeam": True,
            "highBeam": cycle == 2,
            "wipers": cycle == 3,
            "parkBrake": False,
            "engineOn": True,
            "airWarn": False,
            "airEmergency": False,
            "engineWarn": False,
            "motorBrake": cycle == 1,
            "diffLock": False,
            "liftAxle": reversing,
            "fuelWarn": False,
            "fuel": round(fuel, 1),
            "fuelCap": 1000.0,
            "fuelRange": round(fuel / 0.76),
            "adblue": 52.0,
            "adblueCap": 80.0,
            "truckDamage": 0.03,
            "cargoDamage": 0.0,
            "oilTemp": 82.0,
            "waterTemp": 78.0,
            "brakeTemp": round(120 + 220 * max(0.0, math.sin(t / 9)), 1),
            "airPressure": round(8.4 - 0.6 * max(0.0, math.sin(t / 4)), 2),
            "airWarnLevel": 6.4,
            "accel": [round(-1.2 * math.cos(t / 6), 2), 0.0, round(1.0 * math.sin(t / 3), 2)],
            "steer": round(steer, 3),
            "hitch": round(hitch, 1),
            "odometer": round(124000 + t * 0.02, 2),
            "gameTime": self._game_minutes(t),
            "restStop": 340 - int(t / 2) % 340,
            "trailer": True,
            "navDist": 214000.0,
            "navTime": 11400.0,
            "job": {
                "src": "Berlin",
                "dst": "Praha",
                "cargo": "Thiết bị điện tử",
                "mass": 18000,
                "deadline": 1 * 1440 + 18 * 60 + 30,
                "plannedKm": 520,
                "income": 4820,
            },
        }

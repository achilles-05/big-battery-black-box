"""The diagnoser. It sees only decoded CAN readings, never the simulation.

Each possible cause gets a score. 1.0 means "enough evidence to raise a ticket".

  pump       cells are hotter than a healthy cooling loop would leave them
  weak_cell  one cell dips further than its neighbours for every amp drawn
  inverter   power is asked for, none arrives, and the cells look healthy
  comms      a sender has gone quiet

The four limits below were set on practice runs, then frozen before the blind test.
"""
from dataclasses import dataclass, field

import numpy as np

from battery.can_link import from_frame
from battery import model as healthy  # design values only, no fault information

LIMITS = {
    "pump_degrees": 1.2,          # hotter than expected
    "weak_cell_share": 0.20,      # extra resistance, as a share of a normal cell
    "inverter_seconds": 60.0,     # no power although it was asked for
    "comms_seconds": 30.0,        # silence from one sender
}
HOLD = 20.0                       # seconds a score must stay above 1.0
MEMORY = 1200.0                   # seconds the weak-cell check looks back

# The plain alarms we compare against: fixed limits, no reasoning.
PLAIN_TEMP = 35.0
PLAIN_VOLTS = (2.90, 3.55)

SENDERS = ("BMS", "PCS", "TMS")


@dataclass
class Alarm:
    t: float
    cause: str
    ranking: list
    evidence: dict = field(default_factory=dict)


class Diagnoser:
    def __init__(self, limits=None):
        self.lim = {**LIMITS, **(limits or {})}
        self.now = {}                                  # latest reading of everything
        self.last_heard = {s: 0.0 for s in SENDERS}
        self.fresh = set()
        self.t = 0.0
        self.expected = self.expected_water = None
        self.no_power_since = None
        self.above_since = {}
        self.scores = {f: 0.0 for f in healthy.FAULTS}
        self.alarm = None
        self.plain_alarm = None                        # (time, reason)
        n = healthy.N
        self.w = 0.0
        self.mean_i, self.var_i = 0.0, 0.0
        self.mean_d, self.cov = np.zeros(n), np.zeros(n)
        self.extra = np.zeros(n)                       # extra resistance share, per cell

    def listen(self, frame):
        """Take one CAN frame. The bench clock frame closes each time step."""
        heard = from_frame(frame)
        if heard is None:
            return False
        sender, readings = heard
        if sender == "BENCH":
            self.tick(readings["Seconds"])
            return True
        self.fresh.add(sender)
        self.now.update(readings)
        return False

    def tick(self, t):
        dt, self.t = t - self.t, t
        for sender in self.fresh:
            self.last_heard[sender] = t
        if "CellTempAvg" in self.now and "CoolantTemp" in self.now and "PowerActual" in self.now:
            self._pump(dt)
            if "BMS" in self.fresh and dt > 0:
                # Near empty and near full, healthy cells spread apart by themselves.
                if 12 < self.now["ChargeLevel"] < 92:
                    self._weak_cell(dt)
                self._plain(t)
            self._inverter(t)
        self._comms(t)
        self.fresh.clear()
        self._decide(t)

    # --- the four checks -------------------------------------------------
    def _pump(self, dt):
        """Run a healthy cooling loop alongside, fed with the measured current."""
        n = self.now
        if self.expected is None:
            self.expected, self.expected_water = n["CellTempAvg"], n["CoolantTemp"]
        amps = n["PackCurrent"] / healthy.PARALLEL
        heat = amps ** 2 * healthy.CELL_OHM * healthy.SERIES * healthy.PARALLEL
        moved = healthy.CELL_TO_WATER * (self.expected - self.expected_water)
        chill = min(max(healthy.CHILLER_GAIN * (self.expected_water - healthy.WATER_SET), 0),
                    healthy.CHILLER_MAX)
        leak = healthy.OUTSIDE_LEAK * (n["OutsideTemp"] - self.expected)
        self.expected += (heat - moved + leak) * dt / healthy.CELL_HEAT
        self.expected_water += (moved - chill) * dt / healthy.WATER_HEAT
        gap = n["CellTempAvg"] - self.expected
        self.gap = getattr(self, "gap", 0.0) + 0.05 * (gap - getattr(self, "gap", 0.0))
        self.scores["pump"] = max(self.gap / self.lim["pump_degrees"], 0.0)

    def _weak_cell(self, dt):
        """Fit a line for each cell: dip below its neighbours against current."""
        volts = np.array([self.now[f"Cell{i + 1:02d}"] for i in range(healthy.N)])
        order = np.sort(volts)
        dip = (order[5] + order[6]) / 2 - volts            # below the middle of the 12 cells
        amps = self.now["PackCurrent"] / healthy.PARALLEL
        k = dt / MEMORY
        self.w += k * (1 - self.w)
        k = k / self.w                                 # so early averages are fair
        di, dd = amps - self.mean_i, dip - self.mean_d
        self.mean_i += k * di
        self.mean_d += k * dd
        self.var_i = (1 - k) * (self.var_i + k * di * di)
        self.cov = (1 - k) * (self.cov + k * di * dd)
        if self.var_i > 400:                           # needs the load to have moved
            self.extra = self.cov / self.var_i / healthy.CELL_OHM
        self.scores["weak_cell"] = max(float(self.extra.max()) / self.lim["weak_cell_share"], 0.0)

    def _inverter(self, t):
        n = self.now
        asked = abs(n["PowerRequest"]) > 50 and 10 < n["ChargeLevel"] < 90
        if asked and abs(n["PowerActual"]) < 10 and "PCS" in self.fresh:
            if self.no_power_since is None:
                self.no_power_since = t
        elif "PCS" in self.fresh:
            self.no_power_since = None
        waited = t - self.no_power_since if self.no_power_since is not None else 0.0
        self.scores["inverter"] = min(waited / self.lim["inverter_seconds"], 5.0)

    def _comms(self, t):
        quiet = max(t - s for s in self.last_heard.values())
        self.scores["comms"] = min(quiet / self.lim["comms_seconds"], 5.0)

    # --- decision --------------------------------------------------------
    def _decide(self, t):
        for cause, score in self.scores.items():
            if score >= 1:
                self.above_since.setdefault(cause, t)
            else:
                self.above_since.pop(cause, None)
        if self.alarm is None:
            ready = [c for c, s in self.above_since.items() if t - s >= HOLD]
            if ready:
                ranking = sorted(self.scores.items(), key=lambda x: -x[1])
                self.alarm = Alarm(t, ranking[0][0], ranking, self.evidence())

    def _plain(self, t):
        if self.plain_alarm is None:
            volts = [self.now[f"Cell{i + 1:02d}"] for i in range(healthy.N)]
            if self.now["CellTempMax"] > PLAIN_TEMP:
                self.plain_alarm = (t, "temperature")
            elif min(volts) < PLAIN_VOLTS[0] or max(volts) > PLAIN_VOLTS[1]:
                self.plain_alarm = (t, "voltage")

    def evidence(self):
        n = self.now
        worst = int(self.extra.argmax())
        return {
            "cell_temp": round(n.get("CellTempAvg", 0), 1),
            "expected_temp": round(self.expected or 0, 1),
            "worst_cell": worst + 1,
            "worst_cell_extra_pct": round(float(self.extra[worst]) * 100),
            "request_kw": round(n.get("PowerRequest", 0)),
            "power_kw": round(n.get("PowerActual", 0)),
            "charge_pct": round(n.get("ChargeLevel", 0), 1),
            "quiet": [s for s in SENDERS if self.t - self.last_heard[s] >= self.lim["comms_seconds"]],
        }

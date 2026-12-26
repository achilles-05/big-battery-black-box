"""A small simulated battery container. Every number here is made up for this
project from textbook values. It is not a model of any real product.

Size: 1,000 kW and 2,000 kWh. 372 lithium iron phosphate cells in series, 6 in
parallel. We watch 12 of the series cells and treat them as a fair sample.

The physics, one line each:
  charge level   goes up or down with current (counting amp-hours)
  cell voltage   = resting voltage at that charge level - current x resistance
  heat made      = current squared x resistance, over all cells
  cell heating   = (heat made - heat passed to coolant + leak from outside) / heat capacity
  coolant        = takes heat from the cells, gives it to the chiller
  inverter       = follows the power request, with a ramp limit and a start-up delay

Sign rule everywhere: positive current and power mean discharging.
"""
import random
from dataclasses import dataclass

DT = 2.0                 # seconds per step
N = 12                   # cells watched
SERIES, PARALLEL = 372, 6
CELL_AH = 280.0
CELL_OHM = 0.0006        # resistance of one cell, seen over minutes
POWER_KW = 1000.0
CELL_HEAT = 12.0e6       # J per degree, all cells together
WATER_HEAT = 1.4e6       # J per degree, coolant
CELL_TO_WATER = 8000.0   # W per degree with the pump at full flow
CHILLER_GAIN = 9000.0    # W per degree above the coolant setpoint
CHILLER_MAX = 40000.0    # W
WATER_SET = 22.0         # degrees C
OUTSIDE_LEAK = 100.0     # W per degree between outside air and cells

FAULTS = ("pump", "weak_cell", "inverter", "comms")

# Resting voltage of an LFP cell against charge level (typical textbook shape).
_SOC = [0.0, .05, .10, .20, .30, .40, .50, .60, .70, .80, .90, .95, 1.0]
_OCV = [2.60, 3.05, 3.18, 3.24, 3.28, 3.295, 3.30, 3.31, 3.33, 3.335, 3.34, 3.36, 3.50]


def resting_voltage(soc):
    soc = min(max(soc, 0.0), 1.0)
    for i in range(1, len(_SOC)):
        if soc <= _SOC[i]:
            f = (soc - _SOC[i - 1]) / (_SOC[i] - _SOC[i - 1])
            return _OCV[i - 1] + f * (_OCV[i] - _OCV[i - 1])
    return _OCV[-1]


@dataclass
class Fault:
    kind: str            # one of FAULTS, or "none"
    start: float = 0.0   # seconds
    size: float = 0.0    # meaning depends on the kind, see make_fault
    grow: float = 0.0    # seconds to reach full size
    cell: int = 0        # weak cell number, 0 to 11
    nodes: tuple = ()    # which senders go silent


def make_fault(kind, rng):
    start = rng.uniform(1800, 7200)
    if kind == "pump":            # size = share of coolant flow lost
        return Fault(kind, start, rng.uniform(0.3, 1.0), rng.uniform(0, 900))
    if kind == "weak_cell":       # size = extra resistance, 0.25 means +25%
        return Fault(kind, start, rng.uniform(0.10, 2.0), rng.uniform(300, 1800),
                     cell=rng.randrange(N))
    if kind == "inverter":
        return Fault(kind, start, 1.0)
    if kind == "comms":
        nodes = rng.choice([("BMS", "PCS", "TMS"), ("BMS",), ("PCS",), ("TMS",)])
        return Fault(kind, start, 1.0, nodes=nodes)
    return Fault("none")


class Battery:
    """Call step() repeatedly. It returns the readings the sensors would show."""

    def __init__(self, seed, fault_kind="none"):
        rng = self.rng = random.Random(seed)
        self.fault = make_fault(fault_kind, rng)
        self.t = 0.0
        # No two containers are the same, and the monitor does not know these.
        self.ohm = CELL_OHM * rng.uniform(0.88, 1.12)
        self.to_water = CELL_TO_WATER * rng.uniform(0.88, 1.12)
        self.cell_heat = CELL_HEAT * rng.uniform(0.92, 1.08)
        self.cell_ohm = [self.ohm * rng.gauss(1, 0.03) for _ in range(N)]
        self.cell_soc = [rng.gauss(0, 0.004) for _ in range(N)]
        self.temp_bias = rng.gauss(0, 0.3)
        self.outside_mid = rng.uniform(8, 38)
        self.soc = rng.uniform(0.35, 0.75)
        self.water = WATER_SET + 0.5
        self.temp = WATER_SET + rng.uniform(1.0, 3.0)
        self.outside = self.outside_mid
        self.power = 0.0
        self.request = 0.0
        self.block_end = 0.0
        self.direction = rng.choice([-1, 1])
        self.standby_until = 0.0
        # Harmless events a healthy site also has: short power dips and short
        # message gaps. They are here to tempt the monitor into false alarms.
        self.dips = [(s, s + rng.uniform(5, 45)) for s in
                     (rng.uniform(600, 28000) for _ in range(rng.randrange(3)))]
        self.gaps = [(s, s + rng.uniform(4, 25)) for s in
                     (rng.uniform(600, 28000) for _ in range(rng.randrange(4)))]

    def _grown(self):
        f = self.fault
        if f.kind == "none" or self.t < f.start:
            return 0.0
        return f.size * (min((self.t - f.start) / f.grow, 1.0) if f.grow else 1.0)

    def _new_request(self):
        """A trading-style plan: blocks of charge, discharge and rest."""
        rng = self.rng
        self.block_end = self.t + rng.uniform(900, 3600)
        if rng.random() < 0.15:
            self.request = 0.0
            return
        if self.soc < 0.25:
            self.direction = -1
        elif self.soc > 0.80:
            self.direction = 1
        elif rng.random() < 0.6:
            self.direction *= -1
        if self.power == 0:
            self.standby_until = self.t + rng.uniform(4, 25)
        self.request = self.direction * POWER_KW * rng.uniform(0.4, 1.0)

    def step(self):
        rng, f = self.rng, self.fault
        if self.t >= self.block_end:
            self._new_request()
        # The battery protects itself near empty and near full (not a fault).
        want = self.request
        if want > 0:
            want *= min(max((self.soc - 0.05) / 0.05, 0), 1)
        elif want < 0:
            want *= min(max((0.95 - self.soc) / 0.05, 0), 1)
        if self.t < self.standby_until:
            want = 0.0
        ramp = POWER_KW / 10 * DT
        self.power += min(max(want - self.power, -ramp), ramp)
        if any(a <= self.t < b for a, b in self.dips):
            self.power = 0.0
        size = self._grown()
        if f.kind == "inverter" and size:
            self.power = 0.0

        # Electrical
        ohm = list(self.cell_ohm)
        if f.kind == "weak_cell":
            ohm[f.cell] *= 1 + size
        volts_rest = resting_voltage(self.soc) * SERIES
        amps = self.power * 1000 / volts_rest          # whole container
        cell_amps = amps / PARALLEL
        self.soc -= cell_amps * DT / 3600 / CELL_AH
        cells = [resting_voltage(self.soc + self.cell_soc[i]) - cell_amps * ohm[i]
                 for i in range(N)]

        # Thermal
        flow = 1 - size if f.kind == "pump" else 1.0
        heat = cell_amps ** 2 * self.ohm * SERIES * PARALLEL
        moved = self.to_water * max(flow, 0.03) * (self.temp - self.water)
        chill = min(max(CHILLER_GAIN * (self.water - WATER_SET), 0), CHILLER_MAX)
        leak = OUTSIDE_LEAK * (self.outside - self.temp)
        self.temp += (heat - moved + leak) * DT / self.cell_heat
        self.water += (moved - chill) * DT / WATER_HEAT
        self.outside += (self.outside_mid - self.outside) * 1e-4 + rng.gauss(0, 0.01)

        t = self.t
        self.t += DT
        silent = set()
        if any(a <= t < b for a, b in self.gaps):
            silent = {"BMS", "PCS", "TMS"}
        if f.kind == "comms" and size:
            silent |= set(f.nodes)
        return {
            "t": t, "silent": silent,
            "request_kw": self.request,
            "power_kw": self.power + (rng.gauss(0, 1.5) if self.power else 0),
            "amps": amps + rng.gauss(0, 1.0), "soc": self.soc * 100,
            "pack_volts": sum(cells) * SERIES / N,
            "cells": [v + rng.gauss(0, 0.002) for v in cells],
            "temp_avg": self.temp + self.temp_bias + rng.gauss(0, 0.1),
            "temp_max": self.temp + self.temp_bias + 1.5 + rng.gauss(0, 0.15),
            "water": self.water + rng.gauss(0, 0.1),
            "outside": self.outside + rng.gauss(0, 0.2),
        }

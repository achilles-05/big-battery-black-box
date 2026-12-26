"""Turns sensor readings into CAN frames and back, using virtual_battery.dbc."""
import struct
from pathlib import Path

import can
import cantools

DBC = cantools.database.load_file(Path(__file__).with_name("virtual_battery.dbc"))

class Packer:
    """Packs one message with Python's struct, using the layout in the DBC file.

    Every signal in the file is little-endian and sits on whole bytes, so this
    gives the same bytes as cantools (a test checks that) and runs much faster.
    """

    def __init__(self, m):
        letters = {(8, False): "B", (16, False): "H", (16, True): "h",
                   (32, False): "I"}
        self.signals = sorted(m.signals, key=lambda s: s.start)
        self.names = [s.name for s in self.signals]
        self.scales = [s.scale for s in self.signals]
        self.limits = [(s.minimum, s.maximum) for s in self.signals]
        used = sum(s.length for s in self.signals) // 8
        self.struct = struct.Struct("<" + "".join(letters[s.length, s.is_signed]
                                                  for s in self.signals) + "x" * (m.length - used))
        self.sender, self.id, self.name = m.senders[0], m.frame_id, m.name

    def encode(self, values):
        return self.struct.pack(*(round(min(max(values[n], lo), hi) / k) for n, k, (lo, hi)
                                  in zip(self.names, self.scales, self.limits)))

    def decode(self, data):
        return {n: x * k for n, k, x in zip(self.names, self.scales, self.struct.unpack(data))}


PACKERS = [Packer(m) for m in DBC.messages]
BY_ID = {p.id: p for p in PACKERS}


def to_frames(r, count):
    """All frames for one step. A sender listed in r['silent'] sends nothing."""
    values = {
        "BMS_Pack": {"PackVoltage": r["pack_volts"], "PackCurrent": r["amps"],
                     "ChargeLevel": r["soc"], "PackCounter": count % 256},
        "BMS_Temps": {"CellTempAvg": r["temp_avg"], "CellTempMax": r["temp_max"],
                      "TempCounter": count % 256},
        "PCS_Power": {"PowerRequest": r["request_kw"], "PowerActual": r["power_kw"],
                      "PowerCounter": count % 256},
        "TMS_Cooling": {"CoolantTemp": r["water"], "OutsideTemp": r["outside"],
                        "CoolCounter": count % 256},
    }
    values["BENCH_Clock"] = {"Seconds": r["t"]}
    for k, name in enumerate(("BMS_Cells_A", "BMS_Cells_B", "BMS_Cells_C")):
        values[name] = {f"Cell{4 * k + j + 1:02d}": r["cells"][4 * k + j] for j in range(4)}
    frames = []
    for p in PACKERS:
        if p.sender not in r["silent"]:
            frames.append(can.Message(arbitration_id=p.id, is_extended_id=False,
                                      data=p.encode(values[p.name])))
    return frames


def from_frame(frame):
    """Returns (sender, readings), or None if the frame is not ours."""
    p = BY_ID.get(frame.arbitration_id)
    return (p.sender, p.decode(frame.data)) if p else None

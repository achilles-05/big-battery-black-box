"""Program 2 of 2: the monitor. Listens to the bus and knows nothing else.

    python -m monitor.listener --port 43113 --out run.json --number 1

It saves one row of readings a minute, plus the alarm and the repair ticket.
"""
import argparse
import json

import can

from battery.model import DT, FAULTS, N
from battery.sender import GROUP
from monitor.diagnose import Diagnoser
from monitor.ticket import write_ticket

COLUMNS = ["PowerRequest", "PowerActual", "ChargeLevel", "CellTempAvg", "CoolantTemp",
           "OutsideTemp"] + [f"Cell{i + 1:02d}" for i in range(N)]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=43113)
    a.add_argument("--hours", type=float, default=8)
    a.add_argument("--out", required=True)
    a.add_argument("--number", type=int, default=1)
    a = a.parse_args()
    dia, rows, steps = Diagnoser(), [], 0
    end = a.hours * 3600 - DT
    with can.Bus(interface="udp_multicast", channel=GROUP, port=a.port, hop_limit=0) as bus:
        while dia.t < end:
            frame = bus.recv(timeout=20)
            if frame is None:
                break
            if dia.listen(frame):
                steps += 1
                if dia.t % 60 == 0:
                    rows.append([round(dia.now.get(c, 0), 3) for c in COLUMNS]
                                + [round(dia.expected or 0, 2)]
                                + [round(dia.scores[f], 2) for f in FAULTS]
                                + [round(dia.t - max(dia.last_heard.values())),
                                   round(dia.t - min(dia.last_heard.values()))])
    lost = int(a.hours * 3600 / DT) - steps
    result = {
        "columns": COLUMNS + ["Expected"] + list(FAULTS) + ["QuietAll", "QuietAny"],
        "rows": rows, "clock_frames_lost": lost,
        "alarm": dia.alarm and {"min": round(dia.alarm.t / 60, 1), "cause": dia.alarm.cause},
        "plain": dia.plain_alarm and {"min": round(dia.plain_alarm[0] / 60, 1), "why": dia.plain_alarm[1]},
        "ticket": write_ticket(dia.alarm, a.number) if dia.alarm else None,
    }
    with open(a.out, "w") as f:
        json.dump(result, f, separators=(",", ":"))
    print(a.out, "rows", len(rows), "lost", lost, "alarm", result["alarm"], "plain", result["plain"])


if __name__ == "__main__":
    main()

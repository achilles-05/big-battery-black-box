"""Practice runs and the blind test.

    python -m blindtest.run practice     used while choosing the limits
    python -m blindtest.run blind        100 fault runs and 100 healthy runs

Practice and blind runs use different random seeds, so no blind run was ever
seen while the limits were being chosen. Every reading passes through real CAN
frames (packed and unpacked with the DBC file) before the diagnoser sees it.
"""
import json
import random
import statistics as st
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from battery.can_link import to_frames
from battery.model import DT, FAULTS, Battery
from monitor.diagnose import LIMITS, Diagnoser

HOURS = 8
SEED = {"practice": 1_000_000, "blind": 7_000_000}
OUT = Path(__file__).resolve().parent.parent / "docs" / "data"


def one_run(job):
    seed, kind = job
    bat, dia = Battery(seed, kind), Diagnoser()
    peak = {}
    for i in range(int(HOURS * 3600 / DT)):
        r = bat.step()
        for frame in to_frames(r, i):
            dia.listen(frame)
        for c, s in dia.scores.items():
            peak[c] = max(peak.get(c, 0), s)
    f, a = bat.fault, dia.alarm
    return {
        "seed": seed, "truth": kind, "start_min": round(f.start / 60, 1), "size": round(f.size, 2),
        "said": a.cause if a else None, "alarm_min": round(a.t / 60, 1) if a else None,
        "early": bool(a and kind != "none" and a.t < f.start),
        "plain_min": round(dia.plain_alarm[0] / 60, 1) if dia.plain_alarm else None,
        "plain_why": dia.plain_alarm[1] if dia.plain_alarm else None,
        "peak": {c: round(s, 2) for c, s in peak.items()},
    }


def jobs(which):
    base = SEED[which]
    pick = random.Random(base)
    kinds = [pick.choice(FAULTS) for _ in range(100)] + ["none"] * 100
    return [(base + i, k) for i, k in enumerate(kinds)]


def wilson(k, n):
    """95% range for a success rate from k successes in n tries."""
    if not n:
        return [0, 0]
    z, p = 1.96, k / n
    mid = (p + z * z / 2 / n) / (1 + z * z / n)
    half = z * ((p * (1 - p) / n + z * z / 4 / n / n) ** 0.5) / (1 + z * z / n)
    return [round(100 * (mid - half)), round(100 * (mid + half))]


def summarise(runs):
    faults = [r for r in runs if r["truth"] != "none"]
    fine = [r for r in runs if r["truth"] == "none"]
    right = [r for r in faults if r["said"] == r["truth"] and not r["early"]]
    out = {
        "limits": LIMITS, "hours_per_run": HOURS,
        "fault_runs": len(faults), "right_first": len(right),
        "right_range": wilson(len(right), len(faults)),
        "wrong_cause": sum(1 for r in faults if r["said"] and r["said"] != r["truth"] and not r["early"]),
        "missed": sum(1 for r in faults if not r["said"]),
        "alarm_before_fault": sum(r["early"] for r in faults),
        "healthy_runs": len(fine), "false_alarms": sum(1 for r in fine if r["said"]),
        "false_range": wilson(sum(1 for r in fine if r["said"]), len(fine)),
        "by_cause": {},
    }
    for c in FAULTS:
        mine = [r for r in faults if r["truth"] == c]
        ok = [r for r in right if r["truth"] == c]
        delay = [r["alarm_min"] - r["start_min"] for r in ok]
        both = [r["plain_min"] - r["alarm_min"] for r in ok
                if r["plain_min"] is not None and r["plain_min"] >= r["start_min"]]
        out["by_cause"][c] = {
            "runs": len(mine), "right": len(ok),
            "median_delay_min": round(st.median(delay), 1) if delay else None,
            "plain_also_fired": len(both),
            "plain_silent": len(ok) - len(both),
            "median_lead_min": round(st.median(both), 1) if both else None,
            "lead_range_min": [round(min(both), 1), round(max(both), 1)] if both else None,
        }
    return out


if __name__ == "__main__":
    which = sys.argv[1]
    with ProcessPoolExecutor(10) as pool:
        runs = list(pool.map(one_run, jobs(which), chunksize=2))
    summary = summarise(runs)
    print(json.dumps(summary))
    for r in runs:
        if r["said"] != (None if r["truth"] == "none" else r["truth"]) or r["early"]:
            print(r)
    if which == "blind":
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "blindtest.json").write_text(json.dumps({"summary": summary, "runs": runs}))

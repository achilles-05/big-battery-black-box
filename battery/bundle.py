"""Joins the ten recorded runs with the truth about each one, for the website.
The truth is added here, after recording, so the listener never had it."""
import json
from pathlib import Path

from battery.model import Battery

KINDS = ("pump", "weak_cell", "inverter", "comms", "none") * 2
DATA = Path(__file__).resolve().parent.parent / "docs" / "data"

if __name__ == "__main__":
    runs = []
    for n, kind in enumerate(KINDS, 1):
        fault = Battery(n, kind).fault
        run = json.loads((DATA / "runs" / f"{n}.json").read_text())
        run["truth"] = {"kind": kind, "start_min": round(fault.start / 60, 1),
                        "size": round(fault.size, 2), "cell": fault.cell + 1, "nodes": list(fault.nodes)}
        runs.append(run)
        print(n, kind, run["truth"]["start_min"], run["alarm"], "lost", run["clock_frames_lost"])
    (DATA / "runs.json").write_text(json.dumps(runs, separators=(",", ":")))

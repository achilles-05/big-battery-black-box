"""Writes a repair ticket from an alarm. The wording is fixed per cause; the
numbers come from the evidence the diagnoser had at that moment."""

NAMES = {"pump": "Cooling pump failure", "weak_cell": "Weak cell",
         "inverter": "Inverter trip", "comms": "Lost communications"}

ACTIONS = {
    "pump": (["Check the pump runs: listen, then measure motor current",
              "Check pump supply, fuse and control signal",
              "Look for a closed valve, air lock or blocked filter in the coolant loop"],
             "Coolant pump, filter, coolant",
             "Full-power run for one hour: cell temperature stays within 1.2 degrees of expected"),
    "weak_cell": (["Compare this cell's voltage with a hand-held meter to rule out the sensor",
                   "Check the busbar joints beside the cell for a loose or hot connection",
                   "Measure the cell's resistance against its neighbours"],
                  "Cell module, busbar hardware, sense lead",
                  "One charge and discharge: extra resistance back under 10%"),
    "inverter": (["Read the inverter's own fault log before resetting anything",
                  "Check AC and DC breakers and the emergency stop chain",
                  "Check insulation and grid-side voltage"],
                 "Depends on the inverter fault log",
                 "Follow a power request to 50% and back with no trip"),
    "comms": (["Check whether one sender or all of them went quiet",
               "Check power to the silent controller, then its CAN connectors",
               "Measure bus resistance: about 60 ohms between CAN high and CAN low, power off"],
              "CAN cable, connector, terminating resistor, controller fuse",
              "One hour with no gap longer than 5 seconds"),
}


def why(cause, e):
    if cause == "pump":
        return (f"Cells are at {e['cell_temp']} C. The load explains only {e['expected_temp']} C, "
                f"so {e['cell_temp'] - e['expected_temp']:.1f} degrees are unexplained.")
    if cause == "weak_cell":
        return (f"Cell {e['worst_cell']} dips further than its neighbours under load, as if its "
                f"resistance were {e['worst_cell_extra_pct']}% higher.")
    if cause == "inverter":
        return (f"{e['request_kw']} kW was requested and {e['power_kw']} kW arrived, while the cells "
                f"look healthy at {e['charge_pct']}% charge.")
    return (f"No messages from {', '.join(e['quiet'])}. The last readings before the silence were "
            f"normal (cells {e['cell_temp']} C).")


def write_ticket(alarm, number):
    checks, parts, done = ACTIONS[alarm.cause]
    h, m = divmod(int(alarm.t // 60), 60)
    return {
        "number": f"SIM-{number:04d}", "raised": f"{h:02d}:{m:02d} into the run",
        "asset": "Virtual battery (simulated)", "cause": NAMES[alarm.cause],
        "why": why(alarm.cause, alarm.evidence),
        "ranking": [[NAMES[c], round(s, 2)] for c, s in alarm.ranking],
        "checks": checks, "parts": parts, "closed_when": done,
        "safety": "Qualified staff only. Isolate, lock out and prove dead before opening the container.",
    }

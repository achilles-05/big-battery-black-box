"""Turns the stored AEMO readings into the small files the website replays.

    python -m pipeline.analyse

Definitions (all on the size of the output, so charging and discharging count):
  first output   first 5-minute reading above 2 MW, which is 1% of full power
  held           seven readings in a row, so half an hour, at or above a value
  level reached  95% of 50, 100, 150 or 200 MW held for half an hour
  pause          time between two readings above 2 MW, before full power
  step back      fall of the best held output of the last 7 days below the record
"""
import json
from datetime import timedelta
from pathlib import Path

import duckdb
import numpy as np

from pipeline.download import DB, UNITS

OUT = Path(__file__).resolve().parent.parent / "docs" / "data"
FULL = 200.0
LEVELS = (50, 100, 150, 200)
ACTIVE = 2.0
HELD = 7
DROP_MW, DROP_STEPS, QUIET_TARGET = 40.0, 3, 10.0   # sudden drop: 40 MW in 12 s
ON_PATH = 20.0                                      # and within 20 MW of its path before


def held_output(mw):
    """Best value held for half an hour ending at each reading."""
    size = np.abs(np.nan_to_num(mw))
    out = np.zeros(len(size))
    if len(size) >= HELD:
        out[HELD - 1:] = np.lib.stride_tricks.sliding_window_view(size, HELD).min(axis=1)
    return out


def startup(times, mw, share=0.95):
    """Start-up facts for one battery. `times` are datetimes 5 minutes apart."""
    size, held = np.abs(np.nan_to_num(mw)), held_output(mw)
    first = times[int(np.argmax(size > ACTIVE))]
    reached = {}
    for level in LEVELS:
        hit = np.flatnonzero(held >= share * level)
        reached[level] = times[hit[0]] if len(hit) else None
    full = reached[LEVELS[-1]]
    stages, marks = [], [first] + [reached[v] for v in LEVELS]
    for name, a, b in zip(("up to 50 MW", "50 to 100 MW", "100 to 150 MW", "150 to 200 MW"),
                          marks, marks[1:]):
        stages.append({"stage": name, "days": round((b - a) / timedelta(days=1), 1)})
    active = [t for t, s in zip(times, size) if s > ACTIVE and first <= t <= full]
    pause = max(((b - a, a, b) for a, b in zip(active, active[1:])), key=lambda p: p[0])
    # step back: best held output over the last 7 days against the record so far
    record, worst = 0.0, (0.0, first, 0.0)
    week = 7 * 288
    start = times.index(first)
    end = times.index(full)
    for i in range(start, end, 12):
        recent = held[max(0, i - week):i + 1].max()
        record = max(record, recent)
        if record - recent > worst[0]:
            worst = (record - recent, times[i], recent)
    return {
        "first": first.isoformat(), "full": full.isoformat(),
        "days_to_full": round((full - first) / timedelta(days=1), 1),
        "reached": {k: v.isoformat() for k, v in reached.items()}, "stages": stages,
        "pause": {"days": round(pause[0] / timedelta(days=1), 1),
                  "from": pause[1].isoformat(), "to": pause[2].isoformat()},
        "step_back": {"mw": round(worst[0]), "on": worst[1].isoformat(), "to_mw": round(worst[2])},
        "active_days": len({t.date() for t in active}),
    }


def round_trip(con, unit, start):
    """Energy out for each unit in, by month, corrected for stored energy."""
    rows = con.execute("""
        SELECT strftime(s.t, '%Y-%m') m, sum(greatest(s.mw,0))/12, sum(greatest(-s.mw,0))/12,
               arg_min(l.stored_mwh, s.t), arg_max(l.stored_mwh, s.t), count(*)
        FROM scada5 s LEFT JOIN load5 l USING (t, unit)
        WHERE unit = ? AND s.t >= ? GROUP BY 1 ORDER BY 1""", [unit, start]).fetchall()
    months, out_all, in_all = [], 0.0, 0.0
    for m, out, into, s0, s1, n in rows:
        if n < 8000:
            continue                                   # part month
        change = (s1 or 0) - (s0 or 0)
        out_all, in_all = out_all + out, in_all + into
        months.append({"month": m, "out": round(out), "in": round(into),
                       "eff": round(100 * (out + change) / into, 1)})
    return {"months": months, "overall": round(100 * out_all / in_all, 1),
            "out_mwh": round(out_all), "in_mwh": round(in_all)}


def sudden_drops(t0, mw, plan):
    size, target = np.abs(mw), np.abs(plan)
    fall = size[:-DROP_STEPS] - size[DROP_STEPS:]
    quiet = np.abs(target[:-DROP_STEPS] - target[DROP_STEPS:]) < QUIET_TARGET
    on_path = np.abs(mw - plan)[:-DROP_STEPS] < ON_PATH
    found, last = [], -999
    for i in np.flatnonzero((fall >= DROP_MW) & quiet & on_path):
        if i - last > 15:                              # one minute apart = new event
            found.append({"s": int(i * 4), "from": round(float(mw[i])),
                          "to": round(float(mw[i + DROP_STEPS])), "plan": round(float(plan[i]))})
        last = i
    return found


def fast_days(con):
    """One small binary file per day: int16 tenths of a MW, measured then planned."""
    folder = OUT / "fast"
    folder.mkdir(parents=True, exist_ok=True)
    days = [r[0] for r in con.execute("""SELECT CAST(t - INTERVAL '4 hours 1 second' AS DATE) d
        FROM fast4 GROUP BY 1 HAVING count(*) > 60000 ORDER BY 1""").fetchall()]
    index = []
    for d in days:
        block, info = [], {"day": d.isoformat(), "units": {}}
        for u in UNITS:
            r = con.execute("""SELECT CAST(date_diff('second', CAST(? AS TIMESTAMP) + INTERVAL 4 HOUR, t)/4 AS INTEGER)-1 AS i,
                mw, scheduled_mw FROM fast4 WHERE unit = ? AND quality = 1 AND t > CAST(? AS TIMESTAMP) + INTERVAL 4 HOUR
                AND t <= CAST(? AS TIMESTAMP) + INTERVAL 28 HOUR ORDER BY 1""", [d, u, d, d]).fetchnumpy()
            i = np.asarray(r["i"], int)
            two = np.full((2, 21600), np.nan)
            two[0, i] = np.ma.filled(np.ma.asarray(r["mw"], float), np.nan)
            two[1, i] = np.ma.filled(np.ma.asarray(r["scheduled_mw"], float), np.nan)
            block.append(np.where(np.isnan(two), -32768, np.round(np.nan_to_num(two) * 10)).astype("<i2"))
            info["units"][u] = {
                "drops": sudden_drops(d, *two),
                "gap": round(float(np.nanmean(np.abs(two[0] - two[1]))), 2),
                "peak": round(float(np.nanmax(np.abs(two[0]))), 1),
                "missing": int(np.isnan(two[0]).sum())}
        np.concatenate(block).tofile(folder / f"{d.isoformat()}.bin")
        index.append(info)
    return index


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB), read_only=True)
    result = {"units": {}}
    for u in UNITS:
        rows = con.execute("SELECT t, mw FROM scada5 WHERE unit = ? ORDER BY t", [u]).fetchall()
        times, mw = [r[0] for r in rows], np.array([r[1] for r in rows], float)
        facts = startup(times, mw)
        facts["full_if"] = {f"{int(s * 100)}": startup(times, mw, s)["days_to_full"]
                            for s in (0.90, 0.95, 0.98)}
        held = held_output(mw)
        daily = {}
        for t, m, h in zip(times, np.nan_to_num(mw), held):
            d = daily.setdefault((t - timedelta(seconds=1)).date().isoformat(), [0, 0, 0])
            d[0], d[1], d[2] = max(d[0], m), min(d[1], m), max(d[2], h)
        facts["daily"] = [[d, *(round(float(x), 1) for x in v)] for d, v in daily.items() if d < "2026-01-11"]
        facts["round_trip"] = round_trip(con, u, facts["full"])
        result["units"][u] = facts
    result["fast"] = fast_days(con)
    (OUT / "replay.json").write_text(json.dumps(result, separators=(",", ":")))
    for u, f in result["units"].items():
        print(u, {k: v for k, v in f.items() if k not in ("daily", "round_trip")})
        print("  round trip", f["round_trip"]["overall"], [m["eff"] for m in f["round_trip"]["months"]])
        print("  drops", sum(len(d["units"][u]["drops"]) for d in result["fast"]),
              "gap", [d["units"][u]["gap"] for d in result["fast"]][::5],
              "missing", sum(d["units"][u]["missing"] for d in result["fast"]))
    print(len(result["fast"]), "days", result["fast"][0]["day"], result["fast"][-1]["day"])


if __name__ == "__main__":
    main()

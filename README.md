# Big Battery Black Box

Condition monitoring and fault diagnostics for grid-scale battery energy storage systems (BESS). Reconstructs the commissioning ramp of a real 600 MW site from public AEMO data, then exposes a simulated battery to fault injection, model-based diagnosis and automated repair ticketing.

**Live site: https://achilles-05.github.io/big-battery-black-box/**

Independent student project. Not connected with AEMO, Tesla, Equis or SEC.

## Commissioning Ramp Analysis

The Melbourne Renewable Energy Hub comprises three 200 MW batteries on a single site. Analysis question: did the third unit reach full output faster than the first?

**No, not by calendar duration.**

| | A1 | A2 | A3 |
|---|---|---|---|
| First output | 11 Aug 2025 | 25 Aug 2025 | 1 Oct 2025 |
| Full power (95%, sustained for half an hour) | 15 Sep 2025 | 18 Nov 2025 | 7 Nov 2025 |
| **Days between** | **34.6** | **84.8** | **37.1** |
| Longest pause | 8.9 days | 29.7 days | 24.7 days |
| Days with any output | 14 | 38 | 6 |

Excluding the longest pause of each unit, A3 required 12.4 days against 25.7 for A1. The dataset does not attribute a cause to any pause.

The threshold definition is material for A2: sustained operation at about 183 MW for several weeks means a 90% criterion returns 58.7 days instead of 84.8. A1 and A3 are insensitive to the criterion.

## Blind-Test Diagnostic Performance

100 randomised faults and 100 healthy runs, unseen by the diagnoser, at eight simulated hours each.

| | Result |
|---|---|
| Correct root cause ranked first | 95 of 100 (95% range: 89 to 98) |
| Misattributed | 0 |
| Undetected | 5 |
| False alarms | 0 of 100 healthy runs (95% range: 0 to 4%) |
| Lead time over a fixed-threshold alarm, pump faults | typically 189 minutes, in the 5 runs where both warned |
| Lead time over a fixed-threshold alarm, weak cells | typically 164 minutes, in the 4 runs where both warned |

**Undetected cases.** Three were partial pump failures (35 to 41% flow loss) with insufficient cell temperature rise. Two were inverter trips suppressed by design: missing power is disregarded below 10% or above 90% state of charge, where a healthy battery self-limits, and the state of charge of a tripped battery remains static.

**Validity boundary.** Simulator and diagnoser share the same governing equations. Hidden parameters, noise, power dips and message gaps are randomised for each battery, but a physical asset exhibits effects that neither model represents.

## System Architecture

```
AEMO files -> pipeline/download.py -> DuckDB -> pipeline/analyse.py -> docs/data -> website
battery/sender.py  ==virtual CAN bus==>  monitor/listener.py -> alarm + repair ticket -> website
```

| Folder | Function |
|---|---|
| `pipeline/` | Acquires AEMO files, isolates the three batteries and computes the commissioning ramp metrics |
| `battery/` | Simulated battery, its CAN message definition (`virtual_battery.dbc`) and the transmitter |
| `monitor/` | Diagnoser, listener and repair ticket generator |
| `blindtest/` | Development runs and the blind test |
| `tests/` | Automated verification |
| `docs/` | Website with stored results |

**Diagnostic methods**, implemented in `monitor/diagnose.py`:

- **Coolant pump:** executes a healthy cooling-loop model in parallel, driven by the measured current. Triggers when actual cell temperature exceeds the prediction by 1.2 degrees.
- **Cell resistance:** estimates voltage sag relative to neighbouring cells per ampere. Triggers at 20% excess internal resistance.
- **Inverter:** power demanded with no delivery for 60 seconds.
- **Communications:** transmitter silent for 30 seconds.

Each residual must exceed its threshold for 20 seconds. Thresholds were calibrated on development runs with independent random seeds and then frozen. Fault severity was subsequently reduced without recalibration. The blind set was executed once.

## Execution

```
pip install -r requirements.txt
python -m pytest
python -m pipeline.download history 2025-06 2026-11   # about 2.5 GB passes through, very little is kept
python -m pipeline.download fast 28                   # 28 days of 4-second data, about 4.5 GB passes through
python -m pipeline.analyse
python -m blindtest.run blind
bash record_runs.sh && python -m battery.bundle       # in Ubuntu or WSL
python -m http.server -d docs
```

WSL has no CAN driver by default, so the two processes communicate over the python-can `udp_multicast` interface. This constitutes a **virtual CAN bus**: real CAN frames, transported over the local network instead of a physical wire. A bench clock message closes each step, compressing eight hours into under half a minute.

## Scope and Limitations

- 5-minute history is sourced from monthly files, because AEMO's daily copies extend back only one year. 4-second data is acquired by the day.
- Public 4-second data for the commissioning months is no longer available, so the Response screen presents late November and December 2026.
- 4-second readings not flagged as good by AEMO are excluded. An early version counted frozen readings as sudden drops.
- Energy efficiency is estimated from 5-minute readings.
- The diagnoser covers four fault classes, one at a time.
- Public data shows what a battery did, not why. Nothing here implies that a real site was faulty.
- The size, physical parameters and CAN messages of the simulated battery are synthetic and replicate no manufacturer's design.

Measured data: AEMO, [NEMweb](https://nemweb.com.au). Code: MIT licence.

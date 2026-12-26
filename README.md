# Big Battery Black Box

A flight recorder for Victoria's giant batteries. It replays how a real 600 MW site came to life, then hands you a virtual battery to break and diagnose.

**Live site: https://achilles-05.github.io/big-battery-black-box/**

Independent student project. Not connected with AEMO, Tesla, Equis or SEC.

## The question

The Melbourne Renewable Energy Hub is three 200 MW batteries on one site. Did the third come online faster than the first?

**No, not by the calendar.**

| | A1 | A2 | A3 |
|---|---|---|---|
| First output | 11 Aug 2025 | 25 Aug 2025 | 1 Oct 2025 |
| Full power (95%, held half an hour) | 15 Sep 2025 | 18 Nov 2025 | 7 Nov 2025 |
| **Days between** | **34.6** | **84.8** | **37.1** |
| Longest pause | 8.9 days | 29.7 days | 24.7 days |
| Days with any output | 14 | 38 | 6 |

Leave out each battery's longest pause and A3 took 12.4 days against 25.7 for A1. The data does not say why any pause happened.

The rule matters for A2: it ran at about 183 MW for weeks, so with a 90% rule it takes 58.7 days instead of 84.8. A1 and A3 do not change.

## The diagnosis test

100 random faults and 100 healthy runs the tool had never seen, eight simulated hours each.

| | Result |
|---|---|
| Right cause named first | 95 of 100 (95% range: 89 to 98) |
| Wrong cause | 0 |
| Missed | 5 |
| False alarms | 0 of 100 healthy runs (95% range: 0 to 4%) |
| Head start on a plain alarm, pump faults | typically 189 minutes, in the 5 runs where both warned |
| Head start on a plain alarm, weak cells | typically 164 minutes, in the 4 runs where both warned |

**The misses.** Three were partial pump failures (35 to 41% of flow lost) that never heated the cells enough. Two were inverter trips the tool stayed quiet about: it ignores missing power below 10% or above 90% charge, because a healthy battery limits itself there, and a tripped battery's charge level stays where it is.

**Why real life is harder.** The simulator and the diagnoser use the same basic equations. The simulator varies each battery's hidden values and adds noise, power dips and message gaps, but a real battery has effects neither of them knows about.

## How it works

```
AEMO files -> pipeline/download.py -> DuckDB -> pipeline/analyse.py -> docs/data -> website
battery/sender.py  ==virtual CAN bus==>  monitor/listener.py -> alarm + repair ticket -> website
```

| Folder | What is in it |
|---|---|
| `pipeline/` | Downloads AEMO's files, keeps only the three batteries, works out the start-up facts |
| `battery/` | The virtual battery, its CAN message file (`virtual_battery.dbc`) and the sender |
| `monitor/` | The diagnoser, the listener and the ticket writer |
| `blindtest/` | Practice runs and the blind test |
| `tests/` | Automatic checks |
| `docs/` | The website, with saved results |

**The four checks**, all in `monitor/diagnose.py`:

- **Pump:** runs a healthy cooling loop alongside, fed with the measured current. Warns when the real cells are 1.2 degrees hotter than it predicts.
- **Weak cell:** for each cell, fits how far it dips below its neighbours per amp. Warns at 20% extra resistance.
- **Inverter:** power is asked for and none arrives for 60 seconds.
- **Communications:** a sender is silent for 30 seconds.

A score must stay above its limit for 20 seconds. The limits were set on practice runs with other random seeds. After that the fault sizes were made milder and the limits were left alone. The blind set was run once.

## Run it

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

WSL has no CAN driver by default, so the two programs talk over python-can's `udp_multicast` interface. It is a **virtual CAN bus**: real CAN frames, carried over the local network instead of a wire. A bench clock message closes each step, so eight hours can play in under half a minute.

## Limits

- 5-minute history comes as monthly files, because AEMO's daily copies only go back a year. 4-second data is taken by the day.
- Public 4-second data for the start-up months is no longer available, so the Response screen shows late November and December 2026.
- 4-second readings that AEMO does not flag as good are left out. An early version counted frozen readings as sudden drops.
- Energy efficiency is estimated from 5-minute readings.
- The diagnoser knows four faults, one at a time.
- Public data shows what a battery did, not why. Nothing here says a real site was faulty.
- The virtual battery's size, physics values and CAN messages are made up for this project and copy no manufacturer's design.

Real readings: AEMO, [NEMweb](https://nemweb.com.au). Code: MIT licence.

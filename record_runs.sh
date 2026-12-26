#!/usr/bin/env bash
# Records the ten runs shown on the website. Run it inside Ubuntu (WSL).
# Seeds are simply 1 to 10. No run was dropped or swapped for a nicer one.
set -e
PY=${PY:-python3}
mkdir -p docs/data/runs
kinds=(pump weak_cell inverter comms none pump weak_cell inverter comms none)
record() {
  "$PY" -m monitor.listener --port $((43200 + $1)) --number "$1" --out "docs/data/runs/$1.json" &
  local listener=$!
  sleep 2
  "$PY" -m battery.sender --port $((43200 + $1)) --seed "$1" --fault "${kinds[$1 - 1]}"
  wait $listener
}
for n in ${RUNS:-1 2 3 4 5 6 7 8 9 10}; do record "$n" & done
wait

from datetime import datetime, timedelta

import numpy as np
import pytest

from battery.can_link import to_frames
from battery.model import DT, Battery, resting_voltage
from monitor.diagnose import Diagnoser
from monitor.ticket import write_ticket
from pipeline.analyse import held_output, startup, sudden_drops


def test_short_spike_is_not_a_level():
    mw = np.zeros(50)
    mw[10:16] = 200                       # six readings: 25 minutes
    assert held_output(mw).max() == 0
    mw[30:37] = -100                      # seven readings: half an hour, charging
    assert held_output(mw).max() == 100


def test_startup_on_a_made_up_battery():
    t0 = datetime(2025, 1, 1)
    times = [t0 + timedelta(minutes=5 * i) for i in range(288 * 10)]
    mw = np.zeros(len(times))
    for day, level in ((1, 50), (2, 100), (6, 150), (8, 200)):
        mw[288 * day:288 * day + 12] = level
    r = startup(times, mw)
    assert r["days_to_full"] == pytest.approx(7.0, abs=0.1)
    assert [s["days"] for s in r["stages"]] == pytest.approx([0, 1, 4, 2], abs=0.1)
    assert r["pause"]["days"] == pytest.approx(4, abs=0.1)
    assert r["active_days"] == 4


def test_drop_found_only_when_target_is_steady():
    plan = np.full(200, 150.0)
    mw = plan.copy()
    mw[100:] = 20
    assert len(sudden_drops("d", mw, plan)) == 1
    assert sudden_drops("d", mw, mw) == []
    away = np.full(200, 150.0)
    away[100:] = 20
    assert sudden_drops("d", away, np.full(200, 20.0)) == []   # returning to its path


def test_energy_books_balance():
    """Charge taken out must match current times time."""
    b = Battery(11)
    start, amp_seconds = b.soc, 0.0
    for _ in range(1800):
        b.step()
        amp_seconds += b.power * 1000 / (resting_voltage(b.soc) * 372) / 6 * DT
    assert start - b.soc == pytest.approx(amp_seconds / 3600 / 280, abs=0.002)


@pytest.mark.parametrize("kind", ["pump", "weak_cell", "inverter", "comms", "none"])
def test_clear_fault_is_named(kind):
    b, d = Battery(21, kind), Diagnoser()
    b.fault.size = {"pump": 1.0, "weak_cell": 1.5}.get(kind, b.fault.size)
    for i in range(int(6 * 3600 / DT)):
        for frame in to_frames(b.step(), i):
            d.listen(frame)
    if kind == "none":
        assert d.alarm is None
    else:
        assert d.alarm.cause == kind and d.alarm.t > b.fault.start
        assert write_ticket(d.alarm, 1)["checks"]

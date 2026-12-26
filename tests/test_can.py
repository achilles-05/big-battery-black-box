import pytest

from battery.can_link import DBC, PACKERS, from_frame, to_frames
from battery.model import Battery


def test_fast_packing_matches_cantools():
    bat = Battery(3, "weak_cell")
    for i in range(300):
        for frame in to_frames(bat.step(), i):
            m = DBC.get_message_by_frame_id(frame.arbitration_id)
            _, mine = from_frame(frame)
            theirs = m.decode(bytes(frame.data))
            assert mine == pytest.approx(theirs)
            assert m.encode(theirs) == bytes(frame.data)


def test_every_message_has_a_packer():
    assert {p.name for p in PACKERS} == {m.name for m in DBC.messages}


def test_silent_sender_sends_nothing():
    r = Battery(1).step()
    r["silent"] = {"BMS"}
    assert {from_frame(f)[0] for f in to_frames(r, 0)} == {"PCS", "TMS", "BENCH"}

"""Program 1 of 2: the virtual battery. Sends its readings on a virtual CAN bus.

    python -m battery.sender --seed 1 --fault pump --port 43113

The bus is python-can's "udp_multicast" interface: real CAN frames carried over
the local network, because WSL has no CAN driver by default.
"""
import argparse
import time

import can

from battery.can_link import to_frames
from battery.model import DT, Battery

GROUP = "239.74.163.2"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seed", type=int, required=True)
    a.add_argument("--fault", default="none")
    a.add_argument("--port", type=int, default=43113)
    a.add_argument("--hours", type=float, default=8)
    a.add_argument("--rate", type=float, default=600, help="steps per second")
    a = a.parse_args()
    battery = Battery(a.seed, a.fault)
    with can.Bus(interface="udp_multicast", channel=GROUP, port=a.port, hop_limit=0) as bus:
        begin = time.monotonic()
        for i in range(int(a.hours * 3600 / DT)):
            for frame in to_frames(battery.step(), i):
                bus.send(frame)
            wait = begin + i / a.rate - time.monotonic()
            if wait > 0:
                time.sleep(wait)


if __name__ == "__main__":
    main()

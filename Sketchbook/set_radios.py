#!/usr/bin/env python3
"""
Created by OpenAI GPT-6 (Codex) on 2026-12-23. This code was generated
by AI and likely has not been reviewed by a human.

Configure a Holybro SiK V3 radio pair for an RTCM link.

Requires Python 3.9+ and pyserial 3.5. Attach both antennas before power.
Use two USB adapters for new or unpaired radios. With --remote, connect
only the first adapter and power the already linked second radio.

    python3 set_radios.py --netid 146 --max-window 131  # preview both USB radios
    python3 set_radios.py --netid 26 --apply  # independent pair on network 26
    python3 set_radios.py --netid 146 --remote         # preview via AT and RT
    python3 set_radios.py --netid 146 --remote --apply

NETID defaults to 25. Always specify your desired network ID.
--max-window sets S15 on both radios in milliseconds (default 131).
Command mode briefly interrupts telemetry. Stop all other serial clients.
Only --apply changes settings. EEPROM writes are separate on each radio.
If interrupted, reconnect both directly by USB and rerun the preview.
"""

import argparse
from contextlib import ExitStack
import os
import re
import sys
import time

import serial


# S-register values used by RFD SiK 2.0. Preserve RF band, power and duty cycle.
TARGET = {"SERIAL_SPEED": 57, "AIR_SPEED": 128, "NETID": 25, "ECC": 0,
          "MAVLINK": 0, "OPPRESEND": 0, "RTSCTS": 0, "MAX_WINDOW": 131}
LINK_KEYS = ("MIN_FREQ", "MAX_FREQ", "NUM_CHANNELS", "MANCHESTER")
BAUD = 57600
REGISTER = re.compile(r"S(\d+):\s*([A-Z0-9_]+)\s*=\s*(\d+)")


class Radio:
    def __init__(self, port, remote=False):
        self.in_command = False
        self.port = port
        self.prefix = "RT" if remote else "AT"
        self.label = "remote" if remote else port.name

    def receive(self, seconds):
        end = time.monotonic() + seconds
        data = bytearray()
        while time.monotonic() < end:
            data.extend(self.port.read(self.port.in_waiting or 1))
        return bytes(data)

    def enter(self):
        time.sleep(1.2)
        self.port.reset_input_buffer()
        self.port.write(b"+++")
        self.port.flush()
        reply = self.receive(1.5)
        # A binary RTCM burst may precede OK without a line break.
        if not reply.rstrip().endswith(b"OK"):
            raise RuntimeError(f"{self.label} did not acknowledge +++. Check baud and wiring.")

        self.in_command = True

    def leave(self):
        try:
            if self.in_command and self.port.is_open:
                self.port.write(b"ATO\r")
                self.port.flush()
                self.in_command = False
        except serial.SerialException as exc:
            print(f"{self.label} could not exit command mode: {exc}", file=sys.stderr)

    def send(self, suffix):
        self.port.write((self.prefix + suffix + "\r").encode("ascii"))
        self.port.flush()

    def query(self, suffix):
        self.port.reset_input_buffer()
        self.send(suffix)
        return self.receive(1.8 if self.prefix == "RT" else 0.6).decode("ascii", "replace")

    def acknowledge(self, suffix):
        if "OK" not in self.query(suffix).splitlines():
            raise RuntimeError(f"{self.label} did not acknowledge {self.prefix}{suffix}")

    def identify(self):
        identity = self.query("I")
        if "SiK" not in identity:
            raise RuntimeError(f"{self.label} did not identify as a SiK radio. Check the link.")
        print(self.label, next(line for line in identity.splitlines() if "SiK" in line))

    def read_register(self, index):
        """Accept only a complete numeric reply, never a partial last line."""
        for _ in range(3):
            reply = self.query(f"S{index}?")
            values = [line.strip() for line in reply.splitlines(keepends=True)
                      if line.endswith(("\r", "\n")) and line.strip().isdigit()]
            if len(values) == 1:
                return int(values[0])
        raise RuntimeError(f"{self.label} incomplete S{index} readback")

    def settings(self):
        for _ in range(3):
            # RTI5 can end mid-value (e.g. MAX_WINDOW=13 instead of 131).
            lines = self.query("I5").splitlines(keepends=True)
            entries = [REGISTER.fullmatch(line.strip()) for line in lines
                       if line.endswith(("\r", "\n"))]
            records = [m.groups() for m in entries if m]
            config = {name: (int(index), int(value)) for index, name, value in records}
            indexes = {index for index, value in config.values()}
            if len(records) != len(config) or len(config) != len(indexes):
                continue
            if (self.prefix == "RT" and indexes == set(range(15))
                    and "MAX_WINDOW" not in config):
                # Both supported HM-TRP versions use S15 for MAX_WINDOW.
                config["MAX_WINDOW"] = (15, self.read_register(15))
                indexes.add(15)
                print("Remote RTI5 incomplete. Read MAX_WINDOW directly via RTS15?.")
            if (config.get("MAX_WINDOW", (None,))[0] == 15
                    and set(range(16)) <= indexes
                    and (set(TARGET) | set(LINK_KEYS)) <= config.keys()
                    and config.get("FORMAT", (None,))[0] == 0):
                return config
        raise RuntimeError(f"{self.label} incomplete or unsupported SiK parameter list")

    def verify(self, expected):
        actual = self.settings()
        if actual != expected:
            diff = sorted(k for k in actual.keys() | expected.keys()
                          if actual.get(k) != expected.get(k))
            raise RuntimeError(f"{self.label} readback mismatch: {', '.join(diff)}")


def network_id(value):
    netid = int(value)
    if not 0 <= netid <= 255:
        raise argparse.ArgumentTypeError("NETID must be between 0 and 255")
    return netid


def max_window(value):
    milliseconds = int(value)
    if not 1 <= milliseconds <= 131:
        raise argparse.ArgumentTypeError("MAX_WINDOW must be between 1 and 131 ms")
    return milliseconds


def configure(args):
    profile = dict(TARGET, NETID=args.netid, MAX_WINDOW=args.max_window)
    paths = [args.port] if args.remote else [args.port, args.second or "/dev/ttyUSB1"]
    if len(paths) == 2 and os.path.samefile(*paths):
        raise ValueError("Both paths point to the same device")
    with ExitStack() as stack:
        ports = [stack.enter_context(serial.Serial(path, args.baud, timeout=0.05,
                 write_timeout=2, exclusive=True)) for path in paths]
        direct = [Radio(port) for port in ports]
        first = direct[0]
        other = Radio(ports[0], remote=True) if args.remote else direct[1]
        pair = (other, first)  # Save and reboot the remote end first.
        for radio in direct:
            radio.enter()
            stack.callback(radio.leave)

        current, desired = {}, {}
        for radio in pair:
            radio.identify()
            current[radio] = radio.settings()
            desired[radio] = current[radio].copy()
            for name, target in profile.items():
                index, old = current[radio][name]
                if index == 0:
                    raise ValueError("Unexpected register mapping")
                desired[radio][name] = (index, target)
                print(f"  S{index} {name}: {old}" + (f" -> {target}" if old != target else ""))
        for key in LINK_KEYS:
            if current[first][key][1] != current[other][key][1]:
                raise ValueError(f"Radios disagree on {key}. Check band and hopping settings.")

        if not args.apply:
            print("Preview only. Run again with --apply to save and verify.")
            return

        for radio in pair:
            for name in profile:
                index, target = desired[radio][name]
                if current[radio][name][1] != target:
                    radio.acknowledge(f"S{index}={target}")
            radio.verify(desired[radio])
        for radio in pair:
            radio.acknowledge("&W")
            print(f"{radio.label} saved to EEPROM")
        for radio in pair:
            radio.send("Z")  # Reset may not return OK.
            if radio in direct:
                radio.in_command = False
            time.sleep(1)
        time.sleep(7)
        for port in ports:
            port.baudrate = BAUD
        if not args.remote:
            other.enter()
            other.verify(desired[other])
            other.leave()
        first.enter()
        first.verify(desired[first])
        if not args.remote:
            print("Both USB radios verified independently after reboot.")
        peer = Radio(ports[0], remote=True)
        peer.verify(desired[other])
        print("Verified both configurations after reboot and received a remote RTI5 reply.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", default="/dev/ttyUSB0", help="first radio (default /dev/ttyUSB0)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--second", help="second USB radio (default /dev/ttyUSB1)")
    mode.add_argument("--remote", action="store_true", help="use the first radio's RF link for the peer")
    parser.add_argument("--baud", type=int, default=BAUD, help="current USB baud rate (default 57600)")
    parser.add_argument("--netid", type=network_id, default=TARGET["NETID"],
                        help="target SiK network ID for both radios (0-255, default 25)")
    parser.add_argument("--max-window", type=max_window, default=TARGET["MAX_WINDOW"],
                        metavar="MS", help="maximum transmit window for both radios (1-131 ms, default 131)")
    parser.add_argument("--apply", action="store_true", help="write both EEPROMs, reboot and verify")
    args = parser.parse_args()
    try:
        configure(args)
    except (OSError, ValueError, RuntimeError, KeyboardInterrupt) as exc:
        print(f"Stopped: {exc or 'interrupted'}", file=sys.stderr)
        if args.apply:
            print("Pair not verified. Check each radio over USB before retrying.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

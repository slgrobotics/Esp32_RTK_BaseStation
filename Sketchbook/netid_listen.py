#!/usr/bin/env python3
"""
Created by OpenAI GPT-6 (Codex) on 2026-12-24. This code was generated
by AI and likely has not been reviewed by a human.

Listen for serial payloads delivered by one SiK radio.

Run from Sketchbook with pySerial installed and the serial port free.
Without a NETID the script only reads the port. Reports go to stderr.
Use -v for a timestamped hex dump of every byte on stdout.

    python3 netid_listen.py
    python3 netid_listen.py -v --seconds 30
    python3 netid_listen.py 26 --seconds 120
    python3 netid_listen.py --netid 26 -v
    python3 netid_listen.py --restore

Stop with Ctrl+C or set --seconds. Changing S3 requires saving the local
configuration and rebooting twice. Start with saved settings. The script
verifies the original settings after restoring them. If power or USB fails,
reconnect the same radio and run --restore using the same port and baud.

Use only on networks you are authorized to monitor. The radio can transmit
link management packets. Silence cannot rule out idle or incompatible peers.
Traffic can include the known base. This does not count or identify radios.
"""

import argparse
from contextlib import redirect_stdout
import json
import math
from pathlib import Path
import signal
import sys
import time

import serial
from set_radios import Radio, network_id


def report(message):
    print(message, file=sys.stderr, flush=True)


def positive(value):
    n = float(value)
    if not math.isfinite(n) or n <= 0:
        raise argparse.ArgumentTypeError("expected a positive duration")
    return n


def listen(port, args, stopped, *, expect_echo=False):
    start = previous = time.monotonic()
    deadline = start + args.seconds if args.seconds else math.inf
    total = prior = 0
    report("Listening. Press Ctrl+C to stop.")
    try:
        while not stopped() and time.monotonic() < deadline:
            if expect_echo:
                # pySerial collects split USB reads up to the port timeout.
                # Read only the echo length so the first payload stays intact.
                expect_echo = False
                echo = b"ATO\r\n"
                data = port.read(len(echo))
                if data == echo:
                    continue
            else:
                data = port.read(port.in_waiting or 1)
            now = time.monotonic()
            total += len(data)
            if data and args.verbose:
                print(f"{now-start:10.3f}s  {data.hex(' ')}", flush=True)
            if now - previous >= args.interval:
                report(f"{now-start:.1f}s  RX {total-prior} bytes  "
                       f"{(total-prior)/(now-previous):.1f} B/s  total {total} bytes")
                previous, prior = now, total
    finally:
        elapsed = time.monotonic() - start
        report(f"Total RX {total} bytes in {elapsed:.1f}s "
               f"({total/max(elapsed, 0.001):.1f} B/s)")


def snapshot(radio):
    if not radio.in_command:
        radio.enter()
    with redirect_stdout(sys.stderr):
        radio.identify()
    config = radio.settings()
    if config.get("NETID", (None,))[0] != 3:
        raise RuntimeError("Unexpected S3 mapping")
    return config


def switch(radio, expected):
    target = expected["NETID"][1]
    report(f"Saving local NETID {target} and rebooting...")
    radio.acknowledge(f"S3={target}")
    radio.verify(expected)
    radio.acknowledge("&W")
    radio.send("Z")
    radio.in_command = False
    time.sleep(4)
    radio.enter()
    radio.verify(expected)
    report(f"Verified local NETID {target} and all other registers after reboot.")


def restore(radio, original, state):
    try:
        current = snapshot(radio)
        if dict(current, NETID=original["NETID"]) != original:
            raise RuntimeError("Other registers differ from the saved radio profile")
        switch(radio, original)
        state.unlink()
    except Exception:
        report(f"Restoration unverified. Original NETID {original['NETID'][1]}. "
               f"Reconnect this radio and use --restore. Backup: {state}")
        raise


def run(args, stopped):
    with serial.Serial(args.port, args.baud, timeout=0.1, write_timeout=2,
                       exclusive=True) as port:
        if args.netid is None and not args.restore:
            listen(port, args, stopped)
            return
        # Bind recovery to the USB identity, even if Linux renumbers ttyUSB.
        path = Path(args.port).resolve()
        alias = next((p for p in Path("/dev/serial/by-id").glob("*")
                      if p.resolve() == path), path)
        state = Path.home() / ".local/state/netid_listen" / (alias.name + ".json")
        radio = Radio(port)
        try:
            if args.restore:
                original = {k: tuple(v) for k, v in json.loads(state.read_text()).items()}
                restore(radio, original, state)
                return
            if state.exists():
                raise RuntimeError(f"Unresolved backup {state}. Use --restore first.")
            original = snapshot(radio)
            old = original["NETID"][1]
            report(f"Original local NETID {old}")
            if stopped():
                return
            if old == args.netid:
                radio.leave()
                listen(port, args, stopped, expect_echo=True)
                return
            state.parent.mkdir(parents=True, exist_ok=True)
            with state.open("x") as out:
                json.dump(original, out)
            try:
                switch(radio, dict(original, NETID=(3, args.netid)))
                radio.leave()
                if not stopped():
                    listen(port, args, stopped, expect_echo=True)
            finally:
                restore(radio, original, state)
        finally:
            radio.leave()


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("network", nargs="?", type=network_id, metavar="NETID")
    parser.add_argument("--netid", type=network_id, help="temporary local NETID (0-255)")
    parser.add_argument("--restore", action="store_true", help="recover an interrupted change")
    parser.add_argument("--port", default="/dev/ttyUSB0", help="default /dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=57600, help="local UART rate (default 57600)")
    parser.add_argument("--seconds", type=positive, help="listening time, default until Ctrl+C")
    parser.add_argument("--interval", type=positive, default=5, help="summary interval in seconds (default 5)")
    parser.add_argument("-v", "--verbose", action="store_true", help="print all received bytes in hex")
    args = parser.parse_args()
    if sum((args.network is not None, args.netid is not None, args.restore)) > 1:
        parser.error("choose one of NETID, --netid or --restore")
    if args.baud <= 0:
        parser.error("baud must be positive")
    if args.network is not None:
        args.netid = args.network
    # Defer interruption during EEPROM writes and restoration.
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        run(args, lambda: stopping)
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        report(f"Stopped: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

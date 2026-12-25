#!/usr/bin/env python3
"""
Created by OpenAI GPT-6 (Codex) on 2026-12-23. This code was generated
by AI and likely has not been reviewed by a human.

Verify communication between two SiK radios without changing their settings.

Run from Sketchbook with pySerial installed and both antennas attached.
Close serial monitors and use an isolated pair. The default test prints
both configurations and sends numbered packets both ways for five minutes.

    python3 test_radios.py
    python3 test_radios.py --seconds 60
    python3 test_radios.py --size-sweep --trials 30
    python3 test_radios.py --remote --seconds 30
    python3 test_radios.py --loopback --seconds 60

The size sweep tests 1 to 1024 bytes in each direction. USB1 can be
a TTL adapter connected to the peer UART. Only USB0 issues SiK commands.
The table counts exact, short, empty and other responses by size.

With only USB0 connected, --remote measures diagnostic replies from a
powered peer. For payload echo with --loopback, disconnect other UART
devices and bridge the powered peer's TTL TX and RX pins with power off
before powering it back up. A plain powered radio does not echo payloads.

A clean run reports PASS with zero missing or damaged packets. Timed modes
include delivery, throughput, delay and longest silence. Exit status 1
means a traffic anomaly, 2 means setup or serial error, 130 means interrupted.
"""

import argparse
from contextlib import ExitStack
import math
import os
import re
import secrets
import select
import statistics
import sys
import time

import serial
from set_radios import Radio


def inspect_radio(radio):
    radio.identify()
    settings = radio.settings()
    for key, (index, value) in sorted(settings.items(), key=lambda item: item[1]):
        print(f"  S{index} {key}={value}")
    print(radio.query("I7").strip())
    return settings


class Stream:
    def __init__(self, source, sink, tag, start):
        self.source, self.sink = source, sink
        self.name = f"{source.name} -> {sink.name}"
        self.prefix = b"SIK-" + tag + b"-"
        self.start = self.last = start
        self.gap = 0
        self.sent = []
        self.seen = set()
        self.delays = []
        self.errors = self.duplicates = self.received_bytes = 0
        self.buffer = bytearray()

    def packet(self, seq):
        # Printable, fixed size, no SiK escape sequence or embedded newline.
        return self.prefix + b"%08x-" % seq + b"0123456789ABCDEF" * 3 + b"\n"

    def send(self):
        packet = self.packet(len(self.sent))
        stamp = time.monotonic()
        if self.source.write(packet) != len(packet):
            raise RuntimeError("Short serial write")
        self.sent.append(stamp)

    def receive(self):
        chunk = self.sink.read(self.sink.in_waiting or 1)
        if not chunk:
            return
        self.buffer.extend(chunk)
        while b"\n" in self.buffer:
            end = self.buffer.index(10) + 1
            line = bytes(self.buffer[:end])
            del self.buffer[:end]
            pos = line.rfind(self.prefix)
            if pos != 0:
                self.errors += 1
                if pos < 0:
                    continue
                line = line[pos:]
            try:
                seq = int(line[len(self.prefix):len(self.prefix)+8], 16)
            except ValueError:
                self.errors += 1
                continue
            if not 0 <= seq < len(self.sent) or line != self.packet(seq):
                self.errors += 1
                continue
            if seq in self.seen:
                self.duplicates += 1
                continue
            now = time.monotonic()
            self.seen.add(seq)
            self.delays.append(now - self.sent[seq])
            self.gap = max(self.gap, now - self.last)
            self.last = now
            self.received_bytes += len(line)
        if len(self.buffer) > 4096:
            self.buffer.clear()
            self.errors += 1

    def report(self, duration):
        sent, good = len(self.sent), len(self.seen)
        bad = self.errors + bool(self.buffer)
        missing = sent - good
        gap = max(self.gap, self.start + duration - self.last)
        print(f"{self.name}: sent={sent} valid={good} missing={missing} "
              f"loss={100*missing/max(sent,1):.2f}% duplicates={self.duplicates} "
              f"malformed/unexpected={bad} valid bytes/s={self.received_bytes/duration:.1f} "
              f"longest silence={gap:.3f}s")
        delays(self.delays)
        return bool(sent and not (missing or bad or self.duplicates))


def delays(samples):
    if samples:
        p95 = sorted(samples)[math.ceil(.95 * len(samples)) - 1]
        print(f"  Delay ms: mean={statistics.mean(samples)*1000:.1f} "
              f"p95={p95*1000:.1f} max={max(samples)*1000:.1f}")


def traffic(ports, seconds):
    time.sleep(.4)
    for port in ports:
        port.reset_input_buffer()
    start = time.monotonic()
    streams = [Stream(port, ports[-1-i], secrets.token_hex(5).encode(), start)
               for i, port in enumerate(ports)]
    print("Payload test at 5 packets/s per direction. Delay is",
          "round-trip." if len(ports) == 1 else "one-way, including USB.")
    finish = start + seconds
    next_send, progress = start, start + 60
    try:
        while True:
            now = time.monotonic()
            if now >= finish + 1:
                break
            if now >= next_send and now < finish:
                for stream in streams:
                    stream.send()
                next_send = round(next_send - start + .2, 6) + start
                if next_send <= now:
                    next_send = now + .2
            if now >= progress and progress <= finish:
                print(f"{now-start:.0f}s valid/sent:", *(f"{len(s.seen)}/{len(s.sent)}" for s in streams), flush=True)
                progress += 60
            deadline = next_send if next_send < finish else finish + 1
            ready = select.select(ports, [], [], max(0, deadline-time.monotonic()))[0]
            for stream in streams:
                if stream.sink in ready:
                    stream.receive()
    finally:
        duration = max(.001, min(seconds, time.monotonic()-start))
        results = [s.report(duration) for s in streams]
    return all(results)


def diagnostics(peer, seconds):
    print("Powered peer test using RTI7. No payload echo required.", flush=True)
    start = last = time.monotonic()
    progress = start + 60
    sent, samples, longest = 0, [], 0
    try:
        while time.monotonic() - start < seconds:
            stamp = time.monotonic()
            sent += 1
            peer.port.reset_input_buffer()
            peer.send("I7")
            response = bytearray()
            while time.monotonic() - stamp < 1.8:
                response.extend(peer.port.read(peer.port.in_waiting or 1))
                if re.search(rb"RSSI:.*noise:.*pkts:.*rxe=\d+.*[\r\n]", response):
                    now = time.monotonic()
                    samples.append(now - stamp)
                    longest = max(longest, now-last)
                    last = now
                    break
            if time.monotonic() >= progress:
                print(f"Remote replies {len(samples)}/{sent}", flush=True)
                progress += 60
            time.sleep(max(0, min(start+seconds, stamp+2)-time.monotonic()))
    finally:
        print(f"RTI7 requests={sent} replies={len(samples)} missing={sent-len(samples)} "
              f"loss={100*(sent-len(samples))/max(sent,1):.2f}% "
              f"longest silence={max(longest,time.monotonic()-last):.3f}s")
        delays(samples)
    return sent == len(samples) and sent > 0


SWEEP_SIZES = (1, 16, 32, 64, 128, 192, 224, 240, 250, 255, 256, 300, 512, 850, 1024)


def size_sweep(ports, trials):
    """Send isolated bursts in alternating directions. Never echo received data."""
    time.sleep(.5)
    for port in ports:
        port.reset_input_buffer()
    print(f"Size sweep: {trials} trials per size per direction", flush=True)
    print("A =", ports[0].name, " B =", ports[1].name)
    print("Bytes Direction  Exact  Short Empty Other  Burst loss   RX/TX bytes  Mean ms")
    totals = [0, 0]
    for size in SWEEP_SIZES:
        results = [[], []]
        # Include UART serialization time and allow for SiK scheduling and USB.
        window = .25 + size * 10 / ports[0].baudrate
        for _ in range(trials):
            for direction in (0, 1):
                source, sink = ports[direction], ports[1-direction]
                # Exact wire size, no delimiters or SiK +++ escape sequence.
                payload = secrets.token_bytes(size).replace(b"+", b"-")
                start = time.monotonic()
                if source.write(payload) != size:
                    raise RuntimeError(f"Short write on {source.name}")
                received = bytearray()
                elapsed = 0
                while (remaining := start + window - time.monotonic()) > 0:
                    if not select.select([sink], [], [], remaining)[0]:
                        break
                    chunk = sink.read(sink.in_waiting or 1)
                    if not chunk:
                        raise RuntimeError(f"No data on readable port {sink.name}")
                    elapsed = time.monotonic() - start
                    received.extend(chunk)
                results[direction].append((len(received), received == payload, elapsed))
        for direction, samples in enumerate(results):
            valid = [dt for n, ok, dt in samples if ok]
            good = len(valid)
            totals[direction] += good
            short = sum(0 < n < size for n, _, _ in samples)
            empty = sum(n == 0 for n, _, _ in samples)
            other = trials - good - short - empty
            rx = sum(n for n, _, _ in samples)
            mean = f"{statistics.mean(valid)*1000:.1f}" if valid else "-"
            label = ("A->B", "B->A")[direction]
            print(f"{size:5} {label:>9} {good:6} {short:6} {empty:5} {other:5} "
                  f"{100*(trials-good)/trials:10.2f}% {rx:7}/{size*trials:<7} {mean:>7}",
                  flush=True)
    expected = trials * len(SWEEP_SIZES)
    print(f"Exact bursts A->B {totals[0]}/{expected}, B->A {totals[1]}/{expected}")
    return totals == [expected, expected]


def run(args):
    paths = [args.port]
    if not (args.remote or args.loopback):
        paths.append(args.second or "/dev/ttyUSB1")
        if os.path.samefile(*paths):
            raise ValueError("Both paths point to the same device")
    with ExitStack() as stack:
        ports = [stack.enter_context(serial.Serial(path, args.baud, timeout=.03,
                 write_timeout=1, exclusive=True)) for path in paths]
        # USB1 may be a TTL adapter. Query the remote via USB0 in sweep mode.
        radios = [Radio(p) for p in (ports[:1] if args.size_sweep else ports)]
        for radio in radios:
            radio.enter()
            stack.callback(radio.leave)
        first = inspect_radio(radios[0])
        peer = radios[1] if len(radios) == 2 else Radio(ports[0], remote=True)
        second = inspect_radio(peer)
        # Radio.settings recovers truncated RTI5 replies before comparison.
        if first["MAX_WINDOW"] != second["MAX_WINDOW"]:
            print(f"Warning: MAX_WINDOW differs (local {first['MAX_WINDOW'][1]}, "
                  f"peer {second['MAX_WINDOW'][1]})", file=sys.stderr)
        for key in ("NETID", "AIR_SPEED", "ECC", "MIN_FREQ", "MAX_FREQ", "NUM_CHANNELS", "MANCHESTER"):
            if first[key][1] != second[key][1]:
                raise ValueError(f"Link setting mismatch: {key}")
        if args.size_sweep:
            radios[0].leave()
            return size_sweep(ports, args.trials)
        print(f"Requested duration {args.seconds:g}s", flush=True)
        if args.remote:
            return diagnostics(peer, args.seconds)
        for radio in radios:
            radio.leave()
        return traffic(ports, args.seconds)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", "--duration", type=float, help="timed test duration in seconds (default 300)")
    parser.add_argument("--port", default="/dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=57600)
    parser.add_argument("--size-sweep", action="store_true", help="test 15 burst sizes on two ports")
    parser.add_argument("--trials", type=int, help="bursts per size per direction (default 30)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--second", help="second port (default /dev/ttyUSB1)")
    mode.add_argument("--remote", action="store_true", help="powered peer diagnostic replies")
    mode.add_argument("--loopback", action="store_true", help="remote UART TX-RX jumper")
    args = parser.parse_args()
    if args.size_sweep:
        if args.remote or args.loopback or args.seconds is not None:
            parser.error("--size-sweep uses two ports and --trials instead of a duration")
        if args.trials is None:
            args.trials = 30
        if args.trials < 1:
            parser.error("--trials must be positive")
    elif args.trials is not None:
        parser.error("--trials requires --size-sweep")
    if args.seconds is None:
        args.seconds = 300
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("Specify a positive finite duration")
    try:
        ok = run(args)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

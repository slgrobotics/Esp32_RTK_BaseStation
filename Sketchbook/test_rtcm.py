#!/usr/bin/env python3
"""
Created by OpenAI GPT-6 (Codex) on 2026-12-24. This code was generated
by AI and likely has not been reviewed by a human.

Check the RTCM3 stream received through a USB radio.

Install pySerial, close other serial clients and connect the receiving radio.
Run from Sketchbook with the base transmitting. The default is 30 minutes
at 57600 baud on /dev/ttyUSB0. No radio commands are sent.

    python3 test_rtcm.py
    python3 test_rtcm.py --port /dev/ttyUSB1 --baud 57600 --minutes 5

Each full minute should contain 312 valid frames and 60 epochs with all
four MSM7 types. The final report estimates losses from the base schedule.
A partial first or last epoch can affect counts. Silence includes USB outages.
Each run saves stream.bin, frames.tsv, minutes.txt and summary.txt in a new
directory under ~/radio-captures. Ctrl-C saves a partial report. Exit codes
are 0 for a complete schedule, 1 for anomalies, 2 for setup errors and 130
for interruption.
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import time

import serial


MSM = {1077: "GPS", 1087: "GLONASS", 1097: "Galileo", 1127: "BeiDou"}
PERIOD = {1005: 10, **dict.fromkeys(MSM, 1), 1230: 10, 4072: 1}
DAY = 86400000


def crc24q(data):
    crc = 0
    for byte in data:
        crc ^= byte << 16
        for _ in range(8):
            crc <<= 1
            if crc & 0x1000000:
                crc ^= 0x1864CFB
    return crc


class Decoder:
    """Keep split frames across reads and resynchronize after a failed CRC."""

    def __init__(self):
        self.buffer = bytearray()
        self.offset = self.bad = 0

    def feed(self, data, final=False):
        self.buffer.extend(data)
        b = self.buffer
        pos = 0
        while pos < len(b):
            pos = b.find(b'\xd3', pos)
            if pos < 0:
                pos = len(b)
                break
            if len(b) - pos < 3:
                break
            length = int.from_bytes(b[pos+1:pos+3], 'big')
            if not 2 <= length <= 1023:
                pos += 1
                continue
            end = pos + length + 6
            if end > len(b):
                if not final:
                    break
                pos += 1
                continue
            frame = b[pos:end]
            if crc24q(frame[:-3]) != int.from_bytes(frame[-3:], 'big'):
                self.bad += 1
                pos += 1
                continue
            yield self.offset + pos, frame
            pos = end
        del b[:pos]
        self.offset += pos


def gps_ms(kind, frame, leap):
    # Normalize each constellation's MSM time to GPS milliseconds of day.
    ms = int.from_bytes(frame[6:10], 'big') >> 2
    if kind == 1087:
        ms = (ms & 0x7ffffff) - 3 * 3600000 + leap * 1000
    elif kind == 1127:
        ms += 14000
    return ms % DAY


class Monitor:
    def __init__(self, folder, frames, leap):
        self.folder, self.frames, self.leap = folder, frames, leap
        self.decoder = Decoder()
        self.counts, self.subtypes = Counter(), Counter()
        self.epochs = defaultdict(set)
        self.window = Counter()
        self.seen = set()
        self.size = self.previous_size = self.previous_bad = self.disconnects = 0
        self.last = self.gap = self.longest = self.boundary = 0

    def feed(self, data, elapsed, final=False):
        self.size += len(data)
        for offset, frame in self.decoder.feed(data, final):
            kind = int.from_bytes(frame[3:5], 'big') >> 4
            field = int.from_bytes(frame[4:6], 'big') & 4095
            epoch = -1
            if kind == 4072:
                self.subtypes[field] += 1
            elif kind in MSM and len(frame) >= 13:
                epoch = gps_ms(kind, frame, self.leap)
                # Separate station IDs and unwrap midnight for long captures.
                if self.epochs:
                    prior = next(reversed(self.epochs))[1]
                    epoch += round((prior - epoch) / DAY) * DAY
                key = field, epoch
                self.epochs[key].add(kind)
                self.seen.add(key)
            self.counts[kind] += 1
            self.window[kind] += 1
            self.gap = max(self.gap, elapsed - self.last)
            self.last = elapsed
            print(f"{elapsed:.3f}", offset, len(frame), kind, field, epoch,
                  sep="\t", file=self.frames)

    def report(self, elapsed):
        self.gap = max(self.gap, elapsed - self.last)
        self.longest = max(self.longest, self.gap)
        complete = sum(len(self.epochs[key]) == 4 for key in self.seen)
        counts = " ".join(f"{k}={self.window[k]}" for k in sorted(PERIOD.keys() | self.window.keys()))
        line = (f"{elapsed/60:.2f} min | {self.size-self.previous_size} bytes | "
                f"{sum(self.window.values())} valid | {counts} | "
                f"complete={complete}/{len(self.seen)} observed, "
                f"~{round(elapsed-self.boundary)} expected | "
                f"CRC rejects={self.decoder.bad-self.previous_bad} | "
                f"max silence={self.gap:.3f}s | USB disconnects total={self.disconnects}")
        print(line, flush=True)
        with (self.folder / "minutes.txt").open("a") as out:
            print(line, file=out)
        self.frames.flush()
        self.previous_size, self.previous_bad = self.size, self.decoder.bad
        self.window.clear()
        self.seen.clear()
        self.boundary = elapsed
        self.gap = 0

    def finish(self, elapsed):
        self.feed(b'', elapsed, final=True)
        if elapsed > self.boundary or self.window:
            self.report(elapsed)
        expected = {k: round(elapsed / period) for k, period in PERIOD.items()}
        total = sum(expected.values())
        missing = sum(max(0, n - self.counts[k]) for k, n in expected.items())
        dist = Counter(map(len, self.epochs.values()))
        run = longest_run = 0
        for values in self.epochs.values():
            run = 0 if len(values) == 4 else run + 1
            longest_run = max(run, longest_run)
        lines = [f"Duration {elapsed:.2f}s, {self.size} bytes, "
                 f"{self.size/max(elapsed, 0.001):.1f} bytes/s",
                 f"Valid frames {sum(self.counts.values())}, expected ~{total}, "
                 f"estimated missing {missing} ({100*missing/max(total, 1):.2f}%)",
                 "Type   Valid  Expected  Missing"]
        for k in sorted(expected.keys() | self.counts.keys()):
            n = expected.get(k, 0)
            lines.append(f"{k:4} {self.counts[k]:7} {n:9} {max(0,n-self.counts[k]):8}  {MSM.get(k,'')}")
        lines.extend([f"4072 subtype counts {dict(self.subtypes)}",
                      f"Complete epochs {dist[4]}/{len(self.epochs)} observed, "
                      f"~{round(elapsed)} expected at 1 Hz",
                      f"Complete vs schedule {100*dist[4]/max(1,round(elapsed)):.2f}%, "
                      f"estimated absent epochs {max(0,round(elapsed)-len(self.epochs))}",
                      f"Longest run of incomplete observed epochs {longest_run}",
                      f"Epochs by constellation count {dict(dist)}",
                      f"CRC rejects {self.decoder.bad}, longest silence {self.longest:.3f}s, "
                      f"USB disconnects {self.disconnects}"])
        ok = (bool(dist[4]) and dist[4] == len(self.epochs) == round(elapsed)
              and not (missing or self.decoder.bad or self.disconnects))
        lines.append("PASS" if ok else "CHECK STREAM")
        result = "\n".join(lines) + "\n"
        (self.folder / "summary.txt").write_text(result)
        print(result, end="")
        return 0 if ok else 1


def capture(args, folder, raw, frames):
    port = Path(args.port).absolute()
    # Follow a USB serial number across re-enumeration where available.
    for alias in Path('/dev/serial/by-id').glob('*'):
        if alias.resolve() == port.resolve():
            port = alias
            break
    def connect():
        return serial.Serial(str(port), args.baud, timeout=0.05, exclusive=True)

    monitor = Monitor(folder, frames, args.leap_seconds)
    device = connect()
    duration = args.minutes * 60
    start = time.monotonic()
    interrupted = False
    print(f"{port} at {args.baud} baud, {duration}s, output {folder}", flush=True)
    try:
        while True:
            elapsed = time.monotonic() - start
            if elapsed >= duration:
                break
            if elapsed >= monitor.boundary + 60:
                raw.flush()
                monitor.report(monitor.boundary + 60)
            if device is None:
                try:
                    device = connect()
                    print(f"{elapsed:.2f}s reconnected", flush=True)
                except OSError:
                    time.sleep(0.25)
                    continue
            try:
                data = device.read(device.in_waiting or 1)
            except OSError as error:
                monitor.disconnects += 1
                print(f"{elapsed:.2f}s disconnected, retrying ({error})", flush=True)
                device.close()
                device = None
                monitor.feed(b'', elapsed, final=True)
                continue
            if data:
                raw.write(data)
                monitor.feed(data, min(duration, time.monotonic() - start))
    except KeyboardInterrupt:
        interrupted = True
        duration = time.monotonic() - start
    finally:
        if device is not None:
            device.close()
    raw.flush()
    status = monitor.finish(duration)
    return 130 if interrupted else status


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', default='/dev/ttyUSB0')
    parser.add_argument('--baud', type=int, default=57600)
    parser.add_argument('--minutes', type=int, default=30)
    parser.add_argument('--output', type=Path, default=Path.home() / 'radio-captures')
    parser.add_argument('--leap-seconds', type=int, default=18, help='GPS minus UTC for GLONASS epochs')
    args = parser.parse_args()
    if args.minutes <= 0 or args.baud <= 0:
        parser.error('minutes and baud must be positive')
    try:
        args.output.mkdir(parents=True, exist_ok=True)
        prefix = datetime.now(timezone.utc).strftime('rtcm-%Y%m%dT%H%M%SZ-')
        folder = Path(tempfile.mkdtemp(prefix=prefix, dir=args.output))
        with (folder/'stream.bin').open('wb') as raw, (folder/'frames.tsv').open('w') as frames:
            print("seconds\toffset\tlength\ttype\tstation_or_4072_subtype\tgps_ms", file=frames)
            return capture(args, folder, raw, frames)
    except (OSError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

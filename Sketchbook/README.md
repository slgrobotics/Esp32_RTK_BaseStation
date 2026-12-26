Back to [Main Project Home](https://github.com/slgrobotics/articubot_one/wiki)

-----------------------

# ESP32 RTK base station and email test

**Contents:**

- [What is this feature for?](#what-is-this-feature-for)
- [Arduino IDE setup](#arduino-ide-setup)
- [Local settings](#local-settings)
- [Run the email test](#run-the-email-test)
- [Run the base station](#run-the-base-station)
- [Station email notifications](#station-email-notifications)
- [Configure a pair of Holybro SiK radios](#configure-a-pair-of-holybro-sik-radios)
- [Listen on a SiK NETID](#listen-on-a-sik-netid)
- [Test the radio pair](#test-the-radio-pair)
  - [Two USB radios](#two-usb-radios)
  - [Payload size sweep](#payload-size-sweep)
  - [Powered remote radio](#powered-remote-radio)
  - [Hardware loopback](#hardware-loopback)
  - [Read the test results](#read-the-test-results)
- [Check the correction streams](#check-the-correction-streams)
  - [Best experimental settings for the 500 mW RTCM link](#best-experimental-settings-for-the-500-mw-rtcm-link)
  - [Capture live RTCM over USB](#capture-live-rtcm-over-usb)
  - [Interpret the RTCM reports](#interpret-the-rtcm-reports)

-------------

## What is this feature for?

A GPS antenna at a known location gives nearby robots a reference point.
The base station sends satellite measurements and its known position to
the robots so they can calculate their own positions more accurately.
These data travel as RTCM messages over two independent paths.

- **Internet** — The ESP32 reads the ZED-F9P over I²C, buffers the messages
  and uploads them over Wi-Fi to the RTK2go NTRIP caster. Rovers can
  download the stream by selecting the station's mountpoint.
- **Radio** — The F9P sends RTCM directly from UART2 to the Holybro radio.
  This path bypasses the ESP32's network code.

The [base station sketch](https://github.com/slgrobotics/Esp32_RTK_BaseStation/blob/main/Sketchbook/ESP32_NTRIPServerAlabama/ESP32_NTRIPServerAlabama.ino)
runs the station. The separate [email test](https://github.com/slgrobotics/Esp32_RTK_BaseStation/blob/main/Sketchbook/ESP32_SendEmailTest/ESP32_SendEmailTest.ino)
checks Wi-Fi and SMTP with just an ESP32. Uploading either sketch replaces
the program on that board. Use a spare ESP32 to test email while the station runs.

## Arduino IDE setup

Install **esp32 by Espressif Systems** in Boards Manager and select
**NodeMCU-32S** for this build. The local ESP32 core is 3.3.12.
It supplies WiFi, WiFiClientSecure (NetworkClientSecure) and Wire.
The system provides `time.h`.

Use Library Manager for the following libraries. Versions identify the
local installation. All libraries live outside the sketch folders.

| Library | Installed version | Used by |
| --- | --- | --- |
| ReadyMail by Mobizt | 0.4.3 | Both sketches, SMTP |
| CircularBuffer by AgileWare | 1.4.0 | Station, RTCM queue |
| SparkFun u-blox GNSS Arduino Library | 2.2.29 | Station, F9P control using the v2 API |
| Adafruit NeoPixel | 1.16.0 | Station, enabled by default with `HAS_NEOPIXELS` |
| LiquidCrystal | 1.0.7 | Station, parallel 16×2 LCD |

The first four are under `~/Arduino/libraries/` on this workstation.
LiquidCrystal is under `~/.arduino15/libraries/LiquidCrystal/`.
If the IDE cannot find `LiquidCrystal.h`, install LiquidCrystal in the
active sketchbook. Both sketches use ReadyMail. You can omit the old
ESP32 Mail Client library.

## Local settings

Each sketch has its own `secrets.h`. Editing one leaves the other unchanged.

| Settings | Purpose |
| --- | --- |
| `ssid`, `password` | Wi-Fi network and password |
| `smtpServer`, `smtpServerPort` | SMTP host and implicit TLS port, currently 465 |
| `emailSenderAccount`, `emailSenderPassword`, `emailRecipient` | SMTP login, password or app password, and destination |
| `mntpnt`, `mntpnt_pw` | Station only, registered RTK2go mountpoint and source password |

**Keep credentials private.** Both headers are tracked by Git. Review
changes before committing. The station can print the NTRIP source password
in its connection request. Redact serial logs before sharing them.
Both sketches call `setInsecure()`, which disables SMTP server certificate
verification. Configure a trusted CA before relying on server identity.

## Run the email test

1. Open `Sketchbook/ESP32_SendEmailTest/ESP32_SendEmailTest.ino` in Arduino IDE.
2. Set the local Wi-Fi and SMTP values, select the board and port, and upload.
3. Open Serial Monitor at **115200 baud**. Each boot makes one attempt.
   Resetting the board runs the test again and can send another message.

The test waits up to 30 seconds for Wi-Fi and up to 15 seconds for clock
synchronization via `pool.ntp.org`. It then connects, authenticates and
sends **ESP32 Email Test** with plain text and HTML versions of “Hello World!”.
Look for `Email sent successfully` and check the recipient's inbox.
If it fails, use the last reported stage to check Wi-Fi, NTP access,
SMTP connectivity or credentials.

## Run the base station

1. Check the [wiring diagram](https://github.com/slgrobotics/Esp32_RTK_BaseStation/blob/main/Media/Base%20Station%20Schematics.jpg)
   and the pin assignments below.
2. Open `Sketchbook/ESP32_NTRIPServerAlabama/ESP32_NTRIPServerAlabama.ino`
   and configure its own `secrets.h`.
3. **Check the fixed antenna coordinates before uploading.** The active
   `setStaticPosition()` call in [GNSS.ino](https://github.com/slgrobotics/Esp32_RTK_BaseStation/blob/main/Sketchbook/ESP32_NTRIPServerAlabama/GNSS.ino)
   uses surveyed Earth-centered, Earth-fixed X, Y and Z coordinates.
   Each axis has a centimeter value and a fine correction in 0.1 mm units.
   Replace these values when moving the antenna to another site. Setup
   saves the F9P configuration to flash and battery-backed RAM.
4. Upload, release the idle switch and monitor USB serial at **115200 baud**.
   Watch for `WORKING` and check the LCD for stream activity.

| Connection | Pins or settings |
| --- | --- |
| F9P I²C | ESP32 SDA 21, SCL 22 |
| Holybro radio | F9P UART2 TX to radio RX, 57600 baud |
| LCD | RS 19, enable 18, D4–D7 on 4, 16, 17, 5 |
| Four NeoPixels | GPIO 26 through a level shifter |
| Idle switch | GPIO 13 with external pull-up, low pauses caster uploads |

## Station email notifications

The station uses its own `secrets.h` and sends plain-text reports to
`emailRecipient`. Run the standalone test first to check the SMTP account.
After uploading the station sketch, look for **[RTK] followed by the
mountpoint and event name** in the subject. Events detected together
share a message.

| Event | Trigger |
| --- | --- |
| Station online | First transition to `WORKING` after boot with Wi-Fi and a caster connection |
| RTCM input missing | No incoming RTCM bytes for 60 seconds, including at startup |
| RTCM input restored | Fresh RTCM bytes after an input alert |
| NTRIP offline | Five minutes outside `WORKING` while enabled, including time waiting for Wi-Fi or RTCM |
| NTRIP restored | Return to `WORKING` after an NTRIP alert |
| Wi-Fi restored | Reconnection after at least 60 seconds of observed disconnection |
| Fatal error | GNSS configuration halted or the station entered its fatal error handler |
| Daily health | Every 24 hours of uptime, starting 24 hours after boot |

Reports capture the station state, uptime, satellites used, recent RTCM
input rate, time since the last RTCM byte, FIFO drops, NTRIP byte counter,
Wi-Fi signal strength and last station error at the time of the event.
The station uses automatic NAV-PVT updates for satellite counts. A missing
or stale update shows as unavailable. The RTCM monitor measures byte flow.
Use the stream checks below to confirm message integrity.

**Reading the FIFO and NTRIP statistics.** The ESP32 queues up to 8,192
RTCM bytes and writes up to 512 bytes at a time. It sends a partial block
immediately and removes only the bytes accepted by the socket. After
reconnecting it discards queued corrections and starts a fresh ten-second
timeout window.

- FIFO occupancy is the current byte count. Peak is the highest occupancy
  since boot. A full queue rejects incoming bytes.
- Total FIFO drops count rejected bytes since boot. The report separates
  drops in `WORKING` from drops in all other states. The rolling ten-minute
  count covers both groups. Serial Monitor prints the same counters every
  ten minutes.
- Queue clears count discarded bytes separately, including idle time,
  reconnects and retry delays. They do not increase the overflow counters.
- Compare RTCM input and NTRIP output over the last completed sampling
  interval (normally five seconds). The output rate and MB total measure
  socket writes. Check the mountpoint separately for valid frames.
- Connection uptime starts at caster acceptance. Reconnection count excludes
  the first successful session. Error age helps distinguish a previous
  failure from a current outage.

Each report is a snapshot taken when the event occurs. Persistent increases
in drops while `WORKING` warrant checking the network and socket throughput.

**Throttling.** Each RTCM or NTRIP outage gets one alert and one recovery.
After recovery, that service has a 30-minute cooldown. A new outage that
persists through the cooldown can trigger another alert. Wi-Fi recovery
messages also have a 30-minute cooldown. The idle switch clears pending
incident tracking and suspends RTCM and NTRIP alarms. Daily reports continue.
Rebooting resets the timers and clears queued mail.

**Delivery.** The main loop queues a snapshot without waiting. A separate
FreeRTOS task on core 0 handles NTP, TLS and SMTP using its own socket.
The ESP32 keeps servicing the GNSS receiver during caster retry delays.
Mail and NTRIP still share Wi-Fi bandwidth and memory.

The worker waits for Wi-Fi and tries each report up to three times, one
minute apart after failures. It spaces queued reports by 15 seconds.
The RAM queue holds eight reports, with one slot reserved for fatal errors.
A full queue drops additional reports. Check Serial Monitor for `Mail:`
messages about allocation, queue overflow or SMTP results. SMTP acceptance
does not guarantee inbox delivery.

For a bench check, leave the idle switch released and interrupt the RTCM
input for over a minute. Restore it and check for the alert and recovery.
During a normal upload, watch the caster stream for gaps while the startup
email is sent. Use a test mountpoint to avoid disrupting field users.

## Configure a pair of Holybro SiK radios

> **Tip:** look for more useful scripts [here](https://github.com/slgrobotics/articubot_one/tree/lyrical/scripts/u-blox).

Use `Sketchbook/set_radios.py` on a Linux workstation with Python 3.9+
and pySerial 3.5 (`sudo apt install python3-serial` on Ubuntu). Attach
both antennas before powering the radios. Close serial monitors and
capture programs. Even a preview briefly interrupts telemetry.

**Two USB cables** are the preferred way to configure new or unpaired
radios. Connect one radio to each port. Run the preview first, then
apply the settings if the displayed changes look correct.

```bash
cd ~/Esp32_RTK_BaseStation/Sketchbook
python3 set_radios.py --netid 146 --max-window 131
python3 set_radios.py --netid 146 --max-window 131 --apply
```

**Choose one NETID (S3) per pair - avoid using the factory "25"**.
Always specify the pair’s ID. Omitting `--netid` with `--apply` resets both radios to **25**, the
factory default shared by many radios.

For a new pair, pick an unused ID once, record it, and use it on both ends.
For example, this command draws a random ID from 0–255 excluding 25:

```bash
python3 -c 'import secrets; print(secrets.choice(sorted(set(range(256)) - {25})))'
```

A random ID reduces the chance of accidentally joining a nearby factory-default
network or sending remote commands to the wrong peer. IDs can still collide.
NETID provides no encryption or authentication and cannot prevent RF interference.

When other radios already use the factory network, commission the new
pair directly over USB before using remote commands. A remote reply on
a shared network can come from the existing base station.

The default ports are `/dev/ttyUSB0` and `/dev/ttyUSB1`. Override them
with `--port PATH --second PATH`. Use `--baud` for a different current
USB baud rate. Both directly connected radios must start at the same baud.

**One USB cable** works when the second radio is powered and already
linked to the first. Connect only the first radio to the computer.
The script uses SiK remote commands to reach the second. 

> **Important:** Keep other radios on the same network powered off to avoid addressing the wrong peer.

```bash
python3 set_radios.py --port /dev/ttyUSB0 --remote --netid 26
python3 set_radios.py --port /dev/ttyUSB0 --remote --netid 26 --apply
```

The script targets the profile on both radios.

| Setting | Target |
| --- | --- |
| SERIAL_SPEED | 57 (57600 baud) |
| AIR_SPEED | 128 kbps |
| NETID | 25 by default, overridden with `--netid` |
| MAX_WINDOW | 131 ms by default, overridden with `--max-window` |
| ECC, MAVLINK, OPPRESEND, RTSCTS | 0 (disabled) |

Other settings, including transmit power and frequency limits, are
preserved. Only `--apply` writes EEPROM. It saves the second radio first,
reboots both, compares the settings and checks for a remote `RTI5` reply.
The two saves are independent. If interrupted or if the remote radio
does not answer, connect both over USB and preview again. A successful
readback confirms radio communication. Check RTCM reception separately.

**MAX_WINDOW (S15)** caps how long each radio can transmit before the
other gets a turn. SiK calculates the actual window from the link settings.
Even one-way RTCM traffic shares airtime this way. While the base radio
waits, incoming correction bytes accumulate in its serial buffer.

A shorter window can reduce waiting and buffer pressure, but more frequent
turnarounds cost airtime. Very short windows may leave too little time to
send a packet. Keep **131 ms** as the baseline. The baud sweeps alone do
not establish that the window caused the missing bytes.

To preview a 64 ms experiment, run
`python3 set_radios.py --netid 146 --max-window 64`. Adding `--apply`
writes the full profile to both radios. Compare burst loss and delivery
delay with the payload size sweep, then check actual RTCM reception.
To restore the baseline, use `python3 set_radios.py --netid 146 --apply`.
Omitting `--max-window` targets 131 ms even if a different value was saved.

## Listen on a SiK NETID

Use [netid_listen.py](https://github.com/slgrobotics/Esp32_RTK_BaseStation/blob/main/Sketchbook/netid_listen.py)
to check whether one local radio receives payload bytes on a network.
Install pySerial, connect the receiving radio and close other serial clients.
With no NETID argument the script only reads the port. It defaults to
`/dev/ttyUSB0` at 57600 baud and reports every five seconds until Ctrl+C.

```bash
cd ~/Esp32_RTK_BaseStation/Sketchbook
python3 netid_listen.py
```

Use `-v` for a timestamped hex dump of every received byte. The dump goes
to stdout, so you can save it while watching summaries on stderr.

```bash
python3 netid_listen.py -v --seconds 30 > traffic.hex
python3 netid_listen.py --port /dev/ttyUSB1 --baud 57600 --interval 10
```

**Temporary network change.** To check NETID 25 for five minutes, run
either form below. The second also displays the payload.

```bash
python3 netid_listen.py 25 --seconds 300
python3 netid_listen.py --netid 25 --seconds 300 -v
```

Use an ID from 0 to 255. Start with saved settings. If the ID differs,
the script backs up the local configuration under
`~/.local/state/netid_listen/`, changes S3, saves to EEPROM and reboots.
The listening timer starts after verification. On timeout or Ctrl+C,
leave the radio connected until the script restores the original NETID,
reboots and verifies every register. This interrupts the local link.
The remote radio keeps its settings. Specifying the current ID briefly
enters command mode without saving or rebooting.

If power or USB fails during a change, reconnect the same radio and run
the following command with the original port and baud options.

```bash
python3 netid_listen.py --restore
```

**Reading the results.** Each report shows elapsed time, bytes received
during the interval, average bytes per second for that interval and the
running total. After leaving command mode the listener excludes one exact
leading `ATO\r\n` echo from both the byte count and hex dump. Without a
NETID argument it preserves every byte.

A nonzero count can include your own base station. Zero bytes means no
payload reached the serial port during the test. Idle peers or radios with
different air speeds, frequencies or ECC settings may go undetected.
The radio can still transmit link management packets. Use this test only
on authorized networks. To check correction quality, see
[Capture live RTCM over USB](#capture-live-rtcm-over-usb).

## Test the radio pair

Run `test_radios.py` from `Sketchbook` with pySerial installed. Use an
isolated pair with matching link settings. Attach both antennas before
powering the radios and close serial monitors and capture programs.
The script briefly enters command mode to print both configurations and
signal diagnostics. It leaves the radio settings unchanged.

```bash
cd ~/Esp32_RTK_BaseStation/Sketchbook
```

All modes default to **57600 baud**. Timed tests run for **300 seconds** by default.
Use `--seconds 60` for a one-minute test or `--duration 1800` for half
an hour. Set the local port with `--port` and the UART speed with `--baud`.

### Two USB radios

Connect both radios to the workstation. The default test sends five
numbered packets per second in each direction and checks the received
contents. Each direction has its own loss and one-way delay statistics,
including USB latency.

```bash
python3 test_radios.py --seconds 1800
/dev/ttyUSB0 SiK 1.9 on HM-TRP
  S0 FORMAT=25
  S1 SERIAL_SPEED=57
  S2 AIR_SPEED=128
  S3 NETID=26
  S4 TXPOWER=20
  S5 ECC=0
  S6 MAVLINK=0
  S7 OPPRESEND=0
  S8 MIN_FREQ=915000
  S9 MAX_FREQ=928000
  S10 NUM_CHANNELS=50
  S11 DUTY_CYCLE=100
  S12 LBT_RSSI=0
  S13 MANCHESTER=0
  S14 RTSCTS=0
  S15 MAX_WINDOW=131
ATI7
L/R RSSI: 172/173  L/R noise: 70/70 pkts: 16540  txe=0 rxe=0 stx=0 srx=0 ecc=0/0 temp=33 dco=0
/dev/ttyUSB1 SiK 1.9 on HM-TRP
  S0 FORMAT=25
  S1 SERIAL_SPEED=57
  S2 AIR_SPEED=128
  S3 NETID=26
  S4 TXPOWER=20
  S5 ECC=0
  S6 MAVLINK=0
  S7 OPPRESEND=0
  S8 MIN_FREQ=915000
  S9 MAX_FREQ=928000
  S10 NUM_CHANNELS=50
  S11 DUTY_CYCLE=100
  S12 LBT_RSSI=0
  S13 MANCHESTER=0
  S14 RTSCTS=0
  S15 MAX_WINDOW=131
ATI7
L/R RSSI: 172/172  L/R noise: 69/59 pkts: 16537  txe=0 rxe=4 stx=0 srx=0 ecc=0/0 temp=37 dco=0
Requested duration 1800s
Payload test at 5 packets/s per direction. Delay is one-way, including USB.
60s valid/sent: 300/301 300/301
120s valid/sent: 600/601 600/601
180s valid/sent: 900/901 900/901
240s valid/sent: 1200/1201 1200/1201
   ...
1620s valid/sent: 8100/8101 8100/8101
1680s valid/sent: 8400/8401 8400/8401
1740s valid/sent: 8700/8701 8700/8701
/dev/ttyUSB0 -> /dev/ttyUSB1: sent=9000 valid=9000 missing=0 loss=0.00% duplicates=0 malformed/unexpected=0 valid bytes/s=365.0 longest silence=0.271s
  Delay ms: mean=56.6 p95=86.7 max=142.0
/dev/ttyUSB1 -> /dev/ttyUSB0: sent=9000 valid=9000 missing=0 loss=0.00% duplicates=0 malformed/unexpected=0 valid bytes/s=365.0 longest silence=0.270s
  Delay ms: mean=56.8 p95=86.8 max=94.4
PASS
```

The default ports are `/dev/ttyUSB0` and `/dev/ttyUSB1`. To use other
ports, supply both paths, for example
`python3 test_radios.py --port /dev/ttyUSB2 --second /dev/ttyUSB3`.

### Payload size sweep

Use `--size-sweep` to find which burst sizes arrive intact. Connect the
local SiK radio to USB0 (A). USB1 (B) can be the second radio's USB port
or a 3.3 V TTL adapter connected to the externally powered remote radio.
For the adapter setup, remove the loopback jumper. Connect adapter TX to
radio RX, adapter RX to radio TX, and ground to ground. Leave adapter
power disconnected. The script reads both radios' settings through A.

```bash
python3 test_radios.py --size-sweep
python3 test_radios.py --size-sweep --trials 5 --port /dev/ttyUSB0 --second /dev/ttyUSB1
```

Each size gets 30 trials per direction by default. The script alternates
A → B and B → A, sending a fresh binary payload each time. Sizes in bytes
are 1, 16, 32, 64, 128, 192, 224, 240, 250, 255, 256, 300, 512, 850 and
1024. The default sweep takes about five minutes at 57600 baud. Use
`--trials` to change the sample count. The sweep runs separately from
`--seconds`, `--remote` and `--loopback`.

For each burst the receiver listens for the UART transmission time plus
250 ms. **Exact** means every byte matched. **Short** means some bytes
arrived but fewer than expected. **Empty** means no bytes arrived.
**Other** covers wrong contents or extra bytes. **Burst loss** counts
every trial that was not exact, even if only one byte was missing.
**RX/TX bytes** includes partial data. **Mean ms** measures time from
the host write to the last read of each exact burst, including USB delays.

A burst is one serial write. The radios can split it across RF packets.
A failed 850-byte trial therefore does not imply that an entire second
of RTCM data was lost.

**Bench result on the Holybro V3 100 mW pair.** With SiK 1.9, NETID 26,
AIR_SPEED 128, ECC and MAVLINK off, and a 57600 baud FTDI adapter on B,
all 360 bursts at the six tested sizes through 192 bytes arrived intact.
The first short bursts occurred at 224 bytes. Across all sizes, 175 of
900 bursts arrived short (19.44%), with 667 of 260,640 bytes missing
(0.26%). At 850 bytes, 19 of 30 bursts arrived intact in each direction.
This run does not establish a fixed buffer limit or a cause for the loss.

### Powered remote radio

Connect the local radio to USB and power the remote radio. Leave the
remote UART disconnected. No jumper or remote computer is needed.

```bash
python3 test_radios.py --remote
```

The script requests a SiK `RTI7` signal report every two seconds and
measures reply loss and round-trip delay. This checks the command channel.
Use hardware loopback to check whether arbitrary data returns intact.

### Hardware loopback

With the remote radio **powered off**, disconnect any GPS, USB data
adapter or other UART device. Use the remote radio's pin labels to
connect **TX directly to RX** on its TTL UART connector. Keep the
jumper clear of power and ground. Power the remote radio separately.

```text
Workstation       Local radio                    Remote radio
                  +-----------+                 +-------------+
USB0 <----------> | USB       | <~~ RF link ~~> |          TX |---+
                  |           |                 |          RX |---+ jumper
                  +-----------+                 +-------------+
                                                       |
                                                  Power supply
```

```bash
python3 test_radios.py --loopback
```
> **Note:** in my tests the external UART does not return payloads, and the test fails.
> The jumper must be closed only after the radio is powered and green light indicates stable link.

The remote radio outputs each received packet on TX. The jumper feeds it
back into RX for retransmission. The local radio checks the returned
payload and measures round-trip delay. Power down and remove the jumper
before reconnecting the GPS. Only a simulated echo has been tested so far.

### Read the test results

Timed modes report loss, longest silence, and mean, 95th-percentile and
maximum delay. Timed payload tests also report valid bytes per second,
duplicates and malformed or unexpected data. A missing reply or packet
is enough to fail the test.

| Exit code | Meaning |
| --- | --- |
| 0 | `PASS` — all expected traffic arrived intact |
| 1 | `FAIL` — traffic loss or another packet anomaly |
| 2 | Invalid arguments, setup failure or serial error |
| 130 | Interrupted with Ctrl+C |

## Check the correction streams

At one measurement per second, the sketch requests RTCM 1077, 1087, 1097,
1127, 4072.0 and 4072.1 every second on I²C and UART2. It requests 1005
and 1230 every ten seconds. Verify actual output on each path separately.

- **Internet** — Check the registered mountpoint on `rtk2go.com:2101`
  for fresh messages. If updates stop, check incoming RTCM, the idle
  switch, Wi-Fi and the caster response in the serial log.
- **Radio** — Match the base radio's serial input to the F9P's **57600 baud**.
  Match the receiving radio's serial output to the rover UART. Check for
  RTCM frames with valid CRCs at the receiving end. A working mountpoint
  confirms the Internet path only. If bytes arrive without valid frames,
  check both serial links and the radio antennas.

### Best experimental settings for the 500 mW RTCM link

Use this configuration as a baseline. It delivered our best
30-minute **live RTCM** result with the Holybro SiK V3 500 mW pair.
We verified the same 16 registers on the base station and receiver,
both running RFD SiK 2.0 on HM-TRP.

| Register | Parameter | Value on both radios |
| --- | --- | --- |
| S0 | FORMAT | 26 |
| S1 | SERIAL_SPEED | 57 (57600 baud) |
| S2 | AIR_SPEED | 128 kbps |
| S3 | NETID | 146 |
| S4 | TXPOWER | 20 |
| S5 | ECC | 0 |
| S6 | MAVLINK | 0 |
| S7 | OPPRESEND | 0 |
| S8 | MIN_FREQ | 915000 kHz |
| S9 | MAX_FREQ | 928000 kHz |
| S10 | NUM_CHANNELS | 50 |
| S11 | DUTY_CYCLE | 100% |
| S12 | LBT_RSSI | 0 |
| S13 | MANCHESTER | 0 |
| S14 | RTSCTS | 0 |
| S15 | MAX_WINDOW | 131 ms (upper limit) |

After replacing the USB hub power supply, **9,325 of 9,360 frames**
passed CRC checks (0.37% estimated loss). **1,776 of 1,800 epochs**
contained all four constellations (98.67%). No epoch was entirely
missing. The longest silence was 0.998 seconds, with no USB disconnects
or apparent radio lockups. The tests did not isolate the effect of hub
power or compare shorter transmission windows under identical conditions.

To check the configurable settings through the receiving radio, run this
preview from `Sketchbook` while the base radio is on. It briefly interrupts
telemetry. The script preserves the other registers, including power and
frequency limits. Use the table to check those separately.

```bash
python3 set_radios.py --remote --netid 146 --max-window 131
```

**Earlier trials.** On both radios, we changed
`AIR_SPEED` from 64 to 128 kbps and `MAVLINK` from 1 to 0 for raw RTCM.
We tested `ECC=1` and returned to `ECC=0`. The UART stayed at 57600 baud
(`SERIAL_SPEED=57`). We saved the settings to EEPROM and verified them
after rebooting both radios.

The best two-minute run lost 0.80% of expected frames. In an earlier 30-minute run at
the workstation, 8,678 of 9,360 expected frames passed CRC checks (7.29%
loss). All four constellations were present in 1,498 of 1,800 epochs
(83.22%). No lockups occurred during that run, though earlier tests
required a local radio restart.

### Capture live RTCM over USB

Use [test_rtcm.py](https://github.com/slgrobotics/Esp32_RTK_BaseStation/blob/main/Sketchbook/test_rtcm.py)
to check the corrections that reach the receiving radio. Leave the base
station transmitting, connect the receiver to USB, and close any other
program using its serial port. The test listens without sending radio
commands. It requires Python 3 and pySerial (`sudo apt install python3-serial`
on Ubuntu).

For a 30-minute capture on `/dev/ttyUSB0` at 57600 baud, run

```bash
cd ~/Esp32_RTK_BaseStation/Sketchbook
python3 test_rtcm.py
```

For a five-minute check on a different port with a custom output directory, run

```bash
python3 test_rtcm.py --port /dev/ttyUSB1 --baud 57600 --minutes 5 --output ~/rtcm-tests
```
or, for a 30-minute test:
```
python3 test_rtcm.py --minutes 30
/dev/serial/by-id/usb-FTDI_FT230X_Basic_UART_D309D7BA-if00-port0 at 57600 baud, 1800s, output /home/sergei/radio-captures/rtcm-20261224T230809Z-xdwjlnou
1.00 min | 48248 bytes | 312 valid | 1005=6 1077=60 1087=60 1097=60 1127=60 1230=6 4072=60 | complete=60/60 observed, ~60 expected | CRC rejects=0 | max silence=0.997s | USB disconnects total=0
2.00 min | 48144 bytes | 310 valid | 1005=6 1077=60 1087=59 1097=59 1127=60 1230=6 4072=60 | complete=58/60 observed, ~60 expected | CRC rejects=1 | max silence=0.986s | USB disconnects total=0
   ...
29.00 min | 49067 bytes | 310 valid | 1005=6 1077=59 1087=59 1097=60 1127=60 1230=6 4072=60 | complete=58/60 observed, ~60 expected | CRC rejects=2 | max silence=0.986s | USB disconnects total=0
30.00 min | 49035 bytes | 310 valid | 1005=6 1077=60 1087=60 1097=59 1127=59 1230=6 4072=60 | complete=59/60 observed, ~60 expected | CRC rejects=1 | max silence=0.982s | USB disconnects total=0
Duration 1800.00s, 1466511 bytes, 814.7 bytes/s
Valid frames 9316, expected ~9360, estimated missing 44 (0.47%)
Type   Valid  Expected  Missing
1005     180       180        0  
1077    1790      1800       10  GPS
1087    1787      1800       13  GLONASS
1097    1788      1800       12  Galileo
1127    1791      1800        9  BeiDou
1230     180       180        0  
4072    1800      1800        0  
4072 subtype counts {1: 1800}
Complete epochs 1766/1800 observed, ~1800 expected at 1 Hz
Complete vs schedule 98.11%, estimated absent epochs 0
Longest run of incomplete observed epochs 2
Epochs by constellation count {4: 1766, 3: 24, 2: 10}
CRC rejects 34, longest silence 1.042s, USB disconnects 0
CHECK STREAM
```

Use the receiving radio’s UART baud rate. The script prints the capture
directory at startup and reports every minute, even during silence. It
retries after a disconnect and uses the USB serial ID when available.
The test clock keeps running during outages. Press Ctrl+C to finish early
and save a partial summary.

Each run creates a timestamped directory under `~/radio-captures/` or
the selected `--output` directory. It contains `stream.bin` (raw bytes),
`frames.tsv` (valid frames with arrival times and byte offsets),
`minutes.txt` (interval reports) and `summary.txt` (whole-run totals).

### Interpret the RTCM reports

For this base station, expect **312 valid frames and 60 complete epochs
per full minute**. An epoch is one measurement time. The analyzer groups
observations by station and GNSS time. It uses `--leap-seconds 18` by
default to align GLONASS with GPS time.

| Message | Expected per minute | What it contributes |
| --- | ---: | --- |
| 1077, 1087, 1097, 1127 | 60 each | GPS, GLONASS, Galileo and BeiDou observations, respectively |
| 4072 | 60 total | The analyzer counts all subtypes together and lists them separately in the summary |
| 1005, 1230 | 6 each | Reference station coordinates and GLONASS biases |

The schedule assumes one 4072 per second. The saved 500 mW capture contained
only 4072.1, even though the sketch requests both subtypes.

- **Valid** counts frames that passed CRC24Q. **CRC rejects** counts failed
  frame candidates. A damaged header can hide a frame entirely, so the
  summary estimates missing frames from each type’s expected count.
- **Complete** requires all four observation types. For example,
  `complete=58/60 observed` means two epochs were partial. In contrast,
  `complete=58/58 observed, ~60 expected` suggests two epochs were absent.
  A capture boundary can split an epoch. Use the whole-run summary to
  assess completeness across minute boundaries.
- **Max silence** measures the longest wait for a valid frame, including
  USB downtime. Gaps near one second are normal for this 1 Hz stream.
  If the cumulative USB disconnect count rises, check hub power and cabling
  first. With a stable USB connection, check the radio link and base output
  for longer gaps. Bytes with zero valid frames warrant a baud-rate check.

**Example from the later 500 mW run after replacing the hub power supply.**
Over 30 minutes, 9,325 of 9,360 expected frames passed CRC checks
(0.37% estimated loss). All 1,800 epochs appeared and 1,776 were complete
(98.67%). The longest silence was 0.998 seconds, with no USB disconnects.
This result triggers `CHECK STREAM` because 24 epochs lacked at least one
constellation. The receiver-side capture alone cannot locate the loss.

| Exit code | Meaning |
| --- | --- |
| 0 | `PASS` — expected epoch count, all epochs complete, no frame deficits, CRC rejects or USB disconnects |
| 1 | `CHECK STREAM` — review the counts, gaps and disconnects above |
| 2 | Invalid arguments or setup error, such as an unavailable port at startup |
| 130 | Interrupted with Ctrl+C |

-----------------------

Back to [Main Project Home](https://github.com/slgrobotics/articubot_one/wiki)

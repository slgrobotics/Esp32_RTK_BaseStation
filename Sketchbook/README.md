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
- [Check the correction streams](#check-the-correction-streams)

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

-----------------------

Back to [Main Project Home](https://github.com/slgrobotics/articubot_one/wiki)

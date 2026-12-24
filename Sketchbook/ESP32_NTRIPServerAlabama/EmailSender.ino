#include <time.h>

// Only the mail task touches these clients. The sketch loop owns all station data.
static WiFiClientSecure sslClient;
static SMTPClient smtp(sslClient);
static QueueHandle_t reports = nullptr;
static const char *const subjects[EventCount] = {
  "Station online", "RTCM input missing", "RTCM input restored",
  "NTRIP offline", "NTRIP restored", "Wi-Fi restored", "Fatal error", "Daily health"
};

bool syncEmailClock()
{
  if (time(nullptr) < 1700000000)
  {
    configTime(0, 0, "pool.ntp.org");
    const unsigned long startedAt = millis();
    while (time(nullptr) < 1700000000 && millis() - startedAt < 15000)
      delay(250);
  }

  return time(nullptr) >= 1700000000;
}

String reportDuration(uint64_t ms)
{
  const unsigned long seconds = ms / 1000;
  char text[64];
  snprintf(text, sizeof(text), "%lu d %lu h %lu min %lu s",
           seconds / 86400, seconds / 3600 % 24, seconds / 60 % 60, seconds % 60);
  return String(text);
}

bool sendReport(const MailReport &r)
{
  if (!syncEmailClock()) {
    Serial.println("Mail: clock synchronization failed");
    return false;
  }
  sslClient.setInsecure(); // As in the standalone test, server identity is unchecked.
  if (!smtp.connect(smtpServer, smtpServerPort) || !smtp.isConnected()) {
    Serial.println("Mail: SMTP connection failed");
    return false;
  }
  if (!smtp.authenticate(emailSenderAccount, emailSenderPassword, readymail_auth_password)) {
    Serial.println("Mail: authentication failed");
    return false;
  }

  String title = String("[RTK] ") + mntpnt + " - ";
  bool first = true;
  for (unsigned i = 0; i < EventCount; ++i) {
    if (!(r.events & (1u << i))) continue;
    if (!first) title += ", ";
    title += subjects[i];
    first = false;
  }

  const unsigned long long minutes = r.uptime / 60000;
  const auto days = minutes / 1440;
  const auto hours = minutes / 60 % 24;
  const auto mins = minutes % 60;
  char body[1536];
  snprintf(body, sizeof(body),
           "Mountpoint: %s\r\nState: %s\r\n"
           "Uptime: %llu day%s, %llu hour%s, %llu minute%s\r\n\r\n"
           "Satellites used currently: %s\r\nRTCM input: %.1f bytes/s\r\n"
           "Last RTCM input: %s\r\n\r\n"
           "FIFO occupied: %u / %u bytes\r\n"
           "FIFO peak: %u bytes\r\n"
           "Total FIFO drops: %llu bytes (%.2f MB)\r\n"
           "Drops while WORKING: %llu bytes\r\n"
           "Drops outside WORKING: %llu bytes\r\n"
           "Drops in last 10 minutes: %u bytes\r\n"
           "Discarded on queue clears: %llu bytes\r\n\r\n"
           "NTRIP output: %.1f bytes/s\r\n"
           "Total NTRIP bytes sent: %.2f MB\r\n"
           "NTRIP connection uptime: %s\r\n"
           "NTRIP reconnections: %u\r\n\r\n"
           "Wi-Fi: %s\r\nLast station error: %s\r\nTime since last error: %s\r\n",
           mntpnt, r.state, days, days == 1 ? "" : "s", hours, hours == 1 ? "" : "s",
           mins, mins == 1 ? "" : "s",
           r.satellites < 0 ? "unavailable" : String(r.satellites).c_str(),
           r.bytesPerSecond, r.received ? (String(r.inputAge / 1000) + " seconds ago").c_str() : "never",
           r.queued, RtcmFifo::capacity, r.peak,
           r.workingDrops + r.offlineDrops, (r.workingDrops + r.offlineDrops) / 1000000.0,
           r.workingDrops, r.offlineDrops, r.recentDrops, r.discarded,
           r.outputRate, r.sent / 1000000.0,
           r.connected ? reportDuration(r.sessionAge).c_str() : "offline", r.reconnects,
           r.wifi ? (String(r.rssi) + " dBm").c_str() : "offline", r.error,
           r.hasError ? reportDuration(r.errorAge).c_str() : "n/a");

  SMTPMessage message;
  message.headers.add(rfc822_from, "ESP32 <" + String(emailSenderAccount) + ">");
  message.headers.add(rfc822_to, emailRecipient);
  message.headers.add(rfc822_subject, title);
  message.text.body(body);
  message.timestamp = time(nullptr);
  bool accepted = smtp.send(message);
  if (smtp.isConnected()) smtp.logout();
  return accepted;
}

void mailWorker(void *)
{
  MailReport report;
  for (;;) {
    if (xQueueReceive(reports, &report, portMAX_DELAY) != pdTRUE) continue;
    for (int attempt = 1; attempt <= 3; ++attempt) {
      while (!isWifiConnected()) delay(5000);
      const bool accepted = sendReport(report);
      smtp.stop();
      Serial.printf("Mail: events 0x%x, attempt %d, %s\n", report.events, attempt,
                    accepted ? "accepted" : "failed");
      if (accepted) break;
      if (attempt < 3) delay(60000);
    }
    delay(15000); // Space queued messages after an outage.
  }
}

void startEmailWorker()
{
  reports = xQueueCreate(8, sizeof(MailReport));
  if (!reports || xTaskCreatePinnedToCore(mailWorker, "station-mail", 16384,
                                          nullptr, 1, nullptr, 0) != pdPASS) {
    if (reports) vQueueDelete(reports);
    reports = nullptr;
    Serial.println("Mail disabled: worker allocation failed");
  }
}

void monitorStation(bool fatal)
{
  static StationHealth health;
  static uint64_t lastCheck = 0, sampleStart = 0, reconnectAt = 0;
  static uint64_t previousBytes = 0, previousSent = 0;
  static float rate = 0, outputRate = 0;
  const uint64_t now = uptimeMs();
  if (!reports || (!fatal && now - lastCheck < 1000)) return;
  lastCheck = now;

  const bool wifi = isWifiConnected();
  // Setup failures and idle mode bypass the state machine's normal Wi-Fi retries.
  const bool needsWifi = fatal || state == STATE_GETTING_RTCM || state == STATE_IDLE_BY_SWITCH;
  if (!wifi && needsWifi && now >= reconnectAt && now >= 30000) {
    WiFi.reconnect();
    reconnectAt = now + minuteMs;
  }
  if (now - sampleStart >= 5000) {
    rate = (inputBytes - previousBytes) * 1000.0f / (now - sampleStart);
    outputRate = (serverBytesSent - previousSent) * 1000.0f / (now - sampleStart);
    previousSent = serverBytesSent;
    previousBytes = inputBytes;
    sampleStart = now;
  }

  MailReport report{};
  report.events = health.poll(now, lastInputMs, state == STATE_WORKING && wifi,
                              wifi, isIdleSwitchOn(), fatal);
  if (!report.events) return;
  report.state = StateStrings[state];
  report.uptime = now;
  report.received = lastInputMs != 0;
  report.inputAge = now - lastInputMs;
  report.sent = serverBytesSent;
  drops.advance(now);
  report.queued = rtcms.used;
  report.peak = rtcms.peak;
  report.workingDrops = drops.working;
  report.offlineDrops = drops.offline;
  report.recentDrops = drops.recent;
  report.discarded = rtcms.discarded;
  report.outputRate = outputRate;
  report.connected = state == STATE_WORKING && wifi && sessionStartedMs != 0;
  report.sessionAge = report.connected ? now - sessionStartedMs : 0;
  report.reconnects = casterSessions ? casterSessions - 1 : 0;
  report.hasError = lastErrorMs != 0;
  report.errorAge = report.hasError ? now - lastErrorMs : 0;
  report.satellites = now - lastPvtMs < 5000 ? satellitesUsed : -1;
  report.wifi = wifi;
  report.rssi = wifi ? WiFi.RSSI() : 0;
  report.bytesPerSecond = rate;
  strlcpy(report.error, stationError, sizeof(report.error));
  // Reserve the final slot for a fatal error even after a long outage.
  if ((!fatal && uxQueueSpacesAvailable(reports) <= 1) ||
      (fatal ? xQueueSendToFront(reports, &report, 0) : xQueueSend(reports, &report, 0)) != pdTRUE)
    Serial.println("Mail: queue full, report dropped");
}

#pragma once
#include <stdint.h>

// All times are monotonic milliseconds since boot (esp_timer_get_time / 1000).
enum MailEvent {
  Started, RtcmLost, RtcmBack, CasterLost, CasterBack, WifiBack, Fatal, Daily, EventCount
};
constexpr uint64_t minuteMs = 60000;
constexpr uint64_t dayMs = 1440 * minuteMs;
constexpr uint64_t cooldownMs = 30 * minuteMs;

struct Incident {
  uint64_t nextAlert = 0;
  bool announced = false;

  unsigned update(uint64_t now, bool healthy, bool overdue, MailEvent lost, MailEvent back) {
    if (healthy && announced) {
      announced = false;
      nextAlert = now + cooldownMs;
      return 1u << back;
    }
    if (!healthy && overdue && !announced && now >= nextAlert) {
      announced = true;
      return 1u << lost;
    }
    return 0;
  }
};

struct StationHealth {
  Incident rtcm, caster;
  uint64_t nextDaily = dayMs, nextWifi = 0, offlineSince = 0, lastCaster = 0, enabledAt = 0;
  bool started = false, fatalReported = false, hadWifi = false;

  unsigned poll(uint64_t now, uint64_t lastInput, bool working, bool wifi, bool idle, bool fatal) {
    unsigned events = 0;
    if (now >= nextDaily) {
      events |= 1u << Daily;
      nextDaily = (now / dayMs + 1) * dayMs;
    }
    if (wifi) {
      if (offlineSince && now - offlineSince >= minuteMs && now >= nextWifi) {
        events |= 1u << WifiBack;
        nextWifi = now + cooldownMs;
      }
      offlineSince = 0;
      hadWifi = true;
    } else if (hadWifi && !offlineSince) {
      offlineSince = now;
    }
    if (fatal) {
      if (!fatalReported) events |= 1u << Fatal;
      fatalReported = true;
      return events;
    }
    if (idle) {
      enabledAt = lastCaster = now;
      rtcm.announced = caster.announced = false;
      return events;
    }
    const uint64_t age = now - (lastInput > enabledAt ? lastInput : enabledAt);
    events |= rtcm.update(now, lastInput > enabledAt && age < 3000,
                          age >= minuteMs, RtcmLost, RtcmBack);
    if (working) {
      lastCaster = now;
      if (!started) events |= 1u << Started;
      started = true;
    }
    events |= caster.update(now, working, now - lastCaster >= 5 * minuteMs,
                            CasterLost, CasterBack);
    return events;
  }
};

// Single producer and consumer, both on the Arduino loop task. Only snapshots
// cross into the mail task. Keep the queue intact until the socket accepts data.
struct RtcmFifo {
  static constexpr unsigned capacity = 8192;
  static constexpr unsigned block = 512;
  uint8_t bytes[capacity]{};
  unsigned head = 0, used = 0, peak = 0;
  uint64_t discarded = 0;

  bool isEmpty() const { return used == 0; }

  bool append(uint8_t value) {
    if (used == capacity) return false;
    bytes[(head + used) % capacity] = value;
    if (++used > peak) peak = used;
    return true;
  }

  template<class Socket>
  unsigned writeBlock(Socket &socket) {
    if (!used) return 0;
    unsigned n = used < block ? used : block;
    if (n > capacity - head) n = capacity - head;
    const unsigned accepted = socket.write(bytes + head, n);
    head = (head + accepted) % capacity;
    used -= accepted;
    return accepted;
  }

  void clear() {
    discarded += used;
    head = used = 0;
  }
};

// Rolling ten minutes in one-second buckets, including the current second.
struct DropStats {
  uint64_t working = 0, offline = 0;
  uint64_t second = 0;
  uint32_t buckets[600]{};
  uint32_t recent = 0;

  void advance(uint64_t now) {
    const uint64_t target = now / 1000;
    if (target > second + 600) second = target - 600;
    while (second < target) {
      auto &bucket = buckets[++second % 600];
      recent -= bucket;
      bucket = 0;
    }
  }

  void record(uint64_t now, bool streaming) {
    advance(now);
    ++buckets[second % 600];
    ++recent;
    if (streaming) ++working;
    else ++offline;
  }
};

struct MailReport {
  unsigned events;
  const char *state;
  uint64_t uptime, inputAge;
  uint64_t sent;
  uint64_t workingDrops, offlineDrops, discarded, sessionAge, errorAge;
  unsigned queued, peak, recentDrops, reconnects;
  bool connected, hasError;
  float outputRate;
  int satellites, rssi;
  bool wifi, received;
  float bytesPerSecond;
  char error[112];
};

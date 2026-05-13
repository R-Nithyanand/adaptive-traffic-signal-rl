/*
  uno_b_tm1637_displays.ino
  -------------------------
  Arduino Uno B: drives five 4-digit TM1637 displays.
  TIMING-BASED MODE — queue logic completely removed.

  Install library:
    TM1637Display by Avishay Orpaz  (Tools → Manage Libraries)

  Display layout (5 displays):
  ┌─────────────────────────────────────────────────────────┐
  │  dispN  (pins 2,3)  — NS phase countdown  (seconds)     │
  │  dispS  (pins 4,5)  — NS phase countdown  (seconds)     │
  │  dispE  (pins 6,7)  — EW phase countdown  (seconds)     │
  │  dispW  (pins 8,9)  — EW phase countdown  (seconds)     │
  │  dispT  (pins 10,11)— Active phase        (0=NS, 1=EW)  │
  └─────────────────────────────────────────────────────────┘

  Serial commands (115200 baud):
    PHASE,<0|1>                — which phase is currently active
    T,<ns_cdown>,<ew_cdown>    — NS and EW countdowns in seconds
    D,<next_dur>               — [IGNORED on display] next cycle duration chosen by RL model
    Y,<yellow_cdown>           — [IGNORED on display] yellow transition countdown (seconds)
    BRI,<0..7>                 — set brightness on all displays
    PING                       — responds ACK,PONG
    RESET                      — clear all displays to 0

  All commands are newline-terminated ASCII strings.
  The bridge sends PHASE first, then T and D each polling tick.
*/

#include <TM1637Display.h>

// ── Pin assignments ──────────────────────────────────────────────────
TM1637Display dispN(2,  3);   // NS countdown 1
TM1637Display dispS(4,  5);   // NS countdown 2
TM1637Display dispE(6,  7);   // EW countdown 1
TM1637Display dispW(8,  9);   // EW countdown 2
TM1637Display dispT(10, 11);  // Active phase indicator (0 or 1)

// ── State ────────────────────────────────────────────────────────────
String  lineBuf   = "";
int     lastPhase = 0;    // 0 = NS green, 1 = EW green

// ── Helpers ──────────────────────────────────────────────────────────
int clamp4(long v) {
  if (v < 0)    return 0;
  if (v > 9999) return 9999;
  return (int)v;
}

void showNum(TM1637Display &d, int value) {
  d.showNumberDec(clamp4(value), false);
}

// Show a leading-zero number (useful for countdowns < 10 to look clean)
void showNumZero(TM1637Display &d, int value) {
  d.showNumberDecEx(clamp4(value), 0b01000000, true);  // colon ON, leading zeros
}

// Blank all segments on a display
void blankDisplay(TM1637Display &d) {
  d.clear();
}

// Parse index-th comma-separated integer from a string
// e.g. parseCsv("T,12,45", 1) → 12
int parseCsv(String src, int index) {
  int start   = 0;
  int current = 0;
  for (int i = 0; i <= (int)src.length(); i++) {
    if (i == (int)src.length() || src.charAt(i) == ',') {
      if (current == index) {
        String token = src.substring(start, i);
        token.trim();
        return token.toInt();
      }
      current++;
      start = i + 1;
    }
  }
  return 0;
}

// ── Startup animation — briefly show "----" then 0 ──────────────────
void startupAnimation() {
  // Show dashes on all displays for 800 ms
  uint8_t dashes[] = {0b01000000, 0b01000000, 0b01000000, 0b01000000};
  dispN.setSegments(dashes);
  dispS.setSegments(dashes);
  dispE.setSegments(dashes);
  dispW.setSegments(dashes);
  dispT.setSegments(dashes);
  delay(800);
  // Clear to 0
  showNum(dispN, 0);
  showNum(dispS, 0);
  showNum(dispE, 0);
  showNum(dispW, 0);
  showNum(dispT, 0);
}

// ── Command handler ──────────────────────────────────────────────────
void handleCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;

  // ── PING ────────────────────────────────────────────────────────
  if (cmd == "PING") {
    Serial.println("ACK,PONG");
    return;
  }

  // ── RESET ───────────────────────────────────────────────────────
  if (cmd == "RESET") {
    showNum(dispN, 0);
    showNum(dispS, 0);
    showNum(dispE, 0);
    showNum(dispW, 0);
    showNum(dispT, 0);
    lastPhase = 0;
    Serial.println("ACK,RESET");
    return;
  }

  // ── BRI,<0..7> — brightness ─────────────────────────────────────
  if (cmd.startsWith("BRI,")) {
    int b = parseCsv(cmd, 1);
    b = constrain(b, 0, 7);
    dispN.setBrightness(b);
    dispS.setBrightness(b);
    dispE.setBrightness(b);
    dispW.setBrightness(b);
    dispT.setBrightness(b);
    Serial.println("ACK,BRI");
    return;
  }

  // ── PHASE,<0|1> — track active phase ────────────────────────────
  //    Updates dispT to show the phase number.
  if (cmd.startsWith("PHASE,")) {
    int newPhase = parseCsv(cmd, 1);
    lastPhase = newPhase;
    // dispT shows 0 for NS green, 1 for EW green
    showNum(dispT, lastPhase);
    Serial.println("ACK,PHASE");
    return;
  }

  // ── T,<ns_cdown>,<ew_cdown> — per-phase countdowns ──────────────
  //    dispN and dispS show NS countdown.
  //    dispE and dispW show EW countdown.
  if (cmd.startsWith("T,")) {
    int ns_cdown = parseCsv(cmd, 1);
    int ew_cdown = parseCsv(cmd, 2);

    showNum(dispN, ns_cdown);
    showNum(dispS, ns_cdown);
    showNum(dispE, ew_cdown);
    showNum(dispW, ew_cdown);

    Serial.println("ACK,T");
    return;
  }

  // ── D,<next_dur> — RL model's chosen next cycle duration ────────
  //    Silently ignored on display since dispE is used for EW timers.
  if (cmd.startsWith("D,")) {
    Serial.println("ACK,D_IGNORED");
    return;
  }

  // ── Y,<yellow_cdown> — yellow transition countdown ───────────────
  //    Silently ignored on display since dispW is used for EW timers.
  if (cmd.startsWith("Y,")) {
    Serial.println("ACK,Y_IGNORED");
    return;
  }

  // ── Legacy Q, and W, — silently ignored ─────────────────────────
  if (cmd.startsWith("Q,") || cmd.startsWith("W,")) {
    Serial.println("ACK,IGNORED");
    return;
  }
}

// ── Setup ────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);

  const int brightness = 4;
  dispN.setBrightness(brightness);
  dispS.setBrightness(brightness);
  dispE.setBrightness(brightness);
  dispW.setBrightness(brightness);
  dispT.setBrightness(brightness);

  startupAnimation();

  Serial.println("READY,UNO_B_TIMING");
}

// ── Loop ─────────────────────────────────────────────────────────────
void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') {
      handleCommand(lineBuf);
      lineBuf = "";
    } else if (c != '\r') {
      lineBuf += c;
    }
  }
}
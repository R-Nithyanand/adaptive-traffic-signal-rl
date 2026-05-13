# Week Progress Presentation Guide

Use this guide to present this week's work (Arduino hardware integration) clearly and confidently.

## 1) One-line summary to open with

"This week, we connected our RL traffic signal system to real hardware using two Arduino Uno R3 boards, so backend decisions now drive physical LEDs and 7-segment displays in real time."

## 2) What we completed this week

- Integrated the software backend with hardware using USB serial communication.
- Implemented Board A firmware for 12 traffic LEDs (N/S/E/W each with Red, Yellow, Green).
- Implemented Board B firmware for 5 TM1637 4-digit displays.
- Implemented a PC bridge script to:
  - Read RL simulation state from FastAPI (`/api/sim/step`)
  - Send phase commands to Board A
  - Send queue/wait metrics to Board B
- Wrote a complete wiring and run guide for repeatable setup.

## 3) Files to show in the demo

- `HARDWARE_ARDUINO_GUIDE.md`
- `files/hardware/pc_hardware_bridge.py`
- `files/hardware/uno_a_traffic_lights/uno_a_traffic_lights.ino`
- `files/hardware/uno_b_tm1637_displays/uno_b_tm1637_displays.ino`

## 4) Architecture explanation (talk track)

Say this while showing a simple block flow:

1. FastAPI backend computes current traffic signal action (`ai` or `fixed`).
2. `pc_hardware_bridge.py` polls backend every tick.
3. Bridge sends serial commands to two boards:
   - Uno A: signal light commands (`PHASE,0`, `PHASE,1`, `YELLOW,NS/EW`, `ALL_RED`)
   - Uno B: metrics (`Q,n,s,e,w` and `W,total`)
4. Hardware updates immediately:
   - LEDs show active traffic phase
   - TM1637 displays show direction-wise queues and total waiting

## 5) Live demo plan (5-7 minutes)

### Step A: Setup proof (1 minute)

Show:

- both Uno boards connected
- LED cluster wired to Uno A
- 5 TM1637 modules wired to Uno B

Mention:

- common ground is shared
- Uno A and Uno B are mapped to fixed COM ports

### Step B: Start backend (30 seconds)

From `files/` run:

```bash
python -m uvicorn app:app --port 8000
```

Say:

"Backend API is now serving simulation state and RL action decisions."

### Step C: Run hardware bridge (1 minute)

From `files/hardware/` run:

```bash
python pc_hardware_bridge.py --lights-port COM5 --display-port COM6 --mode ai
```

(Use your actual COM ports.)

Say:

"This bridge is translating backend state into serial commands for both boards."

### Step D: Show behavior (2-3 minutes)

Demonstrate:

- LED phase transitions (NS green/EW red, then switch)
- Yellow transition during phase change
- Queue displays changing on N, S, E, W
- Total waiting display updating continuously

Then run fixed mode for comparison:

```bash
python pc_hardware_bridge.py --lights-port COM5 --display-port COM6 --mode fixed
```

Say:

"Same hardware layer works for both AI and fixed modes; only the control policy changes."

## 6) Key technical points to emphasize

- We separated control intelligence from hardware actuation.
- Hardware layer is protocol-driven and reusable.
- Serial protocol is simple, debuggable, and extendable.
- Fail-safe exists (`ALL_RED` sent on bridge stop).
- Display values are clamped to 4 digits for stability.

## 7) Measurable progress statement

Use this exact statement:

"Before this week, the project was simulation-only. After this week, the backend can drive physical hardware in real time through two Arduino Uno boards, with live phase and queue visualization."

## 8) Likely professor questions + ready answers

### Q1: Is this real traffic sensing?

A: "Currently it is backend simulation state mapped to hardware. Next phase is replacing simulation input with physical sensor input while keeping the same serial control interface."

### Q2: Why two Arduino boards?

A: "One board is dedicated to timing-critical light control, the second to display rendering. This keeps firmware simple and avoids pin/performance bottlenecks."

### Q3: What if communication fails?

A: "Bridge sends `ALL_RED` on shutdown; next upgrade is heartbeat timeout in firmware to force all-red if serial commands stop."

### Q4: Is this scalable beyond this junction?

A: "Yes. The protocol and bridge can be extended for more intersections by adding board IDs and multiplexed command channels."

## 9) Slide structure (if needed)

Use 5 slides maximum:

1. Problem + weekly objective
2. Hardware architecture (backend -> bridge -> 2 Uno boards)
3. What was implemented (files + protocol)
4. Live demo snapshots/results
5. Next week plan

## 10) Next week plan to mention

- Add heartbeat watchdog on both Arduino firmware.
- Add command ACK monitoring and auto-retry in bridge.
- Add simple logging dashboard for serial command trace.
- Begin sensor integration pipeline (replace simulated queue input).

## 11) Final closing line

"This week’s milestone validates end-to-end hardware actuation from our RL system, which is the foundation for moving from simulation to deployable intersection prototypes."
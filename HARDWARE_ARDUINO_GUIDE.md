# Arduino Hardware Integration Guide

This guide connects the traffic RL backend to two Arduino Uno R3 boards.

## What this setup does

- Board A controls 12 traffic LEDs (N/S/E/W each has Red, Yellow, Green).
- Board B controls five 4-digit TM1637 displays.
- PC bridge script reads RL simulation step data from FastAPI and pushes it to both boards over USB serial.

## Files added

- `files/hardware/pc_hardware_bridge.py`
- `files/hardware/uno_a_traffic_lights/uno_a_traffic_lights.ino`
- `files/hardware/uno_b_tm1637_displays/uno_b_tm1637_displays.ino`

## 1) Wiring

### Board A (traffic LEDs)

Use one 220 ohm resistor per LED.

Pin mapping:

- North: R=2, Y=3, G=4
- South: R=5, Y=6, G=7
- East:  R=8, Y=9, G=10
- West:  R=11, Y=12, G=13

Connect LED anode to resistor to Arduino pin, and LED cathode to GND.

### Board B (TM1637 displays)

Each TM1637 module uses 2 pins (CLK, DIO). Use this mapping:

- Display N: CLK=2,  DIO=3
- Display S: CLK=4,  DIO=5
- Display E: CLK=6,  DIO=7
- Display W: CLK=8,  DIO=9
- Display T: CLK=10, DIO=11

Power each module from 5V and GND.

Display usage:

- Display N -> North queue
- Display S -> South queue
- Display E -> East queue
- Display W -> West queue
- Display T -> Total waiting

### Grounding

All grounds must be common:

- Uno A GND
- Uno B GND
- External 5V supply GND (if used)

## 2) Upload firmware

### Uno A

Upload:

- `files/hardware/uno_a_traffic_lights/uno_a_traffic_lights.ino`

### Uno B

Install Arduino library first:

- Library name: `TM1637Display`
- Author: Avishay Orpaz

Then upload:

- `files/hardware/uno_b_tm1637_displays/uno_b_tm1637_displays.ino`

## 3) Find COM ports

In Arduino IDE or Device Manager, identify both board ports, for example:

- Uno A -> COM5
- Uno B -> COM6

## 4) Start backend

From `files/`:

```bash
python -m uvicorn app:app --port 8000
```

## 5) Run hardware bridge

From `files/hardware/`:

```bash
python pc_hardware_bridge.py --lights-port COM5 --display-port COM6
```

Useful options:

```bash
python pc_hardware_bridge.py \
  --lights-port COM5 \
  --display-port COM6 \
  --mode ai \
  --tick-seconds 0.5 \
  --yellow-seconds 2.0
```

## Serial protocol used

### Commands sent to Uno A

- `PHASE,0` -> NS green, EW red
- `PHASE,1` -> EW green, NS red
- `YELLOW,NS` -> NS yellow transition
- `YELLOW,EW` -> EW yellow transition
- `ALL_RED` -> fail-safe stop state

### Commands sent to Uno B

- `Q,n,s,e,w` -> queue values for four directions
- `W,total` -> total waiting metric

## Notes

- Bridge clamps displayed values to 0..9999 (4-digit safe).
- Press Ctrl+C in bridge terminal to stop (it sends `ALL_RED` automatically).
- If the backend episode ends, bridge auto-restarts simulation.

## Optional next upgrades

- Add heartbeat timeout in Arduino sketches to force all-red on communication loss.
- Move from direct LED wiring to shift registers (74HC595) for cleaner expansion.
- Replace simulated `/api/sim/step` with direct real sensor input pipeline.

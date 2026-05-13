# SUMO Visual Simulation — Demo Guide

This guide explains how to run the visual SUMO traffic simulation to demonstrate the RL-based traffic signal optimizer.

---

## Prerequisites

### 1. Install SUMO

Download and install SUMO from: https://sumo.dlr.de/docs/Downloads.php

- **Windows:** Use the installer (`.msi`). Default path: `C:\Program Files (x86)\Eclipse\Sumo\`
- After installing, make sure the `SUMO_HOME` environment variable is set:
  ```
  SUMO_HOME = C:\Program Files (x86)\Eclipse\Sumo
  ```
  The installer usually does this automatically. Verify by opening a terminal and running:
  ```
  echo %SUMO_HOME%
  ```

### 2. Install Python Dependencies

```bash
cd P&T_RL_model_fe
pip install -r requirements.txt
```

This installs `traci` and `sumolib` (the SUMO Python bindings) along with everything else.

### 2.1 Configure Google Maps API Key (for live mode)

Set `GMAPS_API_KEY` before using `--mode live`:

```bash
GMAPS_API_KEY=your_google_maps_api_key_here
```

Use `.env.example` in the project root as a template.

### 3. Train the Model (if not already done)

A trained model should already be in `files/models/`. If not:
```bash
cd files
python train.py
```

---

## Running the Demo

All commands should be run from the `files/` directory:
```bash
cd P&T_RL_model_fe/files
```

### Option 1: RL Agent Demo (Recommended First Demo)

```bash
python run_sumo_demo.py
```

This opens **SUMO-GUI** showing the 4-way junction with vehicles. The trained PPO agent controls the traffic lights in real time. You'll see:
- Cars approaching from all 4 directions
- Traffic lights changing based on RL decisions
- Queues building and clearing dynamically

### Option 2: Fixed Timing Baseline

```bash
python run_sumo_demo.py --mode fixed
```

Same junction, but traffic lights follow a fixed 30-second cycle (alternating NS/EW). Notice how queues build up compared to the RL agent.

### Option 3: Side-by-Side Comparison (Best for Presentations)

```bash
python run_sumo_demo.py --mode compare
```

This runs the **RL agent first**, then the **fixed timing baseline** sequentially with the same traffic conditions. At the end, it prints a comparison:

```
  RL Agent total wait:        12345 vehicle-steps
  Fixed Timing total wait:    34567 vehicle-steps
  Improvement:                  64.3%
```

### Option 4: Live Google Maps Data

First, start the backend server in a separate terminal:
```bash
cd files
python -m uvicorn app:app --port 8000
```

Then run::
```bash
python run_sumo_demo.py --mode live
```

This fetches **real-time congestion** from Google Maps for the configured intersection and uses those values to set vehicle flow rates in SUMO. The RL agent then optimizes signals based on actual traffic conditions.

### Option 5: Custom Traffic Conditions

Set specific congestion values for each direction (0.0 = empty, 1.0 = fully jammed):

```bash
# Heavy north-south traffic, light east-west
python run_sumo_demo.py --congestion 0.9 0.8 0.2 0.1

# Rush hour — heavy everywhere
python run_sumo_demo.py --congestion 0.9 0.9 0.9 0.9

# Asymmetric — heavy east, light everything else
python run_sumo_demo.py --congestion 0.2 0.1 0.9 0.3
```

The four numbers are: **North South East West**.

### Option 6: Headless (No GUI, Stats Only)

```bash
python run_sumo_demo.py --no-gui --mode compare
```

Useful for running quick benchmarks without opening the SUMO window.

---

## What You'll See in SUMO-GUI

When SUMO-GUI opens:

1. **The Junction** — A 4-way intersection at the center of the screen with 2-lane roads in each direction.

2. **Vehicles** — Cars (colored rectangles) appear from the edges and drive towards the junction.

3. **Traffic Lights** — Colored indicators at the junction showing which lanes have green/yellow/red.

4. **What to Watch:**
   - **With RL agent:** Signals adapt to traffic. If the north-south direction is heavier, it gets more green time. Queues stay short.
   - **With fixed timing:** Signals alternate blindly every 30 seconds regardless of traffic. Queues pile up on busy approaches while the quiet direction gets unnecessary green time.

### SUMO-GUI Controls

| Action | How |
|--------|-----|
| **Zoom in/out** | Mouse scroll wheel |
| **Pan** | Right-click and drag |
| **Speed up simulation** | `Delay` slider at top (drag left = faster) |
| **Pause/Resume** | Space bar or the play/pause button |
| **Step one tick** | Click the step button (next to play) |
| **View vehicle info** | Left-click on any vehicle |
| **View TL state** | Left-click on the junction center |

### Adjusting Simulation Speed

The default GUI delay is 50ms per step. For a faster demo:
- Drag the **Delay slider** to the left (0ms = maximum speed)
- Or for a slower, more watchable pace, set it to 100–200ms

---

## Generating Routes from Google Maps

You can also regenerate the SUMO routes file independently:

```bash
cd files/sumo

# Default congestion values
python generate_routes.py

# Custom values
python generate_routes.py --north 0.8 --south 0.3 --east 0.6 --west 0.2

# From live API (backend must be running)
python generate_routes.py --from-api
```

This updates `files/sumo/junction.rou.xml` with vehicle flow rates proportional to the congestion scores.

---

## Demo Script (Suggested Presentation Flow)

1. **Start with the problem statement:** "Fixed-timing traffic signals waste green time on empty roads while vehicles queue on busy ones."

2. **Show Fixed Timing first:**
   ```bash
   python run_sumo_demo.py --mode fixed --congestion 0.8 0.3 0.6 0.2
   ```
   Point out the queues building on the north approach (high traffic) while east-west gets green with fewer cars.

3. **Show RL Agent on the same traffic:**
   ```bash
   python run_sumo_demo.py --congestion 0.8 0.3 0.6 0.2
   ```
   Point out how the agent gives more green time to North-South when it's busier.

4. **Run the comparison for hard numbers:**
   ```bash
   python run_sumo_demo.py --mode compare --congestion 0.8 0.3 0.6 0.2
   ```
   Show the printed improvement percentage.

5. **Show live Google Maps integration:**
   - Start the backend (`python -m uvicorn app:app --port 8000`)
   - Open the web dashboard at `http://localhost:8000` to show the SVG visualization
   - Run SUMO with live data: `python run_sumo_demo.py --mode live`
   - Explain: "The same real-world congestion data from Google Maps is now driving the SUMO simulation."

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| `SUMO_HOME not set` | Set the environment variable: `setx SUMO_HOME "C:\Program Files (x86)\Eclipse\Sumo"` then restart the terminal |
| `netconvert not found` | SUMO bin directory not in PATH. Add `%SUMO_HOME%\bin` to your system PATH |
| `No trained model found` | Run `python train.py` in the `files/` directory first |
| SUMO-GUI doesn't open | Check if `sumo-gui.exe` exists in `%SUMO_HOME%\bin`. Use `--no-gui` as a fallback |
| `traci` import error | Run `pip install traci sumolib` |
| `junction.net.xml` not found | Run: `cd files/sumo && netconvert --node-files junction.nod.xml --edge-files junction.edg.xml --connection-files junction.con.xml --tllogic-files junction.tll.xml --output-file junction.net.xml` |

---

## File Reference

| File | Purpose |
|------|---------|
| `files/run_sumo_demo.py` | Main demo launcher — run this |
| `files/sumo_env.py` | SUMO ↔ Gymnasium bridge (same obs/action as training env) |
| `files/sumo/junction.net.xml` | Compiled road network |
| `files/sumo/junction.rou.xml` | Vehicle routes and flow rates |
| `files/sumo/junction.sumocfg` | SUMO simulation config |
| `files/sumo/generate_routes.py` | Converts congestion scores → SUMO flows |

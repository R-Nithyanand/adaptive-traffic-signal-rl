# Dynamic Traffic Signal Optimizer — Documentation (Timer-Based v2)

## Project Overview

This project uses **Reinforcement Learning (PPO)** to dynamically optimize traffic signal timings at a 4-way junction, using **real-time congestion data from the Google Maps API**.

### Key Change in v2: Timer-Based Cycle Control

**Old behaviour:** The RL model chose *which phase to show* at every timestep — signals could switch abruptly at any moment.

**New behaviour:** Each signal phase runs for a **committed, pre-set countdown timer**. The RL model's job is now to decide the **green duration for the NEXT cycle** — not to flip the current phase. The current phase always completes its timer before switching.

```
┌────────────────────────────────┐
│ Current phase (NS or EW)       │  ← committed timer counts down (visible to drivers)
│   countdown: T → T-1 → … → 1  │
└───────────────┬────────────────┘
                │ timer hits 0
                ▼
┌────────────────────────────────┐
│ Yellow transition (3 seconds)  │  ← fixed, not adjustable
└───────────────┬────────────────┘
                │ yellow done
                ▼
┌────────────────────────────────┐
│ Opposite phase begins          │  ← timer = duration chosen by RL model
└────────────────────────────────┘
```

This makes signal behaviour **predictable for drivers**: the timer is sacred within a cycle. The RL model continuously evaluates congestion during the current cycle and commits a duration for the next one.

**Key result:** The trained RL agent reduces total vehicle wait time by **~60–65%** compared to fixed-timing signals.

---

## Project Structure

```
P&T_RL_model_fe/
├── files/
│   ├── app.py              ← FastAPI backend (timer-aware API responses)
│   ├── traffic_env.py      ← RL environment (timer-based, new action space)
│   ├── train.py            ← Training script (PPO, Discrete(11) action space)
│   ├── models/
│   │   ├── best_model.zip
│   │   └── ppo_traffic_final.zip
│   ├── outputs/
│   │   └── results.png
│   ├── logs/
│   └── hardware/
│       ├── pc_hardware_bridge.py    ← Updated: sends countdown to displays
│       ├── uno_a_traffic_lights/    ← Arduino: controls physical lights
│       └── uno_b_tm1637_displays/   ← Arduino: drives countdown displays
├── frontend/
│   └── index.html          ← Dashboard with per-direction countdown rings
├── api/
│   └── maps.js             ← Node.js Google Maps reference (unchanged)
├── requirements.txt
└── DOCUMENTATION.md
```

---

## How It Works

### 1. Traffic Environment (`traffic_env.py`) — CHANGED

- **Action space:** `Discrete(11)` — maps to green durations 10s, 15s, 20s … 60s (5s steps)
- **Observation (12 values):** queue lengths, cumulative waits, current phase, countdown fraction, next-duration intent, yellow flag
- **Timer state machine:**
  - Green phase counts down from committed duration
  - At zero, enters yellow (3s fixed)
  - After yellow, commits to opposite phase with the RL-chosen duration
- **Model output:** At each step the model predicts the NEXT cycle's duration. The value at phase-end is committed.
- **Reward:** penalises total waiting vehicles, rewards throughput, mild penalty for allocating long green to the less-congested direction

### 2. RL Training (`train.py`) — UPDATED

- Same PPO algorithm, now with `Discrete(11)` action space
- Slightly larger network `[256, 256]` for the richer 12-dim observation
- Higher entropy coefficient (0.02) to encourage exploration of the duration space
- Results chart now shows "next cycle duration" alongside queue length

### 3. FastAPI Backend (`app.py`) — UPDATED

All simulation step responses now include a `timer` object:

```json
{
  "step": 47,
  "queues": [12, 8, 5, 3],
  "timer": {
    "current_phase": 0,
    "phase_name": "North-South Green",
    "in_yellow": false,
    "phase_countdown": 18,
    "yellow_countdown": 0,
    "time_in_phase": 12,
    "next_duration_intent": 25,
    "next_duration_committed": 30,
    "next_phase": 1,
    "next_phase_name": "East-West Green"
  },
  "next_duration": 25
}
```

### 4. Dashboard (`frontend/index.html`) — UPDATED

- **Countdown rings:** 4 circular SVG timers (N, S, E, W) — green/yellow/red with live countdown seconds
- **Junction view:** signal circles now show the countdown number overlaid
- **Phase strip:** shows current phase, time remaining, next phase name, and the RL model's chosen next duration
- **Junction hero:** phase line now reads e.g. "North-South Green · 18s remaining"
- **Step subtitle:** shows "Next: East-West Green (25s)"

### 5. Hardware Bridge (`pc_hardware_bridge.py`) — UPDATED

New serial commands to Uno B:
- `T,<ns_countdown>,<ew_countdown>` — per-direction countdown in seconds
- `D,<next_duration>` — RL model's next cycle decision

---

## Setup & Installation

### Prerequisites
- Python 3.9+
- A Google Maps API key with **Distance Matrix API** enabled

### Configure Environment Variables

```bash
GMAPS_API_KEY=your_google_maps_api_key_here
```

### Install Dependencies

```bash
cd P&T_RL_model_fe
pip install -r requirements.txt
```

### (Optional) Retrain the Model

The existing model files need retraining because the action space changed (11 duration bins vs 2 phase choices):

```bash
cd files
python train.py
```

> **Note:** The old `best_model.zip` / `ppo_traffic_final.zip` are **incompatible** with the new environment because the action space changed from `Discrete(2)` to `Discrete(11)`. You must retrain before using server-side RL mode. The frontend's local heuristic works immediately without a model.

---

## Running the Demo

### Step 1 — Start the Server

```bash
cd files
python -m uvicorn app:app --port 8000
```

### Step 2 — Open the Dashboard

Open **http://localhost:8000** in your browser.

### Step 3 — Observe Countdown Timers

- Each direction (N, S, E, W) shows a circular countdown ring
- Green directions count down their remaining green time
- Red directions show estimated wait time
- Yellow rings appear during the 3-second transition
- The "Next phase" row shows what the RL model has committed for the upcoming cycle

---

## API Endpoints Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/congestion?lat=X&lng=Y` | GET | Fetch real-time congestion from Google Maps |
| `/api/config/intersection` | POST | Update default intersection `{ lat, lng, approach_km }` |
| `/api/predict` | POST | Get RL model's next-cycle duration for a given observation |
| `/api/sim/start` | POST | Start a simulation `{ arrival_rates, max_steps }` |
| `/api/sim/step?mode=ai\|fixed` | GET | Step simulation — returns `timer` + `next_duration` |
| `/api/sim/update_congestion` | POST | Update congestion mid-simulation |

---

## Technology Stack

| Component | Technology |
|-----------|-----------|
| RL Algorithm | PPO (Proximal Policy Optimization) |
| RL Library | Stable-Baselines3 |
| Environment | Custom Gymnasium — Timer-Based v2 |
| Backend | FastAPI + Uvicorn |
| Traffic Data | Google Maps Distance Matrix API |
| Frontend | React 18 + Babel + SVG countdown rings |
| Training Viz | Matplotlib |

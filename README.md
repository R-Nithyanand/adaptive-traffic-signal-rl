# 🚦 Traffic Signal Optimizer

An AI-powered traffic signal control system that uses Reinforcement Learning (PPO) to dynamically adjust green light durations based on real-time congestion data. The RL agent consistently outperforms fixed-timing controllers by reducing vehicle wait times.

---

## Overview

The system trains a [Proximal Policy Optimization (PPO)](https://stable-baselines3.readthedocs.io/) agent to decide the optimal green phase duration for each traffic cycle at a 4-way intersection. Instead of switching phases immediately, the agent commits to a next-cycle duration — making decisions that respect the current phase timer and avoid abrupt signal changes.

Live congestion data is pulled from the **Google Maps Distance Matrix API** and fed into the RL model to produce adaptive signal timings. A web dashboard visualizes the simulation in real time, comparing AI vs. fixed timing side by side.

---

## Features

- **PPO-based RL agent** trained on diverse traffic scenarios (rush hour, quiet, asymmetric, etc.)
- **Timer-based action space** — agent sets next-cycle green duration (5–90 s), not an immediate switch
- **Google Maps integration** — real congestion scores drive arrival rates
- **SUMO simulation support** — validate the trained model in a full traffic microsimulator
- **FastAPI backend** — REST API for inference, simulation stepping, and comparison mode
- **Live dashboard** — React-based frontend showing queue lengths, phase timers, and cumulative wait reduction
- **Hardware bridge** — Arduino integration for physical traffic light and countdown display demos

---

## Project Structure

```
.
├── files/
│   ├── traffic_env.py        # Core Gymnasium environment (mock simulation)
│   ├── sumo_env.py           # SUMO/TraCI-backed environment
│   ├── train.py              # PPO training script
│   ├── quick_train.py        # Fast training run for testing
│   ├── visualize.py          # Plot training results
│   ├── app.py                # FastAPI backend (inference + simulation API)
│   ├── TrafficDashboard.jsx  # React dashboard component
│   ├── run_sumo_demo.py      # Run trained model in SUMO-GUI
│   ├── test_dynamic_timing.py
│   ├── models/               # Saved PPO model checkpoints
│   ├── sumo/                 # SUMO network and route files
│   ├── hardware/             # Arduino sketches and PC bridge script
│   └── logs/                 # TensorBoard training logs
├── frontend/
│   ├── index.html            # Main dashboard
│   └── comparison.html       # Fixed vs AI side-by-side view
├── api/
│   ├── server.js             # Node.js Maps API proxy
│   └── maps.js               # Google Maps helper functions
├── models/                   # Top-level model copies
├── requirements.txt
├── .env.example          # Template — copy to .env and fill in your keys
└── .env                  # Your local secrets (not committed)
```

---

## Quick Start

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy the example file and fill in your values:

```bash
cp .env.example .env
```

Then edit `.env`:

```env
# Google Maps API key (Distance Matrix API must be enabled)
GMAPS_API_KEY=your_google_maps_api_key_here
GOOGLE_MAPS_API_KEY=your_google_maps_api_key_here

# Coordinates of the intersection you want to monitor
INTERSECTION_LAT=51.5074
INTERSECTION_LNG=-0.1278
INTERSECTION_APPROACH_KM=1.0
```

### 3. Train the RL agent

```bash
cd files
python train.py
```

Trained models are saved to `files/models/` (and `models/`). Training takes ~5–10 minutes with the default config (500k timesteps, 8 parallel envs).

For a faster test run:

```bash
cd files
python quick_train.py
```

### 4. Start the backend API

```bash
cd files
uvicorn app:app --reload --port 8000
```

The API will be available at `http://localhost:8000`. The frontend dashboard is served automatically from the `/frontend` directory.

### 5. (Optional) Start the Maps API proxy

```bash
cd api
npm install
node server.js
```

This runs a Node.js proxy on port 5000 for Google Maps geocoding and distance requests.

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/congestion` | Fetch live congestion scores from Google Maps |
| `POST` | `/api/config/intersection` | Set intersection coordinates |
| `POST` | `/api/predict` | Get RL model's recommended green duration |
| `POST` | `/api/sim/start` | Start a new simulation episode |
| `GET` | `/api/sim/step?mode=ai\|fixed` | Advance simulation one step |
| `POST` | `/api/sim/update_congestion` | Update arrival rates mid-simulation |
| `POST` | `/api/comparison/start` | Start fixed vs AI comparison |
| `GET` | `/api/comparison/step` | Step both simulations simultaneously |

---

## SUMO Demo

Requires [SUMO](https://sumo.dlr.de/docs/Downloads.php) installed and `SUMO_HOME` set.

```bash
cd files
python run_sumo_demo.py
```

This opens SUMO-GUI and runs the trained PPO model on the simulated junction network.

---

## Hardware Demo

See [`HARDWARE_ARDUINO_GUIDE.md`](HARDWARE_ARDUINO_GUIDE.md) for wiring diagrams and setup instructions.

- **Uno A** (`files/hardware/uno_a_traffic_lights/`) — controls RGB traffic lights
- **Uno B** (`files/hardware/uno_b_tm1637_displays/`) — drives TM1637 countdown displays
- **PC bridge** (`files/hardware/pc_hardware_bridge.py`) — relays RL decisions to Arduinos over serial

---

## Training Details

| Parameter | Value |
|-----------|-------|
| Algorithm | PPO (Stable-Baselines3) |
| Policy | MlpPolicy (128 × 128) |
| Timesteps | 500,000 |
| Parallel envs | 8 |
| Episode length | 600 steps |
| Action space | Discrete(N bins) → green duration 5–90 s |
| Observation | 12 floats (queues, wait times, phase, timer) |
| Reward | −(total queue) + 0.05 × departures − 0.1 × switch penalty |

Training scenarios cover heavy N-S, heavy E-W, diagonal, uniform, rush hour, quiet, and asymmetric traffic patterns.

---

## Results

The PPO agent typically achieves **20–40% reduction in cumulative vehicle wait time** compared to a fixed 30 s/30 s timing plan, evaluated over 10 episodes using Google Maps congestion reference data.

Training curves and comparison charts are saved to `outputs/results.png` after running `train.py`.

---

## Requirements

- Python 3.9+
- Node.js 18+ (for Maps API proxy)
- SUMO 1.18+ (optional, for SUMO demo)
- Arduino IDE (optional, for hardware demo)
- Google Maps API key with Distance Matrix API enabled

---

## License

[MIT](LICENSE)

"""
app.py — FastAPI backend integrating Google Maps API + RL inference.

Run:  cd files && uvicorn app:app --reload --port 8000
Then open:  http://localhost:8000  (serves the dashboard)

Environment variables:
    GMAPS_API_KEY  — Google Maps API key (required for live Maps endpoints)

KEY CHANGE: The RL model now outputs a next-cycle GREEN DURATION (seconds)
instead of an immediate phase switch. The API exposes full timer state so
the frontend can display per-signal countdowns.
"""

import os
import numpy as np
import requests
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

from traffic_env import (
    TrafficJunctionEnv, PHASES, DIRECTIONS,
    N_DURATION_BINS, bin_to_duration, duration_to_bin,
    MIN_GREEN, MAX_GREEN,
)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR    = os.path.join(BASE_DIR, "models")
FRONTEND_DIR = os.path.join(BASE_DIR, "..", "frontend")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GMAPS_API_KEY = os.environ.get("GMAPS_API_KEY", "")

# Startup check
if GMAPS_API_KEY:
    print(f"[STARTUP] ✅ Google Maps API key loaded: {GMAPS_API_KEY[:10]}...{GMAPS_API_KEY[-4:]}")
else:
    print("[STARTUP] ⚠️  WARNING: GMAPS_API_KEY not found! Live traffic data will not work.")
    print("[STARTUP]    Make sure .env file exists with GMAPS_API_KEY=your_key_here")

intersection_config = {
    "lat": float(os.environ.get("INTERSECTION_LAT", 0.0)),
    "lng": float(os.environ.get("INTERSECTION_LNG", 0.0)),
    "approach_km": float(os.environ.get("INTERSECTION_APPROACH_KM", 1.0)),
}

# ---------------------------------------------------------------------------
# RL Model (lazy-loaded)
# ---------------------------------------------------------------------------
_model = None


def get_model():
    global _model
    if _model is not None:
        return _model
    try:
        from stable_baselines3 import PPO
        best  = os.path.join(MODEL_DIR, "best_model.zip")
        final = os.path.join(MODEL_DIR, "ppo_traffic_final.zip")
        if os.path.exists(best):
            _model = PPO.load(best)
            print(f"[MODEL] Loaded best_model from {best}")
        elif os.path.exists(final):
            _model = PPO.load(final)
            print(f"[MODEL] Loaded ppo_traffic_final from {final}")
        else:
            print("[MODEL] No trained model found. Run train.py first.")
    except Exception as e:
        print(f"[MODEL] Could not load: {e}")
    return _model


# ---------------------------------------------------------------------------
# Google Maps — congestion estimation (unchanged)
# ---------------------------------------------------------------------------
FREE_FLOW_SPEED_KMH = 40


def _approach_points(lat, lng, km):
    deg = km * 0.009
    return {
        "north": f"{lat + deg},{lng}",
        "south": f"{lat - deg},{lng}",
        "east":  f"{lat},{lng + deg}",
        "west":  f"{lat},{lng - deg}",
    }


def fetch_congestion(lat, lng, approach_km=1.0):
    destination = f"{lat},{lng}"
    approaches  = _approach_points(lat, lng, approach_km)
    scores, raw = {}, {}

    if not GMAPS_API_KEY:
        return {d: 0.3 for d in approaches}, {d: {"error": "GMAPS_API_KEY not configured"} for d in approaches}

    for direction, origin in approaches.items():
        try:
            resp = requests.get(
                "https://maps.googleapis.com/maps/api/distancematrix/json",
                params={"origins": origin, "destinations": destination,
                        "departure_time": "now", "key": GMAPS_API_KEY},
                timeout=10,
            )
            data = resp.json()
            if data.get("status") != "OK":
                scores[direction] = 0.3
                raw[direction] = {"error": data.get("status", "UNKNOWN")}
                continue
            element = data["rows"][0]["elements"][0]
            if element.get("status") != "OK":
                scores[direction] = 0.3
                raw[direction] = {"error": element.get("status", "UNKNOWN")}
                continue
            duration_s = element["duration"]["value"]
            distance_m = element["distance"]["value"]
            traffic_s  = element.get("duration_in_traffic", {}).get("value")
            if traffic_s is not None and duration_s > 0:
                ratio = (traffic_s - duration_s) / duration_s
            else:
                free_flow_s = (distance_m / 1000) / FREE_FLOW_SPEED_KMH * 3600
                ratio = (duration_s - free_flow_s) / free_flow_s if free_flow_s > 30 else 0.0
            score = round(min(max(ratio, 0.05), 1.0), 3)
            scores[direction] = score
            raw[direction] = {
                "distance_m": distance_m, "duration_s": duration_s,
                "duration_in_traffic_s": traffic_s, "congestion_score": score, "origin": origin,
            }
        except Exception as e:
            scores[direction] = 0.3
            raw[direction] = {"error": str(e)}

    return scores, raw


# ---------------------------------------------------------------------------
# Server-side simulation state
# ---------------------------------------------------------------------------
_env: Optional[TrafficJunctionEnv] = None
_env_fixed: Optional[TrafficJunctionEnv] = None  # Separate env for fixed timing comparison
_env_ai: Optional[TrafficJunctionEnv] = None     # Separate env for AI timing comparison


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    get_model()
    yield

app = FastAPI(title="Traffic Signal Optimizer — Timer Mode", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
class IntersectionConfig(BaseModel):
    lat: float
    lng: float
    approach_km: Optional[float] = 1.0


class SimStartRequest(BaseModel):
    arrival_rates: Optional[dict] = None
    max_steps: Optional[int] = 3600


class PredictRequest(BaseModel):
    observation: list   # 12 floats


# ---------------------------------------------------------------------------
# Endpoints — Google Maps
# ---------------------------------------------------------------------------
@app.get("/api/congestion")
def congestion_endpoint(lat: Optional[float] = None, lng: Optional[float] = None,
                        approach_km: Optional[float] = None):
    cfg = dict(intersection_config)
    if lat is not None:        cfg["lat"]         = lat
    if lng is not None:        cfg["lng"]         = lng
    if approach_km is not None: cfg["approach_km"] = approach_km
    scores, raw = fetch_congestion(cfg["lat"], cfg["lng"], cfg["approach_km"])
    return {"congestion": scores, "raw": raw, "intersection": cfg}


@app.post("/api/config/intersection")
def set_intersection(cfg: IntersectionConfig):
    global intersection_config
    intersection_config = {"lat": cfg.lat, "lng": cfg.lng, "approach_km": cfg.approach_km}
    return {"intersection": intersection_config}


# ---------------------------------------------------------------------------
# Endpoints — RL prediction
# ---------------------------------------------------------------------------
@app.post("/api/predict")
def predict_action(req: PredictRequest):
    """
    Get the RL model's recommended next-cycle green duration for a given state.
    Returns the action bin and the corresponding duration in seconds.
    """
    m = get_model()
    if m is None:
        return {"error": "No trained model found. Run train.py first."}
    obs = np.array(req.observation, dtype=np.float32)
    action, _ = m.predict(obs, deterministic=True)
    action = int(action)
    duration = bin_to_duration(action)
    return {
        "action":   action,
        "duration": duration,
        "phase":    PHASES[0] if action < N_DURATION_BINS // 2 else PHASES[1],
    }


# ---------------------------------------------------------------------------
# Endpoints — server-side simulation
# ---------------------------------------------------------------------------
@app.post("/api/sim/start")
def start_simulation(req: SimStartRequest):
    global _env
    _env = TrafficJunctionEnv(max_steps=req.max_steps)
    if req.arrival_rates:
        _env.update_arrival_rates(req.arrival_rates)
    obs, _ = _env.reset()
    timer  = _env.get_timer_state()
    return {"observation": obs.tolist(), "step": 0, "done": False, "timer": timer}


@app.get("/api/sim/step")
def step_simulation(mode: str = "ai"):
    """
    Advance the simulation by one step.

    In 'ai' mode:  the PPO model picks the next-cycle duration (action).
    In 'fixed' mode: alternates 30s NS / 30s EW regardless of congestion.

    Both modes respect the committed timer — no abrupt switches.
    The timer state (countdown, next duration, yellow status) is included
    in the response so the frontend can display per-lane timers.
    """
    global _env
    if _env is None:
        return {"error": "No simulation running. POST /api/sim/start first."}

    obs = _env._get_obs()

    if mode == "ai":
        m = get_model()
        if m is not None:
            action, _ = m.predict(obs, deterministic=True)
            action = int(action)
            print(f"[AI] Model predicted action {action} → {bin_to_duration(action)}s")
        else:
            print("[AI] No model loaded, using heuristic fallback")
            # HIGHLY RESPONSIVE Heuristic: Shows dramatic variation for demo
            q = _env.queues
            ns_queue = q[0] + q[1]  # North + South
            ew_queue = q[2] + q[3]  # East + West
            total_q  = ns_queue + ew_queue or 1
            
            # Determine which phase needs more time
            next_phase = 1 - _env.current_phase
            
            # Calculate queue for the NEXT phase (the one about to get green)
            if next_phase == 0:  # Next is North-South
                next_phase_q = ns_queue
                other_phase_q = ew_queue
            else:  # Next is East-West
                next_phase_q = ew_queue
                other_phase_q = ns_queue
            
            # SUPER RESPONSIVE ALGORITHM - Shows variation even with small differences
            if total_q < 3:
                # Almost no traffic - minimum time
                dur = MIN_GREEN
            elif next_phase_q < 3:
                # Next phase has very little traffic - give minimum
                dur = MIN_GREEN + 5  # 10s
            elif next_phase_q > 40:
                # Next phase has VERY HEAVY traffic - give maximum
                dur = MAX_GREEN
            elif next_phase_q > 25:
                # Heavy traffic - give 60-80s
                dur = 60 + int((next_phase_q - 25) * 1.5)
            elif next_phase_q > 15:
                # Moderate-high traffic - give 35-60s
                dur = 35 + int((next_phase_q - 15) * 2.5)
            elif next_phase_q > 8:
                # Moderate traffic - give 20-35s
                dur = 20 + int((next_phase_q - 8) * 2)
            else:
                # Light traffic - give 10-20s
                dur = 10 + int(next_phase_q * 1.2)
            
            # BOOST if next phase has MORE traffic than current
            if next_phase_q > other_phase_q * 1.3:
                dur = min(MAX_GREEN, dur + 15)
            elif next_phase_q > other_phase_q * 1.1:
                dur = min(MAX_GREEN, dur + 8)
            
            # REDUCE if next phase has LESS traffic than current
            if next_phase_q < other_phase_q * 0.7:
                dur = max(MIN_GREEN, dur - 10)
            elif next_phase_q < other_phase_q * 0.9:
                dur = max(MIN_GREEN, dur - 5)
            
            # Ensure within bounds
            dur = max(MIN_GREEN, min(MAX_GREEN, dur))
            
            print(f"[HEURISTIC] NS={ns_queue:.0f}, EW={ew_queue:.0f}, Next phase={next_phase}, Next queue={next_phase_q:.0f} → Duration={dur}s")
            action = duration_to_bin(dur)
    else:
        # Fixed mode: always 30s green for each phase
        action = duration_to_bin(30)

    obs, reward, terminated, truncated, info = _env.step(action)
    timer = _env.get_timer_state()

    return {
        "observation":  obs.tolist(),
        "step":         _env.step_count,
        "done":         terminated or truncated,
        "reward":       float(reward),
        "action":       action,
        "next_duration": bin_to_duration(action),
        "queues":       info["queues"].tolist(),
        "total_waiting": info["total_waiting"],
        "timer":        timer,
    }


@app.post("/api/sim/update_congestion")
def update_sim_congestion(body: dict):
    global _env
    if _env is None:
        return {"error": "No simulation running."}
    congestion = body.get("congestion", {})
    _env.update_arrival_rates(congestion)
    return {"arrival_rates": dict(_env.arrival_rates)}


# ---------------------------------------------------------------------------
# Endpoints — Comparison Mode (Fixed vs AI side-by-side)
# ---------------------------------------------------------------------------
@app.post("/api/comparison/start")
def start_comparison():
    """Start both fixed and AI simulations with identical initial conditions."""
    global _env_fixed, _env_ai
    
    # Create identical environments
    _env_fixed = TrafficJunctionEnv(max_steps=3600)
    _env_ai = TrafficJunctionEnv(max_steps=3600)
    
    # Use same random seed for fair comparison
    obs_fixed, _ = _env_fixed.reset(seed=42)
    obs_ai, _ = _env_ai.reset(seed=42)
    
    timer_fixed = _env_fixed.get_timer_state()
    timer_ai = _env_ai.get_timer_state()
    
    return {
        "fixed": {"observation": obs_fixed.tolist(), "step": 0, "done": False, "timer": timer_fixed},
        "ai": {"observation": obs_ai.tolist(), "step": 0, "done": False, "timer": timer_ai}
    }


@app.get("/api/comparison/step")
def step_comparison():
    """Step both simulations simultaneously."""
    global _env_fixed, _env_ai
    
    if _env_fixed is None or _env_ai is None:
        return {"error": "No comparison running. POST /api/comparison/start first."}
    
    # Step fixed timing (always 30s)
    fixed_action = duration_to_bin(30)
    obs_fixed, reward_fixed, done_fixed, _, info_fixed = _env_fixed.step(fixed_action)
    timer_fixed = _env_fixed.get_timer_state()
    
    # Step AI timing (dynamic)
    obs_ai = _env_ai._get_obs()
    m = get_model()
    if m is not None:
        ai_action, _ = m.predict(obs_ai, deterministic=True)
        ai_action = int(ai_action)
    else:
        # Use heuristic
        q = _env_ai.queues
        ns_queue = q[0] + q[1]
        ew_queue = q[2] + q[3]
        total_q = ns_queue + ew_queue or 1
        next_phase = 1 - _env_ai.current_phase
        
        if next_phase == 0:
            next_phase_q = ns_queue
            other_phase_q = ew_queue
        else:
            next_phase_q = ew_queue
            other_phase_q = ns_queue
        
        if total_q < 3:
            dur = MIN_GREEN
        elif next_phase_q < 3:
            dur = MIN_GREEN + 5
        elif next_phase_q > 40:
            dur = MAX_GREEN
        elif next_phase_q > 25:
            dur = 60 + int((next_phase_q - 25) * 1.5)
        elif next_phase_q > 15:
            dur = 35 + int((next_phase_q - 15) * 2.5)
        elif next_phase_q > 8:
            dur = 20 + int((next_phase_q - 8) * 2)
        else:
            dur = 10 + int(next_phase_q * 1.2)
        
        if next_phase_q > other_phase_q * 1.3:
            dur = min(MAX_GREEN, dur + 15)
        elif next_phase_q > other_phase_q * 1.1:
            dur = min(MAX_GREEN, dur + 8)
        
        if next_phase_q < other_phase_q * 0.7:
            dur = max(MIN_GREEN, dur - 10)
        elif next_phase_q < other_phase_q * 0.9:
            dur = max(MIN_GREEN, dur - 5)
        
        dur = max(MIN_GREEN, min(MAX_GREEN, dur))
        ai_action = duration_to_bin(dur)
    
    obs_ai, reward_ai, done_ai, _, info_ai = _env_ai.step(ai_action)
    timer_ai = _env_ai.get_timer_state()
    
    return {
        "fixed": {
            "observation": obs_fixed.tolist(),
            "step": _env_fixed.step_count,
            "done": done_fixed,
            "reward": float(reward_fixed),
            "action": fixed_action,
            "next_duration": bin_to_duration(fixed_action),
            "queues": info_fixed["queues"].tolist(),
            "total_waiting": info_fixed["total_waiting"],
            "timer": timer_fixed,
        },
        "ai": {
            "observation": obs_ai.tolist(),
            "step": _env_ai.step_count,
            "done": done_ai,
            "reward": float(reward_ai),
            "action": ai_action,
            "next_duration": bin_to_duration(ai_action),
            "queues": info_ai["queues"].tolist(),
            "total_waiting": info_ai["total_waiting"],
            "timer": timer_ai,
        }
    }


# ---------------------------------------------------------------------------
# Serve frontend (must be LAST — catch-all mount)
# ---------------------------------------------------------------------------
if os.path.isdir(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")

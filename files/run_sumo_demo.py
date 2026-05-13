"""
run_sumo_demo.py
----------------
Launch a visual SUMO demonstration comparing:
  - RL Agent (PPO) controlling signals
  - Fixed Timing baseline

Modes:
  --mode rl       Run with the trained PPO agent (default)
  --mode fixed    Run with fixed 30s cycle timing
  --mode compare  Run both side-by-side (two SUMO windows)
  --mode live     Fetch Google Maps congestion and run RL agent

Usage:
    cd files
    python run_sumo_demo.py                          # RL agent demo (SUMO-GUI)
    python run_sumo_demo.py --mode fixed             # Fixed timing demo
    python run_sumo_demo.py --mode compare           # Side-by-side comparison
    python run_sumo_demo.py --mode live              # Live Google Maps data
    python run_sumo_demo.py --no-gui                 # Headless (stats only)
    python run_sumo_demo.py --congestion 0.8 0.3 0.6 0.2  # Custom N S E W
"""

import argparse
import os
import sys
import time
import numpy as np

# Add files/ to path so we can import traffic_env, sumo_env
FILES_DIR = os.path.dirname(os.path.abspath(__file__))
if FILES_DIR not in sys.path:
    sys.path.insert(0, FILES_DIR)


def load_model():
    """Load the trained PPO model."""
    from stable_baselines3 import PPO

    models_dir = os.path.join(FILES_DIR, "models")
    best = os.path.join(models_dir, "best_model.zip")
    final = os.path.join(models_dir, "ppo_traffic_final.zip")

    if os.path.exists(best):
        model = PPO.load(best)
        print(f"[MODEL] Loaded: {best}")
    elif os.path.exists(final):
        model = PPO.load(final)
        print(f"[MODEL] Loaded: {final}")
    else:
        print("[MODEL] No trained model found. Run train.py first.")
        sys.exit(1)
    return model


def fetch_live_congestion() -> dict:
    """Fetch congestion from the running FastAPI backend."""
    import requests
    try:
        resp = requests.get("http://localhost:8000/api/congestion", timeout=10)
        resp.raise_for_status()
        congestion = resp.json()["congestion"]
        print(f"[LIVE] Congestion from Google Maps: {congestion}")
        return congestion
    except Exception as e:
        print(f"[LIVE] Could not fetch from API: {e}")
        print("[LIVE] Using default congestion values.")
        return {"north": 0.4, "south": 0.3, "east": 0.5, "west": 0.2}


def regenerate_routes(congestion: dict):
    """Regenerate SUMO route file from congestion scores."""
    sys.path.insert(0, os.path.join(FILES_DIR, "sumo"))
    from generate_routes import generate_route_xml
    output = os.path.join(FILES_DIR, "sumo", "junction.rou.xml")
    xml_content = generate_route_xml(congestion)
    with open(output, "w", encoding="utf-8") as f:
        f.write(xml_content)
    print(f"[ROUTES] Generated with congestion: {congestion}")


def build_network():
    """Build the SUMO .net.xml from node/edge/connection/tll files."""
    sumo_dir = os.path.join(FILES_DIR, "sumo")
    net_file = os.path.join(sumo_dir, "junction.net.xml")

    # Check if network already exists
    if os.path.exists(net_file):
        print(f"[NET] Using existing network: {net_file}")
        return

    print("[NET] Building SUMO network...")
    import subprocess
    cmd = [
        "netconvert",
        "--node-files", os.path.join(sumo_dir, "junction.nod.xml"),
        "--edge-files", os.path.join(sumo_dir, "junction.edg.xml"),
        "--connection-files", os.path.join(sumo_dir, "junction.con.xml"),
        "--tllogic-files", os.path.join(sumo_dir, "junction.tll.xml"),
        "--output-file", net_file,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[NET] netconvert failed:\n{result.stderr}")
        sys.exit(1)
    print(f"[NET] Network built: {net_file}")


def run_rl_demo(gui: bool, max_steps: int, congestion: dict, label: str = "rl"):
    """Run the RL agent in SUMO and return episode summary."""
    from sumo_env import SumoTrafficEnv

    model = load_model()
    regenerate_routes(congestion)

    env = SumoTrafficEnv(gui=gui, max_steps=max_steps, label=label)
    obs, _ = env.reset()
    done = False
    step = 0

    print(f"\n{'='*60}")
    print(f"  SUMO RL AGENT DEMO — {'GUI' if gui else 'Headless'}")
    print(f"  Congestion: {congestion}")
    print(f"  Max steps: {max_steps}")
    print(f"{'='*60}\n")

    while not done:
        action, _ = model.predict(obs, deterministic=True)
        obs, reward, done, truncated, info = env.step(int(action))
        step += 1

        if step % 100 == 0:
            print(f"  Step {step:4d} | Phase: {info['current_phase']:20s} | "
                  f"Waiting: {info['total_waiting']:5.0f} | Reward: {reward:+.3f}")

    summary = env.get_episode_summary()
    env.close()

    print(f"\n[RL AGENT] Results:")
    print(f"  Total wait:        {summary['total_wait']:.0f} vehicle-steps")
    print(f"  Avg wait/step:     {summary['avg_wait_per_step']:.2f}")
    return summary


def run_fixed_demo(gui: bool, max_steps: int, congestion: dict, cycle: int = 30,
                   label: str = "fixed"):
    """Run fixed-timing baseline in SUMO and return episode summary."""
    from sumo_env import SumoTrafficEnv

    regenerate_routes(congestion)

    env = SumoTrafficEnv(gui=gui, max_steps=max_steps, label=label)
    obs, _ = env.reset()
    done = False
    step = 0

    print(f"\n{'='*60}")
    print(f"  SUMO FIXED TIMING DEMO — {'GUI' if gui else 'Headless'}")
    print(f"  Cycle length: {cycle}s")
    print(f"  Congestion: {congestion}")
    print(f"{'='*60}\n")

    while not done:
        action = (step // cycle) % 2
        obs, reward, done, truncated, info = env.step(action)
        step += 1

        if step % 100 == 0:
            print(f"  Step {step:4d} | Phase: {info['current_phase']:20s} | "
                  f"Waiting: {info['total_waiting']:5.0f}")

    summary = env.get_episode_summary()
    env.close()

    print(f"\n[FIXED TIMING] Results:")
    print(f"  Total wait:        {summary['total_wait']:.0f} vehicle-steps")
    print(f"  Avg wait/step:     {summary['avg_wait_per_step']:.2f}")
    return summary


def run_comparison(gui: bool, max_steps: int, congestion: dict):
    """Run RL and Fixed sequentially and compare results."""
    print("\n" + "=" * 60)
    print("  RUNNING COMPARISON: RL Agent vs Fixed Timing")
    print("=" * 60)

    rl_summary = run_rl_demo(gui, max_steps, congestion, label="rl_compare")
    fixed_summary = run_fixed_demo(gui, max_steps, congestion, label="fixed_compare")

    # Comparison
    rl_wait = rl_summary["total_wait"]
    fixed_wait = fixed_summary["total_wait"]
    if fixed_wait > 0:
        improvement = (fixed_wait - rl_wait) / fixed_wait * 100
    else:
        improvement = 0

    print(f"\n{'='*60}")
    print(f"  COMPARISON RESULTS")
    print(f"{'='*60}")
    print(f"  RL Agent total wait:    {rl_wait:>10.0f} vehicle-steps")
    print(f"  Fixed Timing total wait:{fixed_wait:>10.0f} vehicle-steps")
    print(f"  Improvement:            {improvement:>10.1f}%")
    print(f"{'='*60}")

    return rl_summary, fixed_summary, improvement


def main():
    parser = argparse.ArgumentParser(
        description="Run SUMO visual demo of RL traffic signal optimization"
    )
    parser.add_argument("--mode", choices=["rl", "fixed", "compare", "live"],
                        default="rl", help="Demo mode (default: rl)")
    parser.add_argument("--no-gui", action="store_true",
                        help="Run headless (no SUMO-GUI window)")
    parser.add_argument("--steps", type=int, default=3600,
                        help="Simulation steps (default: 3600 = 1 hour)")
    parser.add_argument("--congestion", nargs=4, type=float, default=None,
                        metavar=("N", "S", "E", "W"),
                        help="Congestion scores for N S E W (0.0–1.0)")
    args = parser.parse_args()

    gui = not args.no_gui

    # Determine congestion values
    if args.mode == "live":
        congestion = fetch_live_congestion()
    elif args.congestion:
        congestion = {
            "north": args.congestion[0],
            "south": args.congestion[1],
            "east":  args.congestion[2],
            "west":  args.congestion[3],
        }
    else:
        congestion = {"north": 0.4, "south": 0.3, "east": 0.5, "west": 0.2}

    # Build network if needed
    build_network()

    # Run chosen mode
    if args.mode == "rl" or args.mode == "live":
        run_rl_demo(gui, args.steps, congestion)
    elif args.mode == "fixed":
        run_fixed_demo(gui, args.steps, congestion)
    elif args.mode == "compare":
        run_comparison(gui, args.steps, congestion)


if __name__ == "__main__":
    main()

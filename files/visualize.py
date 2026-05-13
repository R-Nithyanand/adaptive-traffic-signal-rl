"""
visualize.py
------------
Terminal animation showing your trained PPO agent controlling
the traffic junction in real time. No extra installs needed.

Run: python visualize.py
"""

import time
import os
import numpy as np
from stable_baselines3 import PPO
from traffic_env import TrafficJunctionEnv, PHASES

# ── Config ────────────────────────────────────────────────────────────
MODEL_PATH   = "models/ppo_traffic_final"
MAX_STEPS    = 200          # how many steps to visualize
STEP_DELAY   = 0.3          # seconds between steps (lower = faster)
MODE         = "fixed"         # "ai" or "fixed" to compare
MAPS_CONGESTION = {
    "north": 0.7,
    "south": 0.4,
    "east":  0.7,
    "west":  0.2,
}
# ──────────────────────────────────────────────────────────────────────

# Signal colors in terminal
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"
CLEAR  = "\033c"   # clear terminal screen


def queue_bar(count, max_q=30, width=25):
    """Renders a colored ASCII progress bar for queue length."""
    filled = int((count / max_q) * width)
    empty  = width - filled

    if count > 20:
        color = RED
    elif count > 10:
        color = YELLOW
    else:
        color = GREEN

    bar = color + "█" * filled + DIM + "░" * empty + RESET
    return bar


def signal_light(is_green):
    """Renders a colored circle for signal state."""
    if is_green:
        return GREEN + "⬤  GREEN" + RESET
    else:
        return RED + "⬤  RED  " + RESET


def draw_junction(queues, phase, step, reward, total_wait, history):
    """Draws the full terminal frame."""
    green_lanes = {
        0: [0, 1],
        1: [2, 3],
        2: [0],
        3: [2],
    }.get(int(phase), [])

    dirs      = ["NORTH", "SOUTH", "EAST ", "WEST "]
    dir_icons = ["  ↑  ", "  ↓  ", "  →  ", "  ←  "]
    q         = [int(x) for x in queues]

    # Mini history sparkline
    spark_vals = history[-40:] if len(history) >= 2 else [0]
    spark_max  = max(spark_vals) if max(spark_vals) > 0 else 1
    sparks     = " ".join(
        ["▁","▂","▃","▄","▅","▆","▇","█"][min(7, int((v / spark_max) * 7))]
        for v in spark_vals
    )

    phase_name = PHASES[int(phase)]

    lines = []
    lines.append(BOLD + "━" * 58 + RESET)
    lines.append(BOLD + "  🚦  TRAFFIC SIGNAL OPTIMIZER — LIVE VIEW" + RESET)
    lines.append(DIM  + "━" * 58 + RESET)
    lines.append(f"  Step : {CYAN}{step:>4}{RESET}   "
                 f"Reward : {CYAN}{reward:>7.2f}{RESET}   "
                 f"Total wait : {CYAN}{int(total_wait)}{RESET}")
    lines.append(f"  Mode : {BOLD}{'🤖 AI (PPO)' if MODE == 'ai' else '⏱  Fixed Timing'}{RESET}")
    lines.append(DIM + "━" * 58 + RESET)

    lines.append(f"\n  {BOLD}Active Phase → {GREEN}{phase_name}{RESET}\n")

    # Lane rows
    for i, (d, icon) in enumerate(zip(dirs, dir_icons)):
        is_green = i in green_lanes
        sig      = signal_light(is_green)
        bar      = queue_bar(q[i])
        count    = f"{q[i]:>2} vehicles"
        lines.append(f"  {BOLD}{d}{RESET} {icon}  {bar}  {count:>12}   {sig}")

    lines.append("")
    lines.append(DIM + "━" * 58 + RESET)
    lines.append(f"  Queue history (last {len(spark_vals)} steps):")
    lines.append(f"  {CYAN}{sparks}{RESET}")
    lines.append(DIM + "━" * 58 + RESET)
    lines.append(DIM + "  Press Ctrl+C to stop" + RESET)

    print(CLEAR + "\n".join(lines))


def run_fixed(env, max_steps, green_duration=20):
    """
    Fixed timing controller.
    Alternates between Phase 0 (N-S Green) and Phase 1 (E-W Green)
    every green_duration steps. No intelligence — pure clock-based.
    """
    obs, _ = env.reset()
    for step in range(max_steps):
        # Alternate between 0 and 1 only — just like a real fixed signal
        action = (step // green_duration) % 2
        obs, reward, done, _, info = env.step(int(action))
        yield obs, reward, info, step + 1
        if done:
            break


def run_ai(model, env, max_steps):
    """Trained PPO agent controller."""
    obs, _ = env.reset()
    for step in range(max_steps):
        action, _ = model.predict(obs, deterministic=True)
        obs, reward, done, _, info = env.step(int(action))
        yield obs, reward, info, step + 1
        if done:
            break


# ── Main ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Set up environment
    env = TrafficJunctionEnv(max_steps=MAX_STEPS)
    env.update_arrival_rates(MAPS_CONGESTION)

    total_wait = 0
    queue_history = []

    if MODE == "ai":
        print(f"Loading model from {MODEL_PATH}...")
        model = PPO.load(MODEL_PATH)
        generator = run_ai(model, env, MAX_STEPS)
    else:
        generator = run_fixed(env, MAX_STEPS)

    print("Starting in 1 second... (Ctrl+C to stop)\n")
    time.sleep(1)

    try:
        for obs, reward, info, step in generator:
            queues     = info["queues"]
            phase      = env.current_phase
            total_wait += info["total_waiting"]
            queue_history.append(info["total_waiting"])

            draw_junction(queues, phase, step, reward, total_wait, queue_history)
            time.sleep(STEP_DELAY)

    except KeyboardInterrupt:
        print("\n\n  Stopped. Final stats:")
        print(f"  Total wait : {int(total_wait)}")
        print(f"  Avg queue  : {np.mean(queue_history):.2f} vehicles/step")
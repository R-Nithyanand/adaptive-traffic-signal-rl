"""
train.py
--------
Train a PPO agent to set optimal next-cycle green durations.

KEY CHANGE: Action space is now Discrete(N_DURATION_BINS) — the model
outputs the green duration for the NEXT cycle, not an immediate phase switch.
The environment enforces that the current phase always completes its timer.
"""

import os
import numpy as np
import matplotlib.pyplot as plt
from stable_baselines3 import PPO
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.callbacks import EvalCallback, BaseCallback
from stable_baselines3.common.monitor import Monitor

from traffic_env import TrafficJunctionEnv, bin_to_duration, N_DURATION_BINS


# -----------------------------------------------------------------------
# Evaluation congestion snapshot (Google Maps reference)
# -----------------------------------------------------------------------
MAPS_CONGESTION = {
    "north": 0.4,
    "south": 0.4,
    "east":  0.7,
    "west":  0.2,
}

TRAINING_SCENARIOS = [
    {"north": 0.8, "south": 0.8, "east": 0.2, "west": 0.2},   # heavy N-S
    {"north": 0.2, "south": 0.2, "east": 0.8, "west": 0.8},   # heavy E-W
    {"north": 0.9, "south": 0.1, "east": 0.1, "west": 0.9},   # diagonal
    {"north": 0.5, "south": 0.5, "east": 0.5, "west": 0.5},   # uniform
    {"north": 0.9, "south": 0.9, "east": 0.9, "west": 0.9},   # rush hour
    {"north": 0.1, "south": 0.1, "east": 0.1, "west": 0.1},   # quiet
    {"north": 0.3, "south": 0.7, "east": 0.6, "west": 0.1},   # asymmetric
    {"north": 0.6, "south": 0.2, "east": 0.9, "west": 0.4},   # E dominant
]

# -----------------------------------------------------------------------
# Training config - OPTIMIZED FOR FAST TRAINING
# -----------------------------------------------------------------------
EPISODE_STEPS    = 600     # Reduced from 1800 for faster episodes
N_ENVS           = 8
TOTAL_TIMESTEPS  = 500_000  # Reduced from 2M for faster training
N_STEPS          = 256      # Reduced from 512
BATCH_SIZE       = 64       # Reduced from 128
N_EPOCHS         = 10
EVAL_FREQ        = 10_000   # More frequent evaluation


# -----------------------------------------------------------------------
# Reward Logger
# -----------------------------------------------------------------------
class RewardLoggerCallback(BaseCallback):
    def __init__(self, verbose=0):
        super().__init__(verbose)
        self.episode_rewards = []
        self.episode_lengths = []
        self._current_reward = 0
        self._current_length = 0

    def _on_step(self) -> bool:
        self._current_reward += self.locals["rewards"][0]
        self._current_length += 1
        if self.locals["dones"][0]:
            self.episode_rewards.append(self._current_reward)
            self.episode_lengths.append(self._current_length)
            self._current_reward = 0
            self._current_length = 0
        return True


# -----------------------------------------------------------------------
# Fixed Timing Baseline (30s per phase)
# -----------------------------------------------------------------------
def run_fixed_timing_baseline(env: TrafficJunctionEnv, green_duration: int = 30) -> dict:
    """
    Fixed timing: always sets next duration = green_duration.
    Environment enforces the committed timer, so this alternates 30s NS / 30s EW.
    """
    from traffic_env import duration_to_bin
    obs, _ = env.reset()
    done   = False
    action = duration_to_bin(green_duration)
    while not done:
        obs, reward, done, _, info = env.step(action)
    summary = env.get_episode_summary()
    print(f"\n[BASELINE] Fixed Timing ({green_duration}s) Results:")
    print(f"  Total wait:        {summary['total_wait']:.0f} vehicle-steps")
    print(f"  Avg wait per step: {summary['avg_wait_per_step']:.2f} vehicles")
    return summary


# -----------------------------------------------------------------------
# Train RL Agent
# -----------------------------------------------------------------------
def train_agent(total_timesteps: int = TOTAL_TIMESTEPS) -> tuple:
    print("=" * 60)
    print("  TRAFFIC SIGNAL RL TRAINING  (Timer-Based)")
    print("=" * 60)
    print(f"  Timesteps    : {total_timesteps:,}")
    print(f"  Envs         : {N_ENVS} parallel")
    print(f"  Episode      : {EPISODE_STEPS} steps")
    print(f"  Action space : {N_DURATION_BINS} duration bins "
          f"({bin_to_duration(0)}s – {bin_to_duration(N_DURATION_BINS-1)}s)")
    print("=" * 60)

    def make_env(randomize=True):
        def _init():
            env = TrafficJunctionEnv(max_steps=EPISODE_STEPS, yellow_duration=3)
            if randomize:
                rates = {d: float(np.random.uniform(0.05, 1.0))
                         for d in ["north", "south", "east", "west"]}
                env.update_arrival_rates(rates)
            return Monitor(env)
        return _init

    train_env = make_vec_env(make_env(randomize=True), n_envs=N_ENVS)
    eval_env  = make_vec_env(make_env(randomize=True), n_envs=1)

    model = PPO(
        policy="MlpPolicy",
        env=train_env,
        verbose=1,
        learning_rate=5e-4,      # Increased from 3e-4 for faster learning
        n_steps=N_STEPS,
        batch_size=BATCH_SIZE,
        n_epochs=N_EPOCHS,
        gamma=0.99,              # Reduced from 0.995 for more immediate rewards
        gae_lambda=0.95,
        clip_range=0.2,
        ent_coef=0.05,           # Increased from 0.02 for more exploration
        policy_kwargs=dict(net_arch=[128, 128]),  # Smaller network for faster training
    )

    eval_callback = EvalCallback(
        eval_env,
        best_model_save_path="./models/",
        eval_freq=EVAL_FREQ,
        n_eval_episodes=10,
        deterministic=True,
        verbose=1,
    )
    reward_logger = RewardLoggerCallback()

    print(f"\nStarting training…\n")
    model.learn(total_timesteps=total_timesteps,
                callback=[eval_callback, reward_logger])

    os.makedirs("models", exist_ok=True)
    model.save("models/ppo_traffic_final")
    print("\n✅ Final model saved → models/ppo_traffic_final.zip")
    print("✅ Best model saved  → models/best_model.zip")
    return model, reward_logger


# -----------------------------------------------------------------------
# Evaluate Trained Agent
# -----------------------------------------------------------------------
def evaluate_agent(model, n_episodes: int = 10) -> tuple:
    all_waits    = []
    last_history = []

    for ep in range(n_episodes):
        env = TrafficJunctionEnv(max_steps=EPISODE_STEPS, yellow_duration=3)
        env.update_arrival_rates(MAPS_CONGESTION)
        obs, _ = env.reset()
        done   = False
        while not done:
            action, _ = model.predict(obs, deterministic=True)
            obs, reward, done, _, info = env.step(int(action))
        summary = env.get_episode_summary()
        all_waits.append(summary["total_wait"])
        if ep == n_episodes - 1:
            last_history = env.history

    avg_wait = float(np.mean(all_waits))
    std_wait = float(np.std(all_waits))
    print(f"\n[RL AGENT] Trained PPO Results (avg over {n_episodes} episodes):")
    print(f"  Avg total wait : {avg_wait:.0f} ± {std_wait:.0f} vehicle-steps")
    return {"total_wait": avg_wait, "std_wait": std_wait,
            "avg_wait_per_step": avg_wait / EPISODE_STEPS}, last_history


# -----------------------------------------------------------------------
# Evaluate Fixed Baseline
# -----------------------------------------------------------------------
def evaluate_fixed_baseline(n_episodes: int = 10, green_duration: int = 30) -> dict:
    from traffic_env import duration_to_bin
    all_waits = []
    action    = duration_to_bin(green_duration)
    for _ in range(n_episodes):
        env = TrafficJunctionEnv(max_steps=EPISODE_STEPS, yellow_duration=3)
        env.update_arrival_rates(MAPS_CONGESTION)
        obs, _ = env.reset()
        done   = False
        while not done:
            obs, reward, done, _, info = env.step(action)
        all_waits.append(env.get_episode_summary()["total_wait"])

    avg_wait = float(np.mean(all_waits))
    std_wait = float(np.std(all_waits))
    print(f"\n[BASELINE] Fixed Timing Results (avg over {n_episodes} episodes):")
    print(f"  Avg total wait : {avg_wait:.0f} ± {std_wait:.0f} vehicle-steps")
    return {"total_wait": avg_wait, "std_wait": std_wait,
            "avg_wait_per_step": avg_wait / EPISODE_STEPS}


# -----------------------------------------------------------------------
# Plot Results
# -----------------------------------------------------------------------
def plot_results(reward_logger, baseline_summary, rl_summary, rl_history):
    fig, axes = plt.subplots(1, 3, figsize=(16, 5))
    fig.suptitle("Traffic Signal Optimization (Timer Mode): RL vs Fixed Timing",
                 fontsize=14, fontweight="bold")

    ax1 = axes[0]
    rewards  = reward_logger.episode_rewards
    smoothed = np.convolve(rewards, np.ones(20) / 20, mode="valid")
    ax1.plot(rewards, alpha=0.2, color="steelblue", label="Raw")
    ax1.plot(smoothed, color="steelblue", linewidth=2, label="Smoothed (20-ep avg)")
    ax1.set_title("Training Reward Curve")
    ax1.set_xlabel("Episode"); ax1.set_ylabel("Total Episode Reward")
    ax1.legend(); ax1.grid(True, alpha=0.3)

    ax2 = axes[1]
    labels = ["Fixed Timing", "RL Agent (PPO)"]
    values = [baseline_summary["total_wait"], rl_summary["total_wait"]]
    errors = [baseline_summary["std_wait"],   rl_summary["std_wait"]]
    bars = ax2.bar(labels, values, color=["#e74c3c", "#2ecc71"],
                   edgecolor="white", linewidth=1.5, yerr=errors, capsize=6)
    for bar, val in zip(bars, values):
        ax2.text(bar.get_x() + bar.get_width() / 2,
                 bar.get_height() + max(values) * 0.02,
                 f"{val:.0f}", ha="center", va="bottom", fontweight="bold")
    improvement = (1 - rl_summary["total_wait"] / baseline_summary["total_wait"]) * 100
    ax2.set_title(f"Avg Total Wait Time (10 episodes)\n({improvement:.1f}% improvement)")
    ax2.set_ylabel("Vehicle-Steps Waiting"); ax2.grid(True, alpha=0.3, axis="y")

    ax3 = axes[2]
    steps       = [h["step"] for h in rl_history]
    total_queues = [np.sum(h["queues"]) for h in rl_history]
    durations    = [h["next_dur_intent"] for h in rl_history]
    ax3.plot(steps, total_queues, color="darkorange", linewidth=1.2, alpha=0.8, label="Queue")
    ax3_r = ax3.twinx()
    ax3_r.plot(steps, durations, color="steelblue", linewidth=1, alpha=0.6, label="Next dur (s)")
    ax3_r.set_ylabel("Next Duration (s)", color="steelblue")
    ax3.set_title("Queue & Next Cycle Duration (RL Agent)")
    ax3.set_xlabel("Timestep"); ax3.set_ylabel("Total Vehicles Queued")
    ax3.legend(loc="upper left"); ax3_r.legend(loc="upper right")
    ax3.grid(True, alpha=0.3)

    plt.tight_layout()
    os.makedirs("outputs", exist_ok=True)
    plt.savefig("outputs/results.png", dpi=150, bbox_inches="tight")
    print("\n📊 Charts saved to outputs/results.png")
    plt.show()


# -----------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------
def get_signal_action(model, current_state: np.ndarray) -> dict:
    action, _ = model.predict(current_state, deterministic=True)
    action    = int(action)
    duration  = bin_to_duration(action)
    return {"action_bin": action, "next_green_duration": duration}


def load_model():
    return PPO.load("models/best_model")


# -----------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------
if __name__ == "__main__":
    model, reward_logger = train_agent(total_timesteps=TOTAL_TIMESTEPS)
    best_model           = PPO.load("models/best_model")

    print("\nEvaluating over 10 episodes…")
    baseline_summary           = evaluate_fixed_baseline(n_episodes=10)
    rl_summary, rl_history     = evaluate_agent(best_model, n_episodes=10)

    plot_results(reward_logger, baseline_summary, rl_summary, rl_history)

    print("\n" + "=" * 60)
    print("  FINAL RESULTS SUMMARY  (Timer-Based Mode)")
    print("=" * 60)
    improvement = (1 - rl_summary["total_wait"] / baseline_summary["total_wait"]) * 100
    print(f"  Fixed Timing Wait : {baseline_summary['total_wait']:.0f} "
          f"± {baseline_summary['std_wait']:.0f}")
    print(f"  RL Agent Wait     : {rl_summary['total_wait']:.0f} "
          f"± {rl_summary['std_wait']:.0f}")
    print(f"  Improvement       : {improvement:.1f}%")
    print("=" * 60)

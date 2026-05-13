"""
quick_train.py
--------------
Fast training script for quick model updates with improved dynamic timing.
This trains a model in ~5-10 minutes with the new 5-45 second range.

Run: python quick_train.py
"""

import os
import numpy as np
from stable_baselines3 import PPO
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.callbacks import EvalCallback
from stable_baselines3.common.monitor import Monitor

from traffic_env import TrafficJunctionEnv, bin_to_duration, duration_to_bin

# Quick training config
EPISODE_STEPS    = 400      # Short episodes
N_ENVS           = 4        # Fewer parallel envs
TOTAL_TIMESTEPS  = 200_000  # Fast training
N_STEPS          = 128
BATCH_SIZE       = 32
N_EPOCHS         = 10
EVAL_FREQ        = 10_000

print("=" * 70)
print("  QUICK TRAINING - Dynamic Traffic Signal Optimization")
print("=" * 70)
print(f"  Duration Range : {bin_to_duration(0)}s - {bin_to_duration(8)}s")
print(f"  Total Steps    : {TOTAL_TIMESTEPS:,}")
print(f"  Estimated Time : 5-10 minutes")
print("=" * 70)

def make_env():
    def _init():
        env = TrafficJunctionEnv(max_steps=EPISODE_STEPS, yellow_duration=3)
        # Randomize arrival rates for diverse training
        rates = {d: float(np.random.uniform(0.1, 0.9))
                 for d in ["north", "south", "east", "west"]}
        env.update_arrival_rates(rates)
        return Monitor(env)
    return _init

# Create environments
train_env = make_vec_env(make_env(), n_envs=N_ENVS)
eval_env  = make_vec_env(make_env(), n_envs=1)

# Create model with optimized hyperparameters
model = PPO(
    policy="MlpPolicy",
    env=train_env,
    verbose=1,
    learning_rate=5e-4,
    n_steps=N_STEPS,
    batch_size=BATCH_SIZE,
    n_epochs=N_EPOCHS,
    gamma=0.99,
    gae_lambda=0.95,
    clip_range=0.2,
    ent_coef=0.05,
    policy_kwargs=dict(net_arch=[128, 128]),
)

# Setup evaluation callback
eval_callback = EvalCallback(
    eval_env,
    best_model_save_path="./models/",
    eval_freq=EVAL_FREQ,
    n_eval_episodes=5,
    deterministic=True,
    verbose=1,
)

print("\n🚀 Starting training...\n")
model.learn(total_timesteps=TOTAL_TIMESTEPS, callback=eval_callback)

# Save final model
os.makedirs("models", exist_ok=True)
model.save("models/ppo_traffic_final")

print("\n" + "=" * 70)
print("✅ Training Complete!")
print("=" * 70)
print("  Models saved:")
print("    • models/best_model.zip (best performing)")
print("    • models/ppo_traffic_final.zip (final)")
print("\n  The AI will now dynamically adjust green light duration from 5-45s")
print("  based on real-time traffic conditions!")
print("=" * 70)

# Quick test
print("\n🧪 Testing model on sample scenarios...\n")
test_env = TrafficJunctionEnv(max_steps=200)
best_model = PPO.load("models/best_model")

scenarios = [
    {"name": "Heavy North-South", "rates": {"north": 0.9, "south": 0.9, "east": 0.1, "west": 0.1}},
    {"name": "Heavy East-West", "rates": {"north": 0.1, "south": 0.1, "east": 0.9, "west": 0.9}},
    {"name": "Balanced Traffic", "rates": {"north": 0.5, "south": 0.5, "east": 0.5, "west": 0.5}},
]

for scenario in scenarios:
    test_env.update_arrival_rates(scenario["rates"])
    obs, _ = test_env.reset()
    
    durations = []
    for _ in range(50):
        action, _ = best_model.predict(obs, deterministic=True)
        obs, _, done, _, _ = test_env.step(int(action))
        durations.append(bin_to_duration(int(action)))
        if done:
            break
    
    avg_duration = np.mean(durations)
    print(f"  {scenario['name']:20s} → Avg Duration: {avg_duration:.1f}s (range: {min(durations)}-{max(durations)}s)")

print("\n✨ Model is ready! Start the server with: uvicorn app:app --reload --port 8000")

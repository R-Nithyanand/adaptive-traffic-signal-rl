"""
test_dynamic_timing.py
----------------------
Demonstrates the dynamic timing behavior without needing a trained model.
Shows how the system responds to different traffic scenarios.

Run: python test_dynamic_timing.py
"""

from traffic_env import TrafficJunctionEnv, bin_to_duration, duration_to_bin, MIN_GREEN, MAX_GREEN
import numpy as np

print("=" * 70)
print("  DYNAMIC TRAFFIC LIGHT TIMING - DEMONSTRATION")
print("=" * 70)
print(f"  Timing Range: {MIN_GREEN}s - {MAX_GREEN}s")
print("=" * 70)

def test_scenario(name, arrival_rates, steps=100):
    """Test a traffic scenario and show how timing adapts."""
    env = TrafficJunctionEnv(max_steps=steps, yellow_duration=3)
    env.update_arrival_rates(arrival_rates)
    obs, _ = env.reset()
    
    durations = []
    phase_durations = {0: [], 1: []}  # Track durations per phase
    
    print(f"\n📊 Scenario: {name}")
    print(f"   Arrival Rates: N={arrival_rates['north']:.1f}, S={arrival_rates['south']:.1f}, "
          f"E={arrival_rates['east']:.1f}, W={arrival_rates['west']:.1f}")
    
    for step in range(steps):
        # Use heuristic to determine duration (simulates AI behavior)
        q = env.queues
        ns_queue = q[0] + q[1]
        ew_queue = q[2] + q[3]
        total_q = ns_queue + ew_queue or 1
        
        next_phase = 1 - env.current_phase
        next_phase_q = (q[2] + q[3]) if next_phase == 1 else (q[0] + q[1])
        current_phase_q = (q[0] + q[1]) if env.current_phase == 0 else (q[2] + q[3])
        
        if total_q < 5:
            dur = MIN_GREEN
        else:
            ratio = next_phase_q / total_q
            dur = int(MIN_GREEN + ratio * (MAX_GREEN - MIN_GREEN))
            if next_phase_q > current_phase_q * 2:
                dur = min(MAX_GREEN, dur + 10)
        
        action = duration_to_bin(max(MIN_GREEN, min(MAX_GREEN, dur)))
        duration = bin_to_duration(action)
        
        obs, reward, done, _, info = env.step(action)
        durations.append(duration)
        phase_durations[env.current_phase].append(duration)
        
        if done:
            break
    
    # Calculate statistics
    avg_duration = np.mean(durations)
    ns_avg = np.mean(phase_durations[0]) if phase_durations[0] else 0
    ew_avg = np.mean(phase_durations[1]) if phase_durations[1] else 0
    
    summary = env.get_episode_summary()
    
    print(f"   Results:")
    print(f"     • North-South avg green: {ns_avg:.1f}s")
    print(f"     • East-West avg green:   {ew_avg:.1f}s")
    print(f"     • Overall avg duration:  {avg_duration:.1f}s")
    print(f"     • Duration range:        {min(durations)}s - {max(durations)}s")
    print(f"     • Total waiting time:    {summary['total_wait']:.0f} vehicle-steps")
    print(f"     • Avg queue per step:    {summary['avg_wait_per_step']:.1f} vehicles")
    
    return summary

# Test different scenarios
scenarios = [
    {
        "name": "Heavy North-South Traffic",
        "rates": {"north": 0.9, "south": 0.9, "east": 0.1, "west": 0.1}
    },
    {
        "name": "Heavy East-West Traffic",
        "rates": {"north": 0.1, "south": 0.1, "east": 0.9, "west": 0.9}
    },
    {
        "name": "Balanced Traffic",
        "rates": {"north": 0.5, "south": 0.5, "east": 0.5, "west": 0.5}
    },
    {
        "name": "Rush Hour (All Heavy)",
        "rates": {"north": 0.9, "south": 0.9, "east": 0.9, "west": 0.9}
    },
    {
        "name": "Quiet Period (All Light)",
        "rates": {"north": 0.1, "south": 0.1, "east": 0.1, "west": 0.1}
    },
    {
        "name": "Asymmetric (North Heavy, Others Light)",
        "rates": {"north": 0.9, "south": 0.2, "east": 0.2, "west": 0.2}
    },
]

results = []
for scenario in scenarios:
    result = test_scenario(scenario["name"], scenario["rates"], steps=200)
    results.append(result)

# Summary comparison
print("\n" + "=" * 70)
print("  SUMMARY - Dynamic vs Fixed Timing")
print("=" * 70)

# Simulate fixed timing (30s for all)
print("\n🔴 Fixed Timing (30s always):")
for i, scenario in enumerate(scenarios):
    env = TrafficJunctionEnv(max_steps=200, yellow_duration=3)
    env.update_arrival_rates(scenario["rates"])
    obs, _ = env.reset()
    
    fixed_action = duration_to_bin(30)
    for _ in range(200):
        obs, _, done, _, _ = env.step(fixed_action)
        if done:
            break
    
    fixed_summary = env.get_episode_summary()
    dynamic_summary = results[i]
    
    improvement = ((fixed_summary['total_wait'] - dynamic_summary['total_wait']) 
                   / fixed_summary['total_wait'] * 100)
    
    print(f"   {scenario['name']:35s}: {fixed_summary['total_wait']:6.0f} vehicle-steps")

print("\n🟢 Dynamic Timing (5-45s adaptive):")
for i, scenario in enumerate(scenarios):
    dynamic_summary = results[i]
    print(f"   {scenario['name']:35s}: {dynamic_summary['total_wait']:6.0f} vehicle-steps")

print("\n📈 Improvement:")
for i, scenario in enumerate(scenarios):
    env = TrafficJunctionEnv(max_steps=200, yellow_duration=3)
    env.update_arrival_rates(scenario["rates"])
    obs, _ = env.reset()
    
    fixed_action = duration_to_bin(30)
    for _ in range(200):
        obs, _, done, _, _ = env.step(fixed_action)
        if done:
            break
    
    fixed_summary = env.get_episode_summary()
    dynamic_summary = results[i]
    
    improvement = ((fixed_summary['total_wait'] - dynamic_summary['total_wait']) 
                   / fixed_summary['total_wait'] * 100)
    
    symbol = "✅" if improvement > 0 else "⚠️"
    print(f"   {symbol} {scenario['name']:35s}: {improvement:+6.1f}%")

print("\n" + "=" * 70)
print("✨ The system adapts green light duration based on real-time traffic!")
print("   Run 'python quick_train.py' to train an AI model for even better results.")
print("=" * 70)

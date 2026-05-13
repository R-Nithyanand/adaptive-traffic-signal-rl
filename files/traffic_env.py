"""
traffic_env.py
--------------
Timer-based 4-way junction environment for RL training.

KEY CHANGE vs previous version:
  OLD: Model chose *which phase* to show each step (could switch abruptly).
  NEW: Each phase runs for a committed, pre-set duration (a countdown timer).
       The model's action is to set the NEXT cycle's green duration (in steps).
       The current cycle's timer is never cut short — it always completes.
       This makes signal behaviour predictable for drivers.

Cycle flow:
  ┌─────────────────────────────────┐
  │ Current phase (NS or EW)        │  ← committed timer, counts down
  │   countdown: T → T-1 → … → 1   │
  └────────────┬────────────────────┘
               │ timer hits 0
               ▼
  ┌─────────────────────────────────┐
  │ Yellow transition (3 steps)     │  ← fixed, not adjustable
  └────────────┬────────────────────┘
               │ yellow done
               ▼
  ┌─────────────────────────────────┐
  │ Opposite phase begins           │  ← timer = next_duration (set by model)
  └─────────────────────────────────┘

At every step during the green phase the model predicts a duration value
(the next cycle's green time). Only the value at the moment the phase ends
is actually committed. This lets the model continuously re-evaluate congestion.

Action space: Discrete(N_DURATION_BINS)
  Maps to durations: MIN_GREEN ... MAX_GREEN seconds in steps of DURATION_STEP.

Observation (12 values, all in [0, 1]):
  [queue_N, queue_S, queue_E, queue_W,            # 0-3  normalised queues
   wait_N,  wait_S,  wait_E,  wait_W,             # 4-7  normalised cum. wait
   current_phase,                                  # 8    0=NS, 1=EW
   countdown_frac,                                 # 9    remaining/total
   next_duration_frac,                             # 10   committed next dur.
   in_yellow]                                      # 11   1 if yellow phase

Reward:
  - Penalise total queued vehicles (normalised)
  - Reward vehicles cleared (throughput)
  - Small penalty for setting very long durations on the UNCONGESTED phase
"""

import numpy as np
import gymnasium as gym
from gymnasium import spaces


# Signal phases
PHASES = {
    0: "North-South Green",
    1: "East-West Green",
}

DIRECTIONS = ["north", "south", "east", "west"]

# Timer discretisation
MIN_GREEN       = 5    # seconds (quick switch for empty lanes)
MAX_GREEN       = 90   # seconds (long duration for heavy traffic)
DURATION_STEP   = 5    # seconds per bin
N_DURATION_BINS = (MAX_GREEN - MIN_GREEN) // DURATION_STEP + 1   # = 18 bins
# Bin 0 -> 5s, Bin 1 -> 10s, ..., Bin 17 -> 90s


def bin_to_duration(bin_idx: int) -> int:
    return MIN_GREEN + bin_idx * DURATION_STEP


def duration_to_bin(duration: int) -> int:
    return round((duration - MIN_GREEN) / DURATION_STEP)


class TrafficJunctionEnv(gym.Env):
    """
    Timer-based 4-way traffic junction environment.
    The RL model sets the NEXT cycle's green duration.
    It never abruptly switches the current phase.
    """

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        max_steps: int = 3600,
        max_queue: int = 50,
        yellow_duration: int = 3,
        default_green_duration: int = 30,
        arrival_rates: dict = None,
        render_mode=None,
    ):
        super().__init__()

        self.max_steps             = max_steps
        self.max_queue             = max_queue
        self.yellow_duration       = yellow_duration
        self.default_green_duration = default_green_duration
        self.render_mode           = render_mode

        self.arrival_rates = arrival_rates or {
            "north": 0.4,
            "south": 0.3,
            "east":  0.5,
            "west":  0.2,
        }

        self.discharge_rate = 2

        self.observation_space = spaces.Box(
            low=0.0, high=1.0, shape=(10,), dtype=np.float32
        )
        self.action_space = spaces.Discrete(N_DURATION_BINS)

        self._reset_state()

    # ------------------------------------------------------------------
    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self._reset_state()
        return self._get_obs(), {}

    def step(self, action: int):
        assert self.action_space.contains(action), f"Invalid action: {action}"

        # Model continuously refines the next cycle intent
        self._next_duration_intent = bin_to_duration(action)

        departed = 0

        if self.in_yellow:
            # Yellow: count down, no phase decisions, half-rate discharge
            self.yellow_countdown -= 1
            for lane_idx in self._get_green_lanes(self.current_phase):
                d = min(self.queues[lane_idx], max(1, self.discharge_rate // 2))
                self.queues[lane_idx] -= d
                departed += d

            if self.yellow_countdown == 0:
                # Commit the switch
                self.in_yellow       = False
                self.current_phase   = 1 - self.current_phase
                self.phase_countdown = self._next_duration_committed
                self.time_in_phase   = 0
                self._next_duration_committed = self._next_duration_intent

        else:
            # Green: count down the committed timer
            self.phase_countdown -= 1
            self.time_in_phase   += 1

            # Arrivals
            for i, direction in enumerate(DIRECTIONS):
                rate     = self.arrival_rates[direction]
                arrivals = self.np_random.poisson(rate)
                self.queues[i] = min(self.queues[i] + arrivals, self.max_queue)
                self.wait_times[i] += self.queues[i]

            # Discharge
            for lane_idx in self._get_green_lanes(self.current_phase):
                d = min(self.queues[lane_idx], self.discharge_rate)
                self.queues[lane_idx] -= d
                departed += d

            if self.phase_countdown <= 0:
                # Timer expired - commit next duration and begin yellow
                self._next_duration_committed = self._next_duration_intent
                self.in_yellow        = True
                self.yellow_countdown = self.yellow_duration

        # Reward - HIGHLY SENSITIVE for visible variation
        total_waiting = float(np.sum(self.queues))
        reward = -total_waiting / (self.max_queue * 4)
        reward += departed * 0.15  # Strong reward for throughput

        # Make the AI very sensitive to queue imbalances
        if not self.in_yellow:
            green_q = sum(self.queues[i] for i in self._get_green_lanes(self.current_phase))
            red_q   = sum(self.queues[i] for i in self._get_red_lanes(self.current_phase))
            
            # STRONG penalties for poor timing (makes AI more responsive)
            if red_q > green_q * 1.5 and self._next_duration_intent > 30:
                reward -= 0.5  # Very strong penalty
            elif red_q > green_q * 1.2 and self._next_duration_intent > 40:
                reward -= 0.3  # Strong penalty
            
            # STRONG rewards for good timing
            if green_q > 20 and self._next_duration_intent > 50:
                reward += 0.25  # Big bonus for giving time to congested lanes
            elif green_q > 10 and self._next_duration_intent > 30:
                reward += 0.15  # Medium bonus
                
            # Reward quick switching when appropriate
            if green_q < 5 and self._next_duration_intent < 15:
                reward += 0.2  # Big bonus for efficiency
            elif green_q < 10 and self._next_duration_intent < 25:
                reward += 0.1  # Medium bonus

        self.episode_total_wait += total_waiting
        self.step_count += 1
        self.history.append({
            "step":            self.step_count,
            "queues":          self.queues.copy(),
            "phase":           self.current_phase,
            "phase_countdown": self.phase_countdown,
            "in_yellow":       self.in_yellow,
            "next_dur_intent": self._next_duration_intent,
            "reward":          reward,
        })

        terminated = self.step_count >= self.max_steps
        return self._get_obs(), reward, terminated, False, self._get_info()

    def render(self):
        if self.render_mode == "human":
            state = "YELLOW" if self.in_yellow else PHASES[self.current_phase]
            cdown = self.yellow_countdown if self.in_yellow else self.phase_countdown
            print(
                f"Step {self.step_count:4d} | {state:30s} | "
                f"Countdown: {cdown:3d}s | NextDur: {self._next_duration_intent}s | "
                f"Queues N:{int(self.queues[0]):3d} S:{int(self.queues[1]):3d} "
                f"E:{int(self.queues[2]):3d} W:{int(self.queues[3]):3d}"
            )

    def close(self):
        pass

    def update_arrival_rates(self, maps_data: dict):
        max_arrival = 1.5
        for direction, congestion_score in maps_data.items():
            if direction in self.arrival_rates:
                self.arrival_rates[direction] = congestion_score * max_arrival
        print(f"[ENV] Arrival rates updated from Maps API: {self.arrival_rates}")

    def get_timer_state(self) -> dict:
        return {
            "current_phase":           self.current_phase,
            "phase_name":              PHASES[self.current_phase],
            "in_yellow":               self.in_yellow,
            "phase_countdown":         int(self.phase_countdown),
            "yellow_countdown":        int(self.yellow_countdown),
            "time_in_phase":           int(self.time_in_phase),
            "next_duration_intent":    int(self._next_duration_intent),
            "next_duration_committed": int(self._next_duration_committed),
            "next_phase":              1 - self.current_phase,
            "next_phase_name":         PHASES[1 - self.current_phase],
        }

    def get_episode_summary(self) -> dict:
        return {
            "total_steps":       self.step_count,
            "total_wait":        self.episode_total_wait,
            "avg_wait_per_step": self.episode_total_wait / max(self.step_count, 1),
            "final_queues":      self.queues.tolist(),
        }

    def _reset_state(self):
        self.queues      = np.zeros(4, dtype=np.float32)
        self.wait_times  = np.zeros(4, dtype=np.float32)

        self.current_phase   = 0
        self.phase_countdown = self.default_green_duration
        self.time_in_phase   = 0

        self.in_yellow        = False
        self.yellow_countdown = 0

        self._next_duration_intent    = self.default_green_duration
        self._next_duration_committed = self.default_green_duration

        self.step_count         = 0
        self.episode_total_wait = 0.0
        self.history            = []

    def _get_obs(self) -> np.ndarray:
        max_wait = self.max_steps * self.max_queue
        obs = np.array([
            *self.queues / self.max_queue,                                          # 0-3: queues
            *(np.clip(self.wait_times, 0, max_wait) / max_wait),                    # 4-7: cum. wait
            float(self.current_phase),                                              # 8:   phase
            float(self.phase_countdown) / MAX_GREEN,                               # 9:   countdown frac
        ], dtype=np.float32)
        return np.clip(obs, 0.0, 1.0)

    def _get_info(self) -> dict:
        return {
            "queues":                  self.queues.copy(),
            "total_waiting":           float(np.sum(self.queues)),
            "avg_wait":                float(np.mean(self.wait_times)),
            "current_phase":           PHASES[self.current_phase],
            "in_yellow":               self.in_yellow,
            "phase_countdown":         int(self.phase_countdown),
            "yellow_countdown":        int(self.yellow_countdown),
            "next_duration_intent":    int(self._next_duration_intent),
            "next_duration_committed": int(self._next_duration_committed),
            "episode_total_wait":      self.episode_total_wait,
        }

    def _get_green_lanes(self, phase: int) -> list:
        return {0: [0, 1], 1: [2, 3]}.get(phase, [])

    def _get_red_lanes(self, phase: int) -> list:
        return {0: [2, 3], 1: [0, 1]}.get(phase, [])

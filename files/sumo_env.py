"""
sumo_env.py
-----------
Gymnasium-compatible traffic junction environment backed by SUMO/TraCI.

Provides the SAME observation space (10 floats) and action space (Discrete(2))
as the mock TrafficJunctionEnv, so the trained PPO model can be used directly.

Requires:
  - SUMO installed (https://sumo.dlr.de/docs/Downloads.php)
  - SUMO_HOME environment variable set
  - pip install traci sumolib

Usage:
    from sumo_env import SumoTrafficEnv
    env = SumoTrafficEnv(gui=True)  # opens SUMO-GUI
    obs, info = env.reset()
    action = model.predict(obs)
    obs, reward, done, truncated, info = env.step(action)
"""

import os
import sys
import numpy as np
import gymnasium as gym
from gymnasium import spaces

# ---------------------------------------------------------------------------
# Ensure SUMO tools are on the path
# ---------------------------------------------------------------------------
if "SUMO_HOME" in os.environ:
    _sumo_tools = os.path.join(os.environ["SUMO_HOME"], "tools")
    if _sumo_tools not in sys.path:
        sys.path.append(_sumo_tools)
else:
    raise EnvironmentError(
        "SUMO_HOME environment variable not set. "
        "Install SUMO and set SUMO_HOME to the installation directory."
    )

import traci
import sumolib

# ---------------------------------------------------------------------------
# Constants — must match traffic_env.py for model compatibility
# ---------------------------------------------------------------------------
DIRECTIONS = ["north", "south", "east", "west"]
PHASES = {0: "North-South Green", 1: "East-West Green"}

# Edge IDs for each direction (inbound edges approaching the junction)
INBOUND_EDGES = {
    "north": "north_in",
    "south": "south_in",
    "east":  "east_in",
    "west":  "west_in",
}

# SUMO traffic light phase indices (matching junction.tll.xml)
#   0 = NS green, 1 = NS yellow, 2 = EW green, 3 = EW yellow
SUMO_PHASE_NS_GREEN  = 0
SUMO_PHASE_NS_YELLOW = 1
SUMO_PHASE_EW_GREEN  = 2
SUMO_PHASE_EW_YELLOW = 3

# Map our action (0=NS, 1=EW) to SUMO green phase index
ACTION_TO_SUMO_GREEN = {0: SUMO_PHASE_NS_GREEN, 1: SUMO_PHASE_EW_GREEN}
ACTION_TO_SUMO_YELLOW = {0: SUMO_PHASE_NS_YELLOW, 1: SUMO_PHASE_EW_YELLOW}

# Traffic light ID in the SUMO network
TLS_ID = "center"

# ---------------------------------------------------------------------------
# SUMO file paths
# ---------------------------------------------------------------------------
SUMO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sumo")
SUMO_CFG = os.path.join(SUMO_DIR, "junction.sumocfg")


class SumoTrafficEnv(gym.Env):
    """
    SUMO-backed 4-way junction environment.

    Observation (10 floats, normalized [0,1]):
        [queue_N, queue_S, queue_E, queue_W,
         wait_N,  wait_S,  wait_E,  wait_W,
         current_phase, time_in_phase]

    Action (Discrete(2)):
        0 = NS Green, 1 = EW Green

    This matches TrafficJunctionEnv exactly, so trained models transfer directly.
    """

    metadata = {"render_modes": ["human", "sumo_gui"]}

    def __init__(
        self,
        gui: bool = True,
        max_steps: int = 3600,
        max_queue: int = 50,
        min_phase_duration: int = 10,
        max_phase_duration: int = 60,
        yellow_duration: int = 3,
        sumo_cfg: str = SUMO_CFG,
        delta_time: int = 1,
        render_mode: str = None,
        label: str = "default",
    ):
        super().__init__()

        self.gui = gui
        self.max_steps = max_steps
        self.max_queue = max_queue
        self.min_phase_duration = min_phase_duration
        self.max_phase_duration = max_phase_duration
        self.yellow_duration = yellow_duration
        self.sumo_cfg = sumo_cfg
        self.delta_time = delta_time
        self.render_mode = render_mode
        self.label = label

        # Observation: same 10-dim as mock env
        self.observation_space = spaces.Box(
            low=0.0, high=1.0, shape=(10,), dtype=np.float32
        )
        # Action: 0 = NS green, 1 = EW green
        self.action_space = spaces.Discrete(2)

        # Internal state
        self.current_phase = 0
        self.time_in_phase = 0
        self.step_count = 0
        self.episode_total_wait = 0.0
        self._sumo_running = False
        self._conn = None
        self.history = []

        # Cumulative wait times (to match mock env's accumulated wait_times)
        self.cum_wait_times = np.zeros(4, dtype=np.float32)

    # ------------------------------------------------------------------
    # Gym Interface
    # ------------------------------------------------------------------

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self._close_sumo()
        self._start_sumo()

        self.current_phase = 0
        self.time_in_phase = 0
        self.step_count = 0
        self.episode_total_wait = 0.0
        self.cum_wait_times = np.zeros(4, dtype=np.float32)
        self.history = []

        # Set initial phase to NS green
        traci.trafficlight.setPhase(TLS_ID, SUMO_PHASE_NS_GREEN)

        # Warm up a few steps so vehicles appear
        for _ in range(5):
            traci.simulationStep()

        return self._get_obs(), {}

    def step(self, action: int):
        assert self.action_space.contains(action), f"Invalid action: {action}"

        # Check if SUMO connection is still alive
        if not self._sumo_running:
            return self._get_fallback_obs(), 0.0, True, False, self._get_fallback_info()

        try:
            return self._do_step(action)
        except (traci.exceptions.FatalTraCIError, traci.exceptions.TraCIException):
            # SUMO-GUI was closed or connection lost
            self._sumo_running = False
            print(f"\n[SUMO] Connection lost at step {self.step_count}. Ending episode.")
            return self._get_fallback_obs(), 0.0, True, False, self._get_fallback_info()

    def _do_step(self, action: int):
        """Internal step logic — separated so we can catch TraCI errors."""

        # Enforce minimum phase duration
        if action != self.current_phase:
            if self.time_in_phase < self.min_phase_duration:
                action = self.current_phase

        just_switched = False
        if action != self.current_phase:
            # Yellow transition
            old_yellow = ACTION_TO_SUMO_YELLOW[self.current_phase]
            traci.trafficlight.setPhase(TLS_ID, old_yellow)
            for _ in range(self.yellow_duration):
                traci.simulationStep()

            # Switch to new green
            self.current_phase = action
            traci.trafficlight.setPhase(TLS_ID, ACTION_TO_SUMO_GREEN[action])
            self.time_in_phase = 0
            just_switched = True
        else:
            self.time_in_phase += 1

        # Advance SUMO by delta_time steps
        for _ in range(self.delta_time):
            traci.simulationStep()

        self.step_count += 1

        # Read state from SUMO
        queues = self._get_queue_lengths()
        wait_times = self._get_waiting_times()

        # Accumulate waits (matching mock env behavior)
        self.cum_wait_times += queues

        # Compute departed vehicles this step
        total_departed = self._get_departed_count()

        # Reward: same formula as mock env
        total_waiting = float(np.sum(queues))
        reward = -total_waiting / (self.max_queue * 4)
        reward += total_departed * 0.05
        if just_switched:
            reward -= 0.1

        self.episode_total_wait += total_waiting

        self.history.append({
            "step": self.step_count,
            "queues": queues.tolist(),
            "phase": self.current_phase,
            "reward": reward,
        })

        terminated = self.step_count >= self.max_steps
        truncated = False

        # Check if SUMO simulation ended early
        if traci.simulation.getMinExpectedNumber() <= 0 and self.step_count > 100:
            terminated = True

        obs = self._get_obs()
        info = self._get_info(queues, total_waiting)

        return obs, reward, terminated, truncated, info

    def _get_fallback_obs(self):
        """Return a zero observation when SUMO is disconnected."""
        return np.zeros(10, dtype=np.float32)

    def _get_fallback_info(self):
        """Return minimal info when SUMO is disconnected."""
        return {
            "queues": np.zeros(4, dtype=np.float32),
            "total_waiting": 0.0,
            "avg_wait": 0.0,
            "current_phase": PHASES[self.current_phase],
            "episode_total_wait": self.episode_total_wait,
        }

    def render(self):
        # SUMO-GUI handles rendering when gui=True
        pass

    def close(self):
        self._close_sumo()

    # ------------------------------------------------------------------
    # SUMO Management
    # ------------------------------------------------------------------

    def _start_sumo(self):
        if self._sumo_running:
            self._close_sumo()

        sumo_binary = "sumo-gui" if self.gui else "sumo"
        sumo_cmd = [
            sumo_binary,
            "-c", self.sumo_cfg,
            "--start",                     # auto-start simulation in GUI
            "--quit-on-end",
            "--no-step-log",
            "--waiting-time-memory", "1000",
            "--time-to-teleport", "-1",    # disable teleporting stuck vehicles
        ]

        if self.gui:
            sumo_cmd += [
                "--delay", "50",           # ms between steps in GUI (adjustable)
                "--window-size", "1200,900",
            ]

        traci.start(sumo_cmd, label=self.label)
        self._sumo_running = True

    def _close_sumo(self):
        if self._sumo_running:
            try:
                traci.close()
            except traci.exceptions.FatalTraCIError:
                pass
            self._sumo_running = False

    # ------------------------------------------------------------------
    # State Reading from SUMO
    # ------------------------------------------------------------------

    def _get_queue_lengths(self) -> np.ndarray:
        """Get halting vehicle count per direction (capped at max_queue)."""
        queues = np.zeros(4, dtype=np.float32)
        for i, direction in enumerate(DIRECTIONS):
            edge_id = INBOUND_EDGES[direction]
            try:
                halting = traci.edge.getLastStepHaltingNumber(edge_id)
                queues[i] = min(halting, self.max_queue)
            except traci.exceptions.TraCIException:
                queues[i] = 0
        return queues

    def _get_waiting_times(self) -> np.ndarray:
        """Get cumulative waiting time per direction."""
        waits = np.zeros(4, dtype=np.float32)
        for i, direction in enumerate(DIRECTIONS):
            edge_id = INBOUND_EDGES[direction]
            try:
                waits[i] = traci.edge.getWaitingTime(edge_id)
            except traci.exceptions.TraCIException:
                waits[i] = 0
        return waits

    def _get_departed_count(self) -> int:
        """Vehicles that left the simulation this step (arrived at destination)."""
        try:
            return traci.simulation.getArrivedNumber()
        except traci.exceptions.TraCIException:
            return 0

    # ------------------------------------------------------------------
    # Observation / Info (compatible with mock env)
    # ------------------------------------------------------------------

    def _get_obs(self) -> np.ndarray:
        queues = self._get_queue_lengths()
        max_wait = self.max_steps * self.max_queue

        obs = np.array([
            *(queues / self.max_queue),
            *(np.clip(self.cum_wait_times, 0, max_wait) / max_wait),
            self.current_phase / (len(PHASES) - 1),
            min(self.time_in_phase, self.max_phase_duration) / self.max_phase_duration,
        ], dtype=np.float32)
        return np.clip(obs, 0.0, 1.0)

    def _get_info(self, queues=None, total_waiting=None) -> dict:
        if queues is None:
            queues = self._get_queue_lengths()
        if total_waiting is None:
            total_waiting = float(np.sum(queues))
        return {
            "queues": queues.copy(),
            "total_waiting": total_waiting,
            "avg_wait": float(np.mean(self.cum_wait_times)),
            "current_phase": PHASES[self.current_phase],
            "episode_total_wait": self.episode_total_wait,
        }

    def get_episode_summary(self) -> dict:
        return {
            "total_steps": self.step_count,
            "total_wait": self.episode_total_wait,
            "avg_wait_per_step": self.episode_total_wait / max(self.step_count, 1),
            "final_queues": self._get_queue_lengths().tolist(),
        }

    # ------------------------------------------------------------------
    # Google Maps Integration
    # ------------------------------------------------------------------

    def update_routes_from_congestion(self, congestion: dict):
        """
        Regenerate SUMO routes from congestion scores and reload.
        For mid-simulation updates, this adjusts vehicle injection rates.
        """
        from sumo.generate_routes import generate_route_xml, congestion_to_vph

        xml_content = generate_route_xml(congestion)
        rou_path = os.path.join(SUMO_DIR, "junction.rou.xml")
        with open(rou_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        print(f"[SUMO ENV] Routes updated from congestion: {congestion}")

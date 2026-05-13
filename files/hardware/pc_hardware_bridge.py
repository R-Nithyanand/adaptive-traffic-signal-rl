"""
pc_hardware_bridge.py
---------------------
Bridge between the RL backend and two Arduino Uno boards over serial.

KEY CHANGE (timer-based mode):
  The backend now returns a `timer` dict in each step response.
  This bridge reads the timer and sends countdown values to Uno B's displays
  so drivers see the real per-direction countdown on physical 7-segment displays.

Uno A (traffic lights) command protocol — unchanged:
  PHASE,0          NS green
  PHASE,1          EW green
  YELLOW,NS        NS lanes going yellow
  YELLOW,EW        EW lanes going yellow
  ALL_RED          all red (fallback)

Uno B (TM1637 displays) command protocol — EXTENDED:
  Q,<north>,<south>,<east>,<west>       queue lengths (vehicles)
  W,<total_wait>                         cumulative wait
  T,<ns_countdown>,<ew_countdown>        NEW: per-phase countdowns (seconds)
  D,<next_dur>                           NEW: next cycle duration decided by RL

Usage:
  python pc_hardware_bridge.py --lights-port COM5 --display-port COM6
"""

import argparse
import time
from typing import Dict, Optional

import requests
import serial


def clamp_int(value: float, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(round(value))))


def send_line(ser: serial.Serial, line: str) -> None:
    ser.write((line.strip() + "\n").encode("ascii", errors="ignore"))


def call_start(api_base: str, arrival_rates: Dict[str, float], max_steps: int) -> None:
    payload = {"arrival_rates": arrival_rates, "max_steps": max_steps}
    resp = requests.post(f"{api_base}/api/sim/start", json=payload, timeout=10)
    resp.raise_for_status()


def call_step(api_base: str, mode: str) -> Dict:
    resp = requests.get(f"{api_base}/api/sim/step", params={"mode": mode}, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data


def send_signal_state(lights_ser: serial.Serial, timer: dict, prev_in_yellow: bool) -> None:
    """
    Send the current phase / yellow state to Uno A.
    Uses the timer dict returned by the updated API.
    """
    in_yellow     = timer.get("in_yellow", False)
    current_phase = timer.get("current_phase", 0)

    if in_yellow:
        # Which lanes are going yellow? The ones that were just green.
        if current_phase == 0:   # NS was green, going yellow
            send_line(lights_ser, "YELLOW,NS")
        else:                    # EW was green, going yellow
            send_line(lights_ser, "YELLOW,EW")
    else:
        send_line(lights_ser, f"PHASE,{current_phase}")


def send_timer_display(display_ser: serial.Serial, timer: dict) -> None:
    phase_countdown  = timer.get("phase_countdown", 0)
    yellow_countdown = timer.get("yellow_countdown", 0)
    in_yellow        = timer.get("in_yellow", False)
    current_phase    = timer.get("current_phase", 0)
    next_committed   = timer.get("next_duration_committed", 30)
    yellow_dur       = 3

    # Guard: never display 0 for a running countdown — clamp to 1 minimum
    phase_countdown = max(phase_countdown, 1) if not in_yellow else phase_countdown

    if in_yellow:
        # current_phase here is the phase that WAS green (now going yellow).
        # The *waiting* phase is the opposite one, which is about to get green.
        if current_phase == 0:
            # NS going yellow → NS shows yellow_countdown, EW shows next_committed
            ns_display = max(yellow_countdown, 1)
            ew_display = next_committed
        else:
            # EW going yellow → EW shows yellow_countdown, NS shows next_committed
            ew_display = max(yellow_countdown, 1)
            ns_display = next_committed
    else:
        estimated_wait = phase_countdown + yellow_dur + next_committed
        if current_phase == 0:
            ns_display = phase_countdown    # NS active: real countdown
            ew_display = phase_countdown + 3     # EW waiting: estimated time to green
        else:
            ew_display = phase_countdown    # EW active: real countdown
            ns_display = phase_countdown + 3   # NS waiting: estimated time to green

    send_line(display_ser, f"T,{clamp_int(ns_display,1,9999)},{clamp_int(ew_display,1,9999)}")


def run_bridge(
    api_base:      str,
    lights_port:   Optional[str],
    display_port:  Optional[str],
    baud:          int,
    mode:          str,
    step_interval: float,
    arrival_rates: Dict[str, float],
    max_steps:     int,
    no_start:      bool = False,
) -> None:
    lights_ser  = serial.Serial(lights_port,  baud, timeout=1) if lights_port  else None
    display_ser = serial.Serial(display_port, baud, timeout=1) if display_port else None

    if lights_ser:  time.sleep(2)   # Arduino reset
    if display_ser: time.sleep(2)

    if no_start:
        print(f"[Bridge] Attaching to existing web simulation (mode={mode}, interval={step_interval}s)")
    else:
        print(f"[Bridge] Starting simulation (mode={mode}, interval={step_interval}s)")
        call_start(api_base, arrival_rates, max_steps)

    prev_in_yellow = False
    prev_signal_cmd = None   # debounce: only send Uno A command on state change

    while True:
        try:
            data  = call_step(api_base, mode)
            timer = data.get("timer", {})

            # ── Lights (Uno A) ───────────────────────────────────────
            if lights_ser:
                in_yellow     = timer.get("in_yellow", False)
                current_phase = timer.get("current_phase", 0)

                if in_yellow:
                    signal_cmd = f"YELLOW,{'NS' if current_phase == 0 else 'EW'}"
                else:
                    signal_cmd = f"PHASE,{current_phase}"

                # Always send during yellow so Arduino doesn't miss it.
                # Debounce only for steady green/red states.
                if in_yellow or signal_cmd != prev_signal_cmd:
                    send_line(lights_ser, signal_cmd)
                    prev_signal_cmd = signal_cmd

            # ── Displays (Uno B) ─────────────────────────────────────
            if display_ser:
                # During yellow, current_phase in timer is the phase that WAS green.
                # Send that so Uno B knows which side is the active (yellow) side.
                active_display_phase = timer.get("current_phase", 0)
                send_line(display_ser, f"PHASE,{active_display_phase}")
                send_timer_display(display_ser, timer)

            # Console log
            phase_name = timer.get("phase_name", "?")
            countdown  = timer.get("phase_countdown", "?")
            in_yellow  = timer.get("in_yellow", False)
            next_dur   = timer.get("next_duration_intent", "?")
            print(
                f"  step={data.get('step',0):5d} | "
                f"{'YELLOW' if in_yellow else phase_name:30s} | "
                f"countdown={countdown:3}s | next_dur={next_dur}s | "
                f"waiting={data.get('total_waiting',0):.0f}"
            )

            if data.get("done"):
                print("[Bridge] Episode complete.")
                break
            time.sleep(step_interval)

        except KeyboardInterrupt:
            print("\n[Bridge] Stopped.")
            break
        except Exception as e:
            print(f"[Bridge] Error: {e}")
            time.sleep(1)

    if lights_ser  and lights_ser.is_open:  lights_ser.close()
    if display_ser and display_ser.is_open: display_ser.close()


# ────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PC ↔ Arduino hardware bridge (timer mode)")
    parser.add_argument("--api",           default="http://localhost:8000")
    parser.add_argument("--lights-port",   default=None)
    parser.add_argument("--display-port",  default=None)
    parser.add_argument("--baud",          type=int,   default=115200)
    parser.add_argument("--mode",          default="ai", choices=["ai", "fixed"])
    parser.add_argument("--interval",      type=float, default=0.5)
    parser.add_argument("--max-steps",     type=int,   default=3600)
    parser.add_argument("--no-start",      action="store_true",
                        help="Do NOT call /api/sim/start — attach to the simulation "
                             "already running on the web dashboard instead.")
    parser.add_argument("--north",         type=float, default=0.4)
    parser.add_argument("--south",         type=float, default=0.3)
    parser.add_argument("--east",          type=float, default=0.5)
    parser.add_argument("--west",          type=float, default=0.2)
    args = parser.parse_args()

    arrival_rates = {
        "north": args.north, "south": args.south,
        "east":  args.east,  "west":  args.west,
    }
    run_bridge(
        api_base=args.api,
        lights_port=args.lights_port,
        display_port=args.display_port,
        baud=args.baud,
        mode=args.mode,
        step_interval=args.interval,
        arrival_rates=arrival_rates,
        max_steps=args.max_steps,
        no_start=args.no_start,
    )
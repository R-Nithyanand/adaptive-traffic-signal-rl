# Hardware Flow Diagram

Complete end-to-end data flow from RL backend to physical hardware (LEDs and 7-segment displays).

---

## Full System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     PC Backend (FastAPI)                         │
│  files/app.py → /api/sim/step → returns:                        │
│    • action (phase: 0 or 1)                                     │
│    • queues [N, S, E, W]                                        │
│    • total_waiting                                               │
│    • done flag                                                   │
└──────────────────┬──────────────────────────────────────────────┘
                   │ HTTP GET request
                   │ every 0.5s (configurable)
                   ↓
┌─────────────────────────────────────────────────────────────────┐
│            PC Bridge Script (Python)                             │
│  files/hardware/pc_hardware_bridge.py                           │
│                                                                  │
│  Main loop:                                                      │
│  1. Call /api/sim/step                                          │
│  2. Parse phase, queues, total_wait                             │
│  3. Check if phase changed → trigger yellow transition          │
│  4. Send PHASE,<n> to Uno A                                     │
│  5. Send Q,n,s,e,w to Uno B                                     │
│  6. Send W,total to Uno B                                       │
│  7. Sleep tick_seconds                                          │
│  8. Loop                                                         │
└──────────────┬──────────────────────┬───────────────────────────┘
               │                      │
      Serial→ COM5                 Serial→ COM6
               │                      │
      ┌────────↓──────────┐  ┌────────↓────────────────┐
      │  Arduino Uno A    │  │  Arduino Uno B          │
      │  Traffic Lights   │  │  7-Seg Displays         │
      └────────┬──────────┘  └────────┬────────────────┘
               │                      │
         ┌─────↓────────┐      ┌──────↓──────────┐
         │ Parse serial │      │ Parse serial    │
         │ command      │      │ command         │
         └─────┬────────┘      └──────┬──────────┘
               │                      │
        ┌──────↓──────────┐    ┌──────↓──────────┐
        │ LED control     │    │ Display render  │
        │ ───────────     │    │ ─────────────── │
        │ PHASE,0 →       │    │ Q,n,s,e,w →    │
        │   NS Green      │    │   N→disp1       │
        │   EW Red        │    │   S→disp2       │
        │                 │    │   E→disp3       │
        │ PHASE,1 →       │    │   W→disp4       │
        │   EW Green      │    │                 │
        │   NS Red        │    │ W,total →       │
        │                 │    │   Total→disp5   │
        │ YELLOW,NS/EW →  │    │                 │
        │   2s yellow     │    └─────────────────┘
        │   transition    │         Display Output
        │                 │    ┌──────────────────┐
        │ ALL_RED →       │    │ 4-digit TM1637   │
        │   safe stop     │    │ modules × 5      │
        └─────────────────┘    │                  │
         LED Output            │ N: queue         │
    ┌─────────┬─────────┐      │ S: queue         │
    │         │         │      │ E: queue         │
    │    N S E W        │      │ W: queue         │
    │    ↓ ↓ ↓ ↓        │      │ T: total_wait    │
    │  R→█ R→█ R→█ R→█  │      └──────────────────┘
    │  Y→ ░ Y→ ░ Y→ ░ Y→ ░   
    │  G→ ░ G→ ░ G→ ░ G→ ░  
    └───────────────────┘
```

---

## Step-by-Step Data Flow

### **Step 1: Backend Computes Decision**

**File:** `files/app.py`

```python
@app.get("/api/sim/step")
def step_simulation(mode: str = "ai"):
    obs = _env._get_obs()  # 10-dim normalized state
    
    if mode == "ai":
        action, _ = model.predict(obs, deterministic=True)  # RL agent
    else:
        action = (_env.step_count // 30) % 2  # fixed timing
    
    obs, reward, terminated, truncated, info = _env.step(action)
    
    # Returns JSON response
    return {
        "action": 0,                    # phase (0=NS green, 1=EW green)
        "queues": [12, 8, 15, 6],       # [North, South, East, West]
        "total_waiting": 41,
        "step": 105,
        "done": False,
        "phase": "North-South Green"
    }
```

---

### **Step 2: Bridge Receives and Parses**

**File:** `files/hardware/pc_hardware_bridge.py`

```python
def run_bridge(args: argparse.Namespace) -> None:
    lights_ser = serial.Serial(args.lights_port, args.baud, timeout=0.2)
    display_ser = serial.Serial(args.display_port, args.baud, timeout=0.2)
    
    while True:
        # Call backend
        step_data = call_step(args.api_base, mode=args.mode)
        
        # Parse response
        phase = int(step_data.get("action", 0))  # 0 or 1
        queues = [clamp_int(q, 0, 9999) for q in step_data.get("queues", [0,0,0,0])]
        total_wait = clamp_int(step_data.get("total_waiting", 0), 0, 9999)
        
        # Send to hardware
        maybe_send_yellow(lights_ser, last_phase, phase, args.yellow_seconds)
        write_lights(lights_ser, phase)
        write_displays(display_ser, queues, total_wait)
        
        time.sleep(args.tick_seconds)
```

---

### **Step 3: Bridge Sends to Uno A (Traffic Lights)**

#### **3a) Yellow Transition (if phase changed)**

```python
def maybe_send_yellow(lights_ser, old_phase, new_phase, yellow_seconds):
    if old_phase is None or old_phase == new_phase:
        return
    
    if old_phase == 0:
        send_line(lights_ser, "YELLOW,NS")  # NS yellow for 2s
    else:
        send_line(lights_ser, "YELLOW,EW")  # EW yellow for 2s
    
    time.sleep(yellow_seconds)
```

**Serial command sent:** `YELLOW,NS\n`

#### **3b) New Phase Command**

```python
def write_lights(lights_ser, phase):
    send_line(lights_ser, f"PHASE,{phase}")
```

**Serial commands sent:**
- `PHASE,0\n` → NS green, EW red
- `PHASE,1\n` → EW green, NS red

#### **3c) Uno A Firmware Processes**

**File:** `files/hardware/uno_a_traffic_lights/uno_a_traffic_lights.ino`

```cpp
void handleCommand(String cmd) {
    if (cmd == "YELLOW,NS") {
        yellowNS();  // N_Y=HIGH, S_Y=HIGH (yellow lights on for 2s)
        Serial.println("ACK,YELLOW,NS");
    }
    
    if (cmd.startsWith("PHASE,")) {
        int phase = cmd.substring(6).toInt();
        if (phase == 0) {
            phaseNS();  // N_G=HIGH, S_G=HIGH, E_R=HIGH, W_R=HIGH
            Serial.println("ACK,PHASE,0");
        } else if (phase == 1) {
            phaseEW();  // E_G=HIGH, W_G=HIGH, N_R=HIGH, S_R=HIGH
            Serial.println("ACK,PHASE,1");
        }
    }
}

void phaseNS() {
    digitalWrite(N_G, HIGH);   // North GREEN
    digitalWrite(S_G, HIGH);   // South GREEN
    digitalWrite(E_R, HIGH);   // East RED
    digitalWrite(W_R, HIGH);   // West RED
}

void phaseEW() {
    digitalWrite(N_R, HIGH);   // North RED
    digitalWrite(S_R, HIGH);   // South RED
    digitalWrite(E_G, HIGH);   // East GREEN
    digitalWrite(W_G, HIGH);   // West GREEN
}
```

#### **3d) Physical Result on LEDs**

```
PHASE,0 received:
┌─────────────────────────────────┐
│ N: R=OFF  Y=OFF  G=ON   (GREEN) │
│ S: R=OFF  Y=OFF  G=ON   (GREEN) │
│ E: R=ON   Y=OFF  G=OFF  (RED)   │
│ W: R=ON   Y=OFF  G=OFF  (RED)   │
└─────────────────────────────────┘

PHASE,1 received:
┌─────────────────────────────────┐
│ N: R=ON   Y=OFF  G=OFF  (RED)   │
│ S: R=ON   Y=OFF  G=OFF  (RED)   │
│ E: R=OFF  Y=OFF  G=ON   (GREEN) │
│ W: R=OFF  Y=OFF  G=ON   (GREEN) │
└─────────────────────────────────┘
```

---

### **Step 4: Bridge Sends to Uno B (7-Segment Displays)**

#### **4a) Queue Values Command**

```python
def write_displays(display_ser, queues, total_wait):
    send_line(display_ser, f"Q,{queues[0]},{queues[1]},{queues[2]},{queues[3]}")
    send_line(display_ser, f"W,{total_wait}")
```

**Serial commands sent:**
- `Q,12,8,15,6\n` → N=12, S=8, E=15, W=6
- `W,41\n` → Total waiting = 41

#### **4b) Uno B Firmware Processes**

**File:** `files/hardware/uno_b_tm1637_displays/uno_b_tm1637_displays.ino`

```cpp
TM1637Display dispN(2, 3);   // Display N on pins 2 (CLK), 3 (DIO)
TM1637Display dispS(4, 5);   // Display S on pins 4 (CLK), 5 (DIO)
TM1637Display dispE(6, 7);   // Display E on pins 6 (CLK), 7 (DIO)
TM1637Display dispW(8, 9);   // Display W on pins 8 (CLK), 9 (DIO)
TM1637Display dispT(10, 11); // Display T (total) on pins 10 (CLK), 11 (DIO)

void handleCommand(String cmd) {
    if (cmd.startsWith("Q,")) {
        int n = parseCsvInt(cmd, 1);  // Extract N value: 12
        int s = parseCsvInt(cmd, 2);  // Extract S value: 8
        int e = parseCsvInt(cmd, 3);  // Extract E value: 15
        int w = parseCsvInt(cmd, 4);  // Extract W value: 6
        
        showNum(dispN, n);  // Display N renders "0012"
        showNum(dispS, s);  // Display S renders "0008"
        showNum(dispE, e);  // Display E renders "0015"
        showNum(dispW, w);  // Display W renders "0006"
        Serial.println("ACK,Q");
    }
    
    if (cmd.startsWith("W,")) {
        int total = parseCsvInt(cmd, 1);  // Extract total: 41
        showNum(dispT, total);  // Display T renders "0041"
        Serial.println("ACK,W");
    }
}

void showNum(TM1637Display &d, int value) {
    d.showNumberDec(clampTo4Digits(value), false);
}
```

#### **4c) Physical Result on Displays**

```
After Q,12,8,15,6 and W,41:

┌────────┬────────┬────────┬────────┬────────┐
│Display │Display │Display │Display │Display │
│   N    │   S    │   E    │   W    │   T    │
├────────┼────────┼────────┼────────┼────────┤
│  0012  │  0008  │  0015  │  0006  │  0041  │
│ (N Q)  │ (S Q)  │ (E Q)  │ (W Q)  │(Total) │
└────────┴────────┴────────┴────────┴────────┘

All 5 displays update simultaneously.
```

---

## Complete Timing of One Loop Cycle (0.5s default)

| Time  | What Happens | Details |
|-------|--------------|---------|
| 0.0s  | Bridge polls backend | Sends `GET /api/sim/step` |
| 0.05s | Backend processes | Computes RL action / fixed timing |
| 0.10s | Response received | JSON with action, queues, total_wait |
| 0.15s | Check phase change | If action ≠ last_phase → trigger yellow |
| 0.20s | Send `PHASE,n` to Uno A | Serial write to COM5 |
| 0.25s | Uno A updates LEDs | digitalWrite() sets pins HIGH/LOW |
| 0.30s | Uno A sends ACK | Bridge continues immediately |
| 0.32s | Send `Q,n,s,e,w` to Uno B | Serial write to COM6 |
| 0.35s | Uno B updates display N,S,E,W | TM1637Display.showNumberDec() called 4×  |
| 0.38s | Send `W,total` to Uno B | Serial write for 5th display |
| 0.40s | Uno B updates display T | TM1637Display.showNumberDec() called 1× |
| 0.45s | Uno B sends ACK | Bridge ready for next cycle |
| 0.50s | **Loop repeats** | Sleep elapsed, next iteration |

---

## Command Protocol Reference

### **Commands sent TO Uno A (Traffic Lights)**

| Command | Effect | Duration |
|---------|--------|----------|
| `PHASE,0` | NS Green, EW Red | Holds until next command |
| `PHASE,1` | EW Green, NS Red | Holds until next command |
| `YELLOW,NS` | NS Yellow, EW Red | 2 seconds (configurable) |
| `YELLOW,EW` | EW Yellow, NS Red | 2 seconds (configurable) |
| `ALL_RED` | All directions Red | Emergency stop (on disconnect) |
| `PING` | Echo test | Diagnostic only |

### **Commands sent TO Uno B (Displays)**

| Command | Effect | Example |
|---------|--------|---------|
| `Q,n,s,e,w` | Update N, S, E, W queue displays | `Q,12,8,15,6` |
| `W,total` | Update Total waiting display | `W,41` |
| `BRI,b` | Set brightness (0-7) | `BRI,4` |
| `PING` | Echo test | Diagnostic only |

---

## Key Design Points

1. **Synchronous Serial**: Bridge waits for ACK before sending next command (prevents buffer overflow).
2. **Phase Transitions**: Yellow phase always inserted between NS↔EW switches (~2 seconds).
3. **Display Clamping**: All values > 9999 are clamped to 9999 (4-digit limit).
4. **Fail-Safe**: Bridge sends `ALL_RED` when stopped or on serial timeout.
5. **Dual Boards**: Uno A handles timing-critical LED updates; Uno B handles display rendering.
6. **Scalable Protocol**: Can extend to multiple boards by adding board IDs to commands.

---

## Files in This Integration

| File | Purpose |
|------|---------|
| `files/hardware/pc_hardware_bridge.py` | Main bridge script (polls backend, sends serial) |
| `files/hardware/uno_a_traffic_lights/uno_a_traffic_lights.ino` | Uno A firmware (LED control) |
| `files/hardware/uno_b_tm1637_displays/uno_b_tm1637_displays.ino` | Uno B firmware (display control) |
| `HARDWARE_ARDUINO_GUIDE.md` | Wiring and setup instructions |
| `HARDWARE_FLOW_DIAGRAM.md` | This file |

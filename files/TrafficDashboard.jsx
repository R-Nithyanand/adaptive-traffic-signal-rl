import { useState, useEffect, useRef } from "react";

const PHASES = {
  0: { name: "N-S Green", green: [0, 1], color: "#22c55e" },
  1: { name: "E-W Green", green: [2, 3], color: "#22c55e" },
  2: { name: "N Left-Turn", green: [0], color: "#f59e0b" },
  3: { name: "E Left-Turn", green: [2], color: "#f59e0b" },
};

const DIRS = ["north", "south", "east", "west"];
const DIR_LABELS = ["N", "S", "E", "W"];
const MAX_QUEUE = 30;

function useTrafficSim(arrivalRates, mode) {
  const [queues, setQueues] = useState([5, 3, 8, 2]);
  const [phase, setPhase] = useState(0);
  const [timeInPhase, setTimeInPhase] = useState(0);
  const [step, setStep] = useState(0);
  const [history, setHistory] = useState([]);
  const [totalWait, setTotalWait] = useState(0);
  const stateRef = useRef({ queues: [5, 3, 8, 2], phase: 0, timeInPhase: 0, step: 0, totalWait: 0 });

  useEffect(() => {
    const interval = setInterval(() => {
      const s = stateRef.current;
      const newQueues = [...s.queues];

      // Arrivals
      for (let i = 0; i < 4; i++) {
        const rate = arrivalRates[DIRS[i]] || 0.3;
        const arrivals = Math.random() < rate ? Math.floor(Math.random() * 3) + 1 : 0;
        newQueues[i] = Math.min(newQueues[i] + arrivals, MAX_QUEUE);
      }

      // Determine next phase
      let nextPhase = s.phase;
      if (mode === "fixed") {
        // Fixed: cycle every 20 steps
        nextPhase = Math.floor(s.step / 20) % 4;
      } else {
        // AI (greedy heuristic simulating RL): pick phase that serves most waiting vehicles
        const phaseScores = [0, 1, 2, 3].map(p => {
          const green = PHASES[p].green;
          return green.reduce((sum, idx) => sum + newQueues[idx], 0);
        });
        if (s.timeInPhase >= 5) {
          nextPhase = phaseScores.indexOf(Math.max(...phaseScores));
        }
      }

      // Discharge green lanes
      const greenLanes = PHASES[nextPhase].green;
      for (const idx of greenLanes) {
        newQueues[idx] = Math.max(0, newQueues[idx] - 2);
      }

      const total = newQueues.reduce((a, b) => a + b, 0);
      const newTotalWait = s.totalWait + total;
      const newStep = s.step + 1;
      const newTimeInPhase = nextPhase === s.phase ? s.timeInPhase + 1 : 0;

      stateRef.current = {
        queues: newQueues,
        phase: nextPhase,
        timeInPhase: newTimeInPhase,
        step: newStep,
        totalWait: newTotalWait,
      };

      setQueues([...newQueues]);
      setPhase(nextPhase);
      setTimeInPhase(newTimeInPhase);
      setStep(newStep);
      setTotalWait(newTotalWait);
      setHistory(h => [...h.slice(-60), { step: newStep, total, phase: nextPhase }]);
    }, 600);

    return () => clearInterval(interval);
  }, [arrivalRates, mode]);

  return { queues, phase, timeInPhase, step, history, totalWait };
}

function QueueBar({ label, queue, isGreen }) {
  const pct = (queue / MAX_QUEUE) * 100;
  const color = isGreen ? "#22c55e" : queue > 20 ? "#ef4444" : queue > 10 ? "#f59e0b" : "#64748b";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
      <div style={{ width: 20, fontFamily: "monospace", fontWeight: "bold", color: "#94a3b8", fontSize: 13 }}>{label}</div>
      <div style={{ flex: 1, background: "#1e293b", borderRadius: 4, height: 22, overflow: "hidden", position: "relative" }}>
        <div style={{
          width: `${pct}%`, height: "100%", background: color,
          transition: "width 0.4s ease, background 0.3s",
          borderRadius: 4,
        }} />
        <span style={{
          position: "absolute", right: 6, top: "50%", transform: "translateY(-50%)",
          fontSize: 11, color: "#fff", fontFamily: "monospace", fontWeight: "bold"
        }}>{queue}</span>
      </div>
      <div style={{ width: 12, height: 12, borderRadius: "50%", background: isGreen ? "#22c55e" : "#374151", boxShadow: isGreen ? "0 0 8px #22c55e" : "none", transition: "all 0.3s" }} />
    </div>
  );
}

function MiniChart({ history, color }) {
  if (history.length < 2) return null;
  const vals = history.map(h => h.total);
  const max = Math.max(...vals, 1);
  const w = 280, h = 60;
  const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * w},${h - (v / max) * h}`).join(" ");
  return (
    <svg width={w} height={h} style={{ display: "block" }}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />
    </svg>
  );
}

export default function TrafficDashboard() {
  const [mode, setMode] = useState("ai");
  const [arrivalRates, setArrivalRates] = useState({ north: 0.7, south: 0.4, east: 0.9, west: 0.2 });
  const [showConfig, setShowConfig] = useState(false);

  const ai = useTrafficSim(arrivalRates, "ai");
  const fixed = useTrafficSim(arrivalRates, "fixed");

  const active = mode === "ai" ? ai : fixed;
  const greenLanes = PHASES[active.phase].green;
  const improvement = fixed.totalWait > 0
    ? ((fixed.totalWait - ai.totalWait) / fixed.totalWait * 100).toFixed(1)
    : 0;

  return (
    <div style={{
      minHeight: "100vh", background: "#0a0f1e", color: "#e2e8f0",
      fontFamily: "'Segoe UI', system-ui, sans-serif", padding: "24px 20px",
    }}>
      {/* Header */}
      <div style={{ textAlign: "center", marginBottom: 28 }}>
        <h1 style={{ fontSize: 22, fontWeight: 800, letterSpacing: 1, margin: 0, color: "#f8fafc" }}>
          🚦 Traffic Signal Optimizer
        </h1>
        <p style={{ fontSize: 12, color: "#64748b", marginTop: 4 }}>RL Agent vs Fixed Timing — Live Simulation</p>
      </div>

      {/* Mode Toggle */}
      <div style={{ display: "flex", justifyContent: "center", gap: 10, marginBottom: 24 }}>
        {["ai", "fixed"].map(m => (
          <button key={m} onClick={() => setMode(m)} style={{
            padding: "8px 24px", borderRadius: 20, border: "none", cursor: "pointer",
            fontWeight: 700, fontSize: 13, letterSpacing: 0.5,
            background: mode === m ? (m === "ai" ? "#6366f1" : "#475569") : "#1e293b",
            color: mode === m ? "#fff" : "#64748b",
            transition: "all 0.2s",
          }}>
            {m === "ai" ? "🤖 AI Mode (PPO)" : "⏱ Fixed Timing"}
          </button>
        ))}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, maxWidth: 680, margin: "0 auto" }}>

        {/* Left: Signal Display */}
        <div style={{ background: "#111827", borderRadius: 12, padding: 20, border: "1px solid #1e293b" }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "#6366f1", letterSpacing: 1, marginBottom: 14, textTransform: "uppercase" }}>
            {mode === "ai" ? "🤖 AI Controller" : "⏱ Fixed Timing"}
          </div>

          <div style={{ background: "#0f172a", borderRadius: 8, padding: "10px 14px", marginBottom: 14 }}>
            <div style={{ fontSize: 11, color: "#64748b" }}>Active Phase</div>
            <div style={{ fontSize: 16, fontWeight: 700, color: PHASES[active.phase].color, marginTop: 2 }}>
              {PHASES[active.phase].name}
            </div>
            <div style={{ fontSize: 11, color: "#475569", marginTop: 4 }}>
              Held for {active.timeInPhase}s · Step {active.step}
            </div>
          </div>

          {DIR_LABELS.map((label, i) => (
            <QueueBar
              key={label}
              label={label}
              queue={active.queues[i]}
              isGreen={greenLanes.includes(i)}
            />
          ))}

          <div style={{ marginTop: 14, fontSize: 11, color: "#475569" }}>
            Total queued: <span style={{ color: "#f8fafc", fontWeight: 700 }}>
              {active.queues.reduce((a, b) => a + b, 0)}
            </span> vehicles
          </div>
        </div>

        {/* Right: Stats + Chart */}
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>

          {/* Improvement badge */}
          <div style={{
            background: improvement > 0 ? "#052e16" : "#1e293b",
            border: `1px solid ${improvement > 0 ? "#16a34a" : "#334155"}`,
            borderRadius: 12, padding: "14px 18px", textAlign: "center"
          }}>
            <div style={{ fontSize: 11, color: "#64748b", marginBottom: 4 }}>AI vs Fixed — Wait Reduction</div>
            <div style={{ fontSize: 32, fontWeight: 900, color: improvement > 0 ? "#4ade80" : "#64748b" }}>
              {improvement > 0 ? `${improvement}%` : "—"}
            </div>
            <div style={{ fontSize: 11, color: "#374151", marginTop: 2 }}>improvement so far</div>
          </div>

          {/* Cumulative waits */}
          <div style={{ background: "#111827", borderRadius: 12, padding: 16, border: "1px solid #1e293b" }}>
            <div style={{ fontSize: 11, color: "#64748b", marginBottom: 10, fontWeight: 700, textTransform: "uppercase", letterSpacing: 0.5 }}>Cumulative Wait</div>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
              <span style={{ fontSize: 11, color: "#6366f1" }}>🤖 AI</span>
              <span style={{ fontFamily: "monospace", fontSize: 13, color: "#a5b4fc" }}>{ai.totalWait.toLocaleString()}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span style={{ fontSize: 11, color: "#ef4444" }}>⏱ Fixed</span>
              <span style={{ fontFamily: "monospace", fontSize: 13, color: "#fca5a5" }}>{fixed.totalWait.toLocaleString()}</span>
            </div>
          </div>

          {/* Live chart */}
          <div style={{ background: "#111827", borderRadius: 12, padding: 16, border: "1px solid #1e293b" }}>
            <div style={{ fontSize: 11, color: "#64748b", marginBottom: 8, fontWeight: 700, textTransform: "uppercase", letterSpacing: 0.5 }}>Queue Over Time</div>
            <MiniChart history={active.history} color={mode === "ai" ? "#6366f1" : "#ef4444"} />
          </div>
        </div>
      </div>

      {/* Config Panel */}
      <div style={{ maxWidth: 680, margin: "18px auto 0" }}>
        <button onClick={() => setShowConfig(!showConfig)} style={{
          background: "#1e293b", border: "1px solid #334155", color: "#94a3b8",
          borderRadius: 8, padding: "8px 16px", fontSize: 12, cursor: "pointer", fontWeight: 600,
        }}>
          {showConfig ? "▲" : "▼"} Configure Arrival Rates (Mock Maps API Data)
        </button>

        {showConfig && (
          <div style={{ background: "#111827", border: "1px solid #1e293b", borderRadius: 12, padding: 20, marginTop: 10 }}>
            <div style={{ fontSize: 11, color: "#64748b", marginBottom: 14 }}>
              Set congestion level per direction (0 = clear, 1 = jammed). In your real project, these come from Google Maps API.
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              {DIRS.map(dir => (
                <div key={dir}>
                  <label style={{ fontSize: 12, color: "#94a3b8", display: "block", marginBottom: 4, textTransform: "capitalize" }}>
                    {dir}: <strong style={{ color: "#f8fafc" }}>{arrivalRates[dir].toFixed(1)}</strong>
                  </label>
                  <input type="range" min="0" max="1" step="0.1"
                    value={arrivalRates[dir]}
                    onChange={e => setArrivalRates(r => ({ ...r, [dir]: parseFloat(e.target.value) }))}
                    style={{ width: "100%", accentColor: "#6366f1" }}
                  />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <div style={{ textAlign: "center", marginTop: 24, fontSize: 11, color: "#1e293b" }}>
        Both simulations run in parallel · AI agent uses greedy RL-style heuristic
      </div>
    </div>
  );
}

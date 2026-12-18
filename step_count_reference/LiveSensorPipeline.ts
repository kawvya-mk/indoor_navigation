import type { SensorSample, SensorSource, StepEvent } from "../mapping/types";
import type { TurnEvent } from "../mapping/schema";
import { StepDetector } from "../mapping/pipeline/StepDetector";
import { HeadingTurnDetector } from "../mapping/pipeline/HeadingTurnDetector";
import { M, PerfMonitor, R, perf as globalPerf } from "../perf/PerfMonitor";

export interface LiveSensorState {
  running: boolean;
  samples: number;
  steps: number;
  heading: number | null;
  headingAbsolute: boolean;
  turnPending: boolean;
  lastTurn: TurnEvent | null;
  turns: number;
  /** performance.now() when the last step was committed (for commit→UI latency) */
  lastStepCommitAt: number | null;
}

export interface SensorPipelineListener {
  /** fired synchronously, in the sensor event handler, the moment a step commits */
  onStep?(heading: number, step: StepEvent, committedAt: number): void;
  onTurn?(turn: TurnEvent): void;
}

/**
 * High-rate sensor path for NAVIGATION, outside React.
 *
 * Every DeviceMotion sample is processed immediately (step + heading/turn);
 * step and turn events are delivered synchronously to subscribers. The UI
 * reads `state` at its own (lower) rate — no React state is touched per
 * sample. Uses the same StepDetector / HeadingTurnDetector as mapping, with
 * unchanged thresholds.
 */
export class LiveSensorPipeline {
  readonly state: LiveSensorState = { running: false, samples: 0, steps: 0, heading: null, headingAbsolute: false, turnPending: false, lastTurn: null, turns: 0, lastStepCommitAt: null };
  private steps = new StepDetector();
  private turns = new HeadingTurnDetector();
  private listeners = new Set<SensorPipelineListener>();

  constructor(
    private source: SensorSource,
    private perf: PerfMonitor = globalPerf,
  ) {}

  get kind() {
    return this.source.kind;
  }

  subscribe(l: SensorPipelineListener): () => void {
    this.listeners.add(l);
    return () => this.listeners.delete(l);
  }

  /** Idempotent: a second call while running does not add listeners. */
  async start(): Promise<{ ok: true } | { ok: false; reason: string }> {
    if (this.state.running) return { ok: true };
    if (!this.source.isSupported()) return { ok: false, reason: "Motion sensors not available in this browser." };
    if (!(await this.source.requestPermission())) return { ok: false, reason: this.source.status().lastError ?? "Motion permission denied." };
    if (this.state.running) return { ok: true };
    this.steps.reset();
    this.turns.reset();
    this.state.running = true;
    this.source.start(this.onSample);
    return { ok: true };
  }

  stop() {
    if (!this.state.running) return;
    this.source.stop();
    this.state.running = false;
  }

  status() {
    return this.source.status();
  }

  /** Exposed for tests / simulator: identical to a sensor event. */
  readonly onSample = (s: SensorSample): void => {
    const t0 = PerfMonitor.now();
    const P = this.perf;
    // event timestamp shares the performance.now() timebase in current browsers
    const dispatch = t0 - s.t;
    if (s.source === "browser" && dispatch >= 0 && dispatch < 2000) P.sample(M.sensorDispatch, dispatch);
    P.tick(R.imu, t0);
    const st = this.state;
    st.samples++;

    const h = this.turns.push(s);
    if (s.heading !== null || s.rotationRate) {
      st.heading = h.heading;
      st.headingAbsolute = s.headingAbsolute;
    }
    st.turnPending = h.turnPending;
    if (h.turnPending && this.turnOnset === null) this.turnOnset = h.pendingSince;
    if (h.turn) {
      st.lastTurn = h.turn;
      st.turns++;
      // onset = first sample past the turn threshold; commit waits for SETTLE_MS of stability
      P.sample(M.turnCommitLag, s.t - (this.turnOnset ?? s.t));
      this.turnOnset = null;
      for (const l of this.listeners) l.onTurn?.(h.turn);
    } else if (!h.turnPending) this.turnOnset = null;

    for (const ev of this.steps.push(s)) {
      st.steps++;
      const now = PerfMonitor.now();
      st.lastStepCommitAt = now;
      // lag between the acceleration peak and the detector's commit (algorithmic)
      P.sample(M.stepCommitLag, s.t - ev.t);
      P.tick(R.steps, now);
      const heading = st.heading ?? 0;
      for (const l of this.listeners) l.onStep?.(heading, ev, now);
    }
    P.sample(M.sensorProcess, PerfMonitor.now() - t0);
  };

  private turnOnset: number | null = null;
}

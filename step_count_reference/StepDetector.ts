import type { SensorSample, StepDiagnostics, StepEvent, StepRejectReason } from "../types";
import { config, type StepConfig } from "../config";

/**
 * Peak-based step detector on acceleration magnitude.
 *
 * 1. |a| (orientation independent) -> low-pass EMA to suppress jitter.
 * 2. Slow EMA baseline removes gravity / bias -> dynamic signal.
 * 3. Hysteresis: a peak arms above THRESHOLD and only completes once the
 *    signal falls below THRESHOLD - HYSTERESIS (the following valley), so one
 *    physical step cannot be counted twice.
 * 4. Each candidate is checked for minimum interval, maximum plausible peak,
 *    and minimum excursion duration.
 * 5. Bout confirmation: a candidate only becomes a step once the walking bout
 *    contains BOUT_CONFIRM_STEPS candidates spaced < MAX_INTERVAL_MS. Isolated
 *    jolts (bumping the phone, sitting down) are therefore discarded.
 *
 * push() returns 0..n confirmed steps (n > 1 when a bout is first confirmed).
 */
export class StepDetector {
  private cfg: StepConfig;
  private filtered = 0;
  private baseline = 0;
  private initialized = false;
  private armed = false;
  private armedAt = 0;
  private peak = 0;
  private peakT = 0;
  private lastCandidateT = -Infinity;
  private lastStepT: number | null = null;
  private pending: StepEvent[] = [];
  private inBout = false;
  private diag: StepDiagnostics = { magnitude: 0, filtered: 0, dynamic: 0, armed: false, lastReject: null };
  private rejects: { t: number; reason: StepRejectReason }[] = [];

  constructor(overrides: Partial<StepConfig> = {}) {
    this.cfg = { ...config.step, ...overrides };
  }

  reset(): void {
    this.filtered = 0;
    this.baseline = 0;
    this.initialized = false;
    this.armed = false;
    this.peak = 0;
    this.lastCandidateT = -Infinity;
    this.lastStepT = null;
    this.pending = [];
    this.inBout = false;
    this.rejects = [];
    this.diag = { magnitude: 0, filtered: 0, dynamic: 0, armed: false, lastReject: null };
  }

  get diagnostics(): StepDiagnostics {
    return this.diag;
  }

  /** Rejections since the last call (for the diagnostics log). */
  drainRejects(): { t: number; reason: StepRejectReason }[] {
    const r = this.rejects;
    this.rejects = [];
    return r;
  }

  push(s: SensorSample): StepEvent[] {
    const v = s.acc ?? s.accLinear;
    if (!v) return [];
    const mag = Math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z);

    if (!this.initialized) {
      this.filtered = mag;
      this.baseline = mag;
      this.initialized = true;
      return [];
    }

    const c = this.cfg;
    this.filtered += c.LOWPASS_ALPHA * (mag - this.filtered);
    this.baseline += c.BASELINE_ALPHA * (this.filtered - this.baseline);
    const dynamic = this.filtered - this.baseline;
    const out: StepEvent[] = [];

    // A bout ends if no candidate arrives within MAX_INTERVAL.
    if (s.t - this.lastCandidateT > c.MAX_INTERVAL_MS) {
      if (this.pending.length) this.reject(this.pending[0].t, "isolated");
      this.pending = [];
      this.inBout = false;
    }

    if (!this.armed) {
      if (dynamic > c.THRESHOLD) {
        this.armed = true;
        this.armedAt = s.t;
        this.peak = dynamic;
        this.peakT = s.t;
      }
    } else {
      if (dynamic > this.peak) {
        this.peak = dynamic;
        this.peakT = s.t;
      }
      if (dynamic < c.THRESHOLD - c.HYSTERESIS) {
        this.armed = false;
        const step = this.evaluate(s.t);
        if (step) out.push(...step);
      }
    }

    this.diag = { magnitude: mag, filtered: this.filtered, dynamic, armed: this.armed, lastReject: this.diag.lastReject };
    return out;
  }

  private reject(t: number, reason: StepRejectReason): void {
    this.diag.lastReject = reason;
    this.rejects.push({ t, reason });
  }

  private evaluate(endT: number): StepEvent[] | null {
    const c = this.cfg;
    const duration = endT - this.armedAt;
    if (this.peak > c.MAX_PEAK) return this.reject(this.peakT, "peak_too_high"), null;
    if (duration < c.MIN_PEAK_DURATION_MS) return this.reject(this.peakT, "too_short"), null;
    if (this.peakT - this.lastCandidateT < c.MIN_INTERVAL_MS) return this.reject(this.peakT, "too_soon"), null;

    const interval = this.lastStepT === null ? null : this.peakT - this.lastStepT;
    this.lastCandidateT = this.peakT;
    const ev: StepEvent = { t: this.peakT, peak: this.peak, interval };

    if (this.inBout) {
      this.lastStepT = this.peakT;
      return [ev];
    }
    this.pending.push(ev);
    if (this.pending.length >= c.BOUT_CONFIRM_STEPS) {
      this.inBout = true;
      const confirmed = this.pending;
      this.pending = [];
      this.lastStepT = confirmed[confirmed.length - 1].t;
      return confirmed;
    }
    return null;
  }
}

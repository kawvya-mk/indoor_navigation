import type { PermissionState, SensorSample, SensorSource, SensorStatus, Vec3 } from "../types";
import { config } from "../config";
import { compassToWalkingHeading, walkingHeading } from "../math/frames";

// iOS 13+ exposes a static requestPermission() on these constructors.
type PermCtor = { requestPermission?: () => Promise<"granted" | "denied"> };

function ctor(name: "DeviceMotionEvent" | "DeviceOrientationEvent"): PermCtor | undefined {
  return (globalThis as unknown as Record<string, PermCtor | undefined>)[name];
}

function screenAngle(): number {
  const so = typeof screen !== "undefined" ? screen.orientation : undefined;
  if (so && typeof so.angle === "number") return so.angle;
  const legacy = (globalThis as unknown as { orientation?: number }).orientation;
  return typeof legacy === "number" ? legacy : 0;
}

function vec(v: DeviceMotionEventAcceleration | null | undefined): Vec3 | null {
  if (!v || v.x === null || v.y === null || v.z === null) return null;
  return { x: v.x, y: v.y, z: v.z };
}

/** Counts events in a sliding window to report the real sampling rate. */
class RateMeter {
  private times: number[] = [];
  tick(t: number): void {
    this.times.push(t);
    const cutoff = t - config.sensor.RATE_WINDOW_MS;
    while (this.times.length && this.times[0] < cutoff) this.times.shift();
  }
  hz(): number {
    if (this.times.length < 2) return 0;
    const span = this.times[this.times.length - 1] - this.times[0];
    return span > 0 ? ((this.times.length - 1) * 1000) / span : 0;
  }
  reset(): void {
    this.times = [];
  }
}

/**
 * Primary real-phone source. Fuses DeviceMotion (accelerometer + gyro) with
 * DeviceOrientation (heading) into normalized SensorSamples. It never
 * fabricates values: a channel the device lacks is reported as null.
 * Requires a secure context (HTTPS) and, on iOS, a user-gesture permission.
 */
export class BrowserSensorSource implements SensorSource {
  readonly kind = "browser" as const;

  private onSample: ((s: SensorSample) => void) | null = null;
  private heading: number | null = null;
  private headingAbsolute = false;
  private sawAbsoluteEvent = false;
  private permission: PermissionState = "unknown";
  private lastError: string | null = null;
  private motionRate = new RateMeter();
  private orientRate = new RateMeter();

  isSupported(): boolean {
    return typeof window !== "undefined" && typeof window.DeviceMotionEvent !== "undefined";
  }

  status(): SensorStatus {
    const w = typeof window !== "undefined" ? window : undefined;
    return {
      kind: this.kind,
      secureContext: !!w?.isSecureContext,
      motionSupported: !!w && typeof w.DeviceMotionEvent !== "undefined",
      orientationSupported: !!w && typeof w.DeviceOrientationEvent !== "undefined",
      absoluteOrientation: this.headingAbsolute,
      permission: this.permission,
      motionHz: Math.round(this.motionRate.hz()),
      orientationHz: Math.round(this.orientRate.hz()),
      lastError: this.lastError,
    };
  }

  async requestPermission(): Promise<boolean> {
    if (typeof window !== "undefined" && !window.isSecureContext) {
      this.lastError = "Motion sensors need a secure context (HTTPS).";
      this.permission = "denied";
      return false;
    }
    try {
      const motion = ctor("DeviceMotionEvent");
      const orient = ctor("DeviceOrientationEvent");
      let explicit = false;
      let ok = true;
      if (typeof motion?.requestPermission === "function") {
        explicit = true;
        ok = (await motion.requestPermission()) === "granted" && ok;
      }
      if (typeof orient?.requestPermission === "function") {
        explicit = true;
        ok = (await orient.requestPermission()) === "granted" && ok;
      }
      this.permission = ok ? (explicit ? "granted" : "not_required") : "denied";
      if (!ok) this.lastError = "Motion/orientation permission denied.";
      return ok;
    } catch (err) {
      this.permission = "denied";
      this.lastError = err instanceof Error ? err.message : "Permission request failed.";
      return false;
    }
  }

  start(onSample: (s: SensorSample) => void): void {
    this.onSample = onSample;
    this.motionRate.reset();
    this.orientRate.reset();
    // Prefer absolute (north-referenced) orientation where the browser offers it.
    window.addEventListener("deviceorientationabsolute", this.handleAbsolute, true);
    window.addEventListener("deviceorientation", this.handleOrientation, true);
    window.addEventListener("devicemotion", this.handleMotion, true);
  }

  stop(): void {
    window.removeEventListener("deviceorientationabsolute", this.handleAbsolute, true);
    window.removeEventListener("deviceorientation", this.handleOrientation, true);
    window.removeEventListener("devicemotion", this.handleMotion, true);
    this.onSample = null;
    this.heading = null;
    this.sawAbsoluteEvent = false;
  }

  private updateHeading(e: DeviceOrientationEvent, absolute: boolean): void {
    this.orientRate.tick(e.timeStamp);
    const webkit = (e as unknown as { webkitCompassHeading?: number }).webkitCompassHeading;
    if (typeof webkit === "number" && webkit >= 0) {
      // iOS: -1 means uncalibrated compass.
      this.heading = compassToWalkingHeading(webkit, screenAngle());
      this.headingAbsolute = true;
      return;
    }
    if (e.alpha === null || e.beta === null || e.gamma === null) return;
    const h = walkingHeading(e.alpha, e.beta, e.gamma, screenAngle());
    if (h === null) return;
    this.heading = h;
    this.headingAbsolute = absolute;
  }

  private handleAbsolute = (e: DeviceOrientationEvent): void => {
    this.sawAbsoluteEvent = true;
    this.updateHeading(e, true);
  };

  private handleOrientation = (e: DeviceOrientationEvent): void => {
    // When the absolute stream exists it is authoritative.
    if (this.sawAbsoluteEvent) return;
    this.updateHeading(e, e.absolute === true);
  };

  private handleMotion = (e: DeviceMotionEvent): void => {
    if (!this.onSample) return;
    this.motionRate.tick(e.timeStamp);
    const acc = vec(e.accelerationIncludingGravity);
    const accLinear = vec(e.acceleration);
    if (!acc && !accLinear) return; // nothing measurable — emit nothing rather than zeros
    const rr = e.rotationRate;
    this.onSample({
      t: e.timeStamp,
      source: this.kind,
      acc,
      accLinear,
      rotationRate:
        rr && rr.alpha !== null && rr.beta !== null && rr.gamma !== null
          ? { alpha: rr.alpha, beta: rr.beta, gamma: rr.gamma }
          : null,
      heading: this.heading,
      headingAbsolute: this.headingAbsolute,
      intervalMs: typeof e.interval === "number" ? e.interval : null,
    });
  };
}

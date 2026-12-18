// All tunable parameters live here so calibration never requires touching
// algorithm code. Values are approximate defaults for a prototype; real-phone
// calibration is still pending (see src/mapping/README.md).

export const config = {
  map: {
    BUILDING_ID: "demo_building",
    BUILDING_NAME: "Unnamed building",
    START_FLOOR: 0,
  },

  sensor: {
    GRAVITY: 9.81, // m/s^2
    RATE_WINDOW_MS: 2000, // window for measured sample-rate estimate
  },

  // Step detection on acceleration magnitude (see pipeline/StepDetector.ts)
  step: {
    LOWPASS_ALPHA: 0.2, // EMA factor, ~2 Hz cutoff at 50 Hz sampling
    BASELINE_ALPHA: 0.02, // slow EMA tracking gravity / sensor bias
    THRESHOLD: 1.0, // m/s^2 above baseline to arm a peak
    HYSTERESIS: 0.6, // must fall below THRESHOLD - HYSTERESIS to confirm
    MIN_INTERVAL_MS: 280, // fastest plausible cadence (~3.5 steps/s)
    MAX_INTERVAL_MS: 2000, // slower than this ends a walking bout
    MIN_PEAK_DURATION_MS: 60, // excursion above threshold must last this long
    MAX_PEAK: 12, // m/s^2 above baseline; larger = bump/drop, not a step
    BOUT_CONFIRM_STEPS: 2, // a bout must contain this many steps to count
  },

  // Heading smoothing and turn detection (see pipeline/HeadingTurnDetector.ts)
  turn: {
    HEADING_SMOOTHING_ALPHA: 0.25, // EMA factor on the unit circle
    THRESHOLD_DEG: 50, // net heading change to register a turn
    STABLE_BAND_DEG: 15, // heading must stay within this band...
    SETTLE_MS: 600, // ...for this long before the turn commits
  },

  // Pedestrian dead reckoning baseline
  pdr: {
    STRIDE_LENGTH_M: 0.7, // configurable default stride length
  },

  // Node generation
  graph: {
    WAYPOINT_STEP_INTERVAL: 15, // intermediate node every N straight steps
    NODE_MERGE_RADIUS_M: 1.0, // new node this close to the last node is merged into it
    LANDMARK_ATTACH_RADIUS_M: 1.5, // landmark attaches to an existing node within this radius
  },

  routing: {
    // Cost used only by the router for vertical connections whose step count
    // is unknown (e.g. elevators). Never written back into the map.
    UNKNOWN_VERTICAL_COST: 20,
    INSTRUCTION_STRAIGHT_DEG: 30, // |relative turn| below this reads as "straight"
    INSTRUCTION_UTURN_DEG: 150, // |relative turn| above this reads as "turn around"
  },

  ui: {
    SNAPSHOT_MIN_INTERVAL_MS: 66, // ~15 Hz UI updates
  },

  storage: {
    DB_NAME: "indoor-mapper",
    DB_VERSION: 2, // v2 adds experiments / nav_session / routes (additive upgrade)
    ACTIVE_SAVE_INTERVAL_MS: 2000, // throttle for active-session autosave
  },

  diagnostics: {
    SAMPLE_BUFFER: 300, // ~6 s at 50 Hz
    EVENT_BUFFER: 200,
  },

  simulator: {
    TICK_MS: 20, // 50 Hz
    STEP_PERIOD_MS: 520, // ~1.9 steps/s
    STEP_AMPLITUDE: 2.6, // m/s^2 vertical bounce
    TURN_RATE_DEG_S: 90,
    NOISE: 0.15, // m/s^2 accel noise (seeded)
    HEADING_NOISE_DEG: 1.5,
  },
} as const;

export type MappingConfig = typeof config;
export type StepConfig = { -readonly [K in keyof typeof config.step]: number };
export type TurnConfig = { -readonly [K in keyof typeof config.turn]: number };

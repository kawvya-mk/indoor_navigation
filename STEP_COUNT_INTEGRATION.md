# Step Count Integration

This archive uses the corrected indoor-navigation project as the base.

## What was integrated

The mobile step sensor in `mobile_step_server.py` now uses the same peak/baseline
step-detection design as the teammate's `StepDetector.ts`:

- acceleration magnitude (orientation independent)
- low-pass EMA: 0.20
- slow baseline EMA: 0.02
- threshold: 1.0 m/s²
- hysteresis: 0.6 m/s²
- minimum interval: 280 ms
- maximum walking-bout gap: 2000 ms
- minimum peak duration: 60 ms
- maximum peak: 12 m/s²
- two-candidate walking-bout confirmation

An isolated phone movement therefore does not immediately increment the route
counter. Once a second plausible step arrives, the two confirmed steps are
committed together, matching the teammate implementation.

## Existing navigation integration retained

`obstacle_detection.py` already reads:

`https://127.0.0.1:8765/state`

from `mobile_step_server.py`.

New mobile steps are then compared against the current route instruction
(e.g. `Walk 8 steps.`). When the required number of steps is reached, the
current instruction advances automatically.

## Run

1. Start the mobile step server:

```bash
python mobile_step_server.py
```

2. Start the Streamlit application:

```bash
streamlit run app.py
```

3. On the phone, open the HTTPS address printed by
   `mobile_step_server.py`.

4. Start the motion sensor and walk normally.

5. In Indoor Navigation, start the route. The obstacle/navigation process
   consumes the same step counter.

The corrected indoor map, route generation, obstacle detection, Piper voice,
and YOLO/MiDaS components remain unchanged.

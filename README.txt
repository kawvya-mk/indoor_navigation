FINAL CORRECTED INDOOR NAVIGATION MAP

This version contains the corrected department-building structure.

Important correction:
- There is ONLY ONE Faculty Room.
- The Faculty Room is the junction.
- LEFT from Faculty Room -> Department of English branch.
- RIGHT from Faculty Room -> Language Lab branch.

Files:
1. walk_log.py
   Teaching-walk input data.

2. generate_map.py
   Builds the node-edge graph from the teaching-walk data and generates:
   - department_map.json
   - department_map.png
   - shortest-path navigation instructions

3. department_map.json
   Generated indoor node-edge graph data.

4. department_map.png
   Visual representation of the indoor map.

How to run:
    pip install networkx matplotlib
    python generate_map.py

Review explanation:
"During the teaching walk, route information such as checkpoints,
directions, and approximate step distances is recorded. The Python
program converts these recorded observations into a node-edge graph,
which represents the indoor navigation map."


STEP COUNT INTEGRATION
----------------------
The mobile_step_server.py page now uses the teammate's StepDetector design
(peak detection + slow baseline + hysteresis + two-step walking-bout
confirmation). obstacle_detection.py already consumes the mobile server's
/state endpoint, so the detected steps drive numeric indoor route progress.

See STEP_COUNT_INTEGRATION.md for the exact integration and run procedure.

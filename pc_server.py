"""
pc_server.py  --  RUN THIS ON THE WINDOWS PC (the "heavy lifting" side)

The Raspberry Pi sends camera frames here. This script runs the same
pipeline that obstacle_detection.py runs (YOLOv5 + MiDaS + free-space +
route + mobile step counter) and sends back spoken instructions as WAV
audio, which the Pi plays.

It imports obstacle_detection.py and reuses its functions, so that file
is NOT modified. Only its voice output is redirected: instead of playing
sound on the PC, messages are turned into WAV files (Piper) and handed
to the Pi.

A live ANNOTATED preview (detection boxes, LEFT/CENTER/RIGHT free-space
bands, route, steps, action) is shown on the PC, like the original window.
Press Q in that window to close it (navigation keeps running).
Use --no-preview to disable it.

Endpoints (plain HTTP, local network):
    GET  /health   -> {"ready": bool, ...}
    POST /frame    -> body = JPEG bytes, returns JSON status
    GET  /speech   -> next WAV to play (200), or 204 if nothing waiting
    POST /next     -> same as pressing N (complete current segment)
    POST /stop     -> stop navigation

Usage:
    python pc_server.py                 # port 8000
    python pc_server.py --port 8000 --no-flip
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
os.chdir(BASE_DIR)

import obstacle_detection as od  # noqa: E402  (reuses all existing logic)


# ============================================================
# MODEL PATHS
# ============================================================
# obstacle_detection.py has C:\IndoorNav\backend\... hard-coded. If that
# folder does not exist, fall back to ./models next to this file.

def fix_model_paths():
    local_yolo = BASE_DIR / "models" / "ultralytics_yolov5_master"
    local_midas = BASE_DIR / "models" / "intel-isl_MiDaS_master"

    if not Path(od.YOLO_REPO).exists():
        if not local_yolo.exists():
            sys.exit(f"YOLOv5 folder not found: {od.YOLO_REPO}")
        od.YOLO_REPO = str(local_yolo)
        od.YOLO_MODEL = str(local_yolo / "yolov5s.pt")

    if not Path(od.MIDAS_REPO).exists():
        if not local_midas.exists():
            sys.exit(
                "MiDaS folder not found.\n"
                f"  Looked for: {od.MIDAS_REPO}\n"
                f"  and:        {local_midas}\n"
                "The MiDaS repo (intel-isl_MiDaS_master) with "
                "dpt_hybrid_384.pt was not in the zip. Copy it from "
                "your C:\\IndoorNav\\backend\\models folder into "
                f"{local_midas.parent}"
            )
        od.MIDAS_REPO = str(local_midas)
        od.MIDAS_MODEL = str(local_midas / "dpt_hybrid_384.pt")
        od.MIDAS_SMALL_MODEL = str(local_midas / "midas_v21_small_256.pt")


# ============================================================
# LIVE PREVIEW  (drawn from the MAIN thread, fed by process())
# ============================================================

class CameraPreview:
    WINDOW = "Smart Glasses - Pi Camera (annotated)"

    def __init__(self):
        self.lock = threading.Lock()
        self.frame = None
        self.enabled = True

    def update(self, frame):
        with self.lock:
            self.frame = frame

    def show(self):
        """Call repeatedly from the main thread."""
        with self.lock:
            frame = self.frame
        if self.enabled and frame is not None:
            cv2.imshow(self.WINDOW, frame)
            key = cv2.waitKey(15) & 0xFF
            if key == ord("q"):
                self.stop()
        else:
            time.sleep(0.03)

    def stop(self):
        self.enabled = False
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass


camera_preview = CameraPreview()


# ============================================================
# SPEECH: text -> WAV (Piper) -> outbox for the Pi
# ============================================================

class SpeechOutbox:
    """Replaces od.speak(). Same behaviour as the original (never blocks,
    drops old messages, ignores immediate repeats) but the result is a
    WAV that the Pi downloads instead of sound played on this PC."""

    MAX_PENDING = 2

    def __init__(self):
        self._cond = threading.Condition()
        self._texts = []      # waiting for Piper
        self._wavs = []       # (text, wav_bytes) ready for the Pi
        self._last_text = None
        threading.Thread(target=self._worker, daemon=True).start()

    def speak(self, text):
        if not text:
            return
        print()
        print("VOICE:")
        print(text)
        with self._cond:
            if self._texts and self._texts[-1] == text:
                return
            self._texts.append(text)
            while len(self._texts) > self.MAX_PENDING:
                self._texts.pop(0)
            self._cond.notify_all()

    def _synthesize(self, text):
        out = BASE_DIR / "_tts_out.wav"
        subprocess.run(
            ["piper", "-m", str(od.PIPER_MODEL), "-f", str(out)],
            input=text, text=True, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out.read_bytes()

    def _worker(self):
        while True:
            with self._cond:
                while not self._texts:
                    self._cond.wait()
                text = self._texts.pop(0)
            try:
                wav = self._synthesize(text)
            except Exception as error:
                print("Piper voice error:", error)
                continue
            with self._cond:
                self._wavs.append((text, wav))
                while len(self._wavs) > self.MAX_PENDING:
                    self._wavs.pop(0)
                self._cond.notify_all()

    def next_wav(self, timeout=8.0):
        """Long-poll: wait up to `timeout` s for a WAV, else None."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while not self._wavs:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(remaining)
            return self._wavs.pop(0)


outbox = SpeechOutbox()
# RouteController and the loop call speak() as a module global, so this
# one assignment redirects every voice message to the Pi.
od.speak = outbox.speak


# ============================================================
# NAVIGATOR  (one frame in -> decision out; mirrors od.main())
# ============================================================

class Navigator:

    def __init__(self, flip):
        self.flip = flip
        self.ready = False
        self.started = False
        self.done = False
        self.lock = threading.Lock()

        self.route = od.RouteController()
        print("Current location:", self.route.start)
        print("Destination:", self.route.destination)
        print("Total route steps:", self.route.total_steps)
        print("Route:", " -> ".join(self.route.path))

        od.configure_cpu_usage()
        self.yolo = od.load_yolo_model()
        self.midas, self.transform = od.load_midas_model()

        print("\nWarming up models...")
        warm = np.zeros((od.FRAME_HEIGHT, od.FRAME_WIDTH, 3), np.uint8)
        od.detect_objects(self.yolo, warm)
        od.estimate_depth(self.midas, self.transform, warm)
        self.depth_worker = od.DepthWorker(
            self.midas, self.transform, od.DEPTH_MIN_INTERVAL
        )

        self.avoid = od.AvoidanceState()
        self.depth_map = None
        self.obstacle_mode = False
        self.steps_client = None
        self.required_steps = None
        self.steps_in_segment = 0

        self._last_print_key = None
        self.ignored_steps = 0
        self._perf_t = time.monotonic()
        self._perf_n = 0
        self._perf_ms = 0.0
        self.ready = True
        print("\nServer ready. Waiting for the Pi to send frames.\n")

    # -- called on the first frame, i.e. when the Pi has really connected
    def _begin(self):
        self.started = True
        self.route.speak_current_instruction()
        # baseline the step counter NOW so older steps are not counted
        self.steps_client = od.MobileStepClient()
        instruction = self.route.current_instruction()
        self.required_steps = self.steps_client.get_required_steps(
            instruction
        )
        self.steps_in_segment = 0
        print(f"Current instruction: {instruction}")
        print(f"Required steps: {self.required_steps}")

    def process(self, frame):
        with self.lock:
            t0 = time.perf_counter()
            if not self.started:
                self._begin()
            if self.done:
                return self._status("CONTINUE", [])

            if self.flip:
                frame = cv2.flip(frame, 1)

            detections = od.detect_objects(self.yolo, frame)

            if self.depth_map is None:
                self.depth_map = od.estimate_depth(
                    self.midas, self.transform, frame
                )
            else:
                self.depth_worker.submit(frame)
                fresh = self.depth_worker.latest()
                if fresh is not None:
                    self.depth_map = fresh

            for d in detections:
                cx, _cy = d["center"]
                d["position"] = od.get_position(cx, frame.shape[1])
                d["proximity"] = od.get_proximity(
                    self.depth_map, d["bbox"]
                )
                d["proximity_label"] = od.proximity_label(d["proximity"])

            free_space = od.get_free_space(self.depth_map)
            free_space = od.apply_detected_obstacles(free_space, detections)

            raw_action = od.choose_direction(
                free_space, self.avoid.current_action
            )
            decision = od.make_stable_decision(raw_action, self.avoid)
            action = decision["action"]
            instruction = decision["instruction"]

            if action in ("MOVE_LEFT", "MOVE_RIGHT", "STOP", "SLOW_DOWN"):
                self.obstacle_mode = True

            # "Continue straight." is never spoken (can contradict route)
            if instruction is not None and instruction != "Continue straight.":
                print("\nAVOIDANCE INSTRUCTION:\n" + instruction)
                od.speak(instruction)

            if (
                self.obstacle_mode
                and action == "CONTINUE"
                and instruction == "Continue straight."
            ):
                self.obstacle_mode = False
                self.route.resume_current_instruction(
                    steps_done=self.steps_in_segment
                )

            self._advance_by_steps()
            if not self.obstacle_mode:
                self.ignored_steps = 0

            self._print_state(detections, free_space, raw_action, action)
            self._publish_preview(frame, detections, free_space, action)

            self._perf_n += 1
            self._perf_ms += (time.perf_counter() - t0) * 1000.0
            if time.monotonic() - self._perf_t >= 5:
                span = time.monotonic() - self._perf_t
                print(
                    f"[PERF] {self._perf_n / span:.1f} FPS | "
                    f"server {self._perf_ms / max(1, self._perf_n):.0f} "
                    f"ms/frame | depth {self.depth_worker.last_ms:.0f} ms"
                )
                self._perf_t = time.monotonic()
                self._perf_n = 0
                self._perf_ms = 0.0

            return self._status(action, detections)

    def _advance_by_steps(self):
        new_steps = self.steps_client.get_new_steps()
        if new_steps <= 0:
            return
        if self.obstacle_mode and not od.COUNT_STEPS_DURING_AVOIDANCE:
            self.ignored_steps += new_steps
            print(f"[MOBILE] Ignoring {new_steps} step(s) during avoidance.")
            return

        self.steps_in_segment += new_steps
        print(
            f"[MOBILE] New steps: {new_steps} | Segment progress: "
            f"{self.steps_in_segment}/"
            f"{self.required_steps if self.required_steps is not None else '?'}"
        )
        while (
            self.required_steps is not None
            and self.steps_in_segment >= self.required_steps
        ):
            surplus = self.steps_in_segment - self.required_steps
            print(f"REQUIRED STEPS COMPLETED ({self.required_steps}).")
            self.route.complete_current_instruction()
            if self.route.route_completed:
                self.done = True
                return
            instruction = self.route.current_instruction()
            self.required_steps = self.steps_client.get_required_steps(
                instruction
            )
            self.steps_in_segment = surplus
            print(f"[MOBILE] Next instruction: {instruction}")
            print(f"[MOBILE] Required steps: {self.required_steps}")

    def _print_state(self, detections, free_space, raw_action, action):
        """Same console output as the original (printed only on change)."""
        key = (
            tuple((d["label"], d["position"], d["proximity_label"])
                  for d in detections),
            tuple(sorted(free_space["status"].items())),
            raw_action, action,
        )
        if key == self._last_print_key:
            return
        self._last_print_key = key

        if detections:
            print("\nDetected objects:")
            for d in detections:
                print(f"  {d['label']} (confidence: {d['confidence']:.2f}) "
                      f"Position: {d['position']} "
                      f"Proximity: {d['proximity_label']} ({d['proximity']:.2f})")
        st, sc = free_space["status"], free_space["scores"]
        print("\n========== FREE SPACE ==========")
        for side in ("LEFT", "CENTER", "RIGHT"):
            print(f"{side:<7}: {st[side]}  (depth score {sc[side]:.2f})")
        print(f"RAW ACTION: {raw_action}")
        print(f"STABLE ACTION: {action}")
        print("================================")

    def _publish_preview(self, frame, detections, free_space, action):
        """Annotate like the original window and hand it to the preview."""
        if not camera_preview.enabled:
            return
        try:
            img = od.draw_detections(frame, detections)
            img = od.draw_free_space(img, free_space)
            white = (255, 255, 255)
            font = cv2.FONT_HERSHEY_SIMPLEX
            h = img.shape[0]

            route_text = self.route.current_instruction()
            if route_text:
                cv2.putText(img, "ROUTE:", (20, 65), font, 0.55, white, 2)
                cv2.putText(img, route_text[:75], (20, 90), font, 0.48, white, 2)

            if self.required_steps is not None:
                paused = (
                    f"  PAUSED: obstacle ({self.ignored_steps} ignored)"
                    if self.obstacle_mode and not od.COUNT_STEPS_DURING_AVOIDANCE
                    else ""
                )
                cv2.putText(
                    img,
                    f"Steps: {self.steps_in_segment}/{self.required_steps}{paused}",
                    (20, h - 75), font, 0.55, white, 2,
                )

            cv2.putText(img, f"Action: {action}", (20, h - 45), font, 0.7, white, 2)
            if self.obstacle_mode:
                cv2.putText(img, "OBSTACLE AVOIDANCE ACTIVE", (20, h - 15),
                            font, 0.55, (0, 255, 255), 2)
            else:
                cv2.putText(img, "ROUTE NAVIGATION ACTIVE", (20, h - 15),
                            font, 0.55, white, 2)
            camera_preview.update(img)
        except Exception as error:
            print("Preview error:", repr(error))

    def manual_next(self):
        """Same as pressing N in the original window."""
        with self.lock:
            if not self.started or self.done:
                return {"ok": False, "reason": "not running"}
            if self.obstacle_mode:
                return {"ok": False, "reason": "obstacle avoidance active"}
            self.route.complete_current_instruction()
            if self.route.route_completed:
                self.done = True
            else:
                self.required_steps = self.steps_client.get_required_steps(
                    self.route.current_instruction()
                )
                self.steps_in_segment = 0
            return {"ok": True}

    def _status(self, action, detections):
        if self.route.route_completed:
            self.done = True
        return {
            "action": action,
            "obstacle_mode": self.obstacle_mode,
            "done": self.done,
            "segment_steps": self.steps_in_segment,
            "required_steps": self.required_steps,
            "detections": [
                {
                    "label": str(d["label"]),
                    "position": str(d["position"]),
                    "proximity": str(d["proximity_label"]),
                }
                for d in detections
            ],
        }


# ============================================================
# HTTP
# ============================================================

nav = None   # set once models are loaded


class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass  # silence per-request logging

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._json(200, {"ready": bool(nav and nav.ready)})

        if self.path == "/speech":
            item = outbox.next_wav()
            if item is None:
                self.send_response(204)
                self.end_headers()
                return
            text, wav = item
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav)))
            self.send_header("X-Text", text.encode("ascii", "ignore").decode())
            self.end_headers()
            self.wfile.write(wav)
            return

        self._json(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b""

        if self.path == "/frame":
            if not (nav and nav.ready):
                return self._json(503, {"error": "models still loading"})
            frame = cv2.imdecode(
                np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR
            )
            if frame is None:
                return self._json(400, {"error": "bad JPEG"})
            try:
                return self._json(200, nav.process(frame))
            except Exception as error:
                print("Frame error:", repr(error))
                return self._json(500, {"error": repr(error)})

        if self.path == "/next":
            return self._json(200, nav.manual_next() if nav else {"ok": False})

        if self.path == "/stop":
            self._json(200, {"ok": True})
            threading.Thread(
                target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True
            ).start()
            return

        self._json(404, {"error": "not found"})


def main():
    global nav
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument(
        "--no-flip", action="store_true",
        help="do not mirror frames (original code mirrors them)",
    )
    ap.add_argument(
        "--no-preview", action="store_true",
        help="do not open the preview window on the PC",
    )
    args = ap.parse_args()

    if args.no_preview:
        camera_preview.enabled = False

    fix_model_paths()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"HTTP server listening on {args.host}:{args.port}")
    print("Loading models (the Pi will be told 'loading' until done)...\n")

    nav = Navigator(flip=not args.no_flip)

    try:
        while not nav.done:
            camera_preview.show()      # OpenCV window: main thread only
        print("\nRoute completed. Letting the last message play...")
        time.sleep(8)
    except KeyboardInterrupt:
        pass
    finally:
        camera_preview.stop()
        server.shutdown()


if __name__ == "__main__":
    main()

import sys
import cv2
import torch
import numpy as np
import json
import subprocess
import re
import urllib.request
import ssl
import os
import time
import threading
import wave
import hashlib
from pathlib import Path

try:
    import winsound          # Windows only
except ImportError:
    winsound = None

# Step server uses a self-signed cert on localhost
_SSL_CTX = ssl._create_unverified_context()

from free_space import (
    get_free_space,
    apply_detected_obstacles,
    choose_direction
)

from obstacle_avoidance import (
    AvoidanceState,
    make_stable_decision
)


# ============================================================
# COMMAND LINE OPTIONS
#   python obstacle_detection.py                 -> with route
#   python obstacle_detection.py --no-route      -> detection only
#   python obstacle_detection.py --camera 1      -> choose camera number
#   python obstacle_detection.py --backend msmf  -> dshow | msmf | any
# ============================================================

def _arg_value(name, default=None):
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return default


USE_ROUTE = "--no-route" not in sys.argv


# ============================================================
# CAMERA SETTINGS  (change these for your webcam)
# ============================================================

CAMERA_INDEX = 1            # 0 = usually laptop camera, 1 = usually webcam

_BACKENDS = {
    "dshow": cv2.CAP_DSHOW,
    "msmf": cv2.CAP_MSMF,
    "any": cv2.CAP_ANY,
}

CAMERA_BACKEND_NAME = "dshow"   # "dshow", "msmf" or "any"

# Mirror the picture? Keep False for a camera that faces the scene,
# otherwise LEFT and RIGHT are swapped.
FLIP_IMAGE = False

_cam_arg = _arg_value("--camera")
if _cam_arg is not None:
    CAMERA_INDEX = int(_cam_arg)

_backend_arg = _arg_value("--backend")
if _backend_arg is not None:
    CAMERA_BACKEND_NAME = _backend_arg.lower()

CAMERA_BACKEND = _BACKENDS.get(CAMERA_BACKEND_NAME, cv2.CAP_DSHOW)


# ============================================================
# BASE DIRECTORY AND FILES
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

ACTIVE_ROUTE_FILE = BASE_DIR / "active_route.json"

PIPER_MODEL = BASE_DIR / "piper_voice" / "en_US-lessac-medium.onnx"


# ============================================================
# MODEL PATHS
# Uses <this folder>\models if it exists, otherwise the old path.
# ============================================================

MODEL_ROOTS = [
    BASE_DIR / "models",
    BASE_DIR.parent / "models",
    Path(r"C:\IndoorNav\backend\models"),
]


def _find_model_dir(folder_name):
    """Return the first models folder that really contains hubconf.py."""

    for root in MODEL_ROOTS:

        candidate = root / folder_name

        if (candidate / "hubconf.py").exists():
            return candidate

    return MODEL_ROOTS[0] / folder_name      # not found; error shows this


YOLO_DIR = _find_model_dir("ultralytics_yolov5_master")
MIDAS_DIR = _find_model_dir("intel-isl_MiDaS_master")

YOLO_REPO = str(YOLO_DIR)
YOLO_MODEL = str(YOLO_DIR / "yolov5s.pt")

MIDAS_REPO = str(MIDAS_DIR)
MIDAS_MODEL = str(MIDAS_DIR / "dpt_hybrid_384.pt")

# OPTIONAL fast depth model. Download midas_v21_small_256.pt into the
# MiDaS folder and set MIDAS_VARIANT = "MiDaS_small". Falls back to
# DPT_Hybrid if anything fails.
MIDAS_VARIANT = "DPT_Hybrid"

MIDAS_SMALL_MODEL = str(MIDAS_DIR / "midas_v21_small_256.pt")


# ============================================================
# PERFORMANCE SETTINGS
# ============================================================

FRAME_WIDTH = 640
FRAME_HEIGHT = 480

# Depth runs in a background thread at most this often (seconds).
DEPTH_MIN_INTERVAL = 1.0

# Shrink the depth-model input (1.0 = original size).
DEPTH_INPUT_SCALE = 0.7

# Count steps toward the route even while avoiding an obstacle.
COUNT_STEPS_DURING_AVOIDANCE = False

# Print detections / free space only when they change.
PRINT_ONLY_ON_CHANGE = True

# Print FPS / timing summary every N seconds (0 = off).
PERF_REPORT_SECONDS = 5

# 320 = faster, 416 = more accurate.
YOLO_IMAGE_SIZE = 320

# CPU cores left free for the UI, camera and OS.
CPU_CORES_LEFT_FREE = 1

# Run at below-normal priority on Windows so the UI stays responsive.
LOWER_PROCESS_PRIORITY = True


# ============================================================
# PIPER TEXT-TO-SPEECH
# ============================================================

# Voice rules (only ONE voice at a time, never two together):
#   - Obstacle warnings ("Move left", "Stop") are urgent. They cut off a
#     route instruction that is being spoken.
#   - Route instructions never cut off a warning. They wait until the
#     warning has finished, then play.
#   - A newer message of the same kind replaces an older waiting one,
#     so the voice does not fall behind the screen.
# Audio files are cached, so repeated sentences play instantly.

VOICE_CACHE_DIR = BASE_DIR / "voice_cache"

ALERT_REPEAT_SECONDS = 4.0     # same warning is not repeated sooner
VOICE_GAP_SECONDS = 0.25       # short pause between two messages

_speech_cond = threading.Condition()
_pending = {"alert": None, "route": None}
_playing_kind = None           # "alert" / "route" / None
_playing_text = None
_interrupt_gen = 0             # increases when playing sound must stop
_last_alert_time = {}
_speech_thread = None
_tts_lock = threading.Lock()   # only one Piper run at a time


def _audio_path(text):

    name = hashlib.md5(text.encode("utf-8")).hexdigest() + ".wav"

    return VOICE_CACHE_DIR / name


def _ensure_audio(text):
    """Return the wav file for this text, creating it with Piper once."""

    path = _audio_path(text)

    with _tts_lock:

        if path.exists() and path.stat().st_size > 0:
            return path

        VOICE_CACHE_DIR.mkdir(exist_ok=True)

        temp = path.with_name(path.stem + "_tmp.wav")

        subprocess.run(
            [
                "piper",
                "-m",
                str(PIPER_MODEL),
                "-f",
                str(temp)
            ],
            input=text,
            text=True,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        os.replace(temp, path)

    return path


def _wav_seconds(path):

    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return 3.0


def _play_wav(path, my_interrupt_gen):
    """Play a wav file and wait until it ends or is interrupted."""

    if winsound is None:

        subprocess.run(
            [
                "powershell",
                "-c",
                f'(New-Object Media.SoundPlayer "{path}").PlaySync()'
            ],
            check=False
        )

        return

    winsound.PlaySound(
        str(path),
        winsound.SND_FILENAME | winsound.SND_ASYNC
    )

    end_time = time.monotonic() + _wav_seconds(path) + 0.1

    with _speech_cond:

        while (
            time.monotonic() < end_time
            and my_interrupt_gen == _interrupt_gen
        ):

            _speech_cond.wait(
                min(0.05, max(0.0, end_time - time.monotonic()))
            )


def _speech_worker():

    global _playing_kind, _playing_text

    while True:

        with _speech_cond:

            while _pending["alert"] is None and _pending["route"] is None:
                _speech_cond.wait()

            # Warnings always go first.
            if _pending["alert"] is not None:
                kind = "alert"
            else:
                kind = "route"

            text = _pending[kind]
            _pending[kind] = None

            _playing_kind = kind
            _playing_text = text
            my_gen = _interrupt_gen

        try:

            path = _ensure_audio(text)

            with _speech_cond:
                cancelled = my_gen != _interrupt_gen

            if not cancelled:
                _play_wav(path, my_gen)

        except Exception as error:

            print("Piper voice error:", error)

        finally:

            with _speech_cond:
                _playing_kind = None
                _playing_text = None
                _speech_cond.notify_all()

        time.sleep(VOICE_GAP_SECONDS)


def speak(text, alert=False):
    """Speak a message. alert=True is for urgent obstacle warnings."""

    global _speech_thread, _interrupt_gen

    if not text:
        return

    kind = "alert" if alert else "route"

    now = time.monotonic()

    with _speech_cond:

        # Do not repeat the same warning too quickly.
        if alert and now - _last_alert_time.get(text, 0.0) < ALERT_REPEAT_SECONDS:
            return

        # Same sentence already waiting or playing: nothing to do.
        if text == _pending[kind]:
            return

        if text == _playing_text and kind == _playing_kind:
            return

        print()
        print("VOICE (warning):" if alert else "VOICE:")
        print(text)

        if _speech_thread is None:
            _speech_thread = threading.Thread(
                target=_speech_worker,
                daemon=True
            )
            _speech_thread.start()

        _pending[kind] = text

        if alert:

            _last_alert_time[text] = now

            # A warning cuts off a route instruction that is playing.
            if _playing_kind == "route":
                _interrupt_gen += 1

            # A newer warning replaces an older warning that is playing.
            elif _playing_kind == "alert":
                _interrupt_gen += 1

        else:

            # A newer route instruction replaces an older one that is
            # playing, but never cuts off a warning.
            if _playing_kind == "route":
                _interrupt_gen += 1

        _speech_cond.notify_all()


def prepare_voice(texts):
    """Create the audio for these sentences in the background."""

    def _run():

        for text in texts:

            try:
                _ensure_audio(text)
            except Exception as error:
                print("[VOICE] Could not prepare audio:", error)
                return

    threading.Thread(target=_run, daemon=True).start()


def wait_for_speech(timeout=15.0):
    """Block until all messages have finished (used at shutdown)."""

    deadline = time.monotonic() + timeout

    with _speech_cond:

        while (
            _pending["alert"] is not None
            or _pending["route"] is not None
            or _playing_kind is not None
        ):

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                break

            _speech_cond.wait(remaining)


# ============================================================
# SINGLE INSTANCE GUARD
# Stops an older detection process so two never speak together.
# ============================================================

PID_FILE = BASE_DIR / "detection.pid"
WINDOW_NAME = "Smart Glasses - Indoor Navigation"


def _pid_is_python(pid):

    try:

        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True
        ).stdout.lower()

        return str(pid) in out and "python" in out

    except Exception:

        return False


def stop_older_instance():

    try:
        old_pid = int(PID_FILE.read_text().strip())
    except Exception:
        old_pid = None

    if old_pid and old_pid != os.getpid() and _pid_is_python(old_pid):

        print(f"Stopping older detection process (PID {old_pid})...")

        subprocess.run(
            ["taskkill", "/PID", str(old_pid), "/F", "/T"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        time.sleep(1.0)

    try:
        PID_FILE.write_text(str(os.getpid()))
    except Exception:
        pass


def remove_pid_file():

    try:
        if PID_FILE.exists() and PID_FILE.read_text().strip() == str(os.getpid()):
            PID_FILE.unlink()
    except Exception:
        pass


# ============================================================
# MOBILE STEP CLIENT
# ============================================================

class MobileStepClient:

    SERVER_URL = "https://127.0.0.1:8765/state"
    POLL_INTERVAL = 0.15

    def __init__(self):

        self.last_total_steps = None
        self.last_poll_time = 0.0
        self.server_available = False
        self._latest_total = None

        print("[MOBILE] Mobile step client initialized.")
        print(f"[MOBILE] Step server: {self.SERVER_URL}")

        # Baseline so steps taken before navigation started are ignored.
        initial_steps = self.get_total_steps()

        if initial_steps is not None:
            self.last_total_steps = initial_steps
            self.server_available = True
            print(f"[MOBILE] Initial step counter: {initial_steps}")
        else:
            self.last_total_steps = 0
            print(
                "[MOBILE] Step server not available yet. "
                "Start mobile_step_server.py."
            )

        self._latest_total = initial_steps

        threading.Thread(
            target=self._poll_loop,
            daemon=True
        ).start()

    def _poll_loop(self):

        while True:

            self._latest_total = self.get_total_steps()

            time.sleep(self.POLL_INTERVAL)

    def get_total_steps(self):

        try:

            with urllib.request.urlopen(
                self.SERVER_URL,
                timeout=0.6,
                context=_SSL_CTX
            ) as response:

                data = json.loads(response.read().decode("utf-8"))

            return int(data.get("total_steps", 0))

        except Exception:

            return None

    def sync_to_server(self):

        total_steps = self.get_total_steps()

        if total_steps is not None:
            self.last_total_steps = total_steps
            self.server_available = True
            return True

        self.server_available = False
        return False

    def get_new_steps(self, force=False):

        now = time.monotonic()

        if not force and (now - self.last_poll_time) < self.POLL_INTERVAL:
            return 0

        self.last_poll_time = now

        if force:
            total_steps = self.get_total_steps()
        else:
            total_steps = self._latest_total

        if total_steps is None:
            self.server_available = False
            return 0

        self.server_available = True

        if self.last_total_steps is None:
            self.last_total_steps = total_steps
            return 0

        new_steps = total_steps - self.last_total_steps

        self.last_total_steps = total_steps

        # Mobile counter was reset.
        if new_steps < 0:
            new_steps = 0

        return new_steps

    def get_required_steps(self, instruction):

        if not instruction:
            return None

        match = re.search(
            r"for\s+(\d+)\s+steps",
            instruction,
            re.IGNORECASE
        )

        if match:
            return int(match.group(1))

        return None


# ============================================================
# ROUTE CONTROLLER
# ============================================================

class RouteController:

    def __init__(self):

        self.start = None
        self.destination = None
        self.path = []
        self.total_steps = 0
        self.instructions = []
        self.current_instruction_index = 0
        self.route_completed = False
        self.last_route_instruction = None

        self.load_route()

    def load_route(self):

        if not ACTIVE_ROUTE_FILE.exists():

            raise FileNotFoundError(
                "active_route.json was not found.\n"
                "Please create a route from the Streamlit "
                "Indoor Navigation page first."
            )

        with open(ACTIVE_ROUTE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.start = data.get("start")
        self.destination = data.get("destination")
        self.path = data.get("path", [])
        self.total_steps = data.get("total_steps", 0)
        self.instructions = data.get("instructions", [])
        self.current_instruction_index = data.get(
            "current_instruction_index",
            0
        )

        if not self.instructions:

            raise ValueError(
                "No route instructions found in active_route.json."
            )

        if self.current_instruction_index >= len(self.instructions):

            self.current_instruction_index = len(self.instructions) - 1

    def save_state(self):

        data = {
            "start": self.start,
            "destination": self.destination,
            "path": self.path,
            "total_steps": self.total_steps,
            "instructions": self.instructions,
            "current_instruction_index": self.current_instruction_index
        }

        try:

            with open(ACTIVE_ROUTE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)

        except Exception as error:

            print("Could not save route state:", error)

    def current_instruction(self):

        if self.route_completed:
            return None

        if self.current_instruction_index >= len(self.instructions):
            return None

        return self.instructions[self.current_instruction_index]

    def speak_current_instruction(self):

        instruction = self.current_instruction()

        if instruction is None:
            return

        print()
        print("================================")
        print("ROUTE INSTRUCTION:")
        print(instruction)
        print("================================")

        speak(instruction)

        self.last_route_instruction = instruction

    def complete_current_instruction(self):

        if self.route_completed:
            return

        completed = self.current_instruction()

        print()
        print("Completed route instruction:")
        print(completed)

        self.current_instruction_index += 1

        self.save_state()

        # Destination reached
        if self.current_instruction_index >= len(self.instructions):

            self.route_completed = True

            print()
            print("================================")
            print("DESTINATION REACHED")
            print(self.destination)
            print("================================")

            speak(f"You have reached {self.destination}.")

            self.save_state()

            return

        # Speak next instruction
        next_instruction = self.current_instruction()

        print()
        print("NEXT ROUTE INSTRUCTION:")
        print(next_instruction)

        speak(next_instruction)

        self.last_route_instruction = next_instruction

        self.save_state()

    def resume_current_instruction(self, steps_done=0):

        if self.route_completed:
            return

        instruction = self.current_instruction()

        if instruction is None:
            return

        # Say only the REMAINING steps, not the original count.
        match = re.search(
            r"for\s+(\d+)\s+steps?",
            instruction,
            re.IGNORECASE
        )

        if match and steps_done > 0:

            remaining = max(1, int(match.group(1)) - steps_done)

            unit = "step" if remaining == 1 else "steps"

            instruction = (
                instruction[:match.start()]
                + f"for {remaining} more {unit}"
                + instruction[match.end():]
            )

        print()
        print("================================")
        print("OBSTACLE CLEARED")
        print("RESUMING ROUTE:")
        print(instruction)
        print("================================")

        speak(instruction)

        self.last_route_instruction = instruction


# ============================================================
# BACKGROUND WORKERS (camera + depth)
# ============================================================

class LatestFrameCamera:
    """Reads the camera in a thread and always serves the newest frame."""

    def __init__(self, capture):

        self._cap = capture
        self._cond = threading.Condition()
        self._frame = None
        self._seq = 0
        self._last_seq = 0
        self._ok = True
        self._running = True

        threading.Thread(
            target=self._run,
            daemon=True
        ).start()

    def _run(self):

        while self._running:

            ret, frame = self._cap.read()

            with self._cond:

                if not ret:
                    self._ok = False
                else:
                    self._frame = frame
                    self._seq += 1

                self._cond.notify_all()

            if not ret:
                time.sleep(0.01)

    def isOpened(self):
        return self._cap.isOpened()

    def read(self):

        with self._cond:

            self._cond.wait_for(
                lambda: self._seq != self._last_seq or not self._ok,
                timeout=2.0
            )

            if self._seq == self._last_seq:
                return False, None

            self._last_seq = self._seq

            return True, self._frame

    def release(self):

        self._running = False

        time.sleep(0.05)

        self._cap.release()


class DepthWorker:
    """Runs MiDaS in a thread so the camera loop never waits for it."""

    def __init__(self, midas, transform, min_interval):

        self._midas = midas
        self._transform = transform
        self._min_interval = min_interval
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._frame = None
        self._depth = None
        self.last_ms = 0.0

        threading.Thread(
            target=self._run,
            daemon=True
        ).start()

    def submit(self, frame):

        with self._lock:
            self._frame = frame

        self._event.set()

    def latest(self):

        with self._lock:
            depth = self._depth
            self._depth = None

        return depth

    def _run(self):

        while True:

            self._event.wait()
            self._event.clear()

            with self._lock:
                frame = self._frame

            started = time.perf_counter()

            try:
                depth = estimate_depth(
                    self._midas,
                    self._transform,
                    frame
                )
            except Exception as error:
                print("[PERF] Depth error:", error)
                time.sleep(1.0)
                continue

            elapsed = time.perf_counter() - started

            self.last_ms = elapsed * 1000.0

            with self._lock:
                self._depth = depth

            time.sleep(max(0.0, self._min_interval - elapsed))


# ============================================================
# LOAD YOLO
# ============================================================

def _skip_yolo_requirement_check():
    """Skip YOLOv5's slow pip requirement scan on every start."""

    try:

        started = time.perf_counter()

        sys.path.insert(0, YOLO_REPO)

        try:
            import utils.general as yolo_general
        finally:
            if YOLO_REPO in sys.path:
                sys.path.remove(YOLO_REPO)

        yolo_general.check_requirements = lambda *a, **k: None

        print(
            f"[LOAD] YOLO helpers imported in "
            f"{time.perf_counter() - started:.1f} s "
            "(requirement check skipped)"
        )

    except Exception as error:

        print("[LOAD] Could not skip YOLO requirement check:", error)


def load_yolo_model():

    print("Loading YOLOv5...")

    started = time.perf_counter()

    _skip_yolo_requirement_check()

    model = torch.hub.load(
        YOLO_REPO,
        "custom",
        path=YOLO_MODEL,
        source="local"
    )

    model.conf = 0.50
    model.iou = 0.45
    model.max_det = 20

    print(
        f"YOLOv5 loaded successfully. "
        f"[LOAD] {time.perf_counter() - started:.1f} s"
    )

    return model


# ============================================================
# LOAD MiDaS
# ============================================================

def configure_cpu_usage():
    """Stop the models from taking every core, so the UI stays usable."""

    cores = os.cpu_count() or 4

    threads = max(2, cores - CPU_CORES_LEFT_FREE)

    torch.set_num_threads(threads)

    print(f"[PERF] CPU cores: {cores} | torch threads: {threads}")

    if LOWER_PROCESS_PRIORITY and os.name == "nt":

        try:

            import ctypes

            BELOW_NORMAL_PRIORITY_CLASS = 0x00004000

            ctypes.windll.kernel32.SetPriorityClass(
                ctypes.windll.kernel32.GetCurrentProcess(),
                BELOW_NORMAL_PRIORITY_CLASS
            )

            print("[PERF] Process priority: below normal")

        except Exception as error:

            print("[PERF] Could not lower priority:", error)


def _load_midas_variant(variant, weights_path):

    midas = torch.hub.load(
        MIDAS_REPO,
        variant,
        source="local",
        pretrained=False
    )

    try:
        state_dict = torch.load(
            weights_path,
            map_location="cpu",
            mmap=True
        )
    except Exception:
        state_dict = torch.load(
            weights_path,
            map_location="cpu"
        )

    midas.load_state_dict(state_dict)

    midas.eval()

    transforms = torch.hub.load(
        MIDAS_REPO,
        "transforms",
        source="local"
    )

    if variant == "MiDaS_small":
        transform = transforms.small_transform
    else:
        transform = transforms.dpt_transform

    return midas, transform


def load_midas_model():

    global DEPTH_INPUT_SCALE

    print("Loading MiDaS...")

    started = time.perf_counter()

    result = None

    if MIDAS_VARIANT == "MiDaS_small" and os.path.exists(MIDAS_SMALL_MODEL):

        try:

            result = _load_midas_variant(
                "MiDaS_small",
                MIDAS_SMALL_MODEL
            )

            DEPTH_INPUT_SCALE = 1.0

            print("[LOAD] Using MiDaS_small.")

        except Exception as error:

            print(
                "[LOAD] MiDaS_small failed, "
                "falling back to DPT_Hybrid:",
                error
            )

    if result is None:

        result = _load_midas_variant("DPT_Hybrid", MIDAS_MODEL)

    print(
        f"MiDaS loaded successfully. "
        f"[LOAD] {time.perf_counter() - started:.1f} s"
    )

    return result


# ============================================================
# YOLO OBJECT DETECTION
# ============================================================

def detect_objects(model, frame):

    results = model(frame, size=YOLO_IMAGE_SIZE)

    detections = []

    for *box, confidence, class_id in results.xyxy[0].tolist():

        x1, y1, x2, y2 = map(int, box)

        confidence = float(confidence)

        class_id = int(class_id)

        label = model.names[class_id]

        center_x = int((x1 + x2) / 2)
        center_y = int((y1 + y2) / 2)

        detections.append({
            "label": label,
            "confidence": confidence,
            "bbox": (x1, y1, x2, y2),
            "center": (center_x, center_y)
        })

    return detections


# ============================================================
# LEFT / CENTER / RIGHT
# ============================================================

def get_position(center_x, frame_width):

    left_boundary = frame_width * 0.33
    right_boundary = frame_width * 0.66

    if center_x < left_boundary:
        return "LEFT"

    elif center_x > right_boundary:
        return "RIGHT"

    else:
        return "CENTER"


# ============================================================
# MiDaS DEPTH ESTIMATION
# ============================================================

def estimate_depth(midas, transform, frame):

    global DEPTH_INPUT_SCALE

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    input_batch = transform(rgb)

    scaled_batch = input_batch

    if DEPTH_INPUT_SCALE < 1.0:

        height, width = input_batch.shape[-2:]

        new_h = max(
            64,
            int(round(height * DEPTH_INPUT_SCALE / 32)) * 32
        )

        new_w = max(
            64,
            int(round(width * DEPTH_INPUT_SCALE / 32)) * 32
        )

        scaled_batch = torch.nn.functional.interpolate(
            input_batch,
            size=(new_h, new_w),
            mode="bilinear",
            align_corners=False
        )

    with torch.inference_mode():

        try:

            prediction = midas(scaled_batch)

        except Exception as error:

            print(
                "[PERF] Reduced depth input failed, "
                "using full size:",
                error
            )

            DEPTH_INPUT_SCALE = 1.0

            prediction = midas(input_batch)

        prediction = (
            torch.nn.functional.interpolate(
                prediction.unsqueeze(1),
                size=frame.shape[:2],
                mode="bicubic",
                align_corners=False
            )
            .squeeze()
        )

    depth = prediction.cpu().numpy()

    depth_min = depth.min()
    depth_max = depth.max()

    if depth_max - depth_min > 1e-6:

        depth = (depth - depth_min) / (depth_max - depth_min)

    else:

        depth = np.zeros_like(depth)

    return depth


# ============================================================
# PROXIMITY FROM DEPTH
# ============================================================

def get_proximity(depth_map, bbox):

    x1, y1, x2, y2 = bbox

    height, width = depth_map.shape

    x1 = max(0, min(x1, width - 1))
    x2 = max(0, min(x2, width - 1))
    y1 = max(0, min(y1, height - 1))
    y2 = max(0, min(y2, height - 1))

    if x2 <= x1 or y2 <= y1:
        return 0.0

    # Use central 50% of the bounding box
    cx1 = x1 + int((x2 - x1) * 0.25)
    cx2 = x2 - int((x2 - x1) * 0.25)
    cy1 = y1 + int((y2 - y1) * 0.25)
    cy2 = y2 - int((y2 - y1) * 0.25)

    region = depth_map[cy1:cy2, cx1:cx2]

    if region.size == 0:
        return 0.0

    return float(np.mean(region))


def proximity_label(value):

    if value >= 0.75:
        return "NEAR"

    elif value >= 0.45:
        return "MEDIUM"

    else:
        return "FAR"


# ============================================================
# DRAWING
# ============================================================

def draw_detections(frame, detections):

    for detection in detections:

        x1, y1, x2, y2 = detection["bbox"]

        label = detection["label"]
        confidence = detection["confidence"]
        position = detection.get("position", "CENTER")
        proximity = detection.get("proximity_label", "FAR")

        text = f"{label} {confidence:.2f} {position} {proximity}"

        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)

        cv2.putText(
            frame,
            text,
            (x1, max(y1 - 10, 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 0),
            2
        )

    return frame


def draw_free_space(frame, free_space):

    status = free_space["status"]

    height, width = frame.shape[:2]

    left_boundary = int(width * 0.33)
    right_boundary = int(width * 0.66)

    cv2.line(frame, (left_boundary, 0), (left_boundary, height), (255, 255, 255), 1)
    cv2.line(frame, (right_boundary, 0), (right_boundary, height), (255, 255, 255), 1)

    cv2.putText(
        frame, f"LEFT: {status['LEFT']}", (20, 30),
        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
    )

    cv2.putText(
        frame, f"CENTER: {status['CENTER']}", (220, 30),
        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
    )

    cv2.putText(
        frame, f"RIGHT: {status['RIGHT']}", (450, 30),
        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
    )

    return frame


# ============================================================
# CAMERA OPEN
# ============================================================

def open_camera():

    print("CAMERA INDEX:", CAMERA_INDEX)
    print("CAMERA BACKEND:", CAMERA_BACKEND_NAME)

    cap = cv2.VideoCapture(CAMERA_INDEX, CAMERA_BACKEND)

    if not cap.isOpened():
        return None

    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass

    # Let the camera warm up and check that it gives a real picture.
    frame = None

    for _ in range(15):
        ok, frame = cap.read()

    if frame is None:
        print("ERROR: Camera opened but gave no frames.")
        cap.release()
        return None

    print(
        f"Camera picture size: {frame.shape[1]}x{frame.shape[0]} | "
        f"brightness: {frame.mean():.1f}"
    )

    if frame.mean() < 3:
        print(
            "WARNING: The picture is almost black. This may be the wrong "
            "camera. Try --camera 0 / 2 or --backend msmf."
        )

    return cap


# ============================================================
# MAIN
# ============================================================

def main():

    print()
    print("========================================")
    print("   SMART GLASSES INDOOR NAVIGATION")
    print("========================================")
    print()
    print("RUNNING FILE:", __file__)
    print("YOLO folder :", YOLO_REPO)
    print("MiDaS folder:", MIDAS_REPO)

    _missing = []

    if not os.path.exists(os.path.join(YOLO_REPO, "hubconf.py")):
        _missing.append(YOLO_REPO)

    if not os.path.exists(os.path.join(MIDAS_REPO, "hubconf.py")):
        _missing.append(MIDAS_REPO)

    if not os.path.exists(MIDAS_MODEL):
        _missing.append(MIDAS_MODEL)

    if not os.path.exists(YOLO_MODEL):
        _missing.append(YOLO_MODEL)

    if _missing:

        print()
        print("ERROR: These model files/folders were not found:")

        for item in _missing:
            print("  ", item)

        print()
        print("Copy the 'models' folder (with ultralytics_yolov5_master")
        print("and intel-isl_MiDaS_master inside) next to this script.")

        return

    stop_older_instance()

    # ========================================================
    # LOAD ROUTE (skipped in --no-route mode)
    # ========================================================

    route = None

    if USE_ROUTE:

        try:

            route = RouteController()

        except Exception as error:

            print("ERROR loading active route:")
            print(error)
            return

        print("Current location:", route.start)
        print("Destination:", route.destination)
        print("Total route steps:", route.total_steps)
        print()
        print("Route:")
        print(" -> ".join(route.path))

        # Make the audio for every instruction now, so it plays instantly.
        prepare_voice(
            list(route.instructions)
            + [f"You have reached {route.destination}."]
        )

    else:

        print("Detection-only mode (no route).")

    # ========================================================
    # LOAD MODELS
    # ========================================================

    _boot_started = time.perf_counter()

    configure_cpu_usage()

    yolo_model = load_yolo_model()

    midas_model, midas_transform = load_midas_model()

    # ========================================================
    # CAMERA
    # ========================================================

    raw_cap = open_camera()

    if raw_cap is None:

        print("ERROR: Could not open camera.")
        print("Try: python obstacle_detection.py --camera 0")
        print("     python obstacle_detection.py --camera 2")
        print("     python obstacle_detection.py --backend msmf")
        return

    cap = LatestFrameCamera(raw_cap)

    print()
    print("Camera started.")

    if route:
        print("Mobile steps automatically advance numeric route segments.")
        print("Press N for manual segment completion when needed.")

    print("Press Q to stop.")
    print()

    # ========================================================
    # INITIAL ROUTE INSTRUCTION / STEP CLIENT
    # ========================================================

    avoidance_state = AvoidanceState()

    mobile_step_client = None
    current_instruction = None
    required_steps = None
    steps_for_current_instruction = 0

    if route:

        route.speak_current_instruction()

        mobile_step_client = MobileStepClient()

        current_instruction = route.current_instruction()

        required_steps = mobile_step_client.get_required_steps(
            current_instruction
        )

        print()
        print("========================================")
        print("MOBILE STEP NAVIGATION ENABLED")
        print("========================================")
        print(f"Current instruction: {current_instruction}")
        print(f"Required steps: {required_steps}")
        print("========================================")

    # ========================================================
    # WARM UP MODELS
    # ========================================================

    depth_map = None

    print()
    print("Warming up models...")

    _warm_started = time.perf_counter()

    _warm = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)

    detect_objects(yolo_model, _warm)

    estimate_depth(midas_model, midas_transform, _warm)

    depth_worker = DepthWorker(
        midas_model,
        midas_transform,
        DEPTH_MIN_INTERVAL
    )

    perf_start = time.monotonic()
    perf_frames = 0
    perf_yolo_ms = 0.0
    last_print_key = None
    ignored_steps = 0

    print(
        f"Models ready. [LOAD] warm-up "
        f"{time.perf_counter() - _warm_started:.1f} s | "
        f"TOTAL start-up "
        f"{time.perf_counter() - _boot_started:.1f} s"
    )

    # ========================================================
    # OBSTACLE STATE
    # ========================================================

    obstacle_mode = False
    shown_frames = 0

    # ========================================================
    # MAIN LOOP
    # ========================================================

    while True:

        ret, frame = cap.read()

        if not ret:

            print("ERROR: Could not read camera frame.")

            break

        if FLIP_IMAGE:
            frame = cv2.flip(frame, 1)

        # ====================================================
        # YOLO
        # ====================================================

        _t0 = time.perf_counter()

        detections = detect_objects(yolo_model, frame)

        perf_yolo_ms += (time.perf_counter() - _t0) * 1000.0
        perf_frames += 1

        if (
            PERF_REPORT_SECONDS
            and time.monotonic() - perf_start >= PERF_REPORT_SECONDS
        ):

            _span = time.monotonic() - perf_start

            print(
                f"[PERF] {perf_frames / _span:.1f} FPS | "
                f"YOLO {perf_yolo_ms / max(1, perf_frames):.0f} ms | "
                f"depth {depth_worker.last_ms:.0f} ms (background)"
            )

            perf_start = time.monotonic()
            perf_frames = 0
            perf_yolo_ms = 0.0

        # ====================================================
        # MiDaS
        # ====================================================

        if depth_map is None:

            depth_map = estimate_depth(
                midas_model,
                midas_transform,
                frame
            )

        else:

            depth_worker.submit(frame)

            fresh_depth = depth_worker.latest()

            if fresh_depth is not None:
                depth_map = fresh_depth

        # ====================================================
        # OBJECT POSITION + PROXIMITY
        # ====================================================

        for detection in detections:

            center_x, center_y = detection["center"]

            position = get_position(center_x, frame.shape[1])

            proximity = get_proximity(depth_map, detection["bbox"])

            detection["position"] = position
            detection["proximity"] = proximity
            detection["proximity_label"] = proximity_label(proximity)

        # ====================================================
        # FREE SPACE
        # ====================================================

        free_space = get_free_space(depth_map)

        free_space = apply_detected_obstacles(free_space, detections)

        # ====================================================
        # DECISION + STABILITY
        # ====================================================

        raw_action = choose_direction(
            free_space,
            avoidance_state.current_action
        )

        decision = make_stable_decision(raw_action, avoidance_state)

        stable_action = decision["action"]

        instruction = decision["instruction"]

        # ====================================================
        # OBSTACLE MODE
        # ====================================================

        if stable_action in ("MOVE_LEFT", "MOVE_RIGHT", "STOP", "SLOW_DOWN"):

            obstacle_mode = True

        # "Continue straight." can contradict the route, so it is never
        # spoken; the resume message replaces it.
        if instruction is not None and instruction != "Continue straight.":

            print()
            print("AVOIDANCE INSTRUCTION:")
            print(instruction)

            speak(instruction, alert=True)

        # ====================================================
        # OBSTACLE CLEARED
        # ====================================================

        if (
            obstacle_mode
            and stable_action == "CONTINUE"
            and instruction == "Continue straight."
        ):

            obstacle_mode = False

            if route:

                route.resume_current_instruction(
                    steps_done=steps_for_current_instruction
                )

        # ====================================================
        # MOBILE STEP PROGRESSION (route mode only)
        # ====================================================

        new_mobile_steps = (
            mobile_step_client.get_new_steps() if route else 0
        )

        if new_mobile_steps > 0:

            if obstacle_mode and not COUNT_STEPS_DURING_AVOIDANCE:

                ignored_steps += new_mobile_steps

                print(
                    f"[MOBILE] Ignoring {new_mobile_steps} step(s) "
                    "during obstacle avoidance."
                )

            else:

                steps_for_current_instruction += new_mobile_steps

                print(
                    f"[MOBILE] New steps: {new_mobile_steps} | "
                    f"Segment progress: "
                    f"{steps_for_current_instruction}/"
                    f"{required_steps if required_steps is not None else '?'}"
                )

                while (
                    required_steps is not None
                    and steps_for_current_instruction >= required_steps
                ):

                    surplus_steps = (
                        steps_for_current_instruction - required_steps
                    )

                    print()
                    print("========================================")
                    print("REQUIRED STEPS COMPLETED")
                    print(f"Completed {required_steps} step(s).")
                    print("Advancing to next route instruction.")
                    print("========================================")

                    route.complete_current_instruction()

                    if route.route_completed:
                        break

                    current_instruction = route.current_instruction()

                    required_steps = mobile_step_client.get_required_steps(
                        current_instruction
                    )

                    steps_for_current_instruction = surplus_steps

                    if surplus_steps > 0:
                        print(
                            f"[MOBILE] Carried over {surplus_steps} "
                            "extra step(s) to the next segment."
                        )

                    print(f"[MOBILE] Next instruction: {current_instruction}")
                    print(f"[MOBILE] Required steps: {required_steps}")

        if not obstacle_mode:
            ignored_steps = 0

        if route and route.route_completed:
            break

        # ====================================================
        # CONSOLE OUTPUT (only when something changes)
        # ====================================================

        _print_key = (
            tuple(
                (d["label"], d["position"], d["proximity_label"])
                for d in detections
            ),
            tuple(sorted(free_space["status"].items())),
            raw_action,
            stable_action
        )

        _should_print = (
            not PRINT_ONLY_ON_CHANGE or _print_key != last_print_key
        )

        last_print_key = _print_key

        if _should_print:

            if detections:

                print()
                print("Detected objects:")

                for detection in detections:

                    print(
                        f"  {detection['label']} "
                        f"(confidence: {detection['confidence']:.2f}) "
                        f"Position: {detection['position']} "
                        f"Proximity: {detection['proximity_label']} "
                        f"({detection['proximity']:.2f})"
                    )

            print()
            print("========== FREE SPACE ==========")
            print(f"LEFT   : {free_space['status']['LEFT']}")
            print(f"CENTER : {free_space['status']['CENTER']}")
            print(f"RIGHT  : {free_space['status']['RIGHT']}")
            print(f"RAW ACTION: {raw_action}")
            print(f"STABLE ACTION: {stable_action}")
            print("================================")

        # ====================================================
        # DISPLAY
        # ====================================================

        frame = draw_detections(frame, detections)

        frame = draw_free_space(frame, free_space)

        current_route_instruction = (
            route.current_instruction() if route else None
        )

        if current_route_instruction:

            cv2.putText(
                frame, "ROUTE:", (20, 65),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2
            )

            cv2.putText(
                frame, current_route_instruction[:75], (20, 90),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 2
            )

        if route and required_steps is not None:

            paused_text = (
                f"  PAUSED: obstacle ({ignored_steps} ignored)"
                if obstacle_mode and not COUNT_STEPS_DURING_AVOIDANCE
                else ""
            )

            cv2.putText(
                frame,
                f"Steps: {steps_for_current_instruction}/{required_steps}"
                + paused_text,
                (20, frame.shape[0] - 75),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2
            )

        cv2.putText(
            frame,
            f"Action: {stable_action}",
            (20, frame.shape[0] - 45),
            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2
        )

        if obstacle_mode:

            status_text = "OBSTACLE AVOIDANCE ACTIVE"
            status_color = (0, 255, 255)

        elif route:

            status_text = "ROUTE NAVIGATION ACTIVE"
            status_color = (255, 255, 255)

        else:

            status_text = "DETECTION ONLY"
            status_color = (255, 255, 255)

        cv2.putText(
            frame,
            status_text,
            (20, frame.shape[0] - 15),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, status_color, 2
        )

        cv2.imshow(WINDOW_NAME, frame)

        # ====================================================
        # KEYBOARD
        # ====================================================

        key = cv2.waitKey(1) & 0xFF

        # Closing the window with the X button must stop the program too.
        shown_frames += 1

        if shown_frames > 5:

            try:
                window_visible = cv2.getWindowProperty(
                    WINDOW_NAME,
                    cv2.WND_PROP_VISIBLE
                )
            except cv2.error:
                window_visible = 0

            if window_visible < 1:

                print()
                print("Window closed. Stopping.")

                break

        # N = next route segment (route mode only)
        if key == ord("n") and route:

            if not obstacle_mode:

                route.complete_current_instruction()

                if route.route_completed:
                    break

            else:

                print()
                print(
                    "Cannot advance route while "
                    "obstacle avoidance is active."
                )

        # Q = quit
        if key == ord("q"):

            print()
            print("Navigation stopped by user.")

            break

    # ========================================================
    # CLEANUP
    # ========================================================

    cap.release()

    cv2.destroyAllWindows()

    wait_for_speech()

    remove_pid_file()

    print()
    print("Stopping...")
    print("Indoor navigation stopped.")


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    main()
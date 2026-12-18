#!/usr/bin/env python3
"""
pi_client.py  --  RUN THIS ON THE RASPBERRY PI

Does only two jobs:
  1. grab camera frames and POST them to the PC (pc_server.py)
  2. download the spoken instructions (WAV) from the PC and play them

No torch / YOLO / MiDaS / Piper needed on the Pi.

Pi setup (once):
    sudo apt install -y python3-opencv alsa-utils espeak-ng
    # (python3-opencv from apt avoids pip/numpy version fights)

Run:
    python3 pi_client.py --server http://<PC-IP>:8000
    python3 pi_client.py --server http://192.168.1.50:8000 --picamera2   # CSI camera
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import cv2


# ------------------------------------------------------------
# Camera
# ------------------------------------------------------------

class UsbCamera:
    def __init__(self, index, width, height):
        self.index, self.width, self.height = index, width, height
        self.cap = None
        self._open()
        if not self.cap.isOpened():
            sys.exit("ERROR: could not open camera (is another program using it? "
                     "try: sudo fuser -v /dev/video0)")

    def _open(self):
        if self.cap is not None:
            self.cap.release()
        # V4L2 directly (avoids the GStreamer path) ...
        cap = cv2.VideoCapture(self.index, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(self.index)
        # ... and MJPG: far less USB bandwidth than raw YUYV, which is a
        # common cause of a webcam delivering a frame or two and then stalling
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        self.cap = cap

    def reopen(self):
        self._open()

    def read(self):
        return self.cap.read()

    def release(self):
        self.cap.release()


class PiCamera2:
    """For the Raspberry Pi Camera Module (CSI ribbon). UNTESTED here."""

    def __init__(self, width, height):
        from picamera2 import Picamera2
        self.cam = Picamera2()
        self.cam.configure(
            self.cam.create_video_configuration(
                main={"size": (width, height), "format": "BGR888"}
            )
        )
        self.cam.start()

    def read(self):
        return True, self.cam.capture_array()

    def reopen(self):
        pass

    def release(self):
        self.cam.stop()


class LatestFrame:
    """Reads the camera continuously so we always send the NEWEST frame,
    never an old buffered one (old frames = extra latency)."""

    def __init__(self, camera):
        self.camera = camera
        self.lock = threading.Lock()
        self.frame = None
        self.seq = 0
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        last_ok = time.monotonic()
        while self.running:
            ok, frame = self.camera.read()
            if ok and frame is not None:
                with self.lock:
                    self.frame = frame
                    self.seq += 1
                last_ok = time.monotonic()
            else:
                time.sleep(0.01)
                if time.monotonic() - last_ok > 3:
                    print("[CAMERA] no frames for 3 s - reopening the camera...")
                    try:
                        self.camera.reopen()
                    except Exception as error:
                        print("[CAMERA] reopen failed:", error)
                    last_ok = time.monotonic()

    def get_new(self, last_seq, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                if self.frame is not None and self.seq != last_seq:
                    return self.frame, self.seq
            time.sleep(0.005)
        return None, last_seq


# ------------------------------------------------------------
# Audio
# ------------------------------------------------------------

def say_local(text):
    """Offline fallback voice on the Pi (used only if the PC is unreachable)."""
    try:
        subprocess.Popen(
            ["espeak-ng", text],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def audio_loop(server, player, stop_event):
    """Long-polls /speech and plays each WAV in order."""
    while not stop_event.is_set():
        try:
            with urllib.request.urlopen(f"{server}/speech", timeout=12) as r:
                if r.status != 200:
                    continue
                wav = r.read()
                text = r.headers.get("X-Text", "")
        except Exception:
            time.sleep(1.0)
            continue

        print(f"[VOICE] {text}")
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            with open(path, "wb") as f:
                f.write(wav)
            result = subprocess.run(player + [path], check=False,
                                    capture_output=True, text=True)
            if result.returncode != 0:
                # Show WHY nothing is audible instead of failing silently
                print(f"[AUDIO ERROR] '{' '.join(player)}' failed "
                      f"(code {result.returncode}): "
                      f"{(result.stderr or result.stdout).strip()[:300]}")
                print("   -> run `aplay -l` on the Pi, then use e.g. "
                      '--player "aplay -q -D plughw:1,0"')
        finally:
            try:
                os.remove(path)
            except OSError:
                pass


# ------------------------------------------------------------
# Main
# ------------------------------------------------------------

def http_json(url, data=None, timeout=5.0, content_type=None):
    req = urllib.request.Request(url, data=data)
    if content_type:
        req.add_header("Content-Type", content_type)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def wait_for_server(server):
    printed = False
    while True:
        try:
            if http_json(f"{server}/health", timeout=3).get("ready"):
                print("PC server is ready.")
                return
            if not printed:
                print("PC server is up but still loading models...")
                printed = True
        except Exception:
            print(f"Waiting for PC server at {server} ...")
        time.sleep(2)


def camera_test(args):
    """Camera only - no PC server needed. Prints real FPS, saves a snapshot."""
    cam = (PiCamera2(args.width, args.height) if args.picamera2
           else UsbCamera(args.camera, args.width, args.height))
    print("Reading the camera for 5 seconds...")
    t0, n, last, gaps, prev = time.monotonic(), 0, None, 0.0, time.monotonic()
    while time.monotonic() - t0 < 5:
        ok, frame = cam.read()
        now = time.monotonic()
        gaps = max(gaps, now - prev)
        prev = now
        if ok and frame is not None:
            n += 1
            last = frame
    cam.release()
    print(f"{n} frames in 5 s = {n / 5:.1f} fps | longest wait between reads: {gaps:.2f} s")
    if last is not None:
        cv2.imwrite("camera_test.jpg", last)
        print(f"Saved camera_test.jpg  (frame size {last.shape[1]}x{last.shape[0]})")
    else:
        print("NO FRAMES at all - the camera is busy, unplugged, or not powered enough.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", help="e.g. http://192.168.1.50:8000")
    ap.add_argument("--camera-test", action="store_true",
                    help="test the camera only, then exit (no server needed)")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--picamera2", action="store_true")
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--quality", type=int, default=70, help="JPEG quality 1-100")
    ap.add_argument("--max-fps", type=float, default=15.0)
    ap.add_argument("--player", default="aplay -q",
                    help='audio command, e.g. "aplay -q -D plughw:1,0"')
    args = ap.parse_args()

    if args.camera_test:
        return camera_test(args)
    if not args.server:
        ap.error("--server is required (or use --camera-test)")

    server = args.server.rstrip("/")
    player = args.player.split()

    print(f"Audio player command: {' '.join(player)}")
    wait_for_server(server)

    camera = (PiCamera2(args.width, args.height) if args.picamera2
              else UsbCamera(args.camera, args.width, args.height))
    frames = LatestFrame(camera)

    stop_event = threading.Event()
    threading.Thread(target=audio_loop, args=(server, player, stop_event),
                     daemon=True).start()

    url = f"{server}/frame"
    enc = [int(cv2.IMWRITE_JPEG_QUALITY), args.quality]
    min_period = 1.0 / args.max_fps
    seq = 0
    lost_since = None
    warned = False
    n, t_report, rtt_sum = 0, time.monotonic(), 0.0

    print("Streaming. Ctrl+C to stop.")
    try:
        while True:
            t0 = time.monotonic()
            frame, seq = frames.get_new(seq)
            if frame is None:
                print("No camera frames! (see [CAMERA] messages; run with "
                      "--camera-test to test the camera alone)")
                continue

            ok, jpg = cv2.imencode(".jpg", frame, enc)
            if not ok:
                continue

            try:
                status = http_json(url, jpg.tobytes(), timeout=5.0,
                                   content_type="image/jpeg")
                lost_since, warned = None, False
            except Exception as error:
                lost_since = lost_since or time.monotonic()
                if time.monotonic() - lost_since > 3 and not warned:
                    print("Connection to PC lost:", error)
                    say_local("Connection lost. Stop and wait.")
                    warned = True
                time.sleep(0.5)
                continue

            rtt_sum += time.monotonic() - t0
            n += 1
            if time.monotonic() - t_report >= 5:
                print(f"[NET] {n / (time.monotonic() - t_report):.1f} fps | "
                      f"round-trip {rtt_sum / n * 1000:.0f} ms | "
                      f"action {status.get('action')}")
                n, t_report, rtt_sum = 0, time.monotonic(), 0.0

            if status.get("done"):
                print("Route completed. Playing last message...")
                time.sleep(7)
                break

            spare = min_period - (time.monotonic() - t0)
            if spare > 0:
                time.sleep(spare)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        frames.running = False
        camera.release()


if __name__ == "__main__":
    main()
import json
import threading
import ssl
import socket
import ipaddress
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


# ============================================================
# SERVER CONFIGURATION
# ============================================================

HOST = "0.0.0.0"
PORT = 8765

BASE_DIR = Path(__file__).resolve().parent
CERT_FILE = BASE_DIR / "mobile_server_cert.pem"
KEY_FILE = BASE_DIR / "mobile_server_key.pem"


# ============================================================
# GET PC LAN IP
# ============================================================

def get_local_ip():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        sock.close()

    return ip


LOCAL_IP = get_local_ip()


# ============================================================
# GENERATE SELF-SIGNED HTTPS CERTIFICATE
# ============================================================

def generate_certificate():
    print()
    print("Generating HTTPS certificate...")
    print("Certificate IP:", LOCAL_IP)

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048
    )

    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Tamil Nadu"),
        x509.NameAttribute(NameOID.LOCALITY_NAME, "Chennai"),
        x509.NameAttribute(
            NameOID.ORGANIZATION_NAME,
            "Smart Glasses Project"
        ),
        x509.NameAttribute(
            NameOID.COMMON_NAME,
            LOCAL_IP
        )
    ])

    now = datetime.now(timezone.utc)

    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.IPAddress(
                    ipaddress.ip_address(LOCAL_IP)
                ),
                x509.DNSName("localhost"),
                x509.IPAddress(
                    ipaddress.ip_address("127.0.0.1")
                )
            ]),
            critical=False
        )
        .sign(private_key, hashes.SHA256())
    )

    with open(KEY_FILE, "wb") as key_file:
        key_file.write(
            private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption()
            )
        )

    with open(CERT_FILE, "wb") as cert_file:
        cert_file.write(
            certificate.public_bytes(
                serialization.Encoding.PEM
            )
        )

    print("HTTPS certificate created.")


# ============================================================
# ENSURE CERTIFICATE EXISTS
# ============================================================

def ensure_certificate():
    if not CERT_FILE.exists() or not KEY_FILE.exists():
        generate_certificate()
    else:
        print("Existing HTTPS certificate found.")


# ============================================================
# SHARED MOBILE STEP STATE
# ============================================================

state = {
    "total_steps": 0,
    "connected": False,
    "motion_events": 0,
    "last_acceleration": 0.0
}

state_lock = threading.Lock()


# ============================================================
# MOBILE HTML PAGE
# ============================================================

HTML_PAGE = r"""
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Glasses - Mobile Step Sensor</title>
<style>
body { font-family: Arial,sans-serif; text-align:center; background:#111; color:white; padding:20px; }
h1 { font-size:28px; }
h2 { font-size:20px; color:#aaa; }
.status { background:#222; padding:18px; margin:20px 0; border-radius:12px; }
#status { font-weight:bold; }
#steps { font-size:70px; font-weight:bold; margin:35px 0; }
button { width:95%; padding:18px; margin:8px 0; font-size:20px; border:none; border-radius:12px; }
.start { background:#28a745; color:white; }
.manual { background:#007bff; color:white; }
.reset { background:#dc3545; color:white; }
.stop { background:#6c757d; color:white; }
.diagnostic { background:#181818; border:1px solid #333; padding:15px; border-radius:10px; margin-top:20px; text-align:left; font-size:15px; line-height:1.7; }
.info { background:#222; padding:15px; border-radius:10px; margin-top:20px; text-align:left; }
</style>
</head>

<body>
<h1>Smart Glasses</h1>
<h2>Mobile Step Sensor</h2>

<div class="status">
Sensor Status:
<span id="status">NOT STARTED</span>
</div>

<div id="steps">0</div>

<button type="button" class="start" onclick="startSensor()">START MOTION SENSOR</button>
<button type="button" class="manual" onclick="manualStep()">+1 STEP TEST</button>
<button type="button" class="reset" onclick="resetSteps()">RESET STEPS</button>
<button type="button" class="stop" onclick="stopSensor()">STOP SENSOR</button>

<div class="diagnostic">
<b>Sensor Diagnostics</b><br>
Secure Context: <span id="secure">CHECKING</span><br>
Device Motion API: <span id="motionApi">CHECKING</span><br>
Motion Events: <span id="motionEvents">0</span><br>
Raw Magnitude: <span id="rawMagnitude">0.00</span><br>
Linear Motion: <span id="linearMotion">0.00</span><br>
Detector: <span id="detector">WAITING</span><br>
Last Server Step: <span id="serverStep">0</span>
</div>

<div class="info">
<b>Test:</b>
<p>1. Press START MOTION SENSOR.</p>
<p>2. Keep the phone in your pocket or firmly attached to your body.</p>
<p>3. Walk normally for several steps.</p>
<p>4. If automatic detection fails, press +1 STEP TEST. That verifies the PC connection.</p>
</div>

<script>
let stepCount = 0;
let motionStarted = false;
let motionEventCount = 0;

// Integrated from teammate's StepDetector.ts configuration.
// The detector is orientation-independent because it operates on
// acceleration magnitude, then removes the slow gravity/bias baseline.
const LOWPASS_ALPHA = 0.20;
const BASELINE_ALPHA = 0.02;
const THRESHOLD = 1.0;
const HYSTERESIS = 0.6;
const MIN_INTERVAL_MS = 280;
const MAX_INTERVAL_MS = 2000;
const MIN_PEAK_DURATION_MS = 60;
const MAX_PEAK = 12;
const BOUT_CONFIRM_STEPS = 2;

let filtered = 0;
let baseline = 0;
let initialized = false;
let armed = false;
let armedAt = 0;
let peak = 0;
let peakT = 0;
let lastCandidateT = -Infinity;
let lastStepT = null;
let pending = [];
let inBout = false;

function updateDisplay() {
    document.getElementById("steps").innerText = stepCount;
}

function setDetector(message) {
    document.getElementById("detector").innerText = message;
}

function sendStepToPC(n) {
    n = n || 1;

    fetch("/step", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({steps: n}),
        cache: "no-store"
    })
    .then(response => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
    })
    .then(data => {
        document.getElementById("serverStep").innerText = data.total_steps;
        document.getElementById("status").innerText = "RUNNING";
    })
    .catch(error => {
        console.error("Step send error:", error);
        document.getElementById("status").innerText = "PC CONNECTION ERROR";
    });
}

function manualStep() {
    stepCount++;
    updateDisplay();
    sendStepToPC();
    setDetector("MANUAL STEP");
}

function resetLocalDetector() {
    motionEventCount = 0;
    filtered = 0;
    baseline = 0;
    initialized = false;
    armed = false;
    armedAt = 0;
    peak = 0;
    peakT = 0;
    lastCandidateT = -Infinity;
    lastStepT = null;
    pending = [];
    inBout = false;

    document.getElementById("motionEvents").innerText = "0";
    document.getElementById("rawMagnitude").innerText = "0.00";
    document.getElementById("linearMotion").innerText = "0.00";

    setDetector(motionStarted ? "MONITORING" : "WAITING");
}

function resetSteps() {
    stepCount = 0;
    updateDisplay();
    resetLocalDetector();

    document.getElementById("serverStep").innerText = "0";
    document.getElementById("status").innerText =
        motionStarted ? "RUNNING" : "READY";

    fetch("/reset", {
        method: "POST",
        cache: "no-store"
    })
    .then(response => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
    })
    .then(data => {
        stepCount = 0;
        updateDisplay();
        document.getElementById("serverStep").innerText = data.total_steps;
        document.getElementById("status").innerText =
            motionStarted ? "RUNNING" : "READY";
        setDetector(motionStarted ? "MONITORING" : "WAITING");
    })
    .catch(error => {
        console.error("Reset error:", error);
        document.getElementById("status").innerText = "RESET SERVER ERROR";
    });
}

async function startSensor() {
    try {
        if (!window.isSecureContext) {
            alert("Motion sensors require HTTPS.");
            return;
        }

        if (typeof DeviceMotionEvent === "undefined") {
            alert("Device Motion is not available in this browser.");
            return;
        }

        if (typeof DeviceMotionEvent.requestPermission === "function") {
            const permission = await DeviceMotionEvent.requestPermission();

            if (permission !== "granted") {
                alert("Motion sensor permission denied.");
                return;
            }
        }

        window.removeEventListener("devicemotion", detectStep);
        resetLocalDetector();
        window.addEventListener("devicemotion", detectStep, {passive:true});

        motionStarted = true;
        document.getElementById("status").innerText = "RUNNING";
        setDetector("MONITORING");

        console.log("Motion sensor started.");
    }
    catch (error) {
        console.error("Sensor start error:", error);
        alert("Unable to start motion sensor: " + error);
    }
}

function stopSensor() {
    window.removeEventListener("devicemotion", detectStep);
    motionStarted = false;
    setDetector("WAITING");
    document.getElementById("status").innerText = "STOPPED";
}

function rejectCandidate(reason) {
    setDetector("REJECTED: " + reason);
}

function emitConfirmedSteps(count, firstPeak, lastPeak) {
    if (count <= 0) return;

    stepCount += count;
    updateDisplay();
    document.getElementById("serverStep").innerText = stepCount;
    setDetector("STEP DETECTED (" + count + ")");
    sendStepToPC(count);
}

function evaluateCandidate(endT) {
    const duration = endT - armedAt;

    if (peak > MAX_PEAK) {
        rejectCandidate("PEAK TOO HIGH");
        return;
    }

    if (duration < MIN_PEAK_DURATION_MS) {
        rejectCandidate("TOO SHORT");
        return;
    }

    if (peakT - lastCandidateT < MIN_INTERVAL_MS) {
        rejectCandidate("TOO SOON");
        return;
    }

    const interval = lastStepT === null ? null : peakT - lastStepT;
    const ev = { t: peakT, peak: peak, interval: interval };
    lastCandidateT = peakT;

    if (inBout) {
        lastStepT = peakT;
        emitConfirmedSteps(1, ev, ev);
        return;
    }

    pending.push(ev);

    // Exactly like teammate's BOUT_CONFIRM_STEPS = 2:
    // an isolated motion peak is held and is not counted. When the
    // second plausible peak arrives, both candidates are committed.
    if (pending.length >= BOUT_CONFIRM_STEPS) {
        inBout = true;
        const confirmed = pending.slice();
        pending = [];
        lastStepT = confirmed[confirmed.length - 1].t;
        emitConfirmedSteps(confirmed.length, confirmed[0], confirmed[confirmed.length - 1]);
    }
}

function detectStep(event) {
    if (!motionStarted) return;

    motionEventCount++;
    document.getElementById("motionEvents").innerText = motionEventCount;

    let x = null;
    let y = null;
    let z = null;

    // Match teammate's SensorSample priority:
    // accelerationIncludingGravity first, then gravity-free acceleration.
    if (event.accelerationIncludingGravity &&
        event.accelerationIncludingGravity.x !== null &&
        event.accelerationIncludingGravity.y !== null &&
        event.accelerationIncludingGravity.z !== null) {

        x = Number(event.accelerationIncludingGravity.x);
        y = Number(event.accelerationIncludingGravity.y);
        z = Number(event.accelerationIncludingGravity.z);

    } else if (event.acceleration &&
               event.acceleration.x !== null &&
               event.acceleration.y !== null &&
               event.acceleration.z !== null) {

        x = Number(event.acceleration.x);
        y = Number(event.acceleration.y);
        z = Number(event.acceleration.z);
    } else {
        setDetector("NO ACCELERATION DATA");
        return;
    }

    const mag = Math.sqrt(x*x + y*y + z*z);

    document.getElementById("rawMagnitude").innerText = mag.toFixed(2);

    if (!initialized) {
        filtered = mag;
        baseline = mag;
        initialized = true;
        document.getElementById("linearMotion").innerText = "0.00";
        setDetector("MONITORING");
        return;
    }

    filtered += LOWPASS_ALPHA * (mag - filtered);
    baseline += BASELINE_ALPHA * (filtered - baseline);
    const dynamic = filtered - baseline;

    document.getElementById("linearMotion").innerText = dynamic.toFixed(2);

    const now = event.timeStamp > 0 ? event.timeStamp : performance.now();

    // A bout ends if no candidate arrives within MAX_INTERVAL_MS.
    if (now - lastCandidateT > MAX_INTERVAL_MS) {
        if (pending.length) {
            pending = [];
            rejectCandidate("ISOLATED");
        }
        inBout = false;
    }

    if (!armed) {
        if (dynamic > THRESHOLD) {
            armed = true;
            armedAt = now;
            peak = dynamic;
            peakT = now;
        }
    } else {
        if (dynamic > peak) {
            peak = dynamic;
            peakT = now;
        }

        if (dynamic < THRESHOLD - HYSTERESIS) {
            armed = false;
            evaluateCandidate(now);
        }
    }

    if (armed) {
        setDetector("PEAK ARMED");
    } else if (document.getElementById("detector").innerText.indexOf("STEP DETECTED") !== 0) {
        setDetector("MONITORING");
    }
}

function syncWithServer() {
    fetch("/state", {cache:"no-store"})
    .then(response => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
    })
    .then(data => {
        document.getElementById("serverStep").innerText =
            data.total_steps;

        if (!motionStarted) {
            stepCount = data.total_steps;
            updateDisplay();
        }
    })
    .catch(error => {
        console.log("Server state error:", error);
    });
}

setInterval(syncWithServer, 1000);
syncWithServer();
</script>
</body>
</html>
"""



# ============================================================
# HTTP HANDLER
# ============================================================

class MobileStepHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        print("[HTTP]", format % args)

    # --------------------------------------------------------
    # SEND RESPONSE
    # --------------------------------------------------------

    def send_data(
        self,
        status_code,
        data,
        content_type="text/html"
    ):

        if isinstance(data, str):
            data = data.encode("utf-8")

        self.send_response(status_code)

        self.send_header(
            "Content-Type",
            content_type
        )

        self.send_header(
            "Content-Length",
            str(len(data))
        )

        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.send_header(
            "Access-Control-Allow-Origin",
            "*"
        )

        self.end_headers()

        self.wfile.write(data)

    # --------------------------------------------------------
    # GET
    # --------------------------------------------------------

    def do_GET(self):

        path = urlparse(self.path).path

        if path == "/":

            self.send_data(
                200,
                HTML_PAGE
            )

            return

        if path == "/state":

            with state_lock:
                response = json.dumps(state)

            self.send_data(
                200,
                response,
                "application/json"
            )

            return

        self.send_data(
            404,
            "Not Found"
        )

    # --------------------------------------------------------
    # POST
    # --------------------------------------------------------

    def do_POST(self):

        path = urlparse(self.path).path

        content_length = int(
            self.headers.get(
                "Content-Length",
                0
            )
        )

        body = self.rfile.read(
            content_length
        )

        # ----------------------------------------------------
        # STEP
        # ----------------------------------------------------

        if path == "/step":

            try:

                data = json.loads(
                    body.decode("utf-8")
                )

                steps = int(
                    data.get(
                        "steps",
                        1
                    )
                )

            except Exception:

                steps = 1

            with state_lock:

                state["total_steps"] += steps

                state["connected"] = True

                total_steps = state["total_steps"]

            print(
                "[MOBILE] Step received. "
                f"Total = {total_steps}"
            )

            response = json.dumps({
                "success": True,
                "total_steps": total_steps
            })

            self.send_data(
                200,
                response,
                "application/json"
            )

            return

        # ----------------------------------------------------
        # RESET
        # ----------------------------------------------------

        if path == "/reset":

            with state_lock:

                state["total_steps"] = 0

                state["connected"] = True

            print(
                "[MOBILE] Step counter reset."
            )

            response = json.dumps({
                "success": True,
                "total_steps": 0
            })

            self.send_data(
                200,
                response,
                "application/json"
            )

            return

        self.send_data(
            404,
            "Not Found"
        )


# ============================================================
# HTTPS SERVER
# ============================================================

def run_server():

    ensure_certificate()

    server = ThreadingHTTPServer(
        (
            HOST,
            PORT
        ),
        MobileStepHandler
    )

    ssl_context = ssl.SSLContext(
        ssl.PROTOCOL_TLS_SERVER
    )

    ssl_context.load_cert_chain(
        certfile=str(CERT_FILE),
        keyfile=str(KEY_FILE)
    )

    server.socket = ssl_context.wrap_socket(
        server.socket,
        server_side=True
    )

    print()
    print("==========================================")
    print("       MOBILE STEP SERVER")
    print("==========================================")
    print(f"PC LAN IP : {LOCAL_IP}")
    print(f"HTTPS Port: {PORT}")
    print()
    print("Open this address on your Vivo phone:")
    print()
    print(f"https://{LOCAL_IP}:{PORT}")
    print()
    print("==========================================")
    print()
    print("HTTPS server running...")
    print("Press CTRL+C to stop.")
    print()

    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print(
            "\nMobile step server stopped."
        )

    finally:

        server.server_close()


# ============================================================
# START
# ============================================================

if __name__ == "__main__":
    run_server()
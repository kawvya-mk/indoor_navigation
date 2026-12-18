import streamlit as st
import subprocess
import os
import sys
from pathlib import Path


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="Live Obstacle Detection",
    page_icon="",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# =====================================================
# CUSTOM CSS
# =====================================================

st.markdown("""
<style>

/* =====================================================
   APPLICATION BACKGROUND
===================================================== */

.stApp {
    background:
        radial-gradient(
            circle at 50% 0%,
            rgba(43, 108, 176, 0.14),
            transparent 40%
        ),
        #0E1117;
}


/* =====================================================
   HIDE SIDEBAR
===================================================== */

[data-testid="stSidebar"] {
    display: none;
}


/* =====================================================
   MAIN CONTAINER
===================================================== */

.block-container {
    max-width: 1100px;
    padding-top: 3rem;
    padding-bottom: 3rem;
}


/* =====================================================
   BACK BUTTON
===================================================== */

.back-button {
    margin-bottom: 55px;
}


/* =====================================================
   PAGE TITLE
===================================================== */

.page-title {
    text-align: center;

    color: #F4F7FB;

    font-size: 48px;

    font-weight: 750;

    letter-spacing: -1px;

    margin-bottom: 18px;
}


/* =====================================================
   TITLE UNDERLINE
===================================================== */

.title-line {
    width: 90px;
    height: 3px;

    margin: 0 auto 55px auto;

    border-radius: 5px;

    background:
        linear-gradient(
            90deg,
            #2563EB,
            #60A5FA
        );
}


/* =====================================================
   DETECTION AREA
===================================================== */

.detection-area {

    min-height: 300px;

    display: flex;

    align-items: center;

    justify-content: center;

    text-align: center;

    border: 1px solid #303946;

    border-radius: 24px;

    background:
        linear-gradient(
            145deg,
            rgba(28, 34, 44, 0.95),
            rgba(18, 23, 31, 0.95)
        );

    box-shadow:
        0 20px 45px
        rgba(0, 0, 0, 0.25);

    margin-bottom: 35px;
}


/* =====================================================
   CAMERA SYMBOL
===================================================== */

.camera-symbol {
    font-size: 70px;

    opacity: 0.85;

    margin-bottom: 18px;
}


/* =====================================================
   STATUS
===================================================== */

.status-text {

    color: #8F9BAB;

    font-size: 16px;

    letter-spacing: 0.3px;
}


/* =====================================================
   START BUTTON
===================================================== */

.stButton > button {

    width: 100%;

    min-height: 62px;

    border-radius: 13px;

    border: 1px solid #3B82F6;

    background:
        linear-gradient(
            135deg,
            #1D4ED8,
            #2563EB
        );

    color: white;

    font-size: 16px;

    font-weight: 650;

    transition: all 0.25s ease;

    box-shadow:
        0 8px 24px
        rgba(37, 99, 235, 0.20);
}


.stButton > button:hover {

    border-color: #60A5FA;

    background:
        linear-gradient(
            135deg,
            #2563EB,
            #3B82F6
        );

    transform: translateY(-2px);

    box-shadow:
        0 12px 30px
        rgba(37, 99, 235, 0.30);
}


/* =====================================================
   SUCCESS / ERROR MESSAGES
===================================================== */

div[data-testid="stAlert"] {
    border-radius: 12px;
}


/* =====================================================
   REMOVE EXTRA STREAMLIT SPACING
===================================================== */

.element-container {
    margin-bottom: 0.5rem;
}


/* =====================================================
   STATUS PILL
===================================================== */

.status-pill {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 10px 18px;
    margin: 0 auto 18px auto;
    width: fit-content;
    border-radius: 999px;
    background: rgba(96, 165, 250, 0.12);
    border: 1px solid rgba(96, 165, 250, 0.42);
    color: #60A5FA;
    font-size: 15px;
    font-weight: 500;
}

.status-pill .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #60A5FA;
    animation: pulse 1.6s ease-in-out infinite;
}

@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.35; }
}

@media (prefers-reduced-motion: reduce) {
    .status-pill .dot { animation: none; }
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# BACK TO DASHBOARD
# =====================================================

st.markdown('<div class="back-button">', unsafe_allow_html=True)

if st.button(
    "← BACK TO DASHBOARD",
    key="back_to_dashboard"
):
    st.switch_page("app.py")

st.markdown('</div>', unsafe_allow_html=True)


# =====================================================
# PAGE TITLE
# =====================================================

st.markdown(
    '<div class="page-title">Live Obstacle Detection</div>',
    unsafe_allow_html=True
)

st.markdown(
    '<div class="title-line"></div>',
    unsafe_allow_html=True
)


# =====================================================
# DETECTION AREA
# =====================================================

st.markdown(
    """
    <div class="detection-area">
        <div>
            <div class="camera-symbol">📷</div>
            <div class="status-text">
                Camera-based obstacle detection
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True
)


# =====================================================
# PROJECT PATHS
# =====================================================

# This file may sit in the project folder or in a "pages" folder
# inside it. Find the folder that contains obstacle_detection.py.

_this_folder = Path(__file__).resolve().parent

if (_this_folder / "obstacle_detection.py").exists():
    project_folder = _this_folder
else:
    project_folder = _this_folder.parent

yolo_project = str(project_folder)

# Same Python that runs Streamlit (must have torch and OpenCV)
python_exe = sys.executable

obstacle_script = str(project_folder / "obstacle_detection.py")


# =====================================================
# START / STOP LIVE DETECTION
# =====================================================

if "detection_process" not in st.session_state:
    st.session_state.detection_process = None

if "detection_error" not in st.session_state:
    st.session_state.detection_error = None

process = st.session_state.detection_process

running = process is not None and process.poll() is None

if running:

    st.markdown(
        '<div class="status-pill"><span class="dot"></span>'
        'Detection running</div>',
        unsafe_allow_html=True
    )

    if st.button(
        "■ STOP DETECTION",
        use_container_width=True,
        key="stop_live_detection"
    ):

        process.terminate()

        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()

        st.session_state.detection_process = None

        st.rerun()

else:

    if st.button(
        "▶ START LIVE DETECTION",
        use_container_width=True,
        key="start_live_detection"
    ):

        st.session_state.detection_error = None

        if not os.path.exists(obstacle_script):

            st.session_state.detection_error = (
                f"Detection script not found: {obstacle_script}"
            )

        else:

            try:

                st.session_state.detection_process = subprocess.Popen(
                    [
                        python_exe,
                        obstacle_script,
                        "--no-route"
                        # To force a camera: "--camera", "1"
                    ],
                    cwd=yolo_project
                )

                st.rerun()

            except Exception as error:

                st.session_state.detection_error = (
                    f"Could not start detection: {error}"
                )

    if st.session_state.detection_error:
        st.error(st.session_state.detection_error)
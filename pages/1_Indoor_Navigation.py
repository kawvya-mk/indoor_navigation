import html
import json
import subprocess
import sys
from pathlib import Path

import streamlit as st
import generate_map


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Indoor Navigation",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# ============================================================
# PATHS
# ============================================================

BASE_DIR = Path(generate_map.__file__).resolve().parent

ACTIVE_ROUTE_FILE = BASE_DIR / "active_route.json"

OBSTACLE_SCRIPT = BASE_DIR / "obstacle_detection.py"

# Same Python that runs Streamlit (it has torch and OpenCV)
PYTHON_EXE = sys.executable


# ============================================================
# SESSION STATE
# ============================================================

defaults = {
    "route_found": False,
    "path": [],
    "total_steps": 0,
    "instructions": [],
    "navigation_process": None,
    "route_error": None,
    "start_error": None,
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


def navigation_running():

    process = st.session_state.navigation_process

    return process is not None and process.poll() is None


# ============================================================
# STYLE
# ============================================================

st.markdown(
    """
    <style>

    @import url('https://fonts.googleapis.com/css2?family=Sora:wght@500;600;700&family=Inter:wght@400;500;600&display=swap');

    :root {
        --bg: #07090C;
        --panel: #12161B;
        --line: #232B35;
        --text: #EDEFF3;
        --muted: #8991A0;
        --accent: #4FC9B8;
        --accent-soft: rgba(79, 201, 184, 0.12);
        --accent-line: rgba(79, 201, 184, 0.42);
    }

    .stApp { background: var(--bg); }

    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

    [data-testid="stSidebar"],
    [data-testid="collapsedControl"],
    #MainMenu,
    footer {
        display: none !important;
    }

    .block-container {
        max-width: 900px;
        padding-top: 2.5rem;
        padding-bottom: 4rem;
    }

    .page-title {
        font-family: 'Sora', sans-serif;
        font-size: 38px;
        font-weight: 700;
        letter-spacing: -0.6px;
        color: var(--text);
        margin: 18px 0 6px 0;
    }

    .page-subtitle {
        color: var(--muted);
        font-size: 16px;
        margin-bottom: 30px;
    }

    .route-panel {
        background: var(--panel);
        border: 1px solid var(--line);
        border-left: 3px solid var(--accent);
        border-radius: 12px;
        padding: 22px 26px;
        margin: 26px 0 20px 0;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 20px;
    }

    .route-places {
        font-family: 'Sora', sans-serif;
        font-size: 21px;
        font-weight: 600;
        color: var(--text);
        line-height: 1.4;
    }

    .route-places .to { color: var(--accent); padding: 0 8px; }

    .route-steps {
        text-align: right;
        color: var(--muted);
        font-size: 14px;
        white-space: nowrap;
    }

    .route-steps b {
        display: block;
        font-family: 'Sora', sans-serif;
        font-size: 30px;
        color: var(--text);
        line-height: 1.1;
    }

    .section-title {
        font-family: 'Sora', sans-serif;
        font-size: 17px;
        font-weight: 600;
        color: var(--text);
        margin: 26px 0 12px 0;
    }

    .instruction {
        display: flex;
        gap: 14px;
        padding: 12px 0;
        border-bottom: 1px solid var(--line);
        color: #C7CDD6;
        font-size: 15px;
        line-height: 1.5;
    }

    .instruction .num {
        color: var(--accent);
        font-weight: 600;
        min-width: 22px;
    }

    .status-pill {
        display: inline-flex;
        align-items: center;
        gap: 9px;
        padding: 8px 16px;
        border-radius: 999px;
        background: var(--accent-soft);
        border: 1px solid var(--accent-line);
        color: var(--accent);
        font-size: 14px;
        font-weight: 500;
        margin: 8px 0 14px 0;
    }

    .status-pill .dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: var(--accent);
        animation: pulse 1.6s ease-in-out infinite;
    }

    @keyframes pulse {
        0%, 100% { opacity: 1; }
        50% { opacity: 0.35; }
    }

    @media (prefers-reduced-motion: reduce) {
        .status-pill .dot { animation: none; }
    }

    .stButton > button {
        min-height: 48px;
        border-radius: 10px;
        font-weight: 600;
    }

    @media (max-width: 700px) {
        .route-panel { flex-direction: column; align-items: flex-start; }
        .route-steps { text-align: left; }
        .page-title { font-size: 30px; }
    }

    </style>
    """,
    unsafe_allow_html=True
)


# ============================================================
# BACK BUTTON
# ============================================================

if st.button("← Dashboard"):
    st.switch_page("app.py")


# ============================================================
# TITLE
# ============================================================

st.markdown(
    '<div class="page-title">Indoor navigation</div>'
    '<div class="page-subtitle">'
    'Pick where you are and where you want to go.'
    '</div>',
    unsafe_allow_html=True
)


# ============================================================
# ROUTE SELECTION
# ============================================================

locations = list(generate_map.G.nodes())

col1, col2 = st.columns(2)

with col1:
    current_location = st.selectbox(
        "Current location",
        locations,
        key="current_location"
    )

with col2:
    destination = st.selectbox(
        "Destination",
        locations,
        key="destination"
    )

if st.button("Find route", use_container_width=True, type="primary"):

    st.session_state.route_error = None

    if current_location == destination:

        st.session_state.route_found = False
        st.session_state.route_error = "Choose a different destination."

    else:

        try:

            path, total_steps, instructions = generate_map.get_route(
                current_location,
                destination
            )

            st.session_state.route_found = True
            st.session_state.path = path
            st.session_state.total_steps = total_steps
            st.session_state.instructions = instructions
            st.session_state.start_error = None

        except Exception as error:

            st.session_state.route_found = False
            st.session_state.route_error = (
                f"No route found: {error}"
            )

if st.session_state.route_error:
    st.error(st.session_state.route_error)


# ============================================================
# ROUTE
# ============================================================

if st.session_state.route_found:

    path = st.session_state.path
    total_steps = st.session_state.total_steps
    instructions = st.session_state.instructions

    start_name = html.escape(str(path[0]))
    end_name = html.escape(str(path[-1]))

    st.markdown(
        f"""
        <div class="route-panel">
            <div class="route-places">
                {start_name}<span class="to">to</span>{end_name}
            </div>
            <div class="route-steps">
                <b>{total_steps}</b>
                steps
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="section-title">Directions</div>',
        unsafe_allow_html=True
    )

    rows = "".join(
        f'<div class="instruction"><span class="num">{index}</span>'
        f'<span>{html.escape(str(text))}</span></div>'
        for index, text in enumerate(instructions, start=1)
    )

    st.markdown(rows, unsafe_allow_html=True)

    map_file = BASE_DIR / "department_map.png"

    if map_file.exists():

        with st.expander("Show map"):

            st.image(str(map_file), use_container_width=True)

    st.markdown("<div style='height: 18px'></div>", unsafe_allow_html=True)

    # --------------------------------------------------------
    # START / STOP
    # --------------------------------------------------------

    if navigation_running():

        st.markdown(
            '<div class="status-pill"><span class="dot"></span>'
            'Navigation running</div>',
            unsafe_allow_html=True
        )

        if st.button("Stop navigation", use_container_width=True):

            process = st.session_state.navigation_process

            process.terminate()

            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()

            st.session_state.navigation_process = None

            st.rerun()

    else:

        if st.button(
            "Start navigation",
            use_container_width=True,
            type="primary"
        ):

            st.session_state.start_error = None

            if not OBSTACLE_SCRIPT.exists():

                st.session_state.start_error = (
                    f"Detection script not found: {OBSTACLE_SCRIPT}"
                )

            else:

                try:

                    # Use the route that is on screen, not the dropdowns.
                    active_route = {
                        "start": path[0],
                        "destination": path[-1],
                        "path": path,
                        "total_steps": total_steps,
                        "instructions": instructions,
                        "current_instruction_index": 0
                    }

                    with open(
                        ACTIVE_ROUTE_FILE,
                        "w",
                        encoding="utf-8"
                    ) as file:

                        json.dump(active_route, file, indent=4)

                    st.session_state.navigation_process = subprocess.Popen(
                        [PYTHON_EXE, str(OBSTACLE_SCRIPT)],
                        cwd=str(BASE_DIR)
                    )

                    st.rerun()

                except Exception as error:

                    st.session_state.start_error = (
                        f"Could not start navigation: {error}"
                    )

        if st.session_state.start_error:
            st.error(st.session_state.start_error)
import streamlit as st


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="Proactive Smart Glass Framework",
    page_icon="🕶️",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# =====================================================
# CUSTOM CSS
# =====================================================

st.markdown("""
<style>

@import url('https://fonts.googleapis.com/css2?family=Sora:wght@500;600;700;800&family=IBM+Plex+Mono:wght@400;500&family=Inter:wght@400;500;600&display=swap');

:root {
    --bg: #07090C;
    --panel: rgba(20, 25, 31, 0.55);
    --panel-solid: #12161B;
    --line: rgba(255,255,255,0.09);
    --line-strong: #232B35;
    --text: #EDEFF3;
    --text-muted: #8991A0;
    --nav: #4FC9B8;
    --nav-soft: rgba(79, 201, 184, 0.12);
    --nav-line: rgba(79, 201, 184, 0.42);
    --nav-glow: rgba(79, 201, 184, 0.22);
    --det: #EFA457;
    --det-soft: rgba(239, 164, 87, 0.12);
    --det-line: rgba(239, 164, 87, 0.42);
    --det-glow: rgba(239, 164, 87, 0.22);
}


/* =====================================================
   BASE
===================================================== */

.stApp { background: var(--bg); }
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

[data-testid="stSidebar"],
[data-testid="collapsedControl"],
#MainMenu,
footer {
    display: none !important;
}

.block-container {
    position: relative;
    z-index: 1;
    max-width: 1680px;
    padding-top: 4rem;
    padding-bottom: 3rem;
    padding-left: 4rem;
    padding-right: 4rem;
}


/* =====================================================
   LIVING BACKGROUND — beacon sweep + drifting signal glow
===================================================== */

.bg-fx {
    position: fixed;
    inset: 0;
    z-index: 0;
    overflow: hidden;
    pointer-events: none;
}

.bg-fx .vignette {
    position: absolute;
    inset: 0;
    background: radial-gradient(ellipse 90% 70% at 50% 0%, transparent 40%, var(--bg) 100%);
}

.bg-fx .grid {
    position: absolute;
    inset: -10%;
    background-image: radial-gradient(circle, rgba(255,255,255,0.05) 1px, transparent 1px);
    background-size: 28px 28px;
}

.bg-fx .sweep {
    position: absolute;
    top: -60vmax;
    right: -55vmax;
    width: 130vmax;
    height: 130vmax;
    background: conic-gradient(from 210deg, transparent 0deg, var(--nav-glow) 14deg, transparent 46deg, transparent 360deg);
    animation: rotateSweep 20s linear infinite;
    mix-blend-mode: screen;
    opacity: 0.8;
}

.bg-fx .orb-nav {
    position: absolute;
    width: 46vmax;
    height: 46vmax;
    left: -14vmax;
    top: 8vmax;
    background: radial-gradient(circle, var(--nav-glow) 0%, transparent 68%);
    filter: blur(6px);
    animation: driftNav 22s ease-in-out infinite alternate;
}

.bg-fx .orb-det {
    position: absolute;
    width: 40vmax;
    height: 40vmax;
    right: -10vmax;
    bottom: -6vmax;
    background: radial-gradient(circle, var(--det-glow) 0%, transparent 68%);
    filter: blur(6px);
    animation: driftDet 26s ease-in-out infinite alternate;
}

@keyframes rotateSweep { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
@keyframes driftNav { from { transform: translate(0, 0); } to { transform: translate(4vmax, 6vmax); } }
@keyframes driftDet { from { transform: translate(0, 0); } to { transform: translate(-5vmax, -4vmax); } }


/* =====================================================
   MOTION SYSTEM
===================================================== */

@keyframes riseIn {
    from { opacity: 0; transform: translateY(14px); }
    to   { opacity: 1; transform: translateY(0); }
}

.rise { animation: riseIn 0.7s cubic-bezier(0.16, 1, 0.3, 1) both; }
.rise-1 { animation-delay: 0.02s; }
.rise-2 { animation-delay: 0.12s; }
.rise-3 { animation-delay: 0.22s; }
.rise-4 { animation-delay: 0.34s; }
.rise-5 { animation-delay: 0.46s; }
.rise-6 { animation-delay: 0.56s; }

@media (prefers-reduced-motion: reduce) {
    .rise, .flow-dot, .sweep, .orb-nav, .orb-det { animation: none !important; }
}


/* =====================================================
   HERO SECTION
===================================================== */

.hero-eyebrow {
    text-align: center;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 12.5px;
    letter-spacing: 3px;
    color: var(--nav);
    margin-bottom: 18px;
}

.hero-eyebrow span.sep { color: var(--line-strong); margin: 0 10px; }

.hero-title {
    text-align: center;
    font-family: 'Sora', sans-serif;
    font-size: 52px;
    font-weight: 700;
    letter-spacing: -0.8px;
    color: var(--text);
    margin-bottom: 14px;
    line-height: 1.16;
}

.hero-title .accent {
    color: var(--nav);
    text-shadow: 0 0 42px var(--nav-glow);
}

.hero-subtitle {
    text-align: center;
    color: var(--text-muted);
    font-size: 16.5px;
    line-height: 1.75;
    max-width: 560px;
    margin: 0 auto;
}


/* =====================================================
   SIGNAL PIPELINE (signature element)
===================================================== */

.pipeline-wrap { margin: 52px 0 58px 0; }

.pipeline {
    display: flex;
    align-items: flex-start;
    justify-content: center;
    max-width: 1040px;
    margin: 0 auto;
}

.pnode {
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 96px;
    flex-shrink: 0;
}

.pnode-badge {
    width: 48px;
    height: 48px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--panel);
    backdrop-filter: blur(10px);
    border: 1px solid var(--nav-line);
    box-shadow: 0 0 0 4px rgba(79,201,184,0.05), 0 0 24px var(--nav-glow);
    color: var(--nav);
    margin-bottom: 10px;
}

.pnode-badge svg { width: 20px; height: 20px; }

.pnode-label {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 10px;
    letter-spacing: 0.5px;
    color: var(--text-muted);
    text-align: center;
    line-height: 1.4;
}

.pconnector {
    position: relative;
    height: 48px;
    flex: 1;
    margin-top: 24px;
    border-top: 1.5px dashed var(--line-strong);
    min-width: 16px;
}

.flow-dot {
    position: absolute;
    top: -3.5px;
    left: 0;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--nav);
    box-shadow: 0 0 8px var(--nav);
    animation: flow 2.6s linear infinite;
}

@keyframes flow {
    0%   { left: 0%;   opacity: 0; }
    8%   { opacity: 1; }
    92%  { opacity: 1; }
    100% { left: 96%;  opacity: 0; }
}

.pconnector:nth-of-type(2) .flow-dot { animation-delay: 0s; }
.pconnector:nth-of-type(4) .flow-dot { animation-delay: 0.65s; }
.pconnector:nth-of-type(6) .flow-dot { animation-delay: 1.3s; }
.pconnector:nth-of-type(8) .flow-dot { animation-delay: 1.95s; }


/* =====================================================
   SECTION HEADING
===================================================== */

.section-eyebrow {
    text-align: center;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 11.5px;
    letter-spacing: 2.5px;
    color: var(--text-muted);
    margin-bottom: 10px;
}

.section-heading {
    text-align: center;
    font-family: 'Sora', sans-serif;
    color: var(--text);
    font-size: 24px;
    font-weight: 600;
    margin-bottom: 34px;
}


/* =====================================================
   MODULE CARDS — glass panels (a literal nod to "Smart Glass")
===================================================== */

.module-card {
    position: relative;
    background: var(--panel);
    backdrop-filter: blur(18px) saturate(140%);
    border: 1px solid var(--line);
    border-radius: 18px;
    padding: 36px 34px 32px 34px;
    min-height: 392px;
    box-sizing: border-box;
    overflow: hidden;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.05);
    transition: border-color 0.25s ease, transform 0.25s ease, box-shadow 0.25s ease;
}

.module-card::before {
    content: "";
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    opacity: 0.8;
}

.module-card.is-nav::before { background: linear-gradient(90deg, transparent, var(--nav), transparent); }
.module-card.is-det::before { background: linear-gradient(90deg, transparent, var(--det), transparent); }

.module-card.is-nav:hover { border-color: var(--nav-line); transform: translateY(-4px); box-shadow: inset 0 1px 0 rgba(255,255,255,0.05), 0 24px 50px -18px var(--nav-glow); }
.module-card.is-det:hover { border-color: var(--det-line); transform: translateY(-4px); box-shadow: inset 0 1px 0 rgba(255,255,255,0.05), 0 24px 50px -18px var(--det-glow); }

.card-bg {
    position: absolute;
    right: -18px;
    bottom: -18px;
    width: 190px;
    height: 190px;
    opacity: 0.12;
    pointer-events: none;
}

.module-tag {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 11px;
    letter-spacing: 1.8px;
    padding: 5px 11px;
    border-radius: 20px;
    margin-bottom: 22px;
}

.module-tag.is-nav { color: var(--nav); background: var(--nav-soft); border: 1px solid var(--nav-line); }
.module-tag.is-det { color: var(--det); background: var(--det-soft); border: 1px solid var(--det-line); }

.module-icon-wrap {
    position: relative;
    width: 58px;
    height: 58px;
    border-radius: 14px;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 18px;
}

.module-icon-wrap.is-nav { background: var(--nav-soft); box-shadow: 0 0 30px var(--nav-glow); }
.module-icon-wrap.is-det { background: var(--det-soft); box-shadow: 0 0 30px var(--det-glow); }

.module-icon { width: 28px; height: 28px; }
.module-icon.is-nav { color: var(--nav); }
.module-icon.is-det { color: var(--det); }

.module-title {
    position: relative;
    font-family: 'Sora', sans-serif;
    color: var(--text);
    font-size: 22px;
    font-weight: 600;
    margin-bottom: 10px;
}

.module-description {
    position: relative;
    color: var(--text-muted);
    font-size: 14.5px;
    line-height: 1.7;
    margin-bottom: 24px;
    max-width: 380px;
}

.feature-list { position: relative; display: flex; flex-direction: column; gap: 11px; }
.feature-item { display: flex; align-items: center; gap: 11px; color: #C7CDD6; font-size: 14px; }
.feature-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
.feature-dot.is-nav { background: var(--nav); box-shadow: 0 0 6px var(--nav); }
.feature-dot.is-det { background: var(--det); box-shadow: 0 0 6px var(--det); }


/* =====================================================
   BUTTONS (colored per column via nth-of-type)
===================================================== */

.stButton > button {
    position: relative;
    width: 100%;
    min-height: 50px;
    border-radius: 10px;
    font-family: 'Inter', sans-serif;
    font-size: 14.5px;
    font-weight: 600;
    letter-spacing: 0.2px;
    margin-top: 22px;
    transition: all 0.2s ease;
}

[data-testid="column"]:nth-of-type(1) .stButton > button {
    background: var(--nav-soft);
    border: 1px solid var(--nav-line);
    color: var(--nav);
}
[data-testid="column"]:nth-of-type(1) .stButton > button:hover {
    background: var(--nav);
    color: #06110F;
    border-color: var(--nav);
    box-shadow: 0 8px 26px -8px var(--nav-glow);
}

[data-testid="column"]:nth-of-type(2) .stButton > button {
    background: var(--det-soft);
    border: 1px solid var(--det-line);
    color: var(--det);
}
[data-testid="column"]:nth-of-type(2) .stButton > button:hover {
    background: var(--det);
    color: #1A1006;
    border-color: var(--det);
    box-shadow: 0 8px 26px -8px var(--det-glow);
}


/* =====================================================
   FOOTER NOTE
===================================================== */

.footer-note {
    margin-top: 54px;
    padding-top: 22px;
    border-top: 1px solid var(--line);
    text-align: center;
    color: var(--text-muted);
    font-size: 13px;
    line-height: 1.7;
}

.footer-note b { color: #C7CDD6; font-weight: 600; }


/* =====================================================
   RESPONSIVE
===================================================== */

@media (max-width: 800px) {
    .hero-title { font-size: 32px; }
    .hero-subtitle { font-size: 15px; }
    .module-card { min-height: auto; }
    .pipeline { flex-wrap: wrap; row-gap: 18px; }
    .pconnector { display: none; }
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# LIVING BACKGROUND
# =====================================================

st.markdown(
    '<div class="bg-fx">'
    '<div class="grid"></div>'
    '<div class="orb-nav"></div>'
    '<div class="orb-det"></div>'
    '<div class="sweep"></div>'
    '<div class="vignette"></div>'
    '</div>',
    unsafe_allow_html=True
)


# =====================================================
# HERO SECTION
# =====================================================

st.markdown(
    '<div class="hero-eyebrow rise rise-1">OFFLINE<span class="sep">·</span>ON-DEVICE<span class="sep">·</span>REAL-TIME</div>'
    '<div class="hero-title rise rise-2">Proactive <span class="accent">Smart-Glass</span> Framework for Indoor Navigation for Visually Impaired with Obstacle Avoidance</div>',
    unsafe_allow_html=True
)


# =====================================================
# SIGNAL PIPELINE — Voice Command -> Routing -> Instructions -> Scene Analysis -> Audio
# =====================================================

mic_icon = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="9" y="2.5" width="6" height="11" rx="3" />'
    '<path d="M5.5 11a6.5 6.5 0 0 0 13 0" /><path d="M12 17.5v4" /><path d="M8.5 21.5h7" />'
    '</svg>'
)
routing_icon = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<circle cx="5" cy="18" r="2" /><circle cx="12" cy="6" r="2" /><circle cx="19" cy="18" r="2" />'
    '<path d="M5 18 Q8 10 12 6" /><path d="M12 6 Q16 10 19 18" stroke-dasharray="2 3" opacity="0.55" />'
    '</svg>'
)
instructions_icon = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M4 15V10a5 5 0 0 1 5-5h7" /><path d="M13 2l3 3-3 3" />'
    '</svg>'
)
vision_icon = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M2 12c2.8-4.6 6.3-6.9 10-6.9s7.2 2.3 10 6.9c-2.8 4.6-6.3 6.9-10 6.9S4.8 16.6 2 12Z" />'
    '<circle cx="12" cy="12" r="2.6" />'
    '</svg>'
)
audio_icon = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M3 10v4h4l5 4V6L7 10H3Z" /><path d="M16.5 8.5a5 5 0 0 1 0 7" />'
    '</svg>'
)

st.markdown(
    '<div class="pipeline-wrap rise rise-4">'
    '<div class="pipeline">'
    f'<div class="pnode"><div class="pnode-badge">{mic_icon}</div><div class="pnode-label">VOICE<br>COMMAND</div></div>'
    '<div class="pconnector"><span class="flow-dot"></span></div>'
    f'<div class="pnode"><div class="pnode-badge">{routing_icon}</div><div class="pnode-label">ROUTING</div></div>'
    '<div class="pconnector"><span class="flow-dot"></span></div>'
    f'<div class="pnode"><div class="pnode-badge">{instructions_icon}</div><div class="pnode-label">INSTRUCTIONS</div></div>'
    '<div class="pconnector"><span class="flow-dot"></span></div>'
    f'<div class="pnode"><div class="pnode-badge">{vision_icon}</div><div class="pnode-label">SCENE<br>ANALYSIS</div></div>'
    '<div class="pconnector"><span class="flow-dot"></span></div>'
    f'<div class="pnode"><div class="pnode-badge">{audio_icon}</div><div class="pnode-label">AUDIO<br>GUIDANCE</div></div>'
    '</div>'
    '</div>',
    unsafe_allow_html=True
)


# =====================================================
# SECTION HEADING
# =====================================================

st.markdown(
    '<div class="section-eyebrow rise rise-5">SELECT A MODE</div>'
    '<div class="section-heading rise rise-5">Choose an Assistance Mode</div>',
    unsafe_allow_html=True
)


# =====================================================
# MODULE CARDS
# =====================================================

col1, col2 = st.columns(2, gap="large")

route_bg_svg = (
    '<svg class="card-bg" viewBox="0 0 190 190" fill="none" stroke="currentColor" '
    'stroke-width="1.4" style="color:var(--nav)">'
    '<path d="M0,150 C50,150 60,90 100,90 S150,40 190,40" stroke-dasharray="2 8" />'
    '<circle cx="0" cy="150" r="3" fill="var(--nav)" stroke="none" />'
    '<circle cx="100" cy="90" r="3" fill="var(--nav)" stroke="none" />'
    '<circle cx="190" cy="40" r="3" fill="var(--nav)" stroke="none" />'
    '</svg>'
)
radar_bg_svg = (
    '<svg class="card-bg" viewBox="0 0 190 190" fill="none" stroke="currentColor" '
    'stroke-width="1.4" style="color:var(--det)">'
    '<circle cx="160" cy="160" r="20" /><circle cx="160" cy="160" r="45" />'
    '<circle cx="160" cy="160" r="70" /><circle cx="160" cy="160" r="95" />'
    '</svg>'
)


# =====================================================
# INDOOR NAVIGATION MODULE
# =====================================================

with col1:

    indoor_card = (
        '<div class="module-card is-nav rise rise-6">'
        + route_bg_svg +
        '<div class="module-tag is-nav">NAVIGATION SYSTEM</div>'
        '<div class="module-icon-wrap is-nav">'
        '<svg class="module-icon is-nav" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="9" r="2.4" />'
        '<path d="M12 21c-4.2-4.4-7-8-7-11.2A7 7 0 0 1 19 9.8C19 13 16.2 16.6 12 21Z" />'
        '</svg>'
        '</div>'
        '<div class="module-title">Indoor Navigation</div>'
        '<div class="module-description">'
        'Navigate confidently through indoor environments using an '
        'intelligent shortest-path guidance system.'
        '</div>'
        '<div class="feature-list">'
        '<div class="feature-item"><span class="feature-dot is-nav"></span>Select your current location</div>'
        '<div class="feature-item"><span class="feature-dot is-nav"></span>Generate the shortest route</div>'
        '<div class="feature-item"><span class="feature-dot is-nav"></span>Receive voice-based guidance</div>'
        '</div>'
        '</div>'
    )

    st.markdown(indoor_card, unsafe_allow_html=True)

    if st.button("Start Indoor Navigation", use_container_width=True, key="open_navigation"):
        st.switch_page("pages/1_Indoor_Navigation.py")


# =====================================================
# LIVE OBSTACLE DETECTION MODULE
# =====================================================

with col2:

    obstacle_card = (
        '<div class="module-card is-det rise rise-6">'
        + radar_bg_svg +
        '<div class="module-tag is-det">VISION SYSTEM</div>'
        '<div class="module-icon-wrap is-det">'
        '<svg class="module-icon is-det" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M2 12c2.8-4.6 6.3-6.9 10-6.9s7.2 2.3 10 6.9c-2.8 4.6-6.3 6.9-10 6.9S4.8 16.6 2 12Z" />'
        '<circle cx="12" cy="12" r="3.1" />'
        '</svg>'
        '</div>'
        '<div class="module-title">Live Obstacle Detection</div>'
        '<div class="module-description">'
        'Detect surrounding obstacles in real time and receive '
        'immediate environmental awareness.'
        '</div>'
        '<div class="feature-list">'
        '<div class="feature-item"><span class="feature-dot is-det"></span>Detect objects in real time</div>'
        '<div class="feature-item"><span class="feature-dot is-det"></span>Understand object proximity</div>'
        '<div class="feature-item"><span class="feature-dot is-det"></span>Receive obstacle awareness alerts</div>'
        '</div>'
        '</div>'
    )

    st.markdown(obstacle_card, unsafe_allow_html=True)

    if st.button("Start Obstacle Detection", use_container_width=True, key="open_obstacle_detection"):
        st.switch_page("pages/2_Live_Obstacle_Detection.py")



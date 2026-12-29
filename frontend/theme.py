"""Smart SamadhanSathi — Architectural Black & Cream Editorial Design System.

Single source of truth for ALL UI styling across every screen.
Strict contrast: Obsidian Black (#111111) ink on Warm Cream (#F6F1E7) paper & Ivory Paper (#FFFDF8) cards.
Semantic status accents used sparingly: Emerald (verified), Crimson (urgent/blocked), Amber (warning).
"""
import streamlit as st

BLACK_CREAM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Libre+Baskerville:wght@400;700&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600&display=swap');

:root {
    --black: #111111;
    --ink: #1C1B18;
    --ink-soft: #4A463E;
    --ink-muted: #6B6559;
    --cream: #F6F1E7;
    --cream-deep: #EAE2D3;
    --ivory: #FFFDF8;
    --rule: #D6CEC0;
    --rule-strong: #111111;
    --ok-bg: #ECFDF3;
    --ok-fg: #14532D;
    --ok-bd: #86EFAC;
    --warn-bg: #FFFBEB;
    --warn-fg: #78350F;
    --warn-bd: #FCD34D;
    --err-bg: #FEF2F2;
    --err-fg: #7F1D1D;
    --err-bd: #FCA5A5;
}

/* Force crisp light ink across the entire app */
html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
    color: var(--black) !important;
}

[data-testid="stAppViewContainer"],
[data-testid="stMain"] {
    background-color: var(--cream) !important;
    color: var(--black) !important;
}

/* Hide Streamlit top chrome cleanly so nothing overlaps the black ribbon */
[data-testid="stHeader"] {
    background: var(--cream) !important;
    height: 0.75rem !important;
}
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {
    display: none !important;
}

[data-testid="stMainBlockContainer"] {
    max-width: 1180px !important;
    padding-top: 0.5rem !important;
    padding-bottom: 3.5rem !important;
    padding-left: 1.75rem !important;
    padding-right: 1.75rem !important;
}

/* Ensure ALL native Streamlit labels, captions, headings & markdown stay razor-black */
label, label p,
[data-testid="stWidgetLabel"] p,
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p,
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li,
[data-testid="stMarkdownContainer"] span,
h3, h4, h5, h6 {
    color: var(--ink) !important;
}

[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {
    color: var(--ink-soft) !important;
    font-size: 0.84rem !important;
}

h1, h2 {
    font-family: 'Libre Baskerville', Georgia, serif !important;
    color: var(--black) !important;
    letter-spacing: -0.02em;
}

code {
    font-family: 'JetBrains Mono', monospace !important;
    background: var(--cream-deep) !important;
    color: var(--black) !important;
    padding: 0.12rem 0.38rem !important;
    border-radius: 4px !important;
    font-size: 0.82em !important;
}

/* ---- Sidebar: Obsidian Black with Crisp Cream Text ---- */
[data-testid="stSidebar"] {
    background: var(--black) !important;
    border-right: 1px solid #2B2A27 !important;
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] span,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] label p,
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] h4 {
    color: var(--cream) !important;
}
[data-testid="stSidebar"] hr {
    border-color: #33312D !important;
}
[data-testid="stSidebar"] .stButton > button {
    background: #1E1D1A !important;
    color: var(--cream) !important;
    border: 1px solid #3D3A34 !important;
    border-radius: 6px !important;
    font-weight: 600 !important;
    font-size: 0.86rem !important;
}
[data-testid="stSidebar"] .stButton > button:hover {
    background: var(--cream) !important;
    color: var(--black) !important;
    border-color: var(--cream) !important;
}
[data-testid="stSidebar"] .stButton > button:hover p {
    color: var(--black) !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] {
    background: #171614 !important;
    border: 1px solid #2F2D28 !important;
    border-radius: 6px !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary,
[data-testid="stSidebar"] [data-testid="stExpander"] summary p {
    color: var(--cream) !important;
}
[data-testid="stSidebar"] [data-baseweb="select"] > div {
    background: #1E1D1A !important;
    border-color: #3D3A34 !important;
    color: var(--cream) !important;
}
[data-testid="stSidebar"] [data-baseweb="select"] span {
    color: var(--cream) !important;
}

/* ---- Form Inputs & Controls ---- */
input, textarea {
    background-color: var(--ivory) !important;
    color: var(--black) !important;
    border: 1.5px solid var(--ink) !important;
    border-radius: 6px !important;
    font-size: 0.94rem !important;
}
input:focus, textarea:focus {
    border-color: var(--black) !important;
    box-shadow: 0 0 0 2px rgba(17, 17, 17, 0.14) !important;
}
[data-testid="stTextInputRootElement"] {
    background: var(--ivory) !important;
    border: 1.5px solid var(--black) !important;
    border-radius: 6px !important;
}
[data-testid="stTextInputRootElement"] input {
    border: none !important;
    box-shadow: none !important;
    background: transparent !important;
}
[data-testid="stTextInputRootElement"] button {
    background: var(--black) !important;
    color: var(--cream) !important;
    border: none !important;
    border-radius: 0 4px 4px 0 !important;
}
[data-testid="stTextInputRootElement"] button svg {
    fill: var(--cream) !important;
    color: var(--cream) !important;
}
[data-baseweb="select"] > div {
    background-color: var(--ivory) !important;
    border: 1.5px solid var(--black) !important;
    border-radius: 6px !important;
    color: var(--black) !important;
}
[data-baseweb="select"] span,
[data-baseweb="select"] div {
    color: var(--black) !important;
}

/* ---- Buttons ---- */
.stButton > button[kind="primary"],
[data-testid="stFormSubmitButton"] button {
    background: var(--black) !important;
    color: var(--cream) !important;
    border: 1.5px solid var(--black) !important;
    border-radius: 6px !important;
    font-weight: 600 !important;
    min-height: 44px !important;
    letter-spacing: 0.01em !important;
    transition: all 0.18s ease !important;
    box-shadow: none !important;
}
.stButton > button[kind="primary"] p,
[data-testid="stFormSubmitButton"] button p {
    color: var(--cream) !important;
    font-weight: 600 !important;
}
.stButton > button[kind="primary"]:hover,
[data-testid="stFormSubmitButton"] button:hover {
    background: #2C2A26 !important;
    border-color: #2C2A26 !important;
    transform: translateY(-1px);
    box-shadow: 0 4px 12px rgba(17, 17, 17, 0.18) !important;
}

.stButton > button[kind="secondary"] {
    background: var(--ivory) !important;
    color: var(--black) !important;
    border: 1.5px solid var(--black) !important;
    border-radius: 6px !important;
    font-weight: 600 !important;
    min-height: 42px !important;
    transition: all 0.18s ease !important;
}
.stButton > button[kind="secondary"] p {
    color: var(--black) !important;
    font-weight: 600 !important;
}
.stButton > button[kind="secondary"]:hover {
    background: var(--cream-deep) !important;
    border-color: var(--black) !important;
}

/* ---- Tabs: Sharp Editorial Underline ---- */
[data-baseweb="tab-list"] {
    gap: 1.25rem !important;
    border-bottom: 1.5px solid var(--rule) !important;
    margin-bottom: 1rem !important;
}
button[role="tab"] {
    background: transparent !important;
    color: var(--ink-muted) !important;
    font-weight: 600 !important;
    font-size: 0.92rem !important;
    padding: 0.65rem 0.25rem !important;
    border: none !important;
}
button[role="tab"] p {
    color: var(--ink-muted) !important;
    font-weight: 600 !important;
}
button[role="tab"][aria-selected="true"] {
    color: var(--black) !important;
    border-bottom: 2.5px solid var(--black) !important;
}
button[role="tab"][aria-selected="true"] p {
    color: var(--black) !important;
    font-weight: 700 !important;
}
[data-baseweb="tab-highlight"] {
    background-color: var(--black) !important;
}

/* ---- Bordered Cards & Expanders ---- */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--ivory) !important;
    border: 1.5px solid var(--black) !important;
    border-radius: 8px !important;
    box-shadow: 4px 4px 0px rgba(17, 17, 17, 0.08) !important;
}
[data-testid="stExpander"] {
    background: var(--ivory) !important;
    border: 1px solid var(--rule) !important;
    border-radius: 8px !important;
}
[data-testid="stExpander"] summary p {
    color: var(--black) !important;
    font-weight: 600 !important;
}

/* ---- Metrics ---- */
[data-testid="stMetric"] {
    background: var(--ivory) !important;
    border: 1px solid var(--black) !important;
    border-top: 4px solid var(--black) !important;
    border-radius: 6px !important;
    padding: 12px 14px !important;
}
[data-testid="stMetricLabel"] p {
    color: var(--ink-soft) !important;
    font-size: 0.72rem !important;
    font-weight: 700 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.06em !important;
}
[data-testid="stMetricValue"] {
    font-family: 'Libre Baskerville', Georgia, serif !important;
    color: var(--black) !important;
    font-size: 1.55rem !important;
}

/* ---- Custom Editorial Components ---- */
.bc-topbar {
    width: 100vw;
    margin-left: calc(50% - 50vw);
    background: var(--black);
    color: var(--cream);
    padding: 8px 24px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    text-align: center;
    border-bottom: 1px solid #2A2926;
}

.bc-brand-wrap {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 14px 0 10px 0;
}
.bc-monogram {
    width: 44px;
    height: 44px;
    background: var(--black);
    color: var(--cream);
    border-radius: 4px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: 'Libre Baskerville', Georgia, serif;
    font-size: 21px;
    font-weight: 700;
    flex-shrink: 0;
}
.bc-brand-name {
    font-family: 'Libre Baskerville', Georgia, serif;
    font-size: 20px;
    font-weight: 700;
    color: var(--black);
    line-height: 1.1;
}
.bc-brand-sub {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--ink-muted);
    margin-top: 3px;
}

.bc-rule {
    border: 0;
    border-top: 2px solid var(--black);
    margin: 2px 0 22px 0;
}

/* Monumental Editorial Hero */
.bc-hero {
    background: var(--black);
    color: var(--cream);
    border-radius: 8px;
    padding: 46px 40px;
    margin: 6px 0 32px 0;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    border: 1.5px solid var(--black);
    box-shadow: 8px 8px 0px #DED6C6;
}
.bc-kicker {
    display: inline-block;
    border: 1px solid rgba(246, 241, 231, 0.35);
    color: #E3DAC8;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    padding: 5px 12px;
    border-radius: 2px;
    margin-bottom: 18px;
}
.bc-hero h1 {
    font-family: 'Libre Baskerville', Georgia, serif !important;
    color: var(--cream) !important;
    font-size: 40px;
    font-weight: 700;
    line-height: 1.18;
    margin: 0 0 14px 0 !important;
    max-width: 780px;
}
.bc-hero p {
    color: #D9D1C1 !important;
    font-size: 15px;
    line-height: 1.7;
    max-width: 680px;
    margin: 0 !important;
}

.bc-hero-meta {
    display: flex;
    gap: 28px;
    margin-top: 26px;
    padding-top: 18px;
    border-top: 1px solid rgba(246, 241, 231, 0.18);
    width: 100%;
    flex-wrap: wrap;
}
.bc-hero-stat b {
    display: block;
    font-family: 'Libre Baskerville', Georgia, serif;
    font-size: 20px;
    color: var(--cream);
}
.bc-hero-stat span {
    font-size: 11px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #B8AF9E;
}

/* Sub-page Black Editorial Banner */
.bc-page-banner {
    background: var(--black);
    color: var(--cream);
    border-radius: 8px;
    padding: 24px 30px;
    margin: 6px 0 22px 0;
    box-shadow: 6px 6px 0px #DED6C6;
}
.bc-page-tag {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: #C9BFA9;
    margin-bottom: 6px;
}
.bc-page-banner h2 {
    font-family: 'Libre Baskerville', Georgia, serif !important;
    color: var(--cream) !important;
    font-size: 28px !important;
    margin: 0 0 6px 0 !important;
    line-height: 1.2 !important;
}
.bc-page-banner p {
    color: #D9D1C1 !important;
    font-size: 13.5px !important;
    margin: 0 !important;
}

/* Section Headers */
.bc-section-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    border-bottom: 2px solid var(--black);
    padding-bottom: 8px;
    margin: 18px 0 18px 0;
}
.bc-section-head h3 {
    font-family: 'Libre Baskerville', Georgia, serif !important;
    font-size: 20px !important;
    color: var(--black) !important;
    margin: 0 !important;
}
.bc-section-head span {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--ink-muted);
}

/* Shutter Portal Tiles & Animated Drawer */
@keyframes bcShutterSlide {
    from { opacity: 0; transform: translateY(-10px); }
    to   { opacity: 1; transform: translateY(0); }
}
.bc-portal-tile {
    background: var(--ivory);
    border: 1.5px solid var(--black);
    border-radius: 8px;
    padding: 24px 24px 18px 24px;
    margin-bottom: 8px;
    box-shadow: 5px 5px 0px #DED6C6;
    transition: all 0.2s ease;
}
.bc-portal-tile.is-open {
    background: var(--black);
    color: var(--cream);
    box-shadow: 5px 5px 0px #B8B0A0;
}
.bc-portal-num {
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.1em;
    color: var(--ink-muted);
    margin-bottom: 10px;
}
.bc-portal-tile.is-open .bc-portal-num { color: #B8AF9E; }
.bc-portal-title {
    font-family: 'Libre Baskerville', Georgia, serif;
    font-size: 22px;
    font-weight: 700;
    color: var(--black);
    margin: 0 0 6px 0;
}
.bc-portal-tile.is-open .bc-portal-title { color: var(--cream); }
.bc-portal-desc {
    font-size: 13.5px;
    line-height: 1.55;
    color: var(--ink-soft);
    min-height: 44px;
}
.bc-portal-tile.is-open .bc-portal-desc { color: #D9D1C1; }

.bc-shutter-bar {
    background: var(--ivory);
    border: 1.5px solid var(--black);
    border-top: 5px solid var(--black);
    border-radius: 8px;
    padding: 14px 20px;
    margin: 14px 0 8px 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    animation: bcShutterSlide 0.25s ease-out;
}
.bc-shutter-bar strong {
    font-family: 'Libre Baskerville', Georgia, serif;
    font-size: 16px;
    color: var(--black);
}
.bc-shutter-bar span {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--ink-muted);
}

/* KPI Grid for Officer Dashboard */
.bc-kpi-grid {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 12px;
    margin: 14px 0 20px 0;
}
.bc-kpi {
    background: var(--ivory);
    border: 1.5px solid var(--black);
    border-radius: 6px;
    padding: 14px 16px;
    box-shadow: 3px 3px 0px #DED6C6;
}
.bc-kpi.dark {
    background: var(--black);
    color: var(--cream);
}
.bc-kpi-label {
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--ink-muted);
}
.bc-kpi.dark .bc-kpi-label { color: #C9BFA9; }
.bc-kpi-val {
    font-family: 'Libre Baskerville', Georgia, serif;
    font-size: 28px;
    font-weight: 700;
    color: var(--black);
    margin-top: 4px;
}
.bc-kpi.dark .bc-kpi-val { color: var(--cream); }

/* 4-Pillar Editorial Capabilities Strip */
.bc-pillars {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 14px;
    margin: 14px 0 28px 0;
}
.bc-pillar {
    background: var(--ivory);
    border: 1px solid var(--rule);
    border-top: 3px solid var(--black);
    border-radius: 6px;
    padding: 18px 16px;
}
.bc-pillar-idx {
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    font-weight: 600;
    color: var(--ink-muted);
    margin-bottom: 6px;
}
.bc-pillar h4 {
    font-family: 'Libre Baskerville', Georgia, serif !important;
    font-size: 14.5px !important;
    color: var(--black) !important;
    margin: 0 0 6px 0 !important;
}
.bc-pillar p {
    font-size: 12.5px !important;
    line-height: 1.55 !important;
    color: var(--ink-soft) !important;
    margin: 0 !important;
}

/* Footer */
.bc-footer {
    width: 100vw;
    margin-left: calc(50% - 50vw);
    margin-top: 52px;
    background: var(--black);
    color: #C9BFA9;
    padding: 30px 24px;
    text-align: center;
    font-size: 12px;
    line-height: 1.9;
}
.bc-footer b {
    font-family: 'Libre Baskerville', Georgia, serif;
    color: var(--cream);
    font-size: 15px;
    letter-spacing: 0.02em;
}

@media (max-width: 820px) {
    .bc-hero { padding: 30px 22px; }
    .bc-hero h1 { font-size: 28px; }
    .bc-kpi-grid { grid-template-columns: repeat(2, 1fr); }
    .bc-pillars { grid-template-columns: repeat(2, 1fr); }
}
</style>
"""


def inject_theme():
    """Apply the unified Obsidian Black & Warm Cream editorial theme."""
    st.html(BLACK_CREAM_CSS)


def render_html(code: str):
    """Strip indentation/blank lines so Markdown never treats HTML as a code block."""
    clean = "\n".join(line.strip() for line in code.splitlines() if line.strip())
    st.markdown(clean, unsafe_allow_html=True)


def render_topbar(text: str = "GOVERNMENT OF MAHARASHTRA · PUBLIC GRIEVANCE REDRESSAL PORTAL"):
    render_html(f'<div class="bc-topbar">{text}</div>')


def render_page_banner(tag: str, title: str, subtitle: str):
    render_html(
        f"""
        <div class="bc-page-banner">
            <div class="bc-page-tag">{tag}</div>
            <h2>{title}</h2>
            <p>{subtitle}</p>
        </div>
        """
    )


def render_section_head(title: str, right_label: str = ""):
    render_html(
        f"""
        <div class="bc-section-head">
            <h3>{title}</h3>
            <span>{right_label}</span>
        </div>
        """
    )


def render_footer(title: str, about: str, links: str, tag: str):
    render_html(
        f"""
        <div class="bc-footer">
            <b>{title}</b><br>
            {about}<br>
            {links}<br>
            <span style="color:#8F8778;">{tag}</span>
        </div>
        """
    )

"""Shared rich Cream + Royal Navy + Saffron Gold + Forest Emerald Indian Government UI theme."""
import streamlit as st

GLOBAL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Serif:wght@600;700;800&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root {
    --cream-bg: #FAF5E9;
    --cream-deep: #F2E9D5;
    --ivory-card: #FFFCF6;
    --sand-border: #DDD0B6;
    --sand-strong: #C9B796;
    --navy-950: #0E1D3A;
    --navy-900: #14274E;
    --navy-800: #1E3A6E;
    --navy-100: #E8EEF8;
    --gold-600: #B4690E;
    --gold-500: #C87D20;
    --gold-100: #FDF3DF;
    --emerald-800: #14532D;
    --emerald-700: #1B6B4D;
    --emerald-100: #E7F4EE;
    --burgundy-800: #7F1D1D;
    --burgundy-100: #FCEAEA;
    --ink: #1F2430;
    --muted: #5A5346;
}

/* Global canvas & typography */
html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
    color: var(--ink);
}
[data-testid="stAppViewContainer"] {
    background: radial-gradient(circle at 12% 8%, #FDF9F0 0%, #FAF5E9 55%, #F2E9D5 100%) !important;
}
[data-testid="stHeader"] {
    background: transparent !important;
}
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #14274E 0%, #0E1D3A 100%) !important;
    border-right: 3px solid var(--gold-500);
}
[data-testid="stSidebar"] * {
    color: #F4EFE3 !important;
}
[data-testid="stSidebar"] .stButton > button {
    background: rgba(255, 252, 246, 0.12) !important;
    border: 1px solid rgba(200, 125, 32, 0.55) !important;
    color: #FFFCF6 !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
}
[data-testid="stSidebar"] .stButton > button:hover {
    background: rgba(200, 125, 32, 0.30) !important;
    border-color: #EAB308 !important;
}
[data-testid="stSidebar"] [data-testid="stExpander"] {
    background: rgba(255, 252, 246, 0.06) !important;
    border: 1px solid rgba(221, 208, 182, 0.25) !important;
    border-radius: 8px !important;
}
[data-testid="stSidebar"] hr {
    border-color: rgba(200, 125, 32, 0.35) !important;
}
[data-testid="stSidebar"] [data-baseweb="select"] > div {
    background: rgba(255, 252, 246, 0.10) !important;
    border-color: rgba(221, 208, 182, 0.4) !important;
}

/* Main container width */
[data-testid="stMainBlockContainer"] {
    max-width: 1220px;
    padding-top: 0.4rem !important;
    padding-bottom: 3rem !important;
}

/* Serif headings */
.gov-serif, h1, h2 {
    font-family: 'Noto Serif', Georgia, serif !important;
    color: var(--navy-900);
}

/* Official Top Utility Strip + Tricolor */
.gov-ribbon, .gov-tricolor {
    width: 100vw;
    margin-left: calc(50% - 50vw);
}
.gov-ribbon {
    background: var(--navy-950);
    color: #EFE6D2;
    padding: 7px 22px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.55px;
    text-align: center;
    text-transform: uppercase;
}
.gov-tricolor {
    height: 4px;
    background: linear-gradient(to right, #FF9933 0% 33.33%, #FFFFFF 33.33% 66.66%, #138808 66.66% 100%);
    box-shadow: 0 1px 4px rgba(20, 39, 78, 0.20);
}

/* Brand Crest Header */
.gov-crest-bar {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 12px 0 8px 0;
}
.gov-emblem {
    width: 50px;
    height: 50px;
    border-radius: 50%;
    background: linear-gradient(145deg, var(--navy-900), var(--navy-800));
    border: 2.5px solid var(--gold-500);
    color: #FDF3DF;
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: 'Noto Serif', serif;
    font-size: 22px;
    font-weight: 800;
    box-shadow: 0 4px 12px rgba(20, 39, 78, 0.22);
    flex-shrink: 0;
}
.gov-brand-title {
    font-family: 'Noto Serif', serif;
    font-size: 20px;
    font-weight: 800;
    color: var(--navy-900);
    line-height: 1.15;
}
.gov-brand-sub {
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 1px;
    color: var(--gold-600);
    text-transform: uppercase;
    margin-top: 2px;
}

/* Hero Banner */
.gov-hero {
    background: linear-gradient(125deg, #0E1D3A 0%, #14274E 55%, #1E3A6E 100%);
    border-radius: 16px;
    padding: 38px 28px;
    text-align: center;
    margin: 14px 0 26px 0;
    border: 1px solid rgba(200, 125, 32, 0.45);
    border-bottom: 5px solid var(--gold-500);
    box-shadow: 0 14px 36px rgba(20, 39, 78, 0.18);
    position: relative;
}
.gov-hero-badge {
    display: inline-block;
    background: rgba(200, 125, 32, 0.18);
    border: 1px solid rgba(234, 179, 8, 0.55);
    color: #FDE7B8;
    padding: 5px 15px;
    border-radius: 999px;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 1.1px;
    text-transform: uppercase;
    margin-bottom: 14px;
}
.gov-hero h1 {
    color: #FFFCF6 !important;
    font-family: 'Noto Serif', serif !important;
    font-size: 38px;
    font-weight: 800;
    margin: 0 0 10px 0 !important;
    letter-spacing: -0.3px;
}
.gov-hero p {
    color: #E7DEC9;
    font-size: 14.5px;
    line-height: 1.7;
    max-width: 760px;
    margin: 0 auto;
}

/* Section Headers */
.gov-section-title {
    font-family: 'Noto Serif', serif;
    font-size: 24px;
    font-weight: 800;
    color: var(--navy-900);
    text-align: center;
    margin: 6px 0 4px 0;
}
.gov-section-rule {
    width: 76px;
    height: 3px;
    background: linear-gradient(90deg, var(--gold-500), var(--emerald-700));
    border-radius: 4px;
    margin: 8px auto 10px auto;
}
.gov-section-sub {
    color: var(--muted);
    font-size: 13.5px;
    text-align: center;
    margin-bottom: 20px;
}

/* Animated Shutter Panel */
@keyframes shutterOpen {
    from { opacity: 0; transform: translateY(-10px); }
    to   { opacity: 1; transform: translateY(0); }
}
.shutter-panel {
    background: var(--ivory-card);
    border: 1px solid var(--sand-border);
    border-radius: 14px;
    padding: 20px 22px;
    box-shadow: 0 10px 28px rgba(20, 39, 78, 0.08);
    animation: shutterOpen 0.28s ease-out;
    margin-top: 8px;
}
.shutter-citizen { border-top: 5px solid var(--navy-900); }
.shutter-officer { border-top: 5px solid var(--emerald-700); }
.shutter-admin   { border-top: 5px solid var(--burgundy-800); }

.shutter-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 10px;
    margin-bottom: 12px;
    border-bottom: 1px dashed var(--sand-strong);
}
.shutter-pill {
    display: inline-block;
    padding: 4px 11px;
    border-radius: 6px;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.7px;
    text-transform: uppercase;
}
.pill-navy     { background: var(--navy-100); color: var(--navy-900); }
.pill-emerald  { background: var(--emerald-100); color: var(--emerald-800); }
.pill-burgundy { background: var(--burgundy-100); color: var(--burgundy-800); }
.pill-gold     { background: var(--gold-100); color: var(--gold-600); }

/* Shutter Trigger Tiles */
.shutter-card-preview {
    background: var(--ivory-card);
    border: 1.5px solid var(--sand-border);
    border-radius: 14px;
    padding: 20px 22px 14px 22px;
    box-shadow: 0 6px 20px rgba(20, 39, 78, 0.06);
    margin-bottom: 8px;
}
.shutter-card-preview.navy-accent { border-top: 5px solid var(--navy-900); }
.shutter-card-preview.emerald-accent { border-top: 5px solid var(--emerald-700); }
.shutter-card-preview.active-card {
    background: #FFF8E7;
    border-color: var(--gold-500);
    box-shadow: 0 10px 26px rgba(180, 105, 14, 0.14);
}
.shutter-title {
    font-family: 'Noto Serif', serif;
    font-size: 20px;
    font-weight: 800;
    color: var(--navy-900);
    margin: 6px 0 4px 0;
}
.shutter-desc {
    color: var(--muted);
    font-size: 13px;
    line-height: 1.55;
    min-height: 40px;
}

/* KPI / Stat Strip */
.gov-stats-grid {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 12px;
    margin: 14px 0 18px 0;
}
.gov-stat-card {
    background: var(--ivory-card);
    border: 1px solid var(--sand-border);
    border-top: 4px solid var(--navy-900);
    border-radius: 12px;
    padding: 12px 16px;
    box-shadow: 0 4px 14px rgba(20, 39, 78, 0.05);
}
.gov-stat-card.gold    { border-top-color: var(--gold-500); }
.gov-stat-card.emerald { border-top-color: var(--emerald-700); }
.gov-stat-card.danger  { border-top-color: var(--burgundy-800); }
.gov-stat-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    text-transform: uppercase;
    color: var(--muted);
}
.gov-stat-value {
    font-family: 'Noto Serif', serif;
    font-size: 26px;
    font-weight: 800;
    color: var(--navy-900);
    margin-top: 2px;
}

/* Service Charter Feature Grid */
.charter-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 14px;
    margin: 22px 0;
}
.charter-card {
    background: var(--ivory-card);
    border: 1px solid var(--sand-border);
    border-bottom: 3px solid var(--gold-500);
    border-radius: 12px;
    padding: 16px 16px;
    box-shadow: 0 4px 14px rgba(20, 39, 78, 0.05);
}
.charter-card h4 {
    font-family: 'Noto Serif', serif;
    font-size: 14.5px;
    color: var(--navy-900);
    margin: 6px 0 4px 0;
}
.charter-card p {
    font-size: 12px;
    color: var(--muted);
    line-height: 1.5;
    margin: 0;
}

/* Streamlit Buttons, Tabs & Containers on Cream Background */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--ivory-card) !important;
    border: 1px solid var(--sand-border) !important;
    border-radius: 13px !important;
    box-shadow: 0 6px 20px rgba(20, 39, 78, 0.06) !important;
}
button[kind="primary"], [data-testid="stFormSubmitButton"] button {
    background: linear-gradient(135deg, var(--navy-900), var(--navy-800)) !important;
    border: 1px solid var(--gold-500) !important;
    color: #FFFCF6 !important;
    border-radius: 8px !important;
    font-weight: 700 !important;
    min-height: 40px !important;
    box-shadow: 0 3px 10px rgba(20, 39, 78, 0.16) !important;
}
button[kind="primary"]:hover, [data-testid="stFormSubmitButton"] button:hover {
    background: linear-gradient(135deg, var(--navy-800), var(--emerald-700)) !important;
    border-color: var(--gold-500) !important;
}
button[kind="secondary"] {
    background: var(--ivory-card) !important;
    border: 1px solid var(--sand-strong) !important;
    color: var(--navy-900) !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    min-height: 38px !important;
}
button[kind="secondary"]:hover {
    background: var(--gold-100) !important;
    border-color: var(--gold-500) !important;
}

/* Tabs */
button[role="tab"] {
    font-weight: 700 !important;
    color: var(--muted) !important;
    font-size: 13.5px !important;
}
button[role="tab"][aria-selected="true"] {
    color: var(--navy-900) !important;
    border-bottom: 3px solid var(--gold-500) !important;
}

/* Inputs */
input, textarea, [data-baseweb="select"] > div {
    background-color: #FFFFFF !important;
    border-color: var(--sand-strong) !important;
    color: var(--ink) !important;
    border-radius: 8px !important;
}

/* Top bar banner for sub-pages */
.page-banner {
    background: linear-gradient(120deg, #0E1D3A 0%, #14274E 65%, #1B6B4D 100%);
    border-radius: 14px;
    padding: 20px 26px;
    color: #FFFCF6;
    border-bottom: 4px solid var(--gold-500);
    box-shadow: 0 10px 26px rgba(20, 39, 78, 0.14);
    margin: 12px 0 18px 0;
}
.page-banner h2 {
    margin: 0 0 4px 0 !important;
    color: #FFFCF6 !important;
    font-size: 26px !important;
}
.page-banner p {
    margin: 0;
    color: #E7DEC9;
    font-size: 13px;
}

.page-banner.burgundy {
    background: linear-gradient(120deg, #3B0D0D 0%, #7F1D1D 60%, #14274E 100%);
}

/* Metrics */
[data-testid="stMetric"] {
    background: var(--ivory-card);
    border: 1px solid var(--sand-border);
    border-top: 3px solid var(--gold-500);
    border-radius: 10px;
    padding: 10px 14px;
    box-shadow: 0 3px 10px rgba(20, 39, 78, 0.04);
}
[data-testid="stMetricLabel"] {
    color: var(--muted) !important;
    font-weight: 700 !important;
}
[data-testid="stMetricValue"] {
    font-family: 'Noto Serif', serif !important;
    color: var(--navy-900) !important;
}

/* Footer */
.gov-footer {
    background: var(--navy-950);
    color: #DDD2BA;
    border-top: 4px solid var(--gold-500);
    width: 100vw;
    margin-left: calc(50% - 50vw);
    margin-top: 44px;
    padding: 26px 24px 22px 24px;
    text-align: center;
    font-size: 12px;
    line-height: 1.9;
}
.gov-footer b { color: #FFFCF6; font-family: 'Noto Serif', serif; font-size: 14px; }

@media (max-width: 820px) {
    .gov-stats-grid { grid-template-columns: repeat(2, 1fr); }
    .charter-grid { grid-template-columns: repeat(2, 1fr); }
    .gov-hero h1 { font-size: 28px; }
}
</style>
"""


def inject_theme():
    """Apply the unified warm-cream, royal-navy, saffron-gold, and emerald theme."""
    st.html(GLOBAL_CSS)


def render_html(code: str):
    """Strip indentation/blank lines so Streamlit Markdown never renders HTML as a code block."""
    clean = "\n".join(line.strip() for line in code.splitlines() if line.strip())
    st.markdown(clean, unsafe_allow_html=True)


def render_gov_ribbon(strip_text: str):
    render_html(
        f"""
        <div class="gov-ribbon">{strip_text}</div>
        <div class="gov-tricolor"></div>
        """
    )


def render_page_banner(title: str, subtitle: str, variant: str = ""):
    cls = f"page-banner {variant}".strip()
    render_html(
        f"""
        <div class="{cls}">
            <h2>{title}</h2>
            <p>{subtitle}</p>
        </div>
        """
    )


def render_footer(title: str, about: str, links: str, tag: str):
    render_html(
        f"""
        <div class="gov-footer">
            <b>{title}</b><br>
            {about}<br>
            {links}<br>
            <span style="color:#B7A88D;">{tag} · Government-inspired Digital Public Grievance Initiative</span>
        </div>
        """
    )

"""
Look of the whole app: one dark "glacial" theme (colours in .streamlit/config.toml, extra CSS
here) on every page, plus a header per provider (badge, title, tagline). The provider's own
colour only tints its badge and the header edge; buttons and accents are the same everywhere.
Badges are neutral monograms drawn here, not the providers' trademarked logos.
"""
import html

import streamlit as st

APP_NAME = "Earth Imagery Toolkit"
APP_VERSION = "1.0.0"
REPO_URL = "https://github.com/anurag-tm/earth-downloader-toolkit"
AUTHOR = "Anurag Sharma"
AUTHOR_GH = "anurag-tm"
AUTHOR_URL = "https://github.com/anurag-tm"
ACC = "#46d9e6"            # glacial cyan accent (same as the Lake 3D viewer)
ACC_INK = "#04161a"        # text on the accent


def badge_svg(p, size=52):
    text = html.escape(p.monogram)
    fs = 20 if len(p.monogram) <= 2 else (15 if len(p.monogram) == 3 else 12)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 52 52" '
            f'role="img" aria-label="{html.escape(p.name)}">'
            f'<rect width="52" height="52" rx="12" fill="{p.accent}"/>'
            f'<rect x=".5" y=".5" width="51" height="51" rx="11.5" fill="none" stroke="#fff" stroke-opacity=".18"/>'
            f'<circle cx="41" cy="11" r="3" fill="#fff" opacity=".85"/>'
            f'<path d="M30 15 Q41 11 44 22" stroke="#fff" stroke-width="1.6" fill="none" opacity=".7"/>'
            f'<text x="26" y="{31 + fs * 0.12:.1f}" text-anchor="middle" font-family="Manrope,Segoe UI,Arial,sans-serif" '
            f'font-weight="800" font-size="{fs}" fill="#fff">{text}</text></svg>')


def page_config(p=None):
    """Window title + tab icon (the provider's, or the app's on the start page). Must run first."""
    if p is None:
        st.set_page_config(page_title=APP_NAME, page_icon="🌍", layout="wide")
    else:
        st.set_page_config(page_title=f"{p.app_title} · {APP_NAME}", page_icon=p.icon, layout="wide")


CSS = f"""<style>
.stApp {{ background: radial-gradient(120% 70% at 62% -8%, #15212a 0, #0b1014 52%, #06080a 100%) fixed; }}
header[data-testid="stHeader"] {{ background: transparent; }}
section[data-testid="stSidebar"] {{ border-right: 1px solid rgba(255,255,255,.07); }}
section[data-testid="stSidebar"] > div {{ background: linear-gradient(180deg, rgba(70,217,230,.05), transparent 220px); }}
h1, h2, h3 {{ letter-spacing: -.015em; }}
h1 {{ font-weight: 800 !important; }}
.block-container {{ padding-top: 2.4rem; }}
/* buttons: cyan primary with dark text, quiet glass secondary */
div.stButton > button[kind="primary"], div.stDownloadButton > button[kind="primary"],
div.stFormSubmitButton > button[kind="primary"], a[data-testid="stPageLink-NavLink"]:focus {{
  background: {ACC}; border-color: {ACC}; color: {ACC_INK}; font-weight: 700; }}
div.stButton > button[kind="primary"]:hover, div.stDownloadButton > button[kind="primary"]:hover,
div.stFormSubmitButton > button[kind="primary"]:hover {{ background: #74ecf4; border-color: #74ecf4; color: {ACC_INK}; }}
div.stButton > button[kind="secondary"], div.stDownloadButton > button[kind="secondary"],
div.stFormSubmitButton > button[kind="secondary"] {{
  background: rgba(255,255,255,.045); border-color: rgba(255,255,255,.14); }}
div.stButton > button[kind="secondary"]:hover, div.stDownloadButton > button[kind="secondary"]:hover {{
  border-color: {ACC}; color: #fff; background: rgba(70,217,230,.08); }}
/* glass panels */
div[data-testid="stExpander"] details {{ background: rgba(13,18,22,.72); border: 1px solid rgba(255,255,255,.10);
  border-radius: 12px; backdrop-filter: blur(10px); }}
div[data-testid="stExpander"] summary:hover {{ color: {ACC}; }}
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > div[data-testid="stVerticalBlock"]),
div[data-testid="stForm"] {{ background: rgba(13,18,22,.55); border-color: rgba(255,255,255,.10) !important; }}
div[data-testid="stMetric"] {{ background: rgba(255,255,255,.035); border: 1px solid rgba(255,255,255,.08);
  border-radius: 12px; padding: 10px 14px; }}
div[data-testid="stMetricValue"] {{ font-family: "JetBrains Mono", monospace; font-weight: 500; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; border-bottom: 1px solid rgba(255,255,255,.08); }}
.stTabs [data-baseweb="tab"] {{ padding: 6px 12px; border-radius: 8px 8px 0 0; }}
.stTabs [aria-selected="true"] {{ color: #fff; background: rgba(255,255,255,.05); }}
div[data-testid="stProgress"] div[role="progressbar"] > div > div {{ background: linear-gradient(90deg, #2fb6c4, {ACC}); }}
div[data-testid="stCaptionContainer"] {{ color: #b4c0c4; }}
code {{ font-family: "JetBrains Mono", monospace; }}
iframe {{ border-radius: 12px; }}
/* provider header */
.sd-head {{ display:flex; gap:16px; align-items:center; padding:14px 18px; margin:-6px 0 18px 0;
  border-radius:14px; border:1px solid rgba(255,255,255,.10); border-left:3px solid var(--brand);
  background: linear-gradient(100deg, rgba(255,255,255,.06), rgba(255,255,255,.015) 60%);
  box-shadow: 0 10px 30px rgba(0,0,0,.25); backdrop-filter: blur(12px); }}
.sd-head h1 {{ font-size:1.6rem; line-height:1.15; margin:0; padding:0; color:#fff; }}
.sd-head .sd-tag {{ margin:3px 0 0 0; color:#d6e0e3; font-size:.95rem; }}
.sd-head .sd-credit {{ margin:5px 0 0 0; color:#8d9ba0; font-size:.74rem; }}
.sd-kick {{ font: 600 .66rem/1 "JetBrains Mono", monospace; letter-spacing:.12em; text-transform:uppercase;
  color:{ACC}; margin:0 0 6px 0; }}
/* start page */
.sd-hero {{ padding: 18px 0 6px 0; }}
.sd-hero h1, .sd-hero h1 span {{ font-size: clamp(1.7rem, 3.3vw, 2.6rem); line-height: 1.04; margin: 0; color:#fff; }}
.sd-hero h1 .acc {{ color: {ACC}; font-weight: inherit; }}
.sd-hero p {{ color:#c4cfd2; font-size:.94rem; max-width: 700px; margin: 10px 0 0 0; }}
.sd-card {{ display:flex; gap:12px; align-items:flex-start; }}
.sd-card b {{ display:block; color:#fff; font-size:1.02rem; }}
.sd-card small {{ display:block; color:#b4c0c4; font-size:.84rem; line-height:1.4; margin-top:2px; }}
.sd-chips {{ margin: 8px 0 2px 0; display:flex; flex-wrap:wrap; gap:5px; }}
.sd-chips span {{ font: 500 .7rem "JetBrains Mono", monospace; color:#d6e0e3; padding:2px 7px; border-radius:999px;
  background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.09); }}
.sd-sec {{ font: 600 .68rem/1 "JetBrains Mono", monospace; letter-spacing:.12em; text-transform:uppercase;
  color:#8d9ba0; margin: 20px 0 8px 0; }}
.sd-by {{ display:inline-block; margin: 30px 0 8px 0; padding: 9px 13px; border-radius: 12px; color:#c4cfd2; font-size:.8rem;
  background: rgba(1,4,10,.62); border: 1px solid rgba(255,255,255,.08); backdrop-filter: blur(8px); }}
.sd-hero h1, .sd-hero p, .sd-kick, .sd-sec {{ text-shadow: 0 0 18px rgba(0,0,0,.95), 0 0 6px rgba(0,0,0,.9); }}
.sd-by b {{ color:#fff; }} .sd-by a {{ color:{ACC}; text-decoration:none; }} .sd-by a:hover {{ text-decoration:underline; }}
.sd-by span {{ display:block; margin-top:4px; color:#7f8d92; font-size:.78rem; }}
/* start page: the moving sky sits behind everything */
.stMainBlockContainer {{ position: relative; z-index: 0; }}
.st-key-sky {{ position: fixed !important; inset: 0; z-index: -1; pointer-events: none; }}
.st-key-sky iframe {{ position: fixed; inset: 0; width: 100vw !important; height: 100vh !important; border-radius: 0; }}
body:has(div[role="dialog"]) .st-key-sky {{ display: none; }}
</style>"""


def theme():
    """Shared CSS for every page (call once per run, after page_config)."""
    st.markdown(CSS, unsafe_allow_html=True)


def header(p):
    """Header of a provider / tool page."""
    st.markdown(
        f"""<div class="sd-head" style="--brand:{p.accent}">{badge_svg(p)}<div>
<h1>{html.escape(p.app_title)}</h1>
<p class="sd-tag">{html.escape(p.tagline)}</p>
<p class="sd-credit">{html.escape(p.credit)}</p></div></div>""",
        unsafe_allow_html=True)


def footer_caption(p=None):
    login = f" · Login: {p.login}" if p is not None else ""
    return (f"{APP_NAME} v{APP_VERSION} · [Help & updates]({REPO_URL}){login}  \n"
            f"Made by {AUTHOR} · [GitHub @{AUTHOR_GH}]({AUTHOR_URL})")

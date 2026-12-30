"""Start page: what the toolkit does, a small icon per provider / tool, and a moving sky behind it."""
import html
import inspect
import os
from urllib.parse import quote

import streamlit as st

from core import branding, logins, registry

SKY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sky.html")


def _sky():
    """Animated background (stars that follow the mouse, rockets, satellites), behind the page."""
    try:
        doc = open(SKY, encoding="utf-8").read()
    except OSError:
        return
    with st.container(key="sky"):
        if hasattr(st, "iframe"):
            st.iframe(doc, height=10)
        else:
            import streamlit.components.v1 as components
            components.html(doc, height=10)


def _icon_css(ps, size=52):
    sel = 'div[class*="st-key-home_"]:not(.st-key-home_last):not(.st-key-home_tool) button'
    rules = []
    for p in ps:
        svg = quote(branding.badge_svg(p, 52))
        rules.append(f'.st-key-home_{p.id} button{{background:url("data:image/svg+xml,{svg}") center/100% no-repeat !important;}}')
    return f"""<style>
{sel} {{ width:{size}px; height:{size}px; min-height:{size}px; padding:0; border-radius:13px;
  border:1px solid rgba(255,255,255,.16); box-shadow:0 8px 22px rgba(0,0,0,.35); transition:transform .15s ease, box-shadow .15s ease; }}
{sel} p {{ font-size:0; }}
{sel}:hover {{ transform:translateY(-3px) scale(1.07); border-color:{branding.ACC};
  box-shadow:0 0 0 2px rgba(70,217,230,.55), 0 12px 28px rgba(70,217,230,.22); }}
{''.join(rules)}
.st-key-home_last button p, .st-key-home_tool button p, .st-key-start_logins button p {{ font-size:.84rem; }}
</style>"""


def _has_horizontal():
    try:
        return "horizontal" in inspect.signature(st.container).parameters
    except (TypeError, ValueError):
        return False


def _icons(ps, pages):
    st.markdown(_icon_css(ps), unsafe_allow_html=True)
    row = st.container(horizontal=True, gap="medium") if _has_horizontal() else None
    cols = None if row else st.columns([1] * len(ps) + [max(1, 12 - len(ps))])
    for k, p in enumerate(ps):
        with (row if row else cols[k]):
            if st.button(p.monogram, key=f"home_{p.id}", help=f"**{p.name}** · {p.tagline} · 🔑 {p.login}"):
                st.switch_page(pages[p.id])


def render(pages, last):
    _sky()
    st.markdown(f"""<div class="sd-hero"><p class="sd-kick">Open satellite data · one app</p>
<h1>{branding.APP_NAME.replace("Imagery", '<b class="acc">Imagery</b>')}</h1>
<p>Search, preview, download and clip satellite data from six providers with the same four steps,
follow a lake or glacier through the years, and turn a glacial-lake outline into a 3D model with
volume, catchments, lake bed and breach (GLOF) numbers. No coding needed.</p></div>""", unsafe_allow_html=True)
    lp = registry.get(last)
    c = st.columns([3, 2, 4])
    if c[0].button(f"Continue with {lp.name}", type="primary", width="stretch", key="home_last"):
        st.switch_page(pages[last])
    tool = next((p for p in registry.PROVIDERS if p.group == "analysis"), None)
    if tool and tool.id != last and c[1].button(f"{tool.icon} {tool.name}", width="stretch", key="home_tool"):
        st.switch_page(pages[tool.id])

    for title, group in (("Data providers", "data"), ("Analysis", "analysis")):
        ps = [p for p in registry.PROVIDERS if p.group == group]
        if ps:
            st.markdown(f'<p class="sd-sec">{title}</p>', unsafe_allow_html=True)
            _icons(ps, pages)
    st.markdown('<p class="sd-sec">Logins</p>', unsafe_allow_html=True)
    logins.button(st.columns([2, 7])[0], key="start_logins", width="stretch")   # beneath the icons
    st.markdown(f"""<div class="sd-by">Made by <b>{html.escape(branding.AUTHOR)}</b> ·
<a href="{branding.AUTHOR_URL}" target="_blank" rel="noopener">GitHub @{html.escape(branding.AUTHOR_GH)}</a>
<span>Point at an icon to see its name. Not affiliated with any data provider.</span></div>""", unsafe_allow_html=True)

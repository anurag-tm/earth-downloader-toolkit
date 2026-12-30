"""
Earth Imagery Toolkit - one app for several satellite data providers and analysis tools.

Pick the provider (server) in the sidebar dropdown; the title, icon, colours and login
change with it, while the steps stay the same:
    1. Area of interest  2. Which data  3. Results / previews  4. Download & process

Providers: ISRO Bhoonidhi, Copernicus Data Space, USGS EarthExplorer, AWS Open Data,
Microsoft Planetary Computer and NASA Earthdata. The list lives in core/registry.py.

Run:  streamlit run app.py      (or double-click run_windows.bat)
Repo: https://github.com/anurag-tm/earth-downloader-toolkit     License: MIT
Not affiliated with any of the data providers.
"""
import importlib
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import branding, home, logins, registry  # noqa: E402
from core.geo_common import Settings  # noqa: E402

APP = Settings("app")          # remembers the last provider (app_settings.json)


def _stac_runner(pid):
    """Page function for a STAC-based provider (shared generic page)."""
    def run():
        try:
            mod = importlib.import_module("providers.stac.page")
            importlib.import_module(registry.get(pid).stac)        # load only this provider
        except Exception as e:                                       # a broken provider stays
            st.error(f"This provider could not be loaded: {e}")       # on its own page
            st.caption("The other providers are not affected - choose one in the sidebar.")
            return
        mod.render(pid)
    run.__name__ = f"stac_{pid}"
    return run


last = APP.get("provider")
if last not in registry.ids():
    last = registry.PROVIDERS[0].id

pages = {}
for p in registry.PROVIDERS:
    target = p.page if p.page else _stac_runner(p.id)
    pages[p.id] = st.Page(target, title=p.app_title, icon=p.icon, url_path=p.id)


def _start():
    """Start page ("/"): what the toolkit does + a card per provider. Every provider keeps
    its own stable address (e.g. /aws) for bookmarks."""
    home.render(pages, last)


start = st.Page(_start, title=branding.APP_NAME, icon="🌍", url_path="start", default=True)
current = st.navigation([start] + list(pages.values()), position="hidden")
on_start = current is start
pid = last if on_start else next((k for k, v in pages.items() if v.url_path == current.url_path), last)
prov = registry.get(pid)

branding.page_config(None if on_start else prov)
branding.theme()

# ---- provider picker: always the first thing in the sidebar
with st.sidebar:
    ids = registry.ids()
    if not on_start and st.button("← Start page", key="to_start", width="stretch"):
        st.switch_page(start)
    choice = st.selectbox(
        "🛰️ Satellite data provider", ids, index=None if on_start else ids.index(pid),
        placeholder="Choose a provider or tool",
        format_func=lambda i: f"{registry.get(i).icon}  {registry.get(i).name}",
        help="Choose where to search and download data. Each provider has its own login "
             "and settings; the steps are the same everywhere.")
    if not on_start:
        st.caption(f"**Data:** {', '.join(prov.data)}  \n**Login:** {prov.login}")
    logins.button(st, key="side_logins", width="stretch")
    st.divider()
if choice is not None and (on_start or choice != pid):
    APP.set(provider=choice)
    st.switch_page(pages[choice])
if not on_start:
    APP.set(provider=pid)
    branding.header(prov)
current.run()

with st.sidebar:
    st.divider()
    st.caption(branding.footer_caption(None if on_start else prov))

"""
All portals: give a point, a box or a shapefile and a date range; one button searches every
portal, reads each image only over your area onto one common grid, and shows them as layers
on top of each other (clearest over your area first). Click the picture to take the top image
away and see the one below.
"""
import json
import os
import sys
from datetime import date, timedelta

import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from core import geo_common as gc  # noqa: E402
from core import logins  # noqa: E402
from providers.compare import engine as E  # noqa: E402

CFG = gc.Settings("compare")
ss = st.session_state
VIEWER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer.html")


def _logged(acc_id):
    acc = next(a for a in logins.ACCOUNTS if a["id"] == acc_id)
    return logins.saved_user(acc)


def _nasa_ready():
    """Log NASA Earthdata in: a fresh token from the saved password first (a saved token may have expired),
    else the saved token."""
    auth = E._cfg("providers.nasa.config").auth
    u = _logged("nasa")
    if u:
        acc = next(a for a in logins.ACCOUNTS if a["id"] == "nasa")
        try:
            if auth.login_password(u, gc.secret_load(acc["key"](u))) is None and auth.ready():
                return True
        except Exception:
            pass
    if auth.ready():
        return True
    tok = gc.secret_load("earthdata:token")
    if tok:
        auth.token = tok
        return True
    return False


aoi, bounds = gc.aoi_widget("cmp", CFG)

st.subheader("2. Dates and portals")
c1, c2, c3, c4 = st.columns(4)
today = date.today()
d0 = c1.date_input("From", value=date.fromisoformat(CFG.get("d0", str(today - timedelta(days=60)))), key="cmp_d0")
d1 = c2.date_input("To", value=date.fromisoformat(CFG.get("d1", str(today))), key="cmp_d1")
maxc = c3.number_input("Skip scenes cloudier than (%)", 0, 100, int(CFG.get("maxc", 90)), 5, key="cmp_maxc",
                       help="The whole scene's cloud. Keep it high: a cloudy scene can still be clear over your lake.")
maxd = c4.number_input("Dates per portal (newest)", 1, 60, int(CFG.get("maxd", 12)), 1, key="cmp_maxd")
CFG.set(d0=str(d0), d1=str(d1), maxc=int(maxc), maxd=int(maxd))

bh_user, nasa_user = _logged("bhoonidhi"), _logged("nasa")
LABELS = {
    "s2": "Sentinel-2 L2A · AWS Open Data (10 m, no login)",
    "landsat": "Landsat 8/9 · Planetary Computer (30 m, no login)",
    "s1": "Sentinel-1 radar · Planetary Computer (10 m, sees through cloud)",
    "hls": "HLS · NASA Earthdata (30 m" + (", logged in)" if nasa_user else ", needs your Earthdata login)"),
    "liss4": "LISS-IV · ISRO Bhoonidhi (quick-look; full scene on request" + (")" if bh_user else ", needs your Bhoonidhi login)"),
    "liss3": "LISS-III · ISRO Bhoonidhi (quick-look" + (")" if bh_user else ", needs your Bhoonidhi login)"),
}
default = CFG.get("src", ["s2", "landsat", "liss4"])
cols = st.columns(2)
off = {sid for sid in LABELS if (sid.startswith("liss") and not bh_user) or (sid == "hls" and not nasa_user)}
chosen = [sid for k, sid in enumerate(LABELS) if cols[k % 2].checkbox(LABELS[sid], value=sid in default and sid not in off,
                                                                      key=f"cmp_src_{sid}", disabled=sid in off)]
CFG.set(src=chosen)
st.caption("Copernicus Data Space and USGS EarthExplorer have the same Sentinel-2 and Landsat scenes, so they are not searched "
           "twice; download full products on their own pages. Logins come from **🔐 My logins**.")
if (d1 - d0).days > 400:
    st.warning("That is more than a year: only the newest dates per portal are read (see *Dates per portal*).")

if st.button("🔎 Search all portals", type="primary", disabled=not (aoi and chosen) or d1 < d0, key="cmp_go"):
    with st.status("Searching every portal...", expanded=True) as stt:
        bh = None
        if any(s.startswith("liss") for s in chosen):
            try:
                bh = E.Bhoonidhi.from_saved()
                stt.write("Bhoonidhi: logged in." if bh and bh.token else "Bhoonidhi: no saved login.")
            except Exception as e:
                stt.write(f"Bhoonidhi: {e}")
        if "hls" in chosen and not _nasa_ready():
            stt.write("NASA Earthdata: could not log in, HLS is skipped.")
        bar = st.progress(0.0, text="Searching...")
        layers, notes, grid, summ = E.search_all(aoi, d0, d1, chosen, maxc, maxd, log=stt.write,
                                                 prog=lambda f, t: bar.progress(min(1.0, f), text=t), bh=bh,
                                                 log_path=os.path.join(os.getcwd(), "compare_last_run.log"))
        bar.empty()
        for n in notes:
            stt.write(n)
        ss["cmp_res"] = {"layers": layers, "notes": notes, "summary": summ, "W": grid["W"], "H": grid["H"], "res": round(grid["res"], 1),
                         "ring": [[round(x, 2), round(y, 2)] for x, y in grid["ring"]], "bh": bh is not None and bool(bh and bh.token)}
        ss["cmp_bh"] = bh
        stt.update(label=f"{len(layers)} images over your area", state="complete", expanded=False)

R = ss.get("cmp_res")
if R:
    st.subheader("3. Your area, image on image")
    if R.get("summary"):
        st.dataframe(R["summary"], hide_index=True, width="stretch")
        st.caption("Per portal: dates found, images shown, skipped (e.g. the image does not cover your area) and failed. "
                   "Details of every image are in compare_last_run.log in the app folder.")
    for n in R.get("notes", []):
        st.warning(n)
    if not R["layers"]:
        st.info("No image covers your area in these dates. Try a longer date range or more portals.")
    else:
        clear = [l for l in R["layers"] if l["kind"] != "radar" and l["aoi_cloud"] <= 10]
        st.caption(f"{len(R['layers'])} images · {len(clear)} with ≤10% cloud over your area. Click the picture to take the top "
                   "image away (right-click or ◀ to put it back); click a row on the right to bring that one to the top.")
        data = {k: R[k] for k in ("W", "H", "res", "ring")}
        data["layers"] = [E.public(l) for l in R["layers"]]
        html = open(VIEWER, encoding="utf-8").read().replace(
            "<script>\n(() => {", "<script>window.CMP_DATA = " + json.dumps(data).replace("<", "\\u003c") + ";</script>\n<script>\n(() => {", 1)
        vh = st.select_slider("Height of the viewer", options=[640, 760, 900, 1100, 1300], value=CFG.get("vh", 900) if CFG.get("vh", 900) in (640, 760, 900, 1100, 1300) else 900,
                              key="cmp_vh", help="Or press ⛶ Full screen in the viewer (Esc to leave).")
        CFG.set(vh=vh)
        if hasattr(st, "iframe"):
            st.iframe(html, height=int(vh))
        else:
            components.html(html, height=int(vh), scrolling=False)
        st.dataframe([{"Date": l["date"], "Image": l["source"], "Portal": l["portal"],
                       "Cloud over area %": None if l["kind"] == "radar" else l["aoi_cloud"],
                       "Scene cloud %": l["scene_cloud"], "Covers area %": l["cover"], "ID": ", ".join(l["ids"])}
                      for l in R["layers"]], hide_index=True, width="stretch")
        st.download_button("⬇️ Save this comparison (one HTML file)", html.encode("utf-8"), file_name="all_portals_layers.html", mime="text/html")
        dl = [l for l in R["layers"] if l.get("_src")]
        if dl:
            st.subheader("4. Download chosen images")
            st.caption("Only your area is read, at full resolution (Sentinel-2 10 m, Landsat 30 m, Sentinel-1 10 m, HLS 30 m), "
                       "in UTM, as GeoTIFFs: the products you tick, and the bands they need (or every band).")
            dopts = {f"{l['date']} · {l['source']} · {l['portal']} · " + ("radar" if l["kind"] == "radar" else f"{l['aoi_cloud']}% cloud") + f" #{k}": l
                     for k, l in enumerate(dl)}
            dpick = st.multiselect("Images", list(dopts), key="cmp_dlpick",
                                   help="Tip: sort the viewer by 'clearest' and take the top ones.")
            c1, c2 = st.columns([3, 1])
            dprods = c1.multiselect("Make these products (optical)", E.PRODUCTS, default=CFG.get("dprods", E.PRODUCTS[:1]), key="cmp_dprods",
                                    help="Radar images always get the SAR colour composite and dB bands.")
            dall = c2.checkbox("Also every band", value=bool(CFG.get("dall", False)), key="cmp_dall")
            dout = st.text_input("Save to folder", value=CFG.get("dout", os.path.join(os.getcwd(), "all_portals_downloads")), key="cmp_dout")
            CFG.set(dprods=dprods, dall=dall, dout=dout)
            if st.button(f"⬇️ Get {len(dpick)} image(s) for my area", type="primary", disabled=not dpick, key="cmp_dlgo"):
                if any(dopts[k]["src"] == "hls" for k in dpick):
                    _nasa_ready()
                os.makedirs(dout, exist_ok=True)
                jobs = []
                for k in dpick:
                    lay = dopts[k]
                    jobs.append((f"{lay['date']} {lay['source']} ({lay['portal']})",
                                 lambda sink, lay=lay: E.download_layer(lay, aoi, dout, dprods, dall, sink)))
                gc.run_jobs(jobs, 3, "Reading your area from the cloud")
        bhl = [l for l in R["layers"] if l["src"] == "bh"]
        if bhl:
            st.subheader(("5." if dl else "4.") + " Download chosen Bhoonidhi scenes")
            st.caption("Bhoonidhi gives whole scenes only (no clipping on the server), so only the ones you choose are downloaded.")
            opts = {f"{l['date']} · {l['source']} · {l['aoi_cloud']}% cloud/snow over area · {l['ids'][0]}": l for l in bhl}
            pick = st.multiselect("Scenes", list(opts), key="cmp_bhpick")
            out = st.text_input("Save to folder", value=CFG.get("out", os.path.join(os.getcwd(), "all_portals_downloads")), key="cmp_out")
            CFG.set(out=out)
            if st.button("⬇️ Download chosen scenes", disabled=not pick, key="cmp_bhgo"):
                bh = ss.get("cmp_bh") or E.Bhoonidhi.from_saved()
                if not bh or not bh.token:
                    st.error("Bhoonidhi login needed: save it in 🔐 My logins.")
                else:
                    os.makedirs(out, exist_ok=True)
                    for k in pick:
                        lay = opts[k]
                        sid = lay["ids"][0]
                        bar = st.progress(0.0, text=f"{sid}: starting...")
                        try:
                            path = os.path.join(out, sid + ".zip")
                            tmp = path + ".part"
                            with bh.http.get(f"{E.BH_BASE}/download", params={"id": sid, "collection": lay.get("collection")},
                                             headers=bh.hdr(), stream=True, timeout=(30, 300)) as r:
                                if r.status_code != 200:
                                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:150]}")
                                total, done = int(r.headers.get("Content-Length", 0)), 0
                                with open(tmp, "wb") as fh:
                                    for chunk in r.iter_content(1024 * 1024):
                                        fh.write(chunk)
                                        done += len(chunk)
                                        bar.progress(min(1.0, done / total) if total else 0.0, text=f"{sid}: {done / 1e6:.1f} MB")
                            os.replace(tmp, path)
                            bar.progress(1.0, text=f"Saved {path}")
                        except Exception as e:
                            bar.empty()
                            st.error(f"{sid}: {e}. The Bhoonidhi page can resume large downloads.")

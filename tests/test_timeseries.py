import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""Time-series tab: a glacial lake that grows every year, read from a simulated
Planetary Computer (Sentinel-2 L2A with SCL cloud mask). Checks year picking, season
filter, cloud fallback, missing year, areas, outputs."""
import os, csv, math, shutil, datetime, requests, numpy as np
from unittest import mock
from osgeo import gdal, ogr
import fake_cloud as F, fixtures as X
BASE = F.start(); F.REAL_GET, F.REAL_POST = requests.get, requests.post
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
H = 6000
KEYS = {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir1": "B11"}
ROCK = {"blue": .10, "green": .11, "red": .12, "nir": .18, "swir1": .22}
WATER = {"blue": .06, "green": .08, "red": .05, "nir": .02, "swir1": .01}
POND = (1200, 0, 120)                       # dx, dy, radius (m) - a second, constant pond
R = {2018: 200, 2019: 230, 2020: 260, 2021: 290, 2022: 320, 2023: 350, 2024: 380}

def scene(prefix, lake_r, cloud_blob=False):
    assets = {}
    for b, key in list(KEYS.items()) + [("scl", "SCL")]:
        res = 20 if b in ("swir1", "scl") else 10
        n = int(2 * H / res)
        c = (np.arange(n) + .5) * res - H
        xx, yy = np.meshgrid(c, -c)
        lake = np.hypot(xx, yy) < lake_r
        pond = np.hypot(xx - POND[0], yy - POND[1]) < POND[2]
        wet = lake | pond
        if b == "scl":
            arr = np.where(wet, 6, 5).astype(np.uint8)          # 6 water, 5 bare
            if cloud_blob:
                arr[(xx < 300) & (np.abs(yy) < 1500)] = 9       # thick cloud over the west of the area
            dt = gdal.GDT_Byte
        else:
            arr = np.where(wet, round((WATER[b] + .1) / 1e-4), round((ROCK[b] + .1) / 1e-4)).astype(np.uint16)
            dt = gdal.GDT_UInt16
        F.cog(os.path.join(F.ROOT, f"mpc/ts/{prefix}/{key}.tif"), arr, (X.CX - H, res, 0, X.CY + H, 0, -res), 32643,
              nodata=0, dtype=dt)
        a = {"href": BASE + f"/mpc/ts/{prefix}/{key}.tif"}
        if b != "scl":
            a["raster:bands"] = [{"scale": 1e-4, "offset": -0.1, "nodata": 0}]
        assets[key] = a
    return assets

feats = []
def add(d, cloud, lake_r, blob=False):
    feats.append({"type": "Feature", "id": f"S2A_MSIL2A_{d.replace('-', '')}_T43SFT", "collection": "sentinel-2-l2a",
                  "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H), "assets": scene(d, lake_r, blob),
                  "properties": {"datetime": f"{d}T05:36:41Z", "eo:cloud_cover": cloud, "s2:mgrs_tile": "43SFT",
                                 "platform": "Sentinel-2A"}})
for y, r in R.items():
    add(f"{y}-06-10", 0.0, 0)                 # June: frozen lake (no water) - outside the season, must be ignored
    if y == 2022:
        continue                              # no image in the season -> year missing
    add(f"{y}-08-05", 10.0, r, blob=(y == 2021))   # 2021: least cloudy scene but cloud over the lake area
    add(f"{y}-08-20", 20.0, r)
F.CATALOG[(PC, "sentinel-2-l2a")] = feats

os.chdir(REPO); _sys.path.insert(0, REPO)
for f in ("planetary_settings.json", "planetary_last_search.json", "app_settings.json", "planetary_last_aoi.json"):
    if os.path.exists(f): os.remove(f)
from streamlit.testing.v1 import AppTest
import providers.planetary.config as PCC; PCC.BLOB_HOSTS = (".blob.core.windows.net", "127.0.0.1")
out = TESTS + "/out_ts"; shutil.rmtree(out, ignore_errors=True)
OK = []
def check(name, cond, info=""):
    OK.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name, info)

with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=900).run()
    at.sidebar.selectbox[0].set_value("planetary").run()
    at.number_input(key="planetary_size").set_value(4.0).run()
    check("tabs shown", any("Time-series" in t.label for t in at.tabs), [t.label for t in at.tabs])
    at.selectbox(key="planetary_ts_col").set_value("Sentinel-2 L2A (10 m, 2015–today)").run()
    print("targets:", at.selectbox(key="planetary_ts_target").options)
    at.select_slider(key="planetary_ts_years").set_value((2018, 2024)).run()
    at.text_input(key="planetary_ts_out").input(out).run()
    btn = [b for b in at.button if b.label.startswith("📈")][0]
    print("button:", btn.label)
    btn.click().run()
    check("no exception", not at.exception and not at.error, (list(at.exception), [e.value for e in at.error]))
    d = os.path.join(out, os.listdir(out)[0])
    print("folder:", os.path.basename(d), sorted(os.listdir(d)))
    rows = list(csv.DictReader(open(os.path.join(d, "area_timeseries.csv"))))
    years = [int(r["year"]) for r in rows]
    check("2022 missing (no image in season)", 2022 not in years and len(years) == 6, years)
    check("season filter: no June images used", all(r["date"][5:7] == "08" for r in rows), [r["date"] for r in rows])
    r21 = [r for r in rows if r["year"] == "2021"][0]
    check("2021 cloudy-over-area scene skipped -> 08-20", r21["date"] == "2021-08-20", r21["date"])
    others = [r["date"][5:] for r in rows if r["year"] != "2021"]
    check("other years take least cloudy (08-05)", set(others) == {"08-05"}, others)
    errs = []
    for r in rows:
        exp = math.pi * R[int(r["year"])] ** 2 / 1e6
        got = float(r[[k for k in r if k.endswith("area_km2")][0]])
        errs.append(abs(got - exp) / exp * 100)
        print(f"  {r['year']} {r['date']} area {got:.4f} km² (expect {exp:.4f}) bodies {r['n_bodies']} cloud {r['cloud_in_area_pct']}%")
    check("areas within 3% of truth (centre lake only, pond excluded)", max(errs) < 3, f"max err {max(errs):.2f}%")
    g = ogr.Open(os.path.join(d, "outlines.gpkg")); lyr = g.GetLayer(0)
    check("gpkg one feature per year", lyr.GetFeatureCount() == 6, lyr.GetName())
    gif = [f for f in os.listdir(d) if f.endswith(".gif")][0]
    from PIL import Image
    im = Image.open(os.path.join(d, gif)); check("GIF has 6 frames", im.n_frames == 6, (gif, im.size))
    check("chart png+pdf", os.path.exists(os.path.join(d, "area_chart.png")) and os.path.exists(os.path.join(d, "area_chart.pdf")))
    check("no temp folders left", not [f for f in os.listdir(d) if f.startswith("ts")])
    print("metrics:", [(m.label, m.value, m.delta) for m in at.metric])
    reads = [(p, r) for p, r, _ in [x for x in F.LOG if len(x) == 3 and isinstance(x[0], str) and x[0].startswith("/mpc/ts/")] if r]
    got = sum(int(r.split('=')[1].split('-')[1]) - int(r.split('=')[1].split('-')[0]) + 1 for p, r in reads)
    full = sum(os.path.getsize(os.path.join(F.ROOT, p.lstrip('/'))) for p in {p for p, _ in reads})
    print(f"read from cloud: {got/1e6:.2f} MB (files touched hold {full/1e6:.2f} MB)")
    # ---- the download tab still works on the same page
    at.date_input(key="planetary_d0").set_value(datetime.date(2024, 8, 1)).run()
    at.date_input(key="planetary_d1").set_value(datetime.date(2024, 8, 31)).run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    check("download tab search still works", len(at.data_editor) == 1 and len(at.data_editor[0].value) == 2,
          at.data_editor[0].value[["Date", "Cloud %"]].to_dict("records") if at.data_editor else None)
print("ALL PASS" if all(OK) else f"{OK.count(False)} FAILED")
sys_exit = 0 if all(OK) else 1
_sys.exit(sys_exit)

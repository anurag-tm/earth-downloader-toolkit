import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""All portals at once: a simulated AWS Sentinel-2 (with SCL), Planetary Computer Landsat 9 (QA_PIXEL)
and Sentinel-1, and a simulated Bhoonidhi (quick-look). Checks the common grid, cloud over the area,
ordering, and the page end to end."""
import base64, datetime, io, os, requests, numpy as np
from unittest import mock
from osgeo import gdal
from PIL import Image
import fake_cloud as F, fixtures as X
BASE = F.start(); F.REAL_GET, F.REAL_POST = requests.get, requests.post
ES, PC = "https://earth-search.aws.element84.com/v1", "https://planetarycomputer.microsoft.com/api/stac/v1"
H = 6000
OK = []
def check(name, cond, info=""):
    OK.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name, info)

def s2(prefix, cloud_west):
    assets = {}
    for b, key in (("red", "red"), ("green", "green"), ("blue", "blue"), ("scl", "scl")):
        res = 20 if b == "scl" else 10; n = int(2 * H / res)
        c = (np.arange(n) + .5) * res - H; xx, yy = np.meshgrid(c, -c)
        if b == "scl":
            arr = np.full((n, n), 5, np.uint8)
            if cloud_west: arr[:, xx[0] < 0] = 9                    # cloud over the west half
            F.cog(os.path.join(F.ROOT, f"aws/cmp/{prefix}/{key}.tif"), arr, (X.CX - H, res, 0, X.CY + H, 0, -res), 32643, nodata=0, dtype=gdal.GDT_Byte)
            assets[key] = {"href": BASE + f"/aws/cmp/{prefix}/{key}.tif"}
        else:
            arr = np.full((n, n), round((X.REFL[b][0] + .1) / 1e-4), np.uint16)
            F.cog(os.path.join(F.ROOT, f"aws/cmp/{prefix}/{key}.tif"), arr, (X.CX - H, res, 0, X.CY + H, 0, -res), 32643, nodata=0)
            assets[key] = {"href": BASE + f"/aws/cmp/{prefix}/{key}.tif", "raster:bands": [{"scale": 1e-4, "offset": -0.1}]}
    return assets
F.CATALOG[(ES, "sentinel-2-c1-l2a")] = [
    {"type": "Feature", "id": f"S2B_43SFT_{d}", "collection": "sentinel-2-c1-l2a", "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H),
     "assets": s2(d, cw), "properties": {"datetime": f"{d}T05:36:41Z", "eo:cloud_cover": cc, "platform": "sentinel-2b"}}
    for d, cw, cc in (("2025-08-05", True, 40.0), ("2025-08-20", False, 70.0))]
# Landsat 9 with QA_PIXEL all clear
la = {}
for b, key in (("red", "red"), ("green", "green"), ("blue", "blue"), ("qa", "qa_pixel")):
    n = int(2 * H / 30)
    arr = np.full((n, n), 21824 if b == "qa" else round((X.REFL[b][1] + .2) / 2.75e-5), np.uint16)
    F.cog(os.path.join(F.ROOT, f"mpc/cmp/L9/{key}.TIF"), arr, (X.CX - H, 30, 0, X.CY + H, 0, -30), 32643, nodata=0 if b != "qa" else None)
    la[key] = {"href": BASE + f"/mpc/cmp/L9/{key}.TIF"} if b == "qa" else {"href": BASE + f"/mpc/cmp/L9/{key}.TIF", "raster:bands": [{"scale": 2.75e-05, "offset": -0.2}]}
F.CATALOG[(PC, "landsat-c2-l2")] = [{"type": "Feature", "id": "LC09_cmp_20250812", "collection": "landsat-c2-l2", "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H),
    "assets": la, "properties": {"datetime": "2025-08-12T05:20:00Z", "eo:cloud_cover": 3.0, "platform": "landsat-9"}},
    {"type": "Feature", "id": "LE07_cmp_20250810", "collection": "landsat-c2-l2", "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H),
    "assets": la, "properties": {"datetime": "2025-08-10T05:20:00Z", "eo:cloud_cover": 3.0, "platform": "landsat-7"}}]
s1 = {}
for pol, v in (("vv", 0.1), ("vh", 0.01)):
    F.cog(os.path.join(F.ROOT, f"mpc/cmp/S1/{pol}.tif"), np.full((1200, 1200), v, np.float32), (X.CX - H, 10, 0, X.CY + H, 0, -10), 32643, nodata=-32768, dtype=gdal.GDT_Float32)
    s1[pol] = {"href": BASE + f"/mpc/cmp/S1/{pol}.tif"}
F.CATALOG[(PC, "sentinel-1-rtc")] = [{"type": "Feature", "id": "S1A_cmp_20250811", "collection": "sentinel-1-rtc", "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H),
    "assets": s1, "properties": {"datetime": "2025-08-11T00:50:00Z", "sat:orbit_state": "ascending", "platform": "SENTINEL-1A"}}]

os.chdir(REPO); _sys.path.insert(0, REPO)
import providers.planetary.config as PCC; PCC.BLOB_HOSTS = (".blob.core.windows.net", "127.0.0.1")
from providers.compare import engine as E
from core import geo_common as gc
aoi, _ = gc.point_aoi(X.LAT, X.LON, 2.0, "Circle")
d0, d1 = datetime.date(2025, 8, 1), datetime.date(2025, 8, 31)

# fake Bhoonidhi: one LISS-IV scene, quick-look half white (cloud) on the west
ql = np.zeros((400, 400, 3), np.uint8); ql[:] = (40, 110, 60); ql[:, :200] = 235
buf = io.BytesIO(); Image.fromarray(ql).save(buf, "JPEG", quality=95); JPG = buf.getvalue()
from pyproj import Transformer
t = Transformer.from_crs(32643, 4326, always_xy=True).transform
fp = [t(X.CX - 20000, X.CY + 20000), t(X.CX + 20000, X.CY + 20000), t(X.CX + 20000, X.CY - 20000), t(X.CX - 20000, X.CY - 20000)]
BHF = {"type": "Feature", "id": "RS2A_L4_cmp", "collection": "ResourceSat-2A_LISS4-MX70_L2", "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in fp + fp[:1]]]},
       "assets": {"browse": {"href": "/data/ql/RS2A_L4_cmp.jpg", "type": "image/jpeg"}}, "properties": {"datetime": "2025-08-15T05:30:00Z"}}
class R:
    def __init__(s, code, js=None, content=b"", text=""): s.status_code, s._js, s.content, s.text = code, js, content, text
    def json(s): return s._js
class FakeHttp:
    def post(self, url, json=None, headers=None, timeout=None): return R(200, {"features": [BHF]})
    def get(self, url, headers=None, timeout=None): return R(200, content=JPG) if url.endswith(".jpg") else R(404)
bh = E.Bhoonidhi(); bh.token = "T"; bh.http = FakeHttp()

with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    layers, notes, grid, summ = E.search_all(aoi, d0, d1, ["s2", "landsat", "s1", "liss4"], 90, 12, bh=bh, log_path=TESTS + "/out_cmp.log")
print("notes:", notes)
byd = {(l["source"].split(" (")[0], l["date"]): l for l in layers}
check("one layer per date and portal", len(layers) == 5, [(l["source"], l["date"], l["aoi_cloud"]) for l in layers])
check("Landsat 7 left out (8/9 only)", not any("2025-08-10" == l["date"] for l in layers))
check("Sentinel-2 cloud over the area: west half cloudy", 40 < byd[("Sentinel-2 L2A", "2025-08-05")]["aoi_cloud"] < 60, byd[("Sentinel-2 L2A", "2025-08-05")]["aoi_cloud"])
check("Sentinel-2 clear date: 0% over the area although the scene says 70%", byd[("Sentinel-2 L2A", "2025-08-20")]["aoi_cloud"] == 0)
check("Landsat 9 clear over the area", byd[("Landsat 8/9", "2025-08-12")]["aoi_cloud"] == 0)
check("LISS-IV quick-look: about half white over the area", 30 < byd[("LISS-IV", "2025-08-15")]["aoi_cloud"] < 70, byd[("LISS-IV", "2025-08-15")]["aoi_cloud"])
sizes = {Image.open(io.BytesIO(base64.b64decode(l["png"].split(",", 1)[1]))).size for l in layers}
check("every layer on the same grid", sizes == {(grid["W"], grid["H"])}, sizes)
check("clearest first, radar last", layers[0]["aoi_cloud"] == 0 and layers[-1]["kind"] == "radar", [l["aoi_cloud"] for l in layers])

# download chosen images: only the area, full resolution
import glob, shutil
dl_dir = TESTS + "/out_cmp_dl"; shutil.rmtree(dl_dir, ignore_errors=True)
with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    s2l = byd[("Sentinel-2 L2A", "2025-08-20")]; s1l = next(l for l in layers if l["kind"] == "radar")
    ok1, m1 = E.download_layer(s2l, aoi, dl_dir, ["TCC – true colour"], False)
    ok2, m2 = E.download_layer(s1l, aoi, dl_dir, ["TCC – true colour"], False)
    ok3, m3 = E.download_layer(byd[("LISS-IV", "2025-08-15")], aoi, dl_dir, ["TCC – true colour"], False)
files = sorted(os.path.basename(f) for f in glob.glob(dl_dir + "/*/*.tif"))
check("Sentinel-2 download: true colour over the area", ok1 and any(f.endswith("_TCC.tif") for f in files), m1)
tcc = gdal.Open(next(f for f in glob.glob(dl_dir + "/*/*_TCC.tif")))
check("full resolution (10 m)", abs(tcc.GetGeoTransform()[1] - 10) < 0.01, tcc.GetGeoTransform()[1])
check("Sentinel-1 download: radar colour", ok2 and any("SAR" in f or "sar" in f.lower() for f in files), m2)
check("quick-look layer is not offered for this download", not ok3, m3)
check("viewer data has no app-only fields", all(not k.startswith("_") for k in E.public(s2l)))

# the page end to end
for f in ("compare_settings.json", "app_settings.json", "cmp_last_aoi.json"):
    if os.path.exists(f): os.remove(f)
from streamlit.testing.v1 import AppTest
with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=600).run()
    at.sidebar.selectbox[0].set_value("compare").run()
    check("page opens", not at.exception, list(at.exception))
    at.text_input(key="cmp_latlon").set_value(f"{X.LAT}, {X.LON}").run()
    at.number_input(key="cmp_size").set_value(2.0).run()
    at.date_input(key="cmp_d0").set_value(d0).run(); at.date_input(key="cmp_d1").set_value(d1).run()
    at.checkbox(key="cmp_src_s1").check().run()
    at.button(key="cmp_go").click().run()
    check("search ran without errors", not at.exception, list(at.exception))
    summ_df = at.dataframe[0].value if at.dataframe else None
    check("per-portal summary", summ_df is not None and list(summ_df["Shown"]) == [2, 1, 1], None if summ_df is None else summ_df.to_dict("records"))
    df = at.dataframe[1].value if len(at.dataframe) > 1 else None
    check("results table", df is not None and len(df) == 4, None if df is None else df[["Date", "Image", "Cloud over area %"]].to_dict("records"))
    check("LISS-IV needs a login (checkbox disabled)", at.checkbox(key="cmp_src_liss4").disabled)
print("ALL PASS" if all(OK) else "SOME FAILED")

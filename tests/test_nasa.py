import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
import os, json, shutil, datetime, requests, numpy as np
from unittest import mock
from osgeo import gdal
import fake_cloud as F, fixtures as X
BASE = F.start(); F.REAL_GET, F.REAL_POST = requests.get, requests.post
CMR = "https://cmr.earthdata.nasa.gov/stac/LPCLOUD"
H = 12000
def hls(prefix):
    a = {}
    for b, key in {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "nir08": "B8A", "swir1": "B11", "swir2": "B12"}.items():
        w = h = int(2 * H / 30); arr = np.zeros((h, w), np.int16)
        arr[:, :w//2] = round(X.REFL[b][0] / 1e-4); arr[:, w//2:] = round(X.REFL[b][1] / 1e-4)
        F.cog(os.path.join(F.ROOT, f"nasa/{prefix}/{key}.tif"), arr, (X.CX - H, 30, 0, X.CY + H, 0, -30), 32643, nodata=-9999, dtype=gdal.GDT_Int16)
        a[key] = {"href": BASE + f"/nasa/{prefix}/{key}.tif"}
    return a
geom = X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H)
# only the ".v2.0" id exists here -> the app must fall back to it; one scene is too cloudy
F.CATALOG[(CMR, "HLSS30.v2.0")] = [
    {"type": "Feature", "id": "HLS.S30.T43SFT.2024193T053641.v2.0", "collection": "HLSS30.v2.0", "geometry": geom, "assets": hls("S30"),
     "properties": {"datetime": "2024-07-11T05:36:41Z", "eo:cloud_cover": 12}},
    {"type": "Feature", "id": "HLS.S30.T43SFT.2024188T053641.v2.0", "collection": "HLSS30.v2.0", "geometry": geom, "assets": hls("S30"),
     "properties": {"datetime": "2024-07-06T05:36:41Z", "eo:cloud_cover": 85}}]
_post = F.post
def post(url, json=None, headers=None, timeout=None, auth=None, **k):
    if url.endswith("/api/users/find_or_create_token"):
        F.LOG.append(("edl", auth))
        return F.R(200, {"access_token": "EDL-TOKEN", "token_type": "Bearer"}) if auth == ("anurag", "pw") else F.R(401, {"error": "invalid"})
    return _post(url, json=json, headers=headers, timeout=timeout, **k)
os.chdir(REPO)
for f in ("nasa_settings.json", "nasa_last_search.json", "app_settings.json"):
    if os.path.exists(f): os.remove(f)
from streamlit.testing.v1 import AppTest
out = TESTS + "/out_nasa"; shutil.rmtree(out, ignore_errors=True)
with mock.patch("requests.post", post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=900).run()
    at.sidebar.selectbox[0].set_value("nasa").run()
    at.number_input(key="nasa_size").set_value(8.0).run()
    at.date_input(key="nasa_d0").set_value(datetime.date(2024, 7, 1)).run(); at.date_input(key="nasa_d1").set_value(datetime.date(2024, 7, 31)).run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    s = [x for x in F.LOG if x[0] == "search"]
    print("search ids tried:", [x[2] for x in s], "| query sent:", [x[3] for x in s])
    print("table (cloud filter local):", at.data_editor[0].value[["Date", "Location", "Cloud %"]].to_dict("records"))
    at.checkbox(key="nasa_all").check().run()
    at.multiselect(key="nasa_prods").set_value(["NDSI – snow & glaciers"]).run()
    at.text_input(key="nasa_out").input(out).run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    print("not logged in ->", [e.value for e in at.error])
    at.sidebar.text_input(key=None) if False else None
    [t for t in at.sidebar.text_input if t.label == "Earthdata username"][0].input("anurag")
    [t for t in at.sidebar.text_input if t.label == "Password"][0].input("wrong")
    [b for b in at.sidebar.button if b.label == "Log in"][0].click().run()
    print("wrong password ->", [e.value for e in at.sidebar.error])
    [t for t in at.sidebar.text_input if t.label == "Password"][0].input("pw")
    [b for b in at.sidebar.button if b.label == "Log in"][0].click().run()
    print("login ->", [s.value for s in at.sidebar.success])
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    print("exc:", list(at.exception), "| errors:", [e.value for e in at.error], "|", [m.value for m in at.success if "finished" in m.value])
    d = os.path.join(out, sorted(os.listdir(out))[0]); print("folder:", os.path.basename(d), sorted(os.listdir(d)))
    nd = [f for f in os.listdir(d) if "NDSI" in f][0]; a = gdal.Open(os.path.join(d, nd)).ReadAsArray()
    print(f"NDSI west {a[a.shape[0]//2, a.shape[1]//4]:.3f} east {a[a.shape[0]//2, 3*a.shape[1]//4]:.3f} (expect -0.429 / 0.818)")
    auth_hdrs = {h for p, r, h in [x for x in F.LOG if len(x) == 3 and isinstance(x[0], str) and x[0].startswith("/nasa/")]}
    print("file reads carried token:", auth_hdrs)

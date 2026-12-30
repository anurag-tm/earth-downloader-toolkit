import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
import os, json, time, shutil, datetime, requests, numpy as np
from unittest import mock
from osgeo import gdal
import fake_cloud as F, fixtures as X
BASE = F.start(); F.REAL_GET, F.REAL_POST = requests.get, requests.post
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
H = 12000
# Landsat 9 L2: DN = (refl + 0.2) / 2.75e-5 ; one scene, west veg / east water
def landsat(prefix):
    assets = {}
    for b, key in {"blue": "blue", "green": "green", "red": "red", "nir": "nir08", "swir1": "swir16", "swir2": "swir22"}.items():
        res = 30; w = h = int(2 * H / res)
        arr = np.zeros((h, w), np.uint16); arr[:, :w//2] = round((X.REFL[b][0] + .2) / 2.75e-5); arr[:, w//2:] = round((X.REFL[b][1] + .2) / 2.75e-5)
        F.cog(os.path.join(F.ROOT, f"mpc/{prefix}/{key}.TIF"), arr, (X.CX - H, res, 0, X.CY + H, 0, -res), 32643, nodata=0)
        assets[key] = {"href": BASE + f"/mpc/{prefix}/{key}.TIF", "raster:bands": [{"scale": 2.75e-05, "offset": -0.2, "nodata": 0}]}
    return assets
F.CATALOG[(PC, "landsat-c2-l2")] = [{"type": "Feature", "id": "LC09_L2SP_147036_20240712_02_T1", "collection": "landsat-c2-l2",
    "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H), "assets": landsat("L9"),
    "properties": {"datetime": "2024-07-12T05:20:00Z", "eo:cloud_cover": 3.0, "landsat:wrs_path": "147", "landsat:wrs_row": "036", "platform": "landsat-9"}}]
# Sentinel-1 RTC (linear gamma0): vv 0.1 (-10 dB), vh 0.01 (-20 dB)
s1 = {}
for pol, v in (("vv", 0.1), ("vh", 0.01)):
    F.cog(os.path.join(F.ROOT, f"mpc/S1/{pol}.tif"), np.full((2400, 2400), v, np.float32), (X.CX - H, 10, 0, X.CY + H, 0, -10), 32643, nodata=-32768, dtype=gdal.GDT_Float32)
    s1[pol] = {"href": BASE + f"/mpc/S1/{pol}.tif"}
F.CATALOG[(PC, "sentinel-1-rtc")] = [{"type": "Feature", "id": "S1A_IW_GRDH_1SDV_20240711", "collection": "sentinel-1-rtc",
    "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H), "assets": s1,
    "properties": {"datetime": "2024-07-11T00:50:00Z", "sat:relative_orbit": 27, "sat:orbit_state": "ascending", "platform": "SENTINEL-1A"}}]
# DEM: two tiles (EPSG:4326), split at the AOI centre longitude; elevation rises to the east
dem = []
for i, (lo0, lo1) in enumerate(((77.30, X.LON), (X.LON, 77.90))):
    w = int(round((lo1 - lo0) * 3600)); h = 3600 // 4
    xs = lo0 + (np.arange(w) + .5) / 3600
    arr = np.tile(4000 + (xs - 77.3) * 5000, (h, 1)).astype(np.float32)
    F.cog(os.path.join(F.ROOT, f"mpc/DEM/t{i}.tif"), arr, (lo0, 1 / 3600, 0, 34.40, 0, -1 / 3600), 4326, dtype=gdal.GDT_Float32)
    dem.append({"type": "Feature", "id": f"Copernicus_DSM_COG_10_N34_00_E077_00_DEM_{i}", "collection": "cop-dem-glo-30",
                "geometry": {"type": "Polygon", "coordinates": [[[lo0, 34.15], [lo1, 34.15], [lo1, 34.4], [lo0, 34.4], [lo0, 34.15]]]} if False else
                {"type": "Polygon", "coordinates": [[[lo0, 33.9], [lo1, 33.9], [lo1, 34.4], [lo0, 34.4], [lo0, 33.9]]]},
                "assets": {"data": {"href": BASE + f"/mpc/DEM/t{i}.tif"}}, "properties": {"datetime": "2021-04-22T00:00:00Z"}})
F.CATALOG[(PC, "cop-dem-glo-30")] = dem
os.chdir(REPO)
for f in ("planetary_settings.json", "planetary_last_search.json", "app_settings.json"):
    if os.path.exists(f): os.remove(f)
from streamlit.testing.v1 import AppTest
import sys; sys.path.insert(0, REPO)
import providers.planetary.config as PCC; PCC.BLOB_HOSTS = (".blob.core.windows.net", "127.0.0.1")
out = TESTS + "/out_mpc"; shutil.rmtree(out, ignore_errors=True)
def px(p, fx, fy=0.5):
    d = gdal.Open(p); return [round(float(d.GetRasterBand(k).ReadAsArray(int(d.RasterXSize*fx), int(d.RasterYSize*fy), 1, 1)[0, 0]), 3) for k in range(1, d.RasterCount + 1)]
with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=900).run()
    at.sidebar.selectbox[0].set_value("planetary").run()
    at.number_input(key="planetary_size").set_value(8.0).run()
    at.text_input(key="planetary_out").input(out).run() if False else None
    print("datasets:", at.selectbox(key="planetary_col").options)
    # ---- Landsat, clip from cloud
    at.selectbox(key="planetary_col").set_value("Landsat 4–9 Collection 2 Level-2 (30 m, 1982–today)").run()
    at.date_input(key="planetary_d0").set_value(datetime.date(2024, 7, 1)).run(); at.date_input(key="planetary_d1").set_value(datetime.date(2024, 7, 31)).run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    print("Landsat table:", at.data_editor[0].value[["Date", "Location", "AOI covered %", "Cloud %", "Platform"]].to_dict("records"))
    at.checkbox(key="planetary_all").check().run()
    at.multiselect(key="planetary_prods").set_value(["FCC – false colour (NIR-Red-Green)", "NDSI – snow & glaciers"]).run()
    at.text_input(key="planetary_out").input(out).run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    print("exc:", list(at.exception), "| errors:", [e.value for e in at.error], "|", [m.value for m in at.success if "finished" in m.value], "| warn:", [w.value for w in at.warning], "| buttons:", [b.label for b in at.button], "| captions:", [c.value[:200] for c in at.caption][-4:])
    d = f"{out}/2024-07-12_Landsat_4_9_Collection_2_Level_2"; print("files:", sorted(os.listdir(d)))
    print("NDSI west/east:", px(f"{d}/2024-07-12_Landsat_4_9_Collection_2_Level_2_NDSI.tif", .25), px(f"{d}/2024-07-12_Landsat_4_9_Collection_2_Level_2_NDSI.tif", .75), "(expect -0.429 / 0.818)")
    sas = [x for x in F.LOG if x[0] == "sas"]; unsigned = [x for x in F.LOG if len(x) == 3 and isinstance(x[0], str) and x[0].startswith("/mpc/") and False]
    print("SAS token requests:", len(sas), "for", sorted({x[1] for x in sas}))
    # ---- Landsat, full download then clip + NDVI
    at.radio(key="planetary_mode").set_value("Full files – whole scenes (selected bands)").run()
    at.multiselect(key="planetary_prods").set_value(["NDVI – vegetation"]).run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    print("full mode exc:", list(at.exception), "|", [m.value for m in at.success if "finished" in m.value])
    print("full files:", sorted(os.listdir(f"{out}/LC09_L2SP_147036_20240712_02_T1")))
    cd = [x for x in os.listdir(out) if x.endswith("_clip")][0]; print("clip folder:", cd, sorted(os.listdir(f"{out}/{cd}"))[-3:])
    nv = [f for f in os.listdir(f"{out}/{cd}") if "NDVI" in f][0]; print("NDVI west:", px(f"{out}/{cd}/{nv}", .25), "(expect 0.75)")
    # ---- Sentinel-1 RTC
    at.radio(key="planetary_mode").set_value("Only my area – clipped straight from the cloud (fast, small files)").run()
    at.selectbox(key="planetary_col").set_value("Sentinel-1 RTC – radar, terrain corrected (10 m)").run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    at.checkbox(key="planetary_all").check().run()
    print("S1 products:", at.multiselect(key="planetary_prods").options)
    at.multiselect(key="planetary_prods").set_value(at.multiselect(key="planetary_prods").options).run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    d = [x for x in os.listdir(out) if "Sentinel_1" in x][0]; print("S1 folder:", d, sorted(os.listdir(f"{out}/{d}")))
    vv = [f for f in os.listdir(f"{out}/{d}") if f.endswith("VV_dB.tif")][0]; print("VV dB:", px(f"{out}/{d}/{vv}", .5), "(expect -10) | exc:", list(at.exception))
    # ---- DEM (two tiles -> one)
    at.selectbox(key="planetary_col").set_value("Copernicus DEM 30 m – elevation").run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    print("DEM tiles:", len(at.data_editor[0].value), "| preselected:", list(at.data_editor[0].value["Select"]))
    at.multiselect(key="planetary_prods").set_value(["Hillshade", "Slope (degrees)"]).run()
    b = [b for b in at.button if b.label.startswith("⬇️")][0]; print("button:", b.label); b.click().run()
    d = f"{out}/DEM_Copernicus_DEM_30_m"; print("DEM files:", sorted(os.listdir(d)), "| exc:", list(at.exception))
    e = gdal.Open(f"{d}/DEM_Copernicus_DEM_30_m_elevation.tif"); a = e.ReadAsArray(); w = a.shape[1]
    print(f"elevation west {a[a.shape[0]//2, w//4]:.0f} < east {a[a.shape[0]//2, 3*w//4]:.0f}; seam row continuous: {np.all(np.diff(a[a.shape[0]//2, w//4:3*w//4]) >= -1)}")
    sl = gdal.Open(f"{d}/DEM_Copernicus_DEM_30_m_Slope.tif").ReadAsArray(); print(f"slope centre {sl[sl.shape[0]//2, w//2]:.1f} deg")

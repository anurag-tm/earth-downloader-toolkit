import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""Regression: the three original providers still work inside the new shell."""
import io, os, json, re, shutil, datetime, zipfile, tarfile, requests, numpy as np
from unittest import mock
from osgeo import gdal, osr
import fake_cloud as F, fixtures as X
gdal.UseExceptions()
OUT = TESTS + "/out_reg"; shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)

def tif_bytes(val, w=400, res=30, dtype=gdal.GDT_UInt16, x0=None, y0=None):
    p = f"/vsimem/r{np.random.randint(1e9)}.tif"
    ds = gdal.GetDriverByName("GTiff").Create(p, w, w, 1, dtype)
    ds.SetGeoTransform((x0 if x0 is not None else X.CX - w * res / 2, res, 0, y0 if y0 is not None else X.CY + w * res / 2, 0, -res))
    s = osr.SpatialReference(); s.ImportFromEPSG(32643); ds.SetProjection(s.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(np.full((w, w), val)); ds = None
    f = gdal.VSIFOpenL(p, "rb"); gdal.VSIFSeekL(f, 0, 2); n = gdal.VSIFTellL(f); gdal.VSIFSeekL(f, 0, 0)
    b = gdal.VSIFReadL(1, n, f); gdal.VSIFCloseL(f); gdal.Unlink(p); return b

class R(F.R):
    pass
FOOT = X.ll_poly(X.CX - 30000, X.CY - 30000, X.CX + 30000, X.CY + 30000)

# ---------------- Bhoonidhi (LISS-IV): zip with BAND2/3/4
liss = io.BytesIO()
with zipfile.ZipFile(liss, "w") as z:
    for b, v in ((2, 300), (3, 200), (4, 900)):
        z.writestr(f"L4/BAND{b}.tif", tif_bytes(v, 1200, 50))
LISS = liss.getvalue()
# ---------------- USGS (Landsat L2 tar)
tb = io.BytesIO(); disp = "LC09_L2SP_147036_20240712_20240714_02_T1"
with tarfile.open(fileobj=tb, mode="w") as t:
    for b in range(1, 8):
        d = tif_bytes(round((0.1 + 0.2) / 2.75e-5)); ti = tarfile.TarInfo(f"{disp}_SR_B{b}.TIF"); ti.size = len(d); t.addfile(ti, io.BytesIO(d))
TAR = tb.getvalue()

def post(url, json=None, data=None, headers=None, timeout=None, **k):
    # Bhoonidhi
    if "bhoonidhi-api" in url:
        if "auth/token" in url: return R(200, {"access_token": "BT", "refresh_token": "BR", "expires_in": 1200})
        if "logout" in url: return R(200, {})
        return R(200, {"features": [{"id": "RAF12JUL2024_L4", "collection": "ResourceSat-2A_LISS4-MX70_L2", "geometry": FOOT,
                                     "properties": {"datetime": "2024-07-12T00:00:00Z", "Online": "Y", "Path": "95", "Row": "46", "Subscene_ID": "D"}}], "links": []})
    # Copernicus
    if "openid-connect/token" in url:
        return R(200, {"access_token": "CT", "refresh_token": "CR", "expires_in": 600, "refresh_expires_in": 3600})
    if url.endswith("/api/v1/process"):
        bb = json["input"]["bounds"]["bbox"]; res = json["output"]["resx"]
        w = int(round((bb[2] - bb[0]) / res)); p = f"/vsimem/p{np.random.randint(1e9)}.tif"
        ds = gdal.GetDriverByName("GTiff").Create(p, w, int(round((bb[3] - bb[1]) / res)), 3, gdal.GDT_Byte)
        ds.SetGeoTransform((bb[0], res, 0, bb[3], 0, -res)); s = osr.SpatialReference(); s.ImportFromEPSG(int(json["input"]["bounds"]["properties"]["crs"].rsplit("/", 1)[1])); ds.SetProjection(s.ExportToWkt())
        for i in range(3): ds.GetRasterBand(i + 1).Fill(100 + i)
        ds = None; f = gdal.VSIFOpenL(p, "rb"); gdal.VSIFSeekL(f, 0, 2); n = gdal.VSIFTellL(f); gdal.VSIFSeekL(f, 0, 0)
        return R(200, content=gdal.VSIFReadL(1, n, f))
    # USGS M2M
    if "m2m.cr.usgs.gov" in url:
        ep = url.rsplit("/", 1)[1]
        ok = lambda d: R(200, {"data": d, "errorCode": None})
        if ep == "login-token": return ok("UKEY")
        if ep == "scene-search": return ok({"results": [{"entityId": "E1", "displayId": disp, "cloudCover": "4", "spatialCoverage": FOOT,
                                                       "temporalCoverage": {"startDate": "2024-07-12"}, "browse": []}], "totalHits": 1, "nextRecord": None})
        if ep == "download-options": return ok([{"id": "B1", "entityId": "E1", "available": True, "productName": "Landsat Collection 2 Level-2 Product Bundle", "secondaryDownloads": []}])
        if ep == "download-request": return ok({"availableDownloads": [{"url": "https://dds.cr.usgs.gov/x/" + disp + ".tar"}], "preparingDownloads": [], "failed": []})
        return ok(True)
    raise AssertionError("POST " + url)

def get(url, params=None, headers=None, stream=False, timeout=None, allow_redirects=True, **k):
    if "bhoonidhi-api" in url and "download" in url:
        return R(200, content=LISS, headers={"Content-Disposition": 'attachment; filename="RAF12JUL2024_L4.zip"', "Content-Length": str(len(LISS))})
    if "catalogue.dataspace" in url and url.endswith("/Products"):
        return R(200, {"value": [{"Id": "c1", "Name": "S2B_MSIL2A_20240712T053641_N0510_R005_T43SFT_x.SAFE", "ContentLength": 1, "Online": True,
                                  "ContentDate": {"Start": "2024-07-12T05:36:41Z"}, "GeoFootprint": FOOT,
                                  "Attributes": [{"Name": "cloudCover", "Value": 4.0}, {"Name": "tileId", "Value": "43SFT"}]}]})
    if "dds.cr.usgs.gov" in url:
        return R(200, content=TAR, headers={"Content-Length": str(len(TAR)), "Content-Disposition": f'attachment; filename="{disp}.tar"'})
    return R(404, {})

os.chdir(REPO)
for f in os.listdir("."):
    if f.endswith(("_settings.json", "_last_search.json", "_last_aoi.json")): os.remove(f)
from streamlit.testing.v1 import AppTest
ti = lambda at, l: [t for t in at.text_input if t.label.startswith(l)][0]
with mock.patch("requests.post", post), mock.patch("requests.get", get), mock.patch("time.sleep", lambda s: None):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=900).run()
    print("START PAGE:", [b.label for b in at.button][:3], "| exc:", list(at.exception))
    at.sidebar.selectbox[0].set_value("bhoonidhi").run()
    # ---------- Bhoonidhi
    ti(at, "User ID").input("anurag"); ti(at, "Password").input("pw"); [b for b in at.sidebar.button if b.label == "Login"][0].click().run()
    [c for c in at.checkbox if c.label.startswith("Read cloud")][0].uncheck().run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    [c for c in at.checkbox if c.label == "Select all"][0].check().run()
    ti(at, "Download folder").input(f"{OUT}/bh").run()
    at.checkbox(key="dl_fcc").check().run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    print("BHOONIDHI exc:", list(at.exception), "| msg:", [m.value for m in at.success if "Done" in m.value], "| files:", sorted(os.listdir(f"{OUT}/bh")))
    print("   settings file still in app folder:", os.path.exists("bhoonidhi_settings.json"))
    # ---------- Copernicus (ready-made, mosaic)
    at.sidebar.selectbox[0].set_value("copernicus").run()
    [t for t in at.sidebar.text_input if t.label.startswith("E-mail")][0].input("me@x"); [t for t in at.sidebar.text_input if t.label == "Password"][0].input("pw")
    [b for b in at.sidebar.button if b.label == "Log in"][0].click().run()
    [t for t in at.sidebar.text_input if t.label == "Client ID"][0].input("sh-1"); [t for t in at.sidebar.text_input if t.label == "Client secret"][0].input("s")
    [b for b in at.sidebar.button if b.label == "Save API client"][0].click().run()
    at.radio(key="cop_when").set_value("One cloud-free mosaic of the whole period").run()
    ti(at, "Save to folder").input(f"{OUT}/cop").run()
    [b for b in at.button if "Make & download" in b.label][0].click().run()
    print("COPERNICUS exc:", list(at.exception), "| msg:", [m.value[:30] for m in at.success if "saved" in m.value], "| files:", sorted(os.listdir(f"{OUT}/cop")))
    # ---------- USGS
    at.sidebar.selectbox[0].set_value("usgs").run()
    [t for t in at.sidebar.text_input if t.label == "ERS username"][0].input("anurag"); [t for t in at.sidebar.text_input if t.label == "Application token"][0].input("T")
    [b for b in at.sidebar.button if b.label == "Log in"][0].click().run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    [c for c in at.checkbox if c.label == "Select all shown"][0].check().run()
    ti(at, "Save to folder").input(f"{OUT}/usgs").run()
    at.multiselect(key="usgs_prods").set_value(["TCC", "NDVI"]).run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    print("USGS exc:", list(at.exception), "| msg:", [m.value[:40] for m in at.success if "downloaded" in m.value], "| files:", sorted(os.listdir(f"{OUT}/usgs")))
    cd = [d for d in os.listdir(f"{OUT}/usgs") if d.endswith("_clip")][0]; print("   clip folder:", [f for f in os.listdir(f"{OUT}/usgs/{cd}") if "TCC" in f or "NDVI" in f])
    # ---------- switch back: Bhoonidhi login & results kept
    at.sidebar.selectbox[0].set_value("bhoonidhi").run()
    print("BACK TO BHOONIDHI: still logged in:", [s.value for s in at.sidebar.success][:1], "| results kept:", len(at.data_editor) > 0, "| exc:", list(at.exception))

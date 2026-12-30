import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""Lake 3D page: only a lake shapefile is given; the DEM comes from (simulated) AWS,
the image from (simulated) Planetary Computer. Checks the files and the 3D data."""
import os, json, re, base64, shutil, numpy as np, requests
from unittest import mock
from osgeo import gdal, ogr, osr
import fake_cloud as F, fixtures as X
BASE = F.start(); F.REAL_GET, F.REAL_POST = requests.get, requests.post
ES = "https://earth-search.aws.element84.com/v1"; PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
OK = []
def check(n, c, i=""): OK.append(bool(c)); print(("PASS " if c else "FAIL ") + n, i)
H = 5000; R0 = 350.0; LAKE_Z = 4500.0
# DEM: two 1x1 deg-style tiles in EPSG:4326 covering the area, bowl valley, flat lake surface
from pyproj import Transformer
to_ll = Transformer.from_crs(32643, 4326, always_xy=True)
lon0, lat0 = to_ll.transform(X.CX, X.CY)
res = 1 / 3600
n = 400
lons = lon0 - 0.1 + (np.arange(n) + .5) * 0.2 / n * 0 + (np.arange(n) + .5) * res - n * res / 2
def dem_tile(i, lo_start):
    cols = n // 2
    lon = lo_start + (np.arange(cols) + .5) * res
    lat = lat0 + n * res / 2 - (np.arange(n) + .5) * res
    LON, LAT = np.meshgrid(lon, lat)
    fw = Transformer.from_crs(4326, 32643, always_xy=True)
    x, y = fw.transform(LON, LAT)
    r = np.hypot(x - X.CX, y - X.CY)
    z = LAKE_Z + 40 + 0.08 * (y - X.CY) + 0.00008 * (x - X.CX) ** 2
    z = np.where(r < R0 + 15, LAKE_Z, z).astype(np.float32)
    F.cog(os.path.join(F.ROOT, f"aws/DEM/t{i}.tif"), z, (lo_start, res, 0, lat0 + n * res / 2, 0, -res), 4326, dtype=gdal.GDT_Float32)
    return {"type": "Feature", "id": f"Copernicus_DSM_COG_10_N34_00_E077_00_DEM_{i}", "collection": "cop-dem-glo-30",
            "geometry": {"type": "Polygon", "coordinates": [[[lo_start, lat0 - n * res / 2], [lo_start + cols * res, lat0 - n * res / 2], [lo_start + cols * res, lat0 + n * res / 2], [lo_start, lat0 + n * res / 2], [lo_start, lat0 - n * res / 2]]]},
            "assets": {"data": {"href": BASE + f"/aws/DEM/t{i}.tif"}}, "properties": {"datetime": "2021-04-22T00:00:00Z"}}
F.CATALOG[(ES, "cop-dem-glo-30")] = [dem_tile(0, lon0 - n * res / 2), dem_tile(1, lon0)]
# FABDEM: one tile at the address the app builds (1x1 degree name, 10x10 degree folder), 5 m lower
_os.environ["EIT_FABDEM_URL"] = BASE + "/fab/{group}/{tile}_FABDEM_V1-2.tif"
def fab_tile():
    lon = lon0 - n * res / 2 + (np.arange(n) + .5) * res; lat = lat0 + n * res / 2 - (np.arange(n) + .5) * res
    LON, LAT = np.meshgrid(lon, lat); x, y = Transformer.from_crs(4326, 32643, always_xy=True).transform(LON, LAT)
    z = LAKE_Z + 40 + 0.08 * (y - X.CY) + 0.00008 * (x - X.CX) ** 2
    z = np.where(np.hypot(x - X.CX, y - X.CY) < R0 + 15, LAKE_Z, z).astype(np.float32) - 5
    import math
    la, lo = math.floor(lat0), math.floor(lon0); ga, go = la // 10 * 10, lo // 10 * 10
    name = f"fab/N{ga:02d}E{go:03d}-N{ga + 10:02d}E{go + 10:03d}_FABDEM_V1-2/N{la:02d}E{lo:03d}_FABDEM_V1-2.tif"
    F.cog(os.path.join(F.ROOT, name), z, (lon0 - n * res / 2, res, 0, lat0 + n * res / 2, 0, -res), 4326, nodata=-9999, dtype=gdal.GDT_Float32)
    return name
FAB = fab_tile()
# Sentinel-2 on Planetary Computer, two dates: least-cloudy one cloudy over the lake (SCL), other clear
KEYS = {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir1": "B11", "swir2": "B12"}
def s2(d, cloud, blob):
    assets = {}
    for b, key in list(KEYS.items()) + [("scl", "SCL")]:
        rs = 20 if b in ("swir1", "swir2", "scl") else 10; m = int(2 * H / rs)
        c = (np.arange(m) + .5) * rs - H; xx, yy = np.meshgrid(c, -c); wet = np.hypot(xx, yy) < R0
        if b == "scl":
            arr = np.where(wet, 6, 5).astype(np.uint8)
            if blob: arr[np.abs(yy) < 2000] = 9
            dt = gdal.GDT_Byte
        else:
            v = {"blue": (.06, .10), "green": (.08, .11), "red": (.05, .12), "nir": (.02, .18), "swir1": (.01, .22), "swir2": (.008, .15)}[b]
            arr = np.where(wet, round((v[0] + .1) / 1e-4), round((v[1] + .1) / 1e-4)).astype(np.uint16); dt = gdal.GDT_UInt16
        F.cog(os.path.join(F.ROOT, f"mpc/l3/{d}/{key}.tif"), arr, (X.CX - H, rs, 0, X.CY + H, 0, -rs), 32643, nodata=0, dtype=dt)
        a = {"href": BASE + f"/mpc/l3/{d}/{key}.tif"}
        if b != "scl": a["raster:bands"] = [{"scale": 1e-4, "offset": -0.1, "nodata": 0}]
        assets[key] = a
    return {"type": "Feature", "id": f"S2B_{d}", "collection": "sentinel-2-l2a", "geometry": X.ll_poly(X.CX - H, X.CY - H, X.CX + H, X.CY + H),
            "assets": assets, "properties": {"datetime": f"{d}T05:36:41Z", "eo:cloud_cover": cloud, "s2:mgrs_tile": "43SFT", "platform": "Sentinel-2B",
                           "s2:mean_solar_zenith": 38.0, "s2:mean_solar_azimuth": 152.0}}
F.CATALOG[(PC, "sentinel-2-l2a")] = [s2("2025-08-12", 3.0, True), s2("2025-09-01", 9.0, False)]
# lake shapefile in UTM 43N
d = TESTS + "/out_l3"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
srs = osr.SpatialReference(); srs.ImportFromEPSG(32643)
ring = ogr.Geometry(ogr.wkbLinearRing)
for a in np.linspace(0, 2 * np.pi, 241): ring.AddPoint_2D(X.CX + R0 * np.cos(a), X.CY + R0 * np.sin(a))
poly = ogr.Geometry(ogr.wkbPolygon); poly.AddGeometry(ring)
ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(d + "/Test_lake.shp"); lyr = ds.CreateLayer("lake", srs, ogr.wkbPolygon)
f = ogr.Feature(lyr.GetLayerDefn()); f.SetGeometry(poly); lyr.CreateFeature(f); ds = None
import geopandas as gpd
REF = gpd.read_file(d + "/Test_lake.shp").to_crs(32643).area.sum()
os.chdir(REPO); _sys.path.insert(0, REPO)
for fn in ("lake3d_settings.json", "app_settings.json"):
    if os.path.exists(fn): os.remove(fn)
import providers.planetary.config as PCC; PCC.BLOB_HOSTS = (".blob.core.windows.net", "127.0.0.1")
from streamlit.testing.v1 import AppTest
with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=600).run()
    at.sidebar.selectbox[0].set_value("lake3d").run()
    check("page opens", not at.exception, [h.value for h in at.subheader])
    at.radio(key="l3_how").set_value("Path on this computer").run()
    at.text_input(key="l3_path").input(d + "/Test_lake.shp").run()
    print("success:", [s.value for s in at.success])
    at.radio(key="l3_imode").set_value("Sentinel-2: fetch the clearest image of a season").run()
    at.number_input(key="l3_year").set_value(2025).run()
    at.text_input(key="l3_out").input(d + "/out").run()
    at.checkbox(key="l3_grow").uncheck().run()
    [b for b in at.button if b.label.startswith("🏔️")][0].click().run()
    check("no error", not at.exception and not at.error, (list(at.exception), [e.value for e in at.error]))
    od = d + "/out/Test_lake_lake3d"; files = sorted(os.listdir(od)) if os.path.isdir(od) else []
    check("files written", {"Test_lake_DEM.tif", "Test_lake_lake.geojson", "Test_lake_image.jpg", "Test_lake_3d.html"} <= set(files), files)
    html = open(od + "/Test_lake_3d.html").read()
    D = json.loads(re.search(r"window.LAKE_DATA = (\{.*?\});</script>", html, re.S).group(1))
    q = np.frombuffer(base64.b64decode(D["dem"]), "<u2").reshape(D["H"], D["W"])
    check("compact DEM (uint16, 0.1 m)", D["demFmt"] == "u16" and D["zs"] == 0.1, (D["demFmt"], D["z0"]))
    dem = np.where(q == 65535, -32767, D["z0"] + q * D["zs"]).astype(np.float32)
    check("UTM 43N, 30 m grid", D["epsg"] == 32643 and abs(D["sx"] - 30) < 1e-6, (D["epsg"], D["sx"], D["W"], D["H"]))
    check("area = CWC calculator (to_crs 32643)", abs(D["area"] - REF) < 0.01, (D["area"], REF))
    cy, cx = D["H"] // 2, D["W"] // 2
    check("two DEM tiles joined, no gap", (dem > 0).all(), int((dem <= 0).sum()))
    xs = D["x0"] + (np.arange(D["W"]) + .5) * D["sx"]; ys = D["y0"] + (np.arange(D["H"]) + .5) * D["sy"]
    XX, YY = np.meshgrid(xs, ys); inl = np.hypot(XX - X.CX, YY - X.CY) < R0 - 40
    check("lake surface from the DEM = 4500 m", abs(np.median(dem[inl]) - LAKE_Z) < 0.5, float(np.median(dem[inl])))
    check("extent ≈ lake + 2.5 km", abs(D["W"] * 30 - (2 * R0 + 5000)) < 100, D["W"] * 30)
    check("image: clear date chosen (cloudy one skipped)", "2025-09-01" in D["note"], D["note"])
    check("viewer html embedded once", html.count("window.LAKE_DATA =") == 1 and "three.min.js" in html)
    # ---- catchment: valley rises to the north, so everything north of the lake drains into it
    C = D.get("catch") or {}
    lab = np.frombuffer(base64.b64decode(C.get("lab", "")), np.uint8).reshape(D["H"], D["W"]) if C else None
    check("catchment files written", {"Test_lake_catchments.geojson", "Test_lake_catchments.csv", "Test_lake_catchment_outline.geojson"} <= set(files), files)
    north = YY > X.CY + R0 + 300; south = YY < X.CY - R0 - 300
    check("catchment: north drains in, south drains away", lab is not None and (lab[north] != 255).mean() > 0.97 and (lab[south] == 255).mean() > 0.97,
          None if lab is None else ((lab[north] != 255).mean(), (lab[south] == 255).mean()))
    check("catchment reaches the map edge (valley goes on)", C.get("cut") is True, C.get("cut"))
    cg = gpd.read_file(od + "/Test_lake_catchments.geojson")
    check("catchment GeoJSON areas add up", abs(cg["area_km2"].sum() - C["total"]) < 0.01 and "Lake surface" in set(cg["name"]),
          (round(cg["area_km2"].sum(), 3), round(C["total"], 3), list(cg["name"])))
    # ---- FABDEM (cloud tiles by name)
    at.selectbox(key="l3_dem").set_value("FABDEM 30 m (forests & buildings removed, non-commercial)").run()
    check("FABDEM licence note shown", any("non-commercial" in c.value for c in at.caption))
    [b for b in at.button if b.label.startswith("🏔️")][0].click().run()
    check("FABDEM: no error", not at.exception and not at.error, (list(at.exception), [e.value for e in at.error]))
    Df = json.loads(re.search(r"window.LAKE_DATA = (\{.*?\});</script>", open(od + "/Test_lake_3d.html").read(), re.S).group(1))
    qf = np.frombuffer(base64.b64decode(Df["dem"]), "<u2").reshape(Df["H"], Df["W"]); demf = Df["z0"] + qf * Df["zs"]
    xs2 = Df["x0"] + (np.arange(Df["W"]) + .5) * Df["sx"]; ys2 = Df["y0"] + (np.arange(Df["H"]) + .5) * Df["sy"]
    X2, Y2 = np.meshgrid(xs2, ys2)
    check("FABDEM read (lake 5 m lower than Copernicus here)", abs(np.median(demf[np.hypot(X2 - X.CX, Y2 - X.CY) < R0 - 40]) - (LAKE_Z - 5)) < 0.5 and "FABDEM" in Df["note"],
          (float(np.median(demf[np.hypot(X2 - X.CX, Y2 - X.CY) < R0 - 40])), Df["note"]))
    at.selectbox(key="l3_dem").set_value("Copernicus DEM 30 m (AWS)").run()
    # ---- own DEM (path) + own 4-band image in WGS84, lake drawn in band 4 only
    ll = Transformer.from_crs(32643, 4326, always_xy=True); lo0, la0 = ll.transform(X.CX, X.CY)
    m = 600; rs = 1.2e-4; img = np.zeros((4, m, m), np.uint16)
    lon = lo0 - m * rs / 2 + (np.arange(m) + .5) * rs; lat = la0 + m * rs / 2 - (np.arange(m) + .5) * rs
    LON, LAT = np.meshgrid(lon, lat); xx, yy = Transformer.from_crs(4326, 32643, always_xy=True).transform(LON, LAT)
    wet = np.hypot(xx - X.CX, yy - X.CY) < R0
    img[0] = 300; img[1] = 400; img[2] = 500; img[3] = np.where(wet, 2000, 600)
    ds = gdal.GetDriverByName("GTiff").Create(d + "/own_img.tif", m, m, 4, gdal.GDT_UInt16)
    ds.SetGeoTransform((lo0 - m * rs / 2, rs, 0, la0 + m * rs / 2, 0, -rs)); s4 = osr.SpatialReference(); s4.ImportFromEPSG(4326); ds.SetProjection(s4.ExportToWkt())
    for k in range(4): ds.GetRasterBand(k + 1).WriteArray(img[k])
    ds = None
    shutil.copy(od + "/Test_lake_DEM.tif", d + "/own_dem.tif")
    at.selectbox(key="l3_dem").set_value("My own DEM file (upload or path, e.g. HMA 8 m)").run()
    at.radio(key="l3_dhow").set_value("Path on this computer").run()
    at.text_input(key="l3_own").input(d + "/own_dem.tif").run()
    at.radio(key="l3_imode").set_value("My own image (e.g. the one I digitised the lake on)").run()
    at.radio(key="l3_ihow").set_value("Path on this computer").run()
    at.text_input(key="l3_ipath").input(d + "/own_img.tif").run()
    print("band caption:", [c.value for c in at.caption if "band" in c.value][:1])
    at.number_input(key="l3_rb").set_value(4).run(); at.number_input(key="l3_gb").set_value(1).run(); at.number_input(key="l3_bb").set_value(2).run()
    [b for b in at.button if b.label.startswith("🏔️")][0].click().run()
    check("own DEM + own image: no error", not at.exception and not at.error, (list(at.exception), [e.value for e in at.error]))
    html = open(od + "/Test_lake_3d.html").read()
    D = json.loads(re.search(r"window.LAKE_DATA = (\{.*?\});</script>", html, re.S).group(1))
    check("note names own files and bands", "own_dem.tif" in D["note"] and "own_img.tif (bands 4-1-2)" in D["note"], D["note"])
    from PIL import Image
    P = np.array(Image.open(od + "/Test_lake_image.jpg")).astype(int); h, w = P.shape[:2]
    gx = D["x0"] + (np.arange(w) + .5) / w * D["W"] * D["sx"]; gy = D["y0"] + (np.arange(h) + .5) / h * D["H"] * D["sy"]
    GX, GY = np.meshgrid(gx, gy); rr = np.hypot(GX - X.CX, GY - X.CY)
    inside, outside = P[rr < R0 - 60], P[(rr > R0 + 60) & (rr < R0 + 800)]
    check("own image lands on the lake (band 4 as red only inside)", inside[:, 0].mean() > 200 and outside[:, 0].mean() < 60,
          (inside[:, 0].mean().round(), outside[:, 0].mean().round()))
    # ---- lake from coordinates only (found on Sentinel-2)
    at.selectbox(key="l3_dem").set_value("Copernicus DEM 30 m (AWS)").run()
    at.radio(key="l3_imode").set_value("No image (terrain colours)").run()
    at.radio(key="l3_how").set_value("Coordinates (find the lake on Sentinel-2)").run()
    at.number_input(key="l3_lat").set_value(round(lat0, 5)).run(); at.number_input(key="l3_lon").set_value(round(lon0, 5)).run()
    at.number_input(key="l3_fyear").set_value(2025).run()
    [b for b in at.button if b.label.startswith("🔎")][0].click().run()
    check("lake found from coordinates", not at.error, [e.value for e in at.error])
    cap = [c.value for c in at.caption if c.value.startswith("Lake outline")]
    suc = [x.value for x in at.success]
    print("found:", cap, suc)
    import re as _re
    a_km2 = float(_re.search(r"Lake area ([0-9.]+) km", suc[-1]).group(1)) if suc else 0
    check("found area within 5% of the true lake", abs(a_km2 - np.pi * R0 ** 2 / 1e6) / (np.pi * R0 ** 2 / 1e6) < 0.05, (a_km2, round(np.pi * R0 ** 2 / 1e6, 4)))
    check("clear date used (cloudy one skipped)", cap and "2025-09-01" in cap[0], cap)
    check("indices + shadow rule used", cap and "MNDWI > 0" in cap[0] and "terrain shadow checked" in cap[0], cap)
    # simple NDWI-only method still there
    at.radio(key="l3_fmeth").set_value("NDWI only (simple)").run()
    [b for b in at.button if b.label.startswith("🔎")][0].click().run()
    cap2 = [c.value for c in at.caption if c.value.startswith("Lake outline")]
    check("NDWI-only method works", not at.error and cap2 and "MNDWI" not in cap2[0], (cap2, [e.value for e in at.error]))
    at.radio(key="l3_fmeth").set_value("Water indices: NDWI + MNDWI, snow and terrain shadow removed").run()
    [b for b in at.button if b.label.startswith("🔎")][0].click().run()
    [b for b in at.button if b.label.startswith("🏔️")][0].click().run()
    built = [x for x in os.listdir(d + "/out") if x.startswith("lake_") and x.endswith("N_" + x.split("N_")[-1])] if os.path.isdir(d + "/out") else []
    check("3D model built from coordinates", not at.error and built and any(f.endswith("_3d.html") for f in os.listdir(d + "/out/" + built[0])), (built, [e.value for e in at.error]))
    # ---- grow the area until the catchment fits (here the valley goes on, so it grows to the limit)
    at.checkbox(key="l3_grow").check().run()
    [b for b in at.button if b.label.startswith("🏔️")][0].click().run()
    msgs = [m.value for m in at.markdown if "km around the lake" in m.value or "Catchment" in m.value]
    check("grow: area made larger, model still built", not at.exception and not at.error and any("trying" in m for m in msgs), (msgs[-4:], [e.value for e in at.error]))
print("ALL PASS" if all(OK) else f"{OK.count(False)} FAILED")
_sys.exit(0 if all(OK) else 1)

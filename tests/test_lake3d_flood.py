"""Lake 3D extras: downstream path, bathymetry gridding (points and raster), OpenStreetMap parsing. Offline."""
import os
import sys
import tempfile
import types

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from providers.lake3d import terrain as T  # noqa: E402


def load_page_helpers():
    """The page module runs Streamlit at import; take only its helper functions."""
    src = open(os.path.join(os.path.dirname(T.__file__), "page.py"), encoding="utf-8").read()
    start = src.index("# ------------------------------------------------------------ villages, roads and bridges")
    end = src.index("def build_html(")
    ns = {"np": np, "os": os, "tempfile": tempfile, "T": T}
    exec(src[start:end], ns)
    return ns


def ok(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra)
    if not cond:
        raise SystemExit(1)


# 1. downstream: a valley sloping to the east, lake at the west end
H, W, dx = 120, 200, 30.0
yy, xx = np.mgrid[0:H, 0:W]
dem = (4000 - xx * 8 + np.abs(yy - 60) * 15).astype(np.float32)
lake = (xx - 20) ** 2 + (yy - 60) ** 2 < 36
dem[lake] = dem[lake].max()
edge, L = T.downstream(dem, lake, dx, dx)
ok("downstream path leaves to the east", edge == "E", f"({edge}, {L / 1000:.2f} km)")
ok("downstream length about the valley length", 4.5e3 < L < 6.5e3)

P = load_page_helpers()
# 2. bathymetry from points: a bowl 20 m deep, lake = circle of 300 m radius, UTM 32643
from shapely.geometry import Point  # noqa: E402
import geopandas as gpd  # noqa: E402
gt = (500000.0, 30.0, 0.0, 3800000.0, 0.0, -30.0)
dem2 = np.full((60, 60), 3800.0, np.float32)
cx0, cy0 = 500000 + 30 * 30, 3800000 - 30 * 30
lake_geom = Point(cx0, cy0).buffer(300)
rng = np.random.default_rng(0)
ang, rad = rng.uniform(0, 2 * np.pi, 400), 290 * np.sqrt(rng.uniform(0, 1, 400))
px, py = cx0 + rad * np.cos(ang), cy0 + rad * np.sin(ang)
dep = 20 * (1 - (rad / 300) ** 2)
pts = gpd.GeoDataFrame({"depth": dep}, geometry=gpd.points_from_xy(px, py), crs=32643)
d, n, how = P["bathy_grid"](dem2, gt, 32643, lake_geom, 3800.0, P["BATH_KINDS"][0], pts=pts, field="depth")
cellA = 900.0
vol, true_vol = np.nansum(d) * cellA, np.pi * 300 ** 2 * 20 / 2
ok("bathymetry: NaN outside the lake", np.isnan(d[0, 0]) and np.isfinite(d[30, 30]))
ok("bathymetry: centre about 20 m", 16 < d[30, 30] < 21, f"({d[30, 30]:.1f} m)")
ok("bathymetry: volume within 15 % of the bowl", abs(vol / true_vol - 1) < 0.15, f"({vol / 1e6:.3f} vs {true_vol / 1e6:.3f} MCM)")
# bed elevations instead of depths give the same grid
pts["elev"] = 3800.0 - pts["depth"]
d2, _, _ = P["bathy_grid"](dem2, gt, 32643, lake_geom, 3800.0, P["BATH_KINDS"][1], pts=pts, field="elev")
ok("bathymetry: bed elevation = surface - depth", np.nanmax(np.abs(d2 - d)) < 1e-3)
# 3. raster: a depth GeoTIFF in lat/lon
from osgeo import gdal, osr  # noqa: E402
tmp = tempfile.mkdtemp()
rp = os.path.join(tmp, "depth.tif")
ds = gdal.GetDriverByName("GTiff").Create(rp, 60, 60, 1, gdal.GDT_Float32)
ds.SetGeoTransform(gt)
sr = osr.SpatialReference(); sr.ImportFromEPSG(32643); ds.SetProjection(sr.ExportToWkt())
r_, c_ = np.mgrid[0:60, 0:60]
X, Y = 500000 + (c_ + 0.5) * 30, 3800000 - (r_ + 0.5) * 30
rr = np.hypot(X - cx0, Y - cy0)
ds.GetRasterBand(1).WriteArray(np.where(rr < 300, 20 * (1 - (rr / 300) ** 2), -9999).astype(np.float32))
ds.GetRasterBand(1).SetNoDataValue(-9999)
ds = None
d3, n3, how3 = P["bathy_grid"](dem2, gt, 32643, lake_geom, 3800.0, P["BATH_KINDS"][0], raster=rp)
ok("bathymetry raster: read onto the DEM grid", how3 == "raster" and abs(d3[30, 30] - 20) < 1, f"({d3[30, 30]:.2f} m, {n3} cells)")
# 4. OpenStreetMap: parse an Overpass answer without the network
sample = {"elements": [
    {"type": "node", "lat": 34.10, "lon": 75.10, "tags": {"place": "village", "name": "Testgaon"}},
    {"type": "way", "tags": {"building": "yes"}, "geometry": [{"lat": 34.1, "lon": 75.1}, {"lat": 34.1001, "lon": 75.1001}]},
    {"type": "way", "tags": {"highway": "track"}, "geometry": [{"lat": 34.1, "lon": 75.1}, {"lat": 34.11, "lon": 75.11}]},
    {"type": "way", "tags": {"highway": "secondary", "bridge": "yes"}, "geometry": [{"lat": 34.1, "lon": 75.1}, {"lat": 34.1003, "lon": 75.1}]}]}


class R:
    def raise_for_status(self):
        pass

    def json(self):
        return sample


fake = types.ModuleType("requests")
fake.post = lambda *a, **k: R()
sys.modules["requests"] = fake
rect_ll = {"type": "Polygon", "coordinates": [[[75.0, 34.0], [75.2, 34.0], [75.2, 34.2], [75.0, 34.2], [75.0, 34.0]]]}
o = P["fetch_osm"](rect_ll, 32643)
ok("OpenStreetMap parsed", len(o["b"]) == 2 and len(o["r"]) == 1 and len(o["br"]) == 1 and o["p"][0][2] == "Testgaon", str({k: len(v) for k, v in o.items()}))
print("ALL PASS")

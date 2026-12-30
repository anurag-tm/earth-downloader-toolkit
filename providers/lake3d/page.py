"""
Lake 3D & GLOF: give only the lake outline. The page fetches the DEM for the lake area
(only that part is read from the cloud), optionally the clearest Sentinel-2 image, and
opens the interactive 3D model: CWC lake volume (4 formulas), modelled lake bed, water
level, breach parameters, breach animation with hydrograph, downstream flow path.
"""
import base64
import calendar
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile
from datetime import date

import numpy as np
import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from core import geo_common as gc  # noqa: E402
from providers.stac import engine as eng  # noqa: E402
from providers.lake3d import terrain as T  # noqa: E402
from providers.lake3d import water as WR  # noqa: E402

CFG = gc.Settings("lake3d")
ss = st.session_state
VIEWER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer.html")
MAX_SIDE = 1000                      # DEM cells per side sent to the 3D view

_DEM = lambda label, cid, asset: eng.Collection(label, (cid,), "dem", {"elevation": asset}, res=30,  # noqa: E731
                                               cloud_prop=None, static=True)
DEM_SOURCES = {
    "Copernicus DEM 30 m (AWS)": ("providers.aws.config", _DEM("Copernicus DEM 30 m", "cop-dem-glo-30", "data")),
    "Copernicus DEM 30 m (Planetary Computer)": ("providers.planetary.config", _DEM("Copernicus DEM 30 m", "cop-dem-glo-30", "data")),
    "ALOS World 3D 30 m (Planetary Computer)": ("providers.planetary.config", _DEM("ALOS AW3D30", "alos-dem", "data")),
    "NASADEM 30 m (Planetary Computer)": ("providers.planetary.config", _DEM("NASADEM", "nasadem", "elevation")),
    "FABDEM 30 m (forests & buildings removed, non-commercial)": "fabdem",
    "My own DEM file (upload or path, e.g. HMA 8 m)": None,
}
IMG_SOURCES = {"Sentinel-2 (Planetary Computer)": "providers.planetary.config",
               "Sentinel-2 (AWS)": "providers.aws.config"}


# ============================================================ helpers
def _cfg(module):
    import importlib
    return importlib.import_module(module).CONFIG


def read_lake(files=None, path=None):
    """Lake outline -> GeoDataFrame (any CRS). Shapefile parts, .zip, GeoJSON, GPKG, or a path."""
    import geopandas as gpd
    os.environ["SHAPE_RESTORE_SHX"] = "YES"          # a .shp without its .shx still opens
    try:
        from osgeo import gdal
        gdal.SetConfigOption("SHAPE_RESTORE_SHX", "YES")
    except Exception:
        pass
    if path:
        gdf = gpd.read_file(path)
    else:
        tmp = tempfile.mkdtemp()
        for f in files:
            data = f.getvalue()
            if f.name.lower().endswith(".zip"):
                zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
            else:
                with open(os.path.join(tmp, os.path.basename(f.name)), "wb") as fh:
                    fh.write(data)
        found = [os.path.join(r, n) for r, _, fs in os.walk(tmp) for n in fs
                 if n.lower().endswith((".shp", ".geojson", ".json", ".gpkg", ".kml"))]
        if not found:
            raise ValueError("Choose the lake's .shp file (with its .shx, .dbf and .prj), a .zip, .geojson or .gpkg.")
        gdf = gpd.read_file(found[0])
    gdf = gdf[gdf.geometry.notna()]
    gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    if gdf.empty:
        raise ValueError("No polygon in this file - the lake outline must be a polygon.")
    if gdf.crs is None:
        b = gdf.total_bounds
        if abs(b[0]) <= 180 and abs(b[2]) <= 180:
            gdf = gdf.set_crs(4326)
        else:
            raise ValueError("The file has no projection (.prj). Select the .prj file too.")
    return gdf


def find_lake(lat, lon, src, year, months, radius_km, thr, work, sink=None, method="indices", dem_src=None, own_dem=None):
    """Lake outline at a point: clearest Sentinel-2 image of the season (cloud checked with SCL over the
    area), water mapped by NDWI + MNDWI with snow and terrain shadow removed (water.py), or by the
    private model if there is one; the water body at (or within 300 m of) the point.
    Returns (GeoDataFrame, note)."""
    import geopandas as gpd
    from pyproj import Transformer
    from shapely.geometry import box, mapping
    from shapely.ops import transform, unary_union
    from providers.stac import timeseries as ts
    epsg = gc.utm_epsg(lon, lat)
    x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
    r = radius_km * 1000
    rect_ll = mapping(transform(Transformer.from_crs(epsg, 4326, always_xy=True).transform,
                                box(x - r, y - r, x + r, y + r).segmentize(100)))
    cfg = _cfg(IMG_SOURCES[src])
    col = next(c for c in cfg.collections if c.kind == "optical" and "sentinel-2" in c.ids[0])
    priv = WR.private_finder() if method == "private" else None
    refine, dem_note, extra = None, "", ("swir1",)
    if dem_src and dem_src.startswith("My own") and not (own_dem and os.path.isfile(own_dem)):
        dem_src = list(DEM_SOURCES)[0]                         # uploaded own DEM: use the cloud DEM for this step
    if method in ("indices", "private"):
        dem = None
        if dem_src:
            try:                                               # DEM of the search box, for shadow and slope
                rect_d = mapping(transform(Transformer.from_crs(epsg, 4326, always_xy=True).transform,
                                           box(x - r - 300, y - r - 300, x + r + 300, y + r + 300)))
                dem = fetch_dem(dem_src, own_dem, {"epsg": epsg}, None, rect_d, work, sink)
            except Exception as e:
                dem_note = f" (DEM not read, terrain shadow not checked: {str(e)[:80]})"
        cache = {}

        def grid_dem(gt, shp):
            if dem is None:
                return None
            k = (tuple(gt), shp)
            if k not in cache:
                cache[k] = WR.dem_on_grid(dem[0], dem[1], dem[2], gt, shp)
            return cache[k]

        def _refine(refl, clear, idx, gt, wkt, item):
            z = grid_dem(gt, idx.shape)
            sun = WR.sun_angles(item)
            if priv is not None:
                illum = None
                if z is not None and sun is not None:
                    zf = np.where(np.isnan(z), np.nanmedian(z), z)
                    ci, cast = WR.terrain_light(zf, abs(gt[1]), *sun)
                    illum = np.where(cast | (ci <= 0), 0, ci).astype(np.float32)
                point = ((y - gt[3]) / gt[5], (x - gt[0]) / gt[1])     # (row, col) of the user's point
                return priv.find(refl, clear, gt, z, illum, point, sink)
            return WR.water_rule(refl, clear, idx, thr, z, abs(gt[1]), sun)
        refine = _refine
        if priv is not None:
            extra = ("swir1", "swir2")
    res, why = None, []
    for yr in (year, year - 1, year - 2):
        if priv is not None and hasattr(priv, "find_point"):        # the add-on's own inputs, if it has them here
            try:
                got = priv.find_point(lat, lon, yr, r, work, sink)
            except Exception as e:
                got, _ = None, why.append(f"{yr}: {e}")
            if got is not None:
                m, g_t, g_epsg, rule = got
                if m.any():
                    from osgeo import osr
                    srs = osr.SpatialReference()
                    srs.ImportFromEPSG(int(g_epsg))
                    polys = ts._polygons(m, g_t, srs.ExportToWkt(), 0.0)
                    geom = unary_union(polys).simplify(4).buffer(0)
                    gdf = gpd.GeoDataFrame({"source": [rule[:250]]}, geometry=[geom], crs=int(g_epsg))
                    return gdf, f"found with {rule}"
                why.append(f"{yr}: no water at the point")
                continue
        try:
            res = ts.run_year(cfg, col, rect_ll, yr, months, 40, 5, "Water / glacial lakes (NDWI)", thr, 0.0005, True,
                              work, sink, extra_bands=extra, refine=refine)
            if res["polys"]:
                break
            why.append(f"{yr}: no water at the point")
            res = None
        except Exception as e:
            why.append(f"{yr}: {e}")
    if res is None:
        raise RuntimeError("No lake found at this point - " + "; ".join(why)[:300] +
                           ". Check the coordinates (they must be on the water), or try another season.")
    geom = unary_union(res["polys"]).simplify(4).buffer(0)
    rule = res.get("rule") or f"NDWI > {thr}"
    gdf = gpd.GeoDataFrame({"source": [f"Sentinel-2 {res['date']}: {rule}"[:250]]}, geometry=[geom], crs=res["epsg"])
    return gdf, f"found on Sentinel-2 of {res['date']} ({rule}){dem_note}"


def lake_info(gdf):
    """Area in m² in the lake's UTM zone (same as the CWC calculator), outline in UTM and WGS84."""
    ll = gdf.to_crs(4326)
    c = ll.union_all().centroid if hasattr(ll, "union_all") else ll.unary_union.centroid
    epsg = gc.utm_epsg(c.x, c.y)
    utm = gdf.to_crs(epsg)
    geom = utm.union_all() if hasattr(utm, "union_all") else utm.unary_union
    return {"epsg": epsg, "area": float(utm.area.sum()), "utm": geom, "lon": c.x, "lat": c.y}


def aoi_rect(info, buf_m, extra=(0, 0, 0, 0)):
    """Rectangle around the lake (UTM) and the same as a WGS84 polygon for cloud clipping.
    extra: metres added on the west, south, east and north sides (to follow the flood down the valley)."""
    from pyproj import Transformer
    from shapely.geometry import box, mapping
    from shapely.ops import transform
    x0, y0, x1, y1 = info["utm"].bounds
    rect = box(x0 - buf_m - extra[0], y0 - buf_m - extra[1], x1 + buf_m + extra[2], y1 + buf_m + extra[3]).segmentize(200)
    to_ll = Transformer.from_crs(info["epsg"], 4326, always_xy=True).transform
    return rect, mapping(transform(to_ll, rect))


def fetch_dem(src, own_path, info, rect, rect_ll, work, sink=None):
    """DEM for the rectangle, in the lake's UTM zone. Returns (array, gt, epsg, label)."""
    from osgeo import gdal
    gdal.UseExceptions()
    out = os.path.join(work, "dem.tif")
    if src.startswith("My own"):
        if not own_path or not os.path.isfile(own_path):
            raise ValueError("Give the full path of your DEM file (GeoTIFF).")
        cut = gc.write_aoi(rect_ll, work)
        gdal.Warp(out, own_path, dstSRS=f"EPSG:{info['epsg']}", cutlineDSName=cut, cropToCutline=True,
                  dstNodata=-32767, resampleAlg="bilinear", creationOptions=["COMPRESS=DEFLATE"])
        label = os.path.basename(own_path)
    elif DEM_SOURCES[src] == "fabdem":
        from shapely.geometry import shape
        urls = T.fabdem_urls(shape(rect_ll).bounds)
        if sink:
            sink.write(f"reading {len(urls)} FABDEM tile(s), only the lake area...")
        opts = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "3", "GDAL_HTTP_RETRY_DELAY": "2",
                "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif"}
        for k, v in opts.items():
            gdal.SetConfigOption(k, v)
        found, why = [], ""
        for u in urls:
            try:
                if gdal.Open("/vsicurl/" + u) is not None:
                    found.append("/vsicurl/" + u)
            except RuntimeError as e:                       # no tile there (sea) or not reachable
                why = str(e)[:160]
        if not found:
            raise RuntimeError("FABDEM: no tile could be read for this lake" + (f" ({why})" if why else "") +
                               ". Check the internet connection, or use Copernicus DEM 30 m (FABDEM is made from it).")
        gdal.BuildVRT(os.path.join(work, "fabdem.vrt"), found).FlushCache()
        cut = gc.write_aoi(rect_ll, work)
        gdal.Warp(out, os.path.join(work, "fabdem.vrt"), dstSRS=f"EPSG:{info['epsg']}", cutlineDSName=cut,
                  cropToCutline=True, srcNodata=-9999, dstNodata=-32767, resampleAlg="bilinear",
                  creationOptions=["COMPRESS=DEFLATE"])
        label = "FABDEM V1-2 30 m (non-commercial licence)"
    else:
        module, col = DEM_SOURCES[src]
        cfg = _cfg(module)
        if sink:
            sink.write("searching the DEM catalogue...")
        items = eng.search(cfg, col, rect_ll, None, None)
        if not items:
            raise RuntimeError(f"{src}: no DEM tile found for this lake.")
        paths, _ = eng.clip_from_cloud(cfg, col, items, ["elevation"], rect_ll, work, "dem_src", sink)
        if "elevation" not in paths:
            raise RuntimeError(f"{src}: the DEM could not be read.")
        ds = gdal.Open(paths["elevation"])
        srs = ds.GetSpatialRef()
        epsg = int(srs.GetAuthorityCode(None)) if srs and srs.GetAuthorityCode(None) else info["epsg"]
        ds = None
        if epsg != info["epsg"]:
            gdal.Warp(out, paths["elevation"], dstSRS=f"EPSG:{info['epsg']}", dstNodata=-32767, resampleAlg="bilinear")
        else:
            shutil.copy(paths["elevation"], out)
        label = src
    ds = gdal.Open(out)
    if max(ds.RasterXSize, ds.RasterYSize) > MAX_SIDE:            # keep the 3D view light
        k = max(ds.RasterXSize, ds.RasterYSize) / MAX_SIDE
        gt = ds.GetGeoTransform()
        ds = None
        small = os.path.join(work, "dem_small.tif")
        gdal.Warp(small, out, xRes=abs(gt[1]) * k, yRes=abs(gt[5]) * k, resampleAlg="average", dstNodata=-32767)
        shutil.move(small, out)
        ds = gdal.Open(out)
    a = ds.GetRasterBand(1).ReadAsArray().astype(np.float32)
    nd = ds.GetRasterBand(1).GetNoDataValue()
    if nd is not None:
        a[a == nd] = np.nan
    a[(a < -500) | (a > 9000)] = np.nan
    if np.isnan(a).all():
        raise RuntimeError("The DEM has no data over this lake.")
    gt = list(ds.GetGeoTransform())
    for _ in range(4):                                  # drop edge rows/columns outside the cut
        if np.isnan(a[0]).any(): a = a[1:]; gt[3] += gt[5]
        if np.isnan(a[-1]).any(): a = a[:-1]
        if np.isnan(a[:, 0]).any(): a = a[:, 1:]; gt[0] += gt[1]
        if np.isnan(a[:, -1]).any(): a = a[:, :-1]
    return a, tuple(gt), info["epsg"], label


def fetch_image(src, rect_ll, gt, shape, epsg, year, months, max_cloud, work, sink=None):
    """Clearest Sentinel-2 true colour of the season (cloud checked over the area with SCL),
    resampled onto the DEM extent. Returns (PNG data URL, date) or (None, reason)."""
    from providers.stac import timeseries as ts
    cfg = _cfg(IMG_SOURCES[src])
    col = next(c for c in cfg.collections if c.kind == "optical" and "sentinel-2" in c.ids[0])
    r, why = None, []
    for y in (year, year - 1, year - 2):
        try:
            r = ts.run_year(cfg, col, rect_ll, y, months, max_cloud, 5, "Water / glacial lakes (NDWI)",
                            0.25, 0.0, False, work, sink)
            break
        except Exception as e:
            why.append(f"{y}: {e}")
    if r is None:
        return None, "; ".join(why)[:300]
    from osgeo import gdal
    rgb = np.nan_to_num(r["rgb"], nan=0).astype(np.float32)
    mem = gdal.GetDriverByName("MEM").Create("", rgb.shape[1], rgb.shape[0], 3, gdal.GDT_Float32)
    mem.SetGeoTransform(r["gt"])
    mem.SetProjection(r["wkt"])
    for k in range(3):
        mem.GetRasterBand(k + 1).WriteArray(rgb[..., k])
        mem.GetRasterBand(k + 1).SetNoDataValue(0)
    a, valid = _onto_dem(mem, (1, 2, 3), gt, shape, epsg)
    if valid.sum() < 100:
        return None, "image does not cover the DEM"
    v = a[valid]
    lo, hi = float(np.percentile(v, 1)), float(np.percentile(v, 99.5))      # one stretch for all bands
    lo = max(0.0, min(lo, hi - 0.2))                                        # keep at least 0.2 reflectance of range
    hi = max(hi, lo + 0.2)
    a = np.clip((a - lo) / (hi - lo), 0, 1) ** 0.85
    a[~valid] = 0.15
    return _png(a), f"Sentinel-2, {r['date']}"


def _onto_dem(src_ds, bands, gt, shape, epsg):
    """Warp the given bands of a raster onto the DEM extent (finer grid). Returns (H', W', 3) float, valid mask."""
    from osgeo import gdal, osr
    H, W = shape
    x0, y0 = gt[0], gt[3]
    x1, y1 = x0 + W * gt[1], y0 + H * gt[5]
    s = osr.SpatialReference()
    s.ImportFromEPSG(epsg)
    tw = int(min(2048, max(256, W * 4)))
    th = int(round(tw * H / W))
    nd = src_ds.GetRasterBand(1).GetNoDataValue()
    vrt = gdal.Translate("", src_ds, format="VRT", bandList=list(bands))
    dst = gdal.Warp("", vrt, format="MEM", dstSRS=s.ExportToWkt(), outputBounds=(x0, min(y0, y1), x1, max(y0, y1)),
                    width=tw, height=th, resampleAlg="bilinear", srcNodata=0 if nd is None else nd, dstNodata=0,
                    outputType=gdal.GDT_Float32)
    a = np.dstack([dst.GetRasterBand(k + 1).ReadAsArray() for k in range(3)]).astype(np.float32)
    return a, (a > 0).all(-1)


def _png(a):
    """Image for the 3D view as JPEG (photos compress 5-10x better than PNG)."""
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def own_image(path, bands, gt, shape, epsg):
    """The user's own image (any projection, any number of bands), chosen bands as R, G, B,
    each stretched 2-98 % over the area. Returns (PNG data URL, label) or (None, reason)."""
    from osgeo import gdal
    gdal.UseExceptions()
    ds = gdal.Open(path)
    n = ds.RasterCount
    bands = [b if b <= n else n for b in bands]
    a, valid = _onto_dem(ds, bands, gt, shape, epsg)
    if valid.sum() < 100:
        return None, "the image does not cover the lake area"
    for k in range(3):
        v = a[..., k][valid]
        lo, hi = np.percentile(v, 2), np.percentile(v, 98)
        a[..., k] = (a[..., k] - lo) / max(hi - lo, 1e-6)
    a = np.clip(a, 0, 1) ** 0.9
    a[~valid] = 0.15
    return _png(a), f"{os.path.basename(path)} (bands {bands[0]}-{bands[1]}-{bands[2]})"


def _saved_upload(f, key):
    """Keep an uploaded file on disk for this session (its path)."""
    if not f:
        return ""
    tag = f"{key}:{f.name}:{f.size}"
    if ss.get(key + "_tag") != tag:
        d = tempfile.mkdtemp(prefix="lake3d_up_")
        path = os.path.join(d, os.path.basename(f.name))
        with open(path, "wb") as fh:
            fh.write(f.getbuffer())
        ss[key + "_tag"], ss[key + "_path"] = tag, path
    return ss[key + "_path"]


SEASONS4 = {"Year": range(1, 13), "Winter": (12, 1, 2), "Spring": (3, 4, 5), "Summer": (6, 7, 8), "Autumn": (9, 10, 11)}


def wind_stats(times, spd, dirs):
    """Per season: prevailing direction (16 sectors, speed-weighted), mean speed and the rose."""
    out = {}
    for k, months in SEASONS4.items():
        h = [0.0] * 16
        s = n = 0
        for t, v, d in zip(times, spd, dirs):
            if v is None or d is None or int(t[5:7]) not in months:
                continue
            h[int(round(d / 22.5)) % 16] += v
            s += v
            n += 1
        if n:
            kx = h.index(max(h))
            out[k] = {"dir": kx * 22.5, "speed": s / n, "rose": [x / s for x in h]}
    return out


def fetch_wind(lat, lon, timeout=25):
    """One year of hourly ERA5 10 m wind for the lake (Open-Meteo archive, free, no key)."""
    import requests
    y = date.today().year - 1
    r = requests.get("https://archive-api.open-meteo.com/v1/archive", timeout=timeout,
                     params={"latitude": round(lat, 4), "longitude": round(lon, 4), "start_date": f"{y}-01-01",
                             "end_date": f"{y}-12-31", "hourly": "wind_speed_10m,wind_direction_10m",
                             "wind_speed_unit": "ms", "timezone": "UTC"})
    r.raise_for_status()
    h = r.json()["hourly"]
    st = wind_stats(h["time"], h["wind_speed_10m"], h["wind_direction_10m"])
    if not st:
        raise RuntimeError("no wind values")
    return {"source": f"ERA5 {y} via Open-Meteo", "seasons": st}


def fetch_climate(lat, lon, elev, timeout=25):
    """One year of daily ERA5 temperature (corrected to the lake's elevation), rain and snowfall (Open-Meteo)."""
    import requests
    y = date.today().year - 1
    r = requests.get("https://archive-api.open-meteo.com/v1/archive", timeout=timeout,
                     params={"latitude": round(lat, 4), "longitude": round(lon, 4), "elevation": round(elev),
                             "start_date": f"{y}-01-01", "end_date": f"{y}-12-31", "timezone": "auto",
                             "daily": "temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,rain_sum,snowfall_sum"})
    r.raise_for_status()
    d = r.json()["daily"]
    if not d.get("time"):
        raise RuntimeError("no climate values")
    return {"source": f"ERA5 {y} via Open-Meteo · temperature corrected to the lake ({elev:.0f} m)", "elev": float(elev),
            "time": d["time"], "t": d["temperature_2m_mean"], "tmax": d["temperature_2m_max"], "tmin": d["temperature_2m_min"],
            "p": d["precipitation_sum"], "rain": d["rain_sum"], "snow": d["snowfall_sum"]}


def lake_surface(dem, gt, geom):
    """Median DEM height inside the lake outline (UTM), like the CWC calculator."""
    import shapely
    H, W = dem.shape
    xs = gt[0] + (np.arange(W) + 0.5) * gt[1]
    ys = gt[3] + (np.arange(H) + 0.5) * gt[5]
    X, Y = np.meshgrid(xs, ys)
    m = shapely.contains_xy(geom, X, Y)
    v = dem[m & ~np.isnan(dem)]
    return float(np.median(v)) if v.size else float(np.nanmedian(dem))


# ------------------------------------------------------------ villages, roads and bridges (OpenStreetMap)
OVERPASS = "https://overpass-api.de/api/interpreter"


def fetch_osm(rect_ll, epsg, timeout=90):
    """Buildings (centres), places, roads and bridges in the rectangle from OpenStreetMap, in the DEM's UTM metres."""
    import requests
    from pyproj import Transformer
    from shapely.geometry import shape
    w, s_, e, n = shape(rect_ll).bounds
    bb = f"({s_:.5f},{w:.5f},{n:.5f},{e:.5f})"
    q = (f"[out:json][timeout:{timeout}];("
         f'way["building"]{bb};'
         f'node["place"~"^(city|town|village|hamlet|isolated_dwelling|locality)$"]{bb};'
         f'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|track)$"]{bb};'
         f'way["bridge"]{bb};);out geom qt;')
    r = requests.post(OVERPASS, data={"data": q}, timeout=timeout + 30,
                      headers={"User-Agent": "EarthImageryToolkit (github.com/anurag-tm/earth-downloader-toolkit)"})
    r.raise_for_status()
    tr = Transformer.from_crs(4326, epsg, always_xy=True).transform
    b, roads, br, places = [], [], [], []
    for el in r.json().get("elements", []):
        tags = el.get("tags", {})
        if el["type"] == "node" and "place" in tags:
            x, y = tr(el["lon"], el["lat"])
            places.append([round(x, 1), round(y, 1), tags.get("name:en") or tags.get("name") or tags["place"], tags["place"]])
        elif el["type"] == "way" and el.get("geometry"):
            xs, ys = tr([p["lon"] for p in el["geometry"]], [p["lat"] for p in el["geometry"]])
            if "building" in tags:
                if len(b) < 60000:
                    b += [round(float(np.mean(xs)), 1), round(float(np.mean(ys)), 1)]
                continue
            flat = [round(float(v), 1) for xy in zip(xs, ys) for v in xy]
            if tags.get("bridge", "no") != "no":
                br.append(flat)
            elif "highway" in tags and len(roads) < 5000:
                roads.append(flat)
    return {"b": b, "r": roads, "br": br, "p": places}


# ------------------------------------------------------------ measured lake depths (bathymetry)
BATH_KINDS = ["Depth below the water surface (m, positive down)", "Bed elevation (m above sea level)"]


def read_points(files=None, path=None):
    """Survey points as a GeoDataFrame: CSV (lon/lat or x/y columns), zipped shapefile, shapefile parts, GeoJSON or GPKG."""
    import geopandas as gpd
    import pandas as pd
    work = tempfile.mkdtemp(prefix="bath_")
    if files:
        names = []
        for f in files:
            fp = os.path.join(work, f.name)
            open(fp, "wb").write(f.getbuffer())
            names.append(fp)
        main = next((p for p in names if p.lower().endswith((".csv", ".txt", ".zip", ".geojson", ".json", ".gpkg", ".shp"))), names[0])
        if main.lower().endswith(".shp"):
            main = next(p for p in names if p.lower().endswith(".shp"))
    else:
        main = path
    if not main or not os.path.isfile(main):
        raise ValueError("Choose the survey file.")
    if main.lower().endswith((".csv", ".txt")):
        df = pd.read_csv(main, sep=None, engine="python")
        low = {c.lower().strip(): c for c in df.columns}
        xc = next((low[k] for k in ("lon", "longitude", "long", "x", "easting", "e") if k in low), None)
        yc = next((low[k] for k in ("lat", "latitude", "y", "northing", "n") if k in low), None)
        if not xc or not yc:
            raise ValueError("The CSV needs lon and lat columns (or x and y in metres).")
        df = df.dropna(subset=[xc, yc])
        geo = df[xc].abs().max() <= 180 and df[yc].abs().max() <= 90
        return gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df[xc], df[yc]), crs=4326 if geo else None), (xc, yc)
    g = gpd.read_file(("zip://" + main) if main.lower().endswith(".zip") else main)
    g = g[g.geometry.notna()]
    g = g.set_geometry(g.geometry.representative_point())
    return g, None


def idw(cx, cy, px, py, pv, k=12, power=2.0):
    """Inverse-distance weighting from points (px, py, pv) to cells (cx, cy), k nearest, in chunks."""
    out = np.empty(len(cx), np.float32)
    k = min(k, len(px))
    for a in range(0, len(cx), 2000):
        d2 = (cx[a:a + 2000, None] - px[None, :]) ** 2 + (cy[a:a + 2000, None] - py[None, :]) ** 2
        idx = np.argpartition(d2, k - 1, axis=1)[:, :k] if len(px) > k else np.tile(np.arange(len(px)), (len(d2), 1))
        dd = np.take_along_axis(d2, idx, 1)
        w = 1.0 / np.maximum(dd, 1e-6) ** (power / 2)
        out[a:a + 2000] = (w * pv[idx]).sum(1) / w.sum(1)
    return out


def bathy_grid(dem, gt, epsg, geom, surf, kind, pts=None, field=None, raster=None, xy_epsg=None):
    """Depth below the lake surface (m) on the DEM grid inside the lake (NaN outside), from survey points or a raster."""
    H, W = dem.shape
    lake = T.lake_mask(dem.shape, gt, geom)
    if not lake.any():
        raise ValueError("The lake is not inside the DEM.")
    rr, cc = np.nonzero(lake)
    cx = gt[0] + (cc + 0.5) * gt[1]
    cy = gt[3] + (rr + 0.5) * gt[5]
    depth = np.full(dem.shape, np.nan, np.float32)
    to_depth = (lambda v: v) if kind == BATH_KINDS[0] else (lambda v: surf - v)
    if raster:
        from osgeo import gdal, osr
        sr = osr.SpatialReference(); sr.ImportFromEPSG(epsg)
        x1, y1 = gt[0] + W * gt[1], gt[3] + H * gt[5]
        ds = gdal.Warp("", raster, format="MEM", dstSRS=sr.ExportToWkt(), outputBounds=(gt[0], min(gt[3], y1), x1, max(gt[3], y1)),
                       width=W, height=H, resampleAlg="bilinear", dstNodata=-99999, outputType=gdal.GDT_Float32)
        a = ds.GetRasterBand(1).ReadAsArray()
        if gt[5] > 0:
            a = a[::-1]
        v = np.where(a[lake] <= -99990, np.nan, to_depth(a[lake].astype(np.float32)))
        ok = np.isfinite(v)
        if ok.sum() < 3:
            raise ValueError("The raster has no values over the lake.")
        if not ok.all():                                    # holes: from the nearest surveyed cells
            v[~ok] = idw(cx[~ok], cy[~ok], cx[ok], cy[ok], v[ok])
        depth[lake] = np.maximum(v, 0)
        return depth, int(ok.sum()), "raster"
    g = pts
    if g.crs is None:
        g = g.set_crs(xy_epsg or epsg, allow_override=True)
    g = g.to_crs(epsg)
    vals = to_depth(np.asarray(g[field], dtype=np.float64))
    px, py = g.geometry.x.to_numpy(), g.geometry.y.to_numpy()
    keep = np.isfinite(vals) & np.isfinite(px) & np.isfinite(py)
    px, py, vals = px[keep], py[keep], vals[keep]
    if len(vals) < 3:
        raise ValueError("Fewer than 3 usable survey points.")
    ring = np.zeros_like(lake)                               # the shore: depth 0
    ring[1:] |= lake[:-1]; ring[:-1] |= lake[1:]; ring[:, 1:] |= lake[:, :-1]; ring[:, :-1] |= lake[:, 1:]
    ring &= ~lake
    sr_, sc_ = np.nonzero(ring)
    sx, sy = gt[0] + (sc_ + 0.5) * gt[1], gt[3] + (sr_ + 0.5) * gt[5]
    inside = shapely_contains(geom, px, py)
    allx, ally = np.r_[px, sx], np.r_[py, sy]
    allv = np.r_[np.maximum(vals, 0), np.zeros(len(sx))]
    depth[lake] = np.maximum(idw(cx, cy, allx, ally, allv), 0)
    return depth, int(inside.sum()), "points"


def shapely_contains(geom, x, y):
    import shapely
    return shapely.contains_xy(geom, x, y)


def build_html(name, info, dem, gt, epsg, img, note, wind=None, climate=None, catch=None, bath=None, osm=None):
    from shapely.geometry import mapping
    g = mapping(info["utm"])
    polys = [g["coordinates"]] if g["type"] == "Polygon" else list(g["coordinates"])
    polys = [[[list(map(float, p[:2])) for p in ring] for ring in poly] for poly in polys]
    H, W = dem.shape
    z0 = float(np.nanmin(dem)) - 1.0                          # compact: 0.1 m steps above the lowest point
    q = np.where(np.isnan(dem), 65535, np.clip(np.round((dem - z0) / 0.1), 0, 65534)).astype("<u2")
    data = {"W": W, "H": H, "x0": gt[0], "y0": gt[3], "sx": gt[1], "sy": gt[5], "epsg": epsg,
            "demFmt": "u16", "z0": z0, "zs": 0.1, "dem": base64.b64encode(q.tobytes()).decode(),
            "polys": polys, "area": info["area"], "img": img, "title": name, "note": note, "wind": wind, "climate": climate}
    if catch is not None:
        lab, sm, cut = catch
        q8 = np.where(lab < 0, 255, lab).astype(np.uint8)
        data["catch"] = {"lab": base64.b64encode(q8.tobytes()).decode(), "rows": sm["rows"], "total": sm["total_km2"],
                         "cut": cut}
    if bath is not None:
        data["bath"] = base64.b64encode(np.asarray(bath, "<f4").tobytes()).decode()
    if osm:
        data["osm"] = osm
    html = open(VIEWER, encoding="utf-8").read()
    inject = "<script>window.LAKE_DATA = " + json.dumps(data).replace("<", "\\u003c") + ";</script>\n"
    key = '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js'
    return html.replace(key, inject + key, 1)


# ============================================================ page
st.subheader("1. Lake outline")
st.caption("Only the outline is needed: the DEM (and an image, if you want one) is fetched for the lake area.")
HOWS = ["Upload files", "Path on this computer", "Coordinates (find the lake on Sentinel-2)"]
how = st.radio("Give the outline as", HOWS, horizontal=True, key="l3_how",
               index=HOWS.index(CFG.get("how")) if CFG.get("how") in HOWS else 0)
CFG.set(how=how)
gdf = None
try:
    if how == "Upload files":
        files = st.file_uploader("Lake polygon: select the .shp, .shx, .dbf and .prj together, or a .zip / .geojson / .gpkg",
                                 type=["shp", "shx", "dbf", "prj", "cpg", "zip", "geojson", "json", "gpkg", "kml"],
                                 accept_multiple_files=True, key="l3_files")
        if files:
            gdf = read_lake(files=files)
    elif how == HOWS[2]:
        c1, c2, c3 = st.columns(3)
        lat = c1.number_input("Latitude (°N)", -90.0, 90.0, float(CFG.get("lat", 34.1394)), format="%.5f", key="l3_lat",
                              help="A point on the water of the lake, e.g. read from Google Earth.")
        lon = c2.number_input("Longitude (°E)", -180.0, 180.0, float(CFG.get("lon", 75.1543)), format="%.5f", key="l3_lon")
        rad = c3.number_input("Search area (km around the point)", 0.5, 5.0, float(CFG.get("rad", 1.5)), 0.5, key="l3_rad",
                              help="Must be larger than the lake.")
        c1, c2, c3, c4 = st.columns(4)
        fsrc = c1.selectbox("Image from", list(IMG_SOURCES), key="l3_fsrc")
        fyear = c2.number_input("Year", 2016, date.today().year, int(CFG.get("fyear", date.today().year - 1)), key="l3_fyear")
        mn = list(calendar.month_abbr)[1:]
        fm = CFG.get("fmonths", [8, 10])
        fa, fb = c3.select_slider("Season", options=mn, value=(mn[fm[0] - 1], mn[fm[1] - 1]), key="l3_fmonths",
                                  help="Late summer: lakes are largest and free of ice.")
        fthr = c4.number_input("NDWI threshold", 0.0, 0.6, float(CFG.get("fthr", 0.2)), 0.05, key="l3_fthr",
                               help="Lower (0.1) for turbid, silty glacial lakes; higher (0.3) if shadows are taken as water.")
        fmonths = (mn.index(fa) + 1, mn.index(fb) + 1)
        PRIV = WR.private_finder()
        METHODS = {"Water indices: NDWI + MNDWI, snow and terrain shadow removed": "indices",
                   "NDWI only (simple)": "ndwi"}
        if PRIV is not None:
            METHODS = {**dict(list(METHODS.items())[:1]), PRIV.LABEL: "private", **dict(list(METHODS.items())[1:])}
        mnames = list(METHODS)
        fmeth = st.radio("How to find the water", mnames, key="l3_fmeth", horizontal=True,
                         index=mnames.index(CFG.get("fmeth")) if CFG.get("fmeth") in mnames else 0,
                         help="Water indices: water is dark in NIR and SWIR (NDWI, MNDWI); bright snow is removed, and in "
                              "terrain shadow (from the DEM chosen below and the sun position of the image) only a strong "
                              "water signal counts, so dark shadowed slopes are not taken as lake.")
        if METHODS[fmeth] == "private":
            if getattr(PRIV, "NOTE", ""):
                st.caption(PRIV.NOTE)
            miss = PRIV.ready() if hasattr(PRIV, "ready") else None
            if miss:
                st.warning(f"The add-on cannot run yet: {miss}")
        CFG.set(lat=lat, lon=lon, rad=rad, fyear=int(fyear), fmonths=list(fmonths), fthr=fthr, fmeth=fmeth)
        key = (round(lat, 5), round(lon, 5), rad, fsrc, int(fyear), fmonths, fthr, fmeth, ss.get("l3_dem"))
        if st.button("🔎 Find the lake", key="l3_find"):
            with st.spinner("Reading Sentinel-2 around the point and mapping water..."):
                tmpw = tempfile.mkdtemp(prefix="lake3d_find_")
                try:
                    dsrc = ss.get("l3_dem") or CFG.get("dem") or list(DEM_SOURCES)[0]
                    ss["l3_found"] = (key,) + find_lake(lat, lon, fsrc, int(fyear), fmonths, rad, fthr, tmpw,
                                                        method=METHODS[fmeth], dem_src=dsrc,
                                                        own_dem=(CFG.get("own_dem") or "").strip().strip('"') or None)
                except Exception as e:
                    ss.pop("l3_found", None)
                    st.error(str(e))
                finally:
                    shutil.rmtree(tmpw, ignore_errors=True)
        found = ss.get("l3_found")
        if found and found[0] == key:
            gdf = found[1]
            st.caption(f"Lake outline {found[2]}.")
        elif found:
            st.caption("Coordinates or settings changed: press Find the lake again.")
    else:
        p = st.text_input("Path to the lake shapefile / GeoJSON", value=CFG.get("lake_path", ""), key="l3_path",
                          placeholder=r"L:\mundiksar 2026\Mundiksar_lake.shp")
        CFG.set(lake_path=p)
        if p.strip():
            gdf = read_lake(path=p.strip().strip('"'))
except Exception as e:
    st.error(f"Could not read the lake outline: {e}")
info = lake_info(gdf) if gdf is not None else None
if info:
    st.success(f"Lake area {info['area'] / 1e6:.4f} km² · centre {info['lat']:.4f}° N, {info['lon']:.4f}° E · UTM zone EPSG:{info['epsg']}")

st.subheader("2. Elevation (DEM)")
c1, c2 = st.columns([2, 1])
names = list(DEM_SOURCES)
src = c1.selectbox("DEM", names, index=names.index(CFG.get("dem")) if CFG.get("dem") in names else 0, key="l3_dem",
                   help="FABDEM is Copernicus GLO-30 with tree and building heights removed: better in forested valleys "
                        "downstream; above the tree line (glacial lakes) the two are almost the same. For more detail use "
                        "your own HMA 8 m or ALOS 12.5 m DEM.")
buf_km = c2.slider("Area around the lake (km)", 0.5, 25.0, float(CFG.get("buf", 2.5)), 0.5, key="l3_buf",
                   help="Up to 25 km on every side. Large areas are drawn with coarser cells (at most 1,000 a side). "
                        "To follow only the valley below the lake, use *Follow the flood down the valley* instead.")
grow = c2.checkbox("Grow it to hold the whole catchment", value=bool(CFG.get("grow", True)), key="l3_grow",
                   help="The lake's catchment (all land draining into it) is mapped from the DEM. If it reaches the edge "
                        "of the area, the area is made larger (up to 25 km around the lake) and the DEM read again.")
if DEM_SOURCES.get(src) == "fabdem":
    st.caption("FABDEM V1-2 (University of Bristol): Copernicus GLO-30 with forest and building heights removed. "
               "Free for **non-commercial** use only (research is fine); cite Hawker et al. (2022).")
own = ""
if src.startswith("My own"):
    dhow = st.radio("Your DEM", ["Upload a file", "Path on this computer"], horizontal=True, key="l3_dhow",
                    index=1 if CFG.get("dhow") == "Path on this computer" else 0,
                    help="Any projection. For large DEMs (whole-region mosaics) the path is faster: only the lake area is read.")
    CFG.set(dhow=dhow)
    if dhow == "Upload a file":
        own = _saved_upload(st.file_uploader("DEM GeoTIFF", type=["tif", "tiff"], key="l3_demup"), "l3_demup")
    else:
        own = st.text_input("Path to your DEM GeoTIFF", value=CFG.get("own_dem", ""), key="l3_own",
                            placeholder=r"E:\J&K_aster_12.5\JK_COP_DEM_GLO30_mosaic_UTM_CLIP.tif").strip().strip('"')
        CFG.set(own_dem=own)
CFG.set(dem=src, buf=buf_km, grow=grow)
c1, c2 = st.columns([1, 2])
down_km = c1.number_input("Follow the flood down the valley (km)", 0.0, 60.0, float(CFG.get("down", 0.0)), 5.0, key="l3_down",
                          help="0 = off. Otherwise the DEM's steepest-descent path from the lake is followed; if it leaves the area "
                               "before this distance, the area is made larger on that side (up to 50 km) and the DEM read again. "
                               "Larger areas are drawn with coarser cells (at most 1,000 a side) to keep the 3D view light.")
want_osm = c2.checkbox("Villages, buildings, roads and bridges from OpenStreetMap", value=bool(CFG.get("osm", True)), key="l3_osm",
                       help="Shown in the 3D view and turned red where the mapped flood reaches them. © OpenStreetMap contributors.")
CFG.set(down=down_km, osm=want_osm)

st.subheader("Lake depth survey (optional)")
BATH_MODES = ["None: model the bed from the CWC volume formulas", "Survey points (CSV, shapefile, GeoJSON)", "Depth or bed raster (GeoTIFF)"]
bmode = st.radio("Bathymetry", BATH_MODES, key="l3_bmode", horizontal=True,
                 index=BATH_MODES.index(CFG.get("bmode")) if CFG.get("bmode") in BATH_MODES else 0,
                 help="With a survey, the 3D lake bed, its depth colours and lines, the volume and the breach all use the measured "
                      "depths instead of the empirical formulas (which are still shown for comparison).")
CFG.set(bmode=bmode)
bath_in = None
if bmode == BATH_MODES[1]:
    bfiles = st.file_uploader("Survey points: CSV with lon, lat and depth columns (or x, y in metres), a zipped shapefile, "
                              "the .shp/.shx/.dbf/.prj together, GeoJSON or GPKG",
                              type=["csv", "txt", "zip", "geojson", "json", "gpkg", "shp", "shx", "dbf", "prj", "cpg"],
                              accept_multiple_files=True, key="l3_bfiles")
    if bfiles:
        try:
            import pandas as pd
            pts, xy = read_points(files=bfiles)
            num = [c for c in pts.columns if c != "geometry" and pd.api.types.is_numeric_dtype(pts[c]) and not (xy and c in xy)]
            if not num:
                raise ValueError("No column with numbers (depth or elevation) was found.")
            c1, c2, c3 = st.columns(3)
            guess = next((i for i, c in enumerate(num) if c.lower() in ("depth", "depth_m", "z", "d", "value", "elev", "elevation")), 0)
            field = c1.selectbox("Value column", num, index=guess, key="l3_bfield")
            kind = c2.radio("The values are", BATH_KINDS, key="l3_bkind")
            xy_epsg = None
            if pts.crs is None:
                xy_epsg = int(c3.number_input("EPSG of the x / y columns", 1000, 99999, int(info["epsg"]) if info else 32643, key="l3_bepsg"))
            st.caption(f"{len(pts)} survey points · values {pts[field].min():.1f} to {pts[field].max():.1f}")
            bath_in = dict(pts=pts, field=field, kind=kind, xy_epsg=xy_epsg)
        except Exception as e:
            st.error(f"Could not read the survey: {e}")
elif bmode == BATH_MODES[2]:
    c1, c2 = st.columns([2, 1])
    rpath = _saved_upload(c1.file_uploader("Depth or bed-elevation GeoTIFF (any projection)", type=["tif", "tiff"], key="l3_brast"), "l3_brast")
    kind = c2.radio("The values are", BATH_KINDS, key="l3_bkind2")
    if rpath:
        bath_in = dict(raster=rpath, kind=kind)

st.subheader("3. Satellite image (optional)")
IMG_MODES = ["No image (terrain colours)", "Sentinel-2: fetch the clearest image of a season",
             "My own image (e.g. the one I digitised the lake on)"]
imode = st.radio("Image on the terrain", IMG_MODES, key="l3_imode",
                 index=IMG_MODES.index(CFG.get("imode")) if CFG.get("imode") in IMG_MODES else 0)
CFG.set(imode=imode)
want_img = imode != IMG_MODES[0]
img_path, rgb_bands = "", (1, 2, 3)
if imode == IMG_MODES[1]:
    c1, c2, c3 = st.columns(3)
    isrc = c1.selectbox("Image from", list(IMG_SOURCES), key="l3_isrc",
                        index=list(IMG_SOURCES).index(CFG.get("isrc")) if CFG.get("isrc") in IMG_SOURCES else 0)
    year = c2.number_input("Year", 2016, date.today().year, int(CFG.get("year", date.today().year - 1)), key="l3_year")
    mn = list(calendar.month_abbr)[1:]
    sm = CFG.get("months", [8, 10])
    ma, mb = c3.select_slider("Season", options=mn, value=(mn[sm[0] - 1], mn[sm[1] - 1]), key="l3_months")
    months = (mn.index(ma) + 1, mn.index(mb) + 1)
    CFG.set(isrc=isrc, year=int(year), months=list(months))
elif imode == IMG_MODES[2]:
    ihow = st.radio("Your image", ["Upload a file", "Path on this computer"], horizontal=True, key="l3_ihow",
                    index=1 if CFG.get("ihow") == "Path on this computer" else 0)
    CFG.set(ihow=ihow)
    if ihow == "Upload a file":
        img_path = _saved_upload(st.file_uploader("Image GeoTIFF (LISS-IV, Sentinel-2, Landsat, a TCC/FCC from this app...)",
                                                  type=["tif", "tiff"], key="l3_imgup"), "l3_imgup")
    else:
        img_path = st.text_input("Path to your image GeoTIFF", value=CFG.get("img_path", ""), key="l3_ipath").strip().strip('"')
        CFG.set(img_path=img_path)
    nb = 0
    if img_path and os.path.isfile(img_path):
        try:
            from osgeo import gdal as _g
            nb = _g.Open(img_path).RasterCount
        except Exception as e:
            st.error(f"Could not open the image: {e}")
    if nb:
        st.caption(f"{nb} band(s). Choose which bands to show as red, green and blue "
                   "(LISS-IV FCC: 3-2-1 = NIR-Red-Green; TCC/FCC GeoTIFFs from this app: 1-2-3).")
        c1, c2, c3 = st.columns(3)
        dflt = CFG.get("rgb", [1, 2, 3])
        rb = c1.number_input("Red = band", 1, nb, min(dflt[0], nb), key="l3_rb")
        gb = c2.number_input("Green = band", 1, nb, min(dflt[1], nb), key="l3_gb")
        bb = c3.number_input("Blue = band", 1, nb, min(dflt[2], nb), key="l3_bb")
        rgb_bands = (int(rb), int(gb), int(bb))
        CFG.set(rgb=list(rgb_bands))
out_root = st.text_input("Save to folder", value=CFG.get("out", os.path.join(os.getcwd(), "lake3d_outputs")), key="l3_out")
CFG.set(out=out_root)

if not gc.gdal_ok():
    st.error("This needs GDAL: run install_windows.bat again.")
elif st.button("🏔️ Build the 3D model", type="primary", disabled=info is None, key="l3_go"):
    if how == HOWS[0]:
        name = os.path.splitext(ss["l3_files"][0].name)[0]
    elif how == HOWS[1]:
        name = os.path.splitext(os.path.basename(CFG.get("lake_path", "") or "lake"))[0]
    else:
        name = f"lake_{info['lat']:.4f}N_{info['lon']:.4f}E"
    name = gc.safe_name(name) or "lake"
    work = tempfile.mkdtemp(prefix="lake3d_")
    try:
        with st.status("Building the 3D model...", expanded=True) as stt:
            class _S:
                def write(self, t): stt.write(t)
                def progress(self, p): pass
            b = float(buf_km)
            extra, want_down = [0.0, 0.0, 0.0, 0.0], float(down_km) * 1000
            for attempt in range(7):
                rect, rect_ll = aoi_rect(info, b * 1000, extra)
                stt.write(f"Reading the DEM for {b:g} km around the lake" + (f" plus {max(extra) / 1000:.1f} km down the valley" if max(extra) else "") + f" from {src}...")
                dem, gt, epsg, dlab = fetch_dem(src, own, info, rect, rect_ll, work, _S())
                stt.write(f"DEM: {dem.shape[1]} × {dem.shape[0]} cells of {abs(gt[1]):.1f} m. Mapping the lake's catchment...")
                catch = None
                try:
                    lmask = T.lake_mask(dem.shape, gt, info["utm"])
                    lab, subs, cut = T.catchment(dem, lmask, abs(gt[1]), abs(gt[5]))
                    sm = T.summary(lab, subs, abs(gt[1]), abs(gt[5]))
                    catch = (lab, sm, cut)
                except Exception as e:
                    stt.write(f"Catchment could not be mapped ({str(e)[:100]}).")
                    break
                grow_c = bool(cut and grow and b < 25)
                more = False
                if want_down > 0 and attempt < 6:
                    edge, plen = T.downstream(dem, lmask, abs(gt[1]), abs(gt[5]))
                    if edge and plen < want_down:
                        k = "WSEN".index(edge)
                        add = min(50000.0 - extra[k], want_down - plen + 1500)
                        if add > 500:
                            extra[k] += add
                            more = True
                            side = {"W": "west", "S": "south", "E": "east", "N": "north"}[edge]
                            stt.write(f"The flow path leaves the area after {plen / 1000:.1f} km ({side}): adding {add / 1000:.1f} km on that side.")
                    else:
                        stt.write(f"Flow path: {plen / 1000:.1f} km inside the area" + (" (reaches the edge)." if edge else "."))
                if grow_c:
                    b = min(25.0, round(b * 1.8 * 2) / 2)
                    stt.write(f"The catchment reaches the edge of the area: trying {b:g} km around the lake.")
                if not (grow_c or more):
                    break
            if catch:
                lab, sm, cut = catch
                nsub = sum(1 for r in sm["rows"] if 0 < r["id"] < T.DIRECT)
                stt.write(f"Catchment {sm['total_km2']:.2f} km² (lake {sm['lake_km2']:.3f} km²), {nsub} sub-catchment(s)"
                          + (" — still reaches the edge of the area, so it may be larger." if cut else "."))
            img, idate = None, None
            if imode == IMG_MODES[1]:
                stt.write("Finding the clearest Sentinel-2 image over the lake...")
                img, idate = fetch_image(isrc, rect_ll, gt, dem.shape, epsg, int(year), months, 40, work, _S())
            elif imode == IMG_MODES[2]:
                if not img_path or not os.path.isfile(img_path):
                    raise ValueError("Choose your image file (or switch the image off).")
                stt.write("Placing your image on the terrain...")
                img, idate = own_image(img_path, rgb_bands, gt, dem.shape, epsg)
            if want_img:
                stt.write(f"Image: {idate}" if img else f"No image: {idate}")
            note = f"DEM: {dlab}" + (f" · Image: {idate}" if img else "")
            wind = None
            try:
                stt.write("Fetching a year of ERA5 wind for the lake (Open-Meteo)...")
                wind = fetch_wind(info["lat"], info["lon"])
                w = wind["seasons"]["Year"]
                stt.write(f"Wind: prevailing from {w['dir']:.0f}°, mean {w['speed']:.1f} m/s ({wind['source']})")
            except Exception as e:
                stt.write(f"Wind data not available ({str(e)[:80]}); you can set the wind by hand in the 3D view.")
            climate = None
            try:
                zl = lake_surface(dem, gt, info["utm"])
                stt.write(f"Fetching a year of daily temperature, rain and snowfall (ERA5) for {zl:.0f} m...")
                climate = fetch_climate(info["lat"], info["lon"], zl)
                tt = [v for v in climate["t"] if v is not None]
                stt.write(f"Climate: {min(tt):.1f} to {max(tt):.1f} °C at the lake, {sum(v or 0 for v in climate['p']):.0f} mm a year")
            except Exception as e:
                stt.write(f"Climate data not available ({str(e)[:80]}); Live water then runs without the year timeline.")
            bath = None
            if bath_in:
                try:
                    surf = lake_surface(dem, gt, info["utm"])
                    bath, nb, bhow = bathy_grid(dem, gt, epsg, info["utm"], surf, bath_in["kind"], pts=bath_in.get("pts"),
                                                field=bath_in.get("field"), raster=bath_in.get("raster"), xy_epsg=bath_in.get("xy_epsg"))
                    vol = float(np.nansum(bath)) * abs(gt[1] * gt[5])
                    stt.write(f"Bathymetry: {nb} {'survey points inside the lake' if bhow == 'points' else 'raster cells'} · "
                              f"volume {vol / 1e6:.3f} MCM · deepest {np.nanmax(bath):.1f} m")
                    note += " · Lake bed: measured bathymetry"
                except Exception as e:
                    stt.write(f"Bathymetry not used: {str(e)[:150]}")
                    bath = None
            osm = None
            if want_osm:
                try:
                    stt.write("Fetching villages, buildings, roads and bridges (OpenStreetMap)...")
                    osm = fetch_osm(rect_ll, epsg)
                    stt.write(f"OpenStreetMap: {len(osm['b']) // 2:,} buildings, {len(osm['r']):,} roads, {len(osm['br'])} bridges, "
                              f"{len(osm['p'])} places")
                except Exception as e:
                    stt.write(f"OpenStreetMap not reachable ({str(e)[:80]}); the flood is shown without villages and roads.")
            html = build_html(name.replace("_", " "), info, dem, gt, epsg, img, note, wind, climate, catch, bath=bath, osm=osm)
            od = os.path.join(out_root, f"{name}_lake3d")
            os.makedirs(od, exist_ok=True)
            shutil.copy(os.path.join(work, "dem.tif"), os.path.join(od, f"{name}_DEM.tif"))
            info_ll = gdf.to_crs(4326)
            info_ll.to_file(os.path.join(od, f"{name}_lake.geojson"), driver="GeoJSON")
            if img:
                open(os.path.join(od, f"{name}_image.jpg"), "wb").write(base64.b64decode(img.split(",", 1)[1]))
            if catch:
                try:
                    T.polygons(catch[0], gt, epsg, os.path.join(od, f"{name}_catchments.geojson"), catch[1])
                    with open(os.path.join(od, f"{name}_catchments.csv"), "w", encoding="utf-8") as fh:
                        fh.write("id,name,area_km2,percent\n")
                        for r in catch[1]["rows"]:
                            fh.write(f"{r['id']},{r['name']},{r['km2']:.4f},{r['pct']:.2f}\n")
                        fh.write(f",Whole catchment (incl. lake),{catch[1]['total_km2']:.4f},100\n")
                except Exception as e:
                    stt.write(f"Catchment files not written: {str(e)[:100]}")
            hp = os.path.join(od, f"{name}_3d.html")
            open(hp, "w", encoding="utf-8").write(html)
            ss["l3_html"], ss["l3_file"], ss["l3_dir"] = html, hp, od
            stt.update(label="3D model ready", state="complete", expanded=False)
    except Exception as e:
        st.error(f"Could not build the 3D model: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)

if ss.get("l3_html"):
    st.subheader("4. 3D model")
    vh = st.select_slider("Height of the 3D window", options=[600, 760, 900, 1100, 1300], value=CFG.get("vh", 900), key="l3_vh",
                          help="Or press ⛶ Full screen in the 3D view's bottom bar (Esc to leave).")
    CFG.set(vh=vh)
    if hasattr(st, "iframe"):                       # Streamlit >= 1.52: HTML goes in as srcdoc
        st.iframe(ss["l3_html"], height=int(vh))
    else:
        components.html(ss["l3_html"], height=int(vh), scrolling=False)
    c1, c2 = st.columns([1, 2])
    c1.download_button("⬇️ Save the 3D model (one HTML file)", ss["l3_html"].encode("utf-8"),
                       file_name=os.path.basename(ss["l3_file"]), mime="text/html")
    c2.caption(f"Saved in {ss['l3_dir']}: DEM GeoTIFF, lake GeoJSON, catchments (GeoJSON + CSV), image (if any) and the 3D HTML. "
               "The HTML opens in any browser and can be shared.")

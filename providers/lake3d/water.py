"""
Water at a point, for "find the lake from coordinates".

Rules (all pixels of one clear Sentinel-2 image):
  * NDWI = (green - NIR) / (green + NIR) above the threshold (McFeeters 1996),
  * MNDWI = (green - SWIR1) / (green + SWIR1) above 0 (Xu 2006): water reflects almost no SWIR,
  * snow and ice removed: MNDWI > 0.4 together with NIR > 0.11 (bright in NIR, unlike water),
  * terrain shadow from the DEM and the sun position of that image: in self shadow (sun behind the
    slope or grazing it) or cast shadow (terrain towards the sun higher than the sun's ray), dark land
    can look like water, so there a pixel must show a strong water signal (NDWI >= 0.35 and MNDWI > 0.2).
No slope rule: a 30 m DEM blurs steep shores into the lake, so a slope limit would cut real lake edges.
"""
import math
import os

import numpy as np

SNOW_MNDWI, SNOW_NIR = 0.4, 0.11
SHADE_COS = 0.15           # cos(incidence) at or below this = self shadow / grazing light
SHADE_NDWI, SHADE_MNDWI = 0.35, 0.2


def sun_angles(item):
    """(azimuth, elevation) of the sun in degrees from a STAC item, or None."""
    p = (item or {}).get("props") or {}
    el, az = p.get("view:sun_elevation"), p.get("view:sun_azimuth")
    if el is None and p.get("s2:mean_solar_zenith") is not None:
        el = 90.0 - float(p["s2:mean_solar_zenith"])
    if az is None:
        az = p.get("s2:mean_solar_azimuth")
    try:
        return float(az), float(el)
    except (TypeError, ValueError):
        return None


def slope_deg(z, res):
    gy, gx = np.gradient(z, res)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def terrain_light(z, res, az, el, reach_m=5000.0):
    """cos of the sun's incidence angle on each cell (north-up grid, rows going south) and the cast-shadow mask."""
    gy, gx = np.gradient(z, res)
    dzdx, dzdn = gx, -gy                                   # east, north
    a, e = math.radians(az), math.radians(el)
    sx, sn, su = math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)
    cosi = (-dzdx * sx - dzdn * sn + su) / np.sqrt(dzdx ** 2 + dzdn ** 2 + 1)
    H, W = z.shape
    step = max(1, int(round(20.0 / res)))                  # one look every ~20 m towards the sun
    k_max = int(reach_m / (step * res))
    rr, cc = np.mgrid[0:H, 0:W]
    dr, dc = -math.cos(a) * step, math.sin(a) * step
    rise = math.tan(e) * step * res
    cast = np.zeros((H, W), bool)
    zz = np.where(np.isnan(z), -1e9, z)
    for k in range(1, k_max + 1):
        r = np.rint(rr + dr * k).astype(np.int64)
        c = np.rint(cc + dc * k).astype(np.int64)
        ok = (r >= 0) & (r < H) & (c >= 0) & (c < W)
        if not ok.any():
            break
        zt = np.full((H, W), -1e9)
        zt[ok] = zz[r[ok], c[ok]]
        cast |= zt - zz > rise * k
    return cosi, cast


def dem_on_grid(dem, dem_gt, epsg, gt, shape):
    """The DEM resampled (bilinear) to an image grid in the same projection."""
    from osgeo import gdal, osr
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(int(epsg))
    src = gdal.GetDriverByName("MEM").Create("", dem.shape[1], dem.shape[0], 1, gdal.GDT_Float32)
    src.SetGeoTransform(dem_gt)
    src.SetProjection(srs.ExportToWkt())
    b = src.GetRasterBand(1)
    b.WriteArray(np.where(np.isnan(dem), -32767, dem).astype(np.float32))
    b.SetNoDataValue(-32767)
    dst = gdal.GetDriverByName("MEM").Create("", shape[1], shape[0], 1, gdal.GDT_Float32)
    dst.SetGeoTransform(gt)
    dst.SetProjection(srs.ExportToWkt())
    db = dst.GetRasterBand(1)
    db.Fill(-32767)
    db.SetNoDataValue(-32767)
    gdal.ReprojectImage(src, dst, None, None, gdal.GRA_Bilinear)
    out = db.ReadAsArray().astype(np.float32)
    out[out <= -32000] = np.nan
    return out


def water_rule(refl, clear, ndwi, thr, z=None, res=10.0, sun=None):
    """Water mask and a short description of the rules used."""
    g, nir, sw = refl["green"], refl["nir"], refl.get("swir1")
    nd = np.nan_to_num(ndwi, nan=-9)
    water = clear & (nd > thr)
    words = [f"NDWI > {thr:g}"]
    md = None
    if sw is not None:
        s = g + sw
        md = np.where(np.abs(s) > 1e-6, (g - sw) / np.where(s == 0, 1, s), -9)
        snow = (md > SNOW_MNDWI) & (nir > SNOW_NIR)
        water &= (md > 0) & ~snow
        words += ["MNDWI > 0", "snow/ice removed"]
    if z is not None and sun is not None and np.isfinite(z).mean() > 0.5:
        zf = np.where(np.isnan(z), np.nanmedian(z), z)
        cosi, cast = terrain_light(zf, res, *sun)
        shade = cast | (cosi <= SHADE_COS)
        strong = nd >= max(SHADE_NDWI, thr)
        if md is not None:
            strong &= md > SHADE_MNDWI
        water &= ~shade | strong
        words.append(f"terrain shadow checked (sun {sun[1]:.0f}° high, from {sun[0]:.0f}°)")
    elif z is not None:
        words.append("no sun angles in this image: terrain shadow not checked")
    return water, ", ".join(words)


# ------------------------------------------------------------ optional private lake finder
def private_finder():
    """A private add-on (providers/lake3d/private_finder.py, never in the public repository) that maps
    the lake with the user's own model. Returns the module or None."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "private_finder.py")
    if not os.path.isfile(p):
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("eit_private_finder", p)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        return None
    return mod if hasattr(mod, "find") and hasattr(mod, "LABEL") else None

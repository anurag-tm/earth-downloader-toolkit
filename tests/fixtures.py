import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
import numpy as np, os
from osgeo import gdal
from pyproj import Transformer
import fake_cloud as F
LAT, LON = 34.1667, 77.5833
CX, CY = [round(v / 10) * 10 for v in Transformer.from_crs(4326, 32643, always_xy=True).transform(LON, LAT)]
REFL = {"blue": (.03, .02), "green": (.08, .05), "red": (.05, .03), "nir": (.35, .01), "nir08": (.34, .01),
        "swir1": (.20, .005), "swir2": (.12, .003)}

def ll_poly(x0, y0, x1, y1, epsg=32643):
    t = Transformer.from_crs(epsg, 4326, always_xy=True).transform
    pts = [t(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
    return {"type": "Polygon", "coordinates": [[list(p) for p in pts]]}

def s2_tile(base, prefix, x0, x1, kind, keys, scale=1e-4, offset=-0.1, half=12000, meta=True):
    """kind: 'veg' or 'water' for the whole tile. Returns asset dict."""
    assets = {}
    for b, key in keys.items():
        if b in ("scl", "fmask", "qa"):
            continue
        res = 20 if b in ("swir1", "swir2", "nir08") else 10
        w = int((x1 - x0) / res); h = int(2 * half / res)
        v = REFL[b][0 if kind == "veg" else 1]
        dn = round((v - offset) / scale)
        arr = np.full((h, w), dn, np.uint16)
        path = f"{prefix}/{key}.tif"
        F.cog(os.path.join(F.ROOT, path.lstrip("/")), arr, (x0, res, 0, CY + half, 0, -res), 32643, nodata=0)
        a = {"href": base + path, "type": "image/tiff; application=geotiff; profile=cloud-optimized"}
        if meta:
            a["raster:bands"] = [{"scale": scale, "offset": offset, "nodata": 0}]
        assets[key] = a
    return assets

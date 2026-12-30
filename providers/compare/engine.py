"""
All portals at once: one area, one date range, every portal searched together.

Each image is read only over the area, onto ONE common grid (UTM, the same pixels for every
layer), so the layers lie exactly on top of each other in the viewer:
  * Sentinel-2 L2A (AWS Open Data), Landsat 8/9 (Planetary Computer), HLS (NASA Earthdata):
    true colour from the cloud-optimised GeoTIFFs, and the % of cloud over YOUR area from the
    scene's own mask (SCL, QA_PIXEL, Fmask);
  * Sentinel-1 radar (Planetary Computer): VV / VH false colour; radar sees through cloud;
  * Resourcesat LISS-IV / LISS-III (ISRO Bhoonidhi): the quick-look placed with the scene's
    footprint corners (approximate), cloud/snow % over the area from its white pixels.
    The full scene is downloaded only when you choose it.
Copernicus Data Space and USGS EarthExplorer hold the same Sentinel-2 and Landsat scenes, so they
are not searched twice.
"""
import base64
import io
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

import numpy as np

from core import geo_common as gc
from providers.stac import engine as eng

BH_BASE = "https://bhoonidhi-api.nrsc.gov.in"
BH_COLS = {"LISS-IV": ["ResourceSat-2_LISS4-MX70_L2", "ResourceSat-2A_LISS4-MX70_L2"],
           "LISS-III": ["ResourceSat-2_LISS3_L2", "ResourceSat-2A_LISS3_L2"]}

# id -> what it is, where from, which STAC config and collection, mask band
SOURCES = {
    "s2": {"label": "Sentinel-2 L2A", "portal": "AWS Open Data", "cfg": "providers.aws.config", "col": 0, "login": None,
           "fallback": [("providers.aws.config", 1, "AWS Open Data"), ("providers.planetary.config", 0, "Planetary Computer")]},
    "landsat": {"label": "Landsat 8/9", "portal": "Planetary Computer", "cfg": "providers.planetary.config", "col": 1,
                "login": None, "platforms": ("landsat-8", "landsat-9")},
    "s1": {"label": "Sentinel-1 radar", "portal": "Planetary Computer", "cfg": "providers.planetary.config", "col": 2, "login": None},
    "hls": {"label": "HLS 30 m", "portal": "NASA Earthdata", "cfg": "providers.nasa.config", "col": (0, 1), "login": "nasa"},
    "liss4": {"label": "LISS-IV", "portal": "ISRO Bhoonidhi", "login": "bhoonidhi", "bh": "LISS-IV"},
    "liss3": {"label": "LISS-III", "portal": "ISRO Bhoonidhi", "login": "bhoonidhi", "bh": "LISS-III"},
}


def _cfg(module):
    import importlib
    return importlib.import_module(module).CONFIG


# ============================================================ common grid
def make_grid(aoi_geom, max_px=640, min_res=10.0):
    """One UTM grid over the area for every layer: (epsg, bounds, res, W, H, area mask)."""
    import shapely
    from pyproj import Transformer
    from shapely.geometry import shape
    g = shape(aoi_geom)
    epsg = gc.utm_epsg(g.centroid.x, g.centroid.y)
    a = gc.reproject(g, Transformer.from_crs(4326, epsg, always_xy=True).transform)
    x0, y0, x1, y1 = a.bounds
    pad = 0.06 * max(x1 - x0, y1 - y0)
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    res = max(min_res, max(x1 - x0, y1 - y0) / max_px)
    W, H = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    x1, y0 = x0 + W * res, y1 - H * res
    xs, ys = x0 + (np.arange(W) + 0.5) * res, y1 - (np.arange(H) + 0.5) * res
    X, Y = np.meshgrid(xs, ys)
    inside = shapely.contains_xy(a, X, Y)
    ring = [((x - x0) / res, (y1 - y) / res) for x, y in (a.exterior.coords if a.geom_type == "Polygon" else a.convex_hull.exterior.coords)]
    return {"epsg": epsg, "bounds": (x0, y0, x1, y1), "res": res, "W": W, "H": H, "inside": inside, "ring": ring,
            "aoi_ll": aoi_geom}


def _warp(srcs, grid, resample="bilinear", headers=None):
    """Read sources onto the common grid. Returns float32 array (NaN = no data)."""
    gdal = eng._gdal()
    gdal.SetThreadLocalConfigOption("GDAL_HTTP_HEADERS", headers or None)
    try:
        ds = gdal.Warp("", srcs, format="MEM", dstSRS=f"EPSG:{grid['epsg']}", outputBounds=grid["bounds"],
                       width=grid["W"], height=grid["H"], resampleAlg=resample, dstNodata=-9999,
                       outputType=gdal.GDT_Float32, multithread=True)
        a = ds.GetRasterBand(1).ReadAsArray()
    finally:
        gdal.SetThreadLocalConfigOption("GDAL_HTTP_HEADERS", None)
    a[a == -9999] = np.nan
    return a


def png_b64(rgb, alpha):
    from PIL import Image
    im = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")
    b = io.BytesIO()
    im.save(b, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def _stretch(v, lo, hi, gamma=1.0):
    return (np.clip((v - lo) / (hi - lo), 0, 1) ** gamma * 255).astype(np.uint8)


# ============================================================ STAC portals
def stac_dates(src_id, aoi_geom, start, end, max_cloud, max_dates, log=None):
    """Dates (all tiles of a day) for one STAC source, newest first: [(cfg, col, date, items, portal)].
    Sentinel-2 also looks in the other catalogues, so a date missing in one is taken from the next."""
    spec = SOURCES[src_id]
    say = log or (lambda t: None)
    where = [(spec["cfg"], c, spec["portal"]) for c in (spec["col"] if isinstance(spec["col"], tuple) else (spec["col"],))]
    where += spec.get("fallback", [])
    out, have, errs = [], set(), []
    n_main = len(where) - len(spec.get("fallback", []))
    for k, (mod, ci, portal) in enumerate(where):
        if k >= n_main and out:                   # the other catalogues only when the first found nothing
            break
        cfg = _cfg(mod)
        col = cfg.collections[ci]
        try:
            items = eng.search(cfg, col, aoi_geom, start, end, max_cloud if col.kind == "optical" else None)
        except Exception as e:
            errs.append(f"{portal} {col.ids[0]}: {str(e)[:160]}")
            say(f"  {spec['label']} – {portal} {col.ids[0]}: search failed: {e}")
            continue
        n0 = len(items)
        if spec.get("platforms"):
            items = [i for i in items if any(p in i["platform"].lower() for p in spec["platforms"])]
        say(f"  {spec['label']} – {portal} {col.ids[0]}: {n0} scene(s), {len(items)} kept")
        for d, its in eng.group_by_date(items, col).items():
            if d[:10] not in have:
                have.add(d[:10])
                out.append((cfg, col, d, its, portal, mod, ci))
    if not out and errs:
        raise RuntimeError("; ".join(errs))
    out.sort(key=lambda t: t[2], reverse=True)
    return out[:max_dates]


def stac_layer(src_id, cfg, col, d, its, portal, mod, ci, grid):
    """One date of one STAC source on the common grid, or None when it does not cover the area."""
    spec = SOURCES[src_id]
    hdr = cfg.auth.gdal_headers()
    srcs = lambda b: ["/vsicurl/" + cfg.auth.sign(i["assets"][col.bands[b]]["href"], i["collection"])  # noqa: E731
                      for i in its if col.bands.get(b) in i["assets"] and i["assets"][col.bands[b]].get("href")]
    inside = grid["inside"]
    if col.kind == "sar":
        vv, vh = (_warp(srcs(b), grid, headers=hdr) for b in ("vv", "vh"))
        valid = np.isfinite(vv) & (vv > 0)
        if (valid & inside).sum() < 0.5 * inside.sum():
            return {"skip": f"covers only {100 * (valid & inside).sum() / max(inside.sum(), 1):.0f}% of the area"}
        vvd, vhd = 10 * np.log10(np.maximum(vv, 1e-5)), 10 * np.log10(np.maximum(np.nan_to_num(vh, nan=1e-5), 1e-5))
        rgb = np.dstack([_stretch(vvd, -20, 0), _stretch(vhd, -28, -6), _stretch(vvd - vhd, 0, 15)])
        aoi_cloud, kind = 0.0, "radar"
    else:
        band = {}
        for b in ("red", "green", "blue"):
            a = _warp(srcs(b), grid, "near", hdr)
            g, o = eng.band_scale(its[0], col, b)
            band[b] = np.where(np.isfinite(a) & (a != 0), a * g + o, np.nan)
        valid = np.isfinite(band["green"])
        if (valid & inside).sum() < 0.5 * inside.sum():
            return {"skip": f"covers only {100 * (valid & inside).sum() / max(inside.sum(), 1):.0f}% of the area"}
        mk = next((m for m in ("scl", "qa", "fmask") if m in col.bands), None)
        from providers.stac.timeseries import clear_mask
        if mk and srcs(mk):
            m = _warp(srcs(mk), grid, "near", hdr)
            clear = clear_mask(mk, np.nan_to_num(m, nan=0)) & np.isfinite(m)
        else:
            clear = valid
        n = (valid & inside).sum()
        aoi_cloud = float(100.0 * (1 - (clear & valid & inside).sum() / max(n, 1)))
        rgb = np.dstack([_stretch(np.nan_to_num(band[b]), 0.0, 0.32, 1 / 1.35) for b in ("red", "green", "blue")])
        kind = "optical"
    cl = [i["cloud"] for i in its if i.get("cloud") is not None]
    return {"source": spec["label"] + (f" ({its[0]['platform']})" if its[0].get("platform") else ""), "src": src_id,
            "portal": portal, "date": d[:10], "kind": kind, "aoi_cloud": round(aoi_cloud, 1),
            "scene_cloud": round(sum(cl) / len(cl), 1) if cl else None,
            "cover": round(100.0 * (valid & inside).sum() / max(inside.sum(), 1)),
            "ids": [i["id"] for i in its], "res": col.res,
            "png": png_b64(rgb, np.where(valid, 255, 0)),
            "_src": {"mod": mod, "ci": ci, "items": its}}          # for "download chosen images" (not sent to the viewer)


# ============================================================ ISRO Bhoonidhi (quick-looks)
class Bhoonidhi:
    """Minimal Bhoonidhi client: login with the saved password, search, quick-looks, scene download."""

    def __init__(self, user=None, pwd=None):
        import requests
        self.http, self.token, self.user = requests, None, user
        if user and pwd:
            r = requests.post(f"{BH_BASE}/auth/token", json={"userId": user, "password": pwd, "grant_type": "password"}, timeout=60)
            if r.status_code != 200:
                raise RuntimeError(f"Bhoonidhi login failed (HTTP {r.status_code})")
            self.token = r.json()["access_token"]

    @classmethod
    def from_saved(cls):
        from core import logins
        acc = next(a for a in logins.ACCOUNTS if a["id"] == "bhoonidhi")
        u = logins.saved_user(acc)
        if not u:
            return None
        return cls(u, gc.secret_load(acc["key"](u)))

    def hdr(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def search(self, cols, bounds, start, end, max_items=200):
        feats, a = [], start
        while a <= end:
            b = min(end, a + timedelta(days=360))
            body = {"collections": cols, "datetime": f"{a:%Y-%m-%d}T00:00:00Z/{b:%Y-%m-%d}T23:59:59Z",
                    "bbox": [round(v, 6) for v in bounds], "limit": 500}
            r = self.http.post(f"{BH_BASE}/data/search", json=body, headers=self.hdr(), timeout=120)
            if r.status_code == 404 and "NO RESULTS" in r.text.upper():
                pass
            elif r.status_code != 200:
                raise RuntimeError(f"Bhoonidhi search failed (HTTP {r.status_code}: {r.text[:120]})")
            else:
                feats += r.json().get("features", [])
            a = b + timedelta(days=1)
        seen, out = set(), []
        for f in feats:
            if f["id"] not in seen:
                seen.add(f["id"])
                out.append(f)
        out.sort(key=lambda f: str((f.get("properties") or {}).get("datetime", "")), reverse=True)
        return out[:max_items]

    @staticmethod
    def quicklooks(item):
        from urllib.parse import urljoin
        c = []
        for k, a in (item.get("assets") or {}).items():
            href, txt = a.get("href", ""), (k + " " + " ".join(a.get("roles") or []) + " " + (a.get("title") or "")).lower()
            if any(w in txt for w in ("browse", "quick", "overview", "preview", "thumb")) or (a.get("type") or "").lower().startswith(("image/jpeg", "image/png")) \
                    or href.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png")):
                c.append((2 if "thumb" in txt else 0, href))
        for ln in item.get("links") or []:
            if ln.get("rel") in ("browse", "preview", "thumbnail"):
                c.append((2 if ln["rel"] == "thumbnail" else 0, ln.get("href", "")))
        return [urljoin(BH_BASE + "/", h) for _, h in sorted(c) if h]

    def get(self, url):
        for h in (self.hdr(), {}):
            try:
                r = self.http.get(url, headers=h, timeout=40)
                if r.status_code == 200 and r.content[:3] in (b"\xff\xd8\xff", b"\x89PN"):
                    return r.content
            except Exception:
                pass
        return None


def corners(footprint):
    """Footprint -> (UL, UR, LR, LL) lon/lat: the two northern corners are the top (north-up quick-look)."""
    from shapely.geometry import shape
    g = shape(footprint)
    if g.geom_type == "MultiPolygon":
        g = max(g.geoms, key=lambda p: p.area)
    r = g.minimum_rotated_rectangle if len(g.exterior.coords) != 5 else g
    pts = list(r.exterior.coords)[:4]
    pts.sort(key=lambda p: -p[1])
    top, bot = sorted(pts[:2]), sorted(pts[2:])
    return top[0], top[1], bot[1], bot[0]


def north_up_frame(im):
    """True when the quick-look is a north-up frame with the tilted scene inside it (three or four black corners)."""
    h, w = im.shape[:2]
    k = max(2, min(h, w) // 25)
    dark = [im[a:b, c:d].max(-1).mean() < 15 for a, b in ((0, k), (h - k, h)) for c, d in ((0, k), (w - k, w))]
    return sum(dark) >= 3


def quicklook_layer(item, jpg, grid, label, portal):
    """Place a quick-look on the map and read it onto the common grid: a north-up frame (black corners) spans the
    footprint's lon/lat box; otherwise the picture's corners are the footprint's corners."""
    from PIL import Image
    from shapely.geometry import shape
    gdal = eng._gdal()
    im = np.asarray(Image.open(io.BytesIO(jpg)).convert("RGB"))
    h, w = im.shape[:2]
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 3, gdal.GDT_Byte)
    for k in range(3):
        mem.GetRasterBand(k + 1).WriteArray(im[:, :, k])
    if north_up_frame(im):
        x0, y0, x1, y1 = shape(item["geometry"]).bounds
        ul, ur, lr, ll = (x0, y1), (x1, y1), (x1, y0), (x0, y0)
    else:
        ul, ur, lr, ll = corners(item["geometry"])
    gcps = [gdal.GCP(ul[0], ul[1], 0, 0, 0), gdal.GCP(ur[0], ur[1], 0, w, 0), gdal.GCP(lr[0], lr[1], 0, w, h), gdal.GCP(ll[0], ll[1], 0, 0, h)]
    from osgeo import osr
    s = osr.SpatialReference(); s.ImportFromEPSG(4326)
    mem.SetGCPs(gcps, s.ExportToWkt())
    out = gdal.Warp("", mem, format="MEM", dstSRS=f"EPSG:{grid['epsg']}", outputBounds=grid["bounds"], width=grid["W"],
                    height=grid["H"], resampleAlg="bilinear", srcNodata=0, dstNodata=0, tps=False, polynomialOrder=1)
    rgb = np.dstack([out.GetRasterBand(k + 1).ReadAsArray() for k in range(3)])
    valid = rgb.max(-1) > 12
    inside = grid["inside"]
    if (valid & inside).sum() < 0.5 * inside.sum():
        return {"skip": f"quick-look covers only {100 * (valid & inside).sum() / max(inside.sum(), 1):.0f}% of the area"}
    v = rgb.astype(np.int16)
    white = (v.min(-1) > 180) & ((v.max(-1) - v.min(-1)) < 45)
    n = (valid & inside).sum()
    p = item.get("properties") or {}
    return {"source": label + (f" ({item.get('collection', '').split('_')[0]})" if item.get("collection") else ""), "src": "bh",
            "portal": portal, "date": str(p.get("datetime", ""))[:10], "kind": "quicklook",
            "aoi_cloud": round(float(100.0 * (white & valid & inside).sum() / max(n, 1)), 1), "scene_cloud": None,
            "cover": round(100.0 * n / max(inside.sum(), 1)), "ids": [item["id"]], "collection": item.get("collection"),
            "res": None, "png": png_b64(rgb, np.where(valid, 255, 0))}


# ============================================================ download chosen images (only the area, full resolution)
PRODUCTS = ["TCC – true colour", "FCC – false colour (NIR-Red-Green)", "NDWI – water & glacial lakes", "NDSI – snow & glaciers"]


def public(layer):
    """The layer without the fields only the app needs (what goes to the viewer and the table)."""
    return {k: v for k, v in layer.items() if not k.startswith("_")}


def download_layer(layer, aoi_geom, out_dir, products, all_bands, sink=None):
    """Read one layer's date over the area at full resolution and make the products. Returns (ok, message)."""
    import os
    src = layer.get("_src")
    if not src:
        return False, "only Sentinel, Landsat and HLS layers can be downloaded here"
    cfg = _cfg(src["mod"])
    col, its = cfg.collections[src["ci"]], src["items"]
    if not cfg.auth.ready():
        return False, "needs a login (🔐 My logins)"
    avail = eng.products_for(col)
    prods = list(avail) if col.kind == "sar" else [p for p in products if p in avail]
    bands = list(col.bands) if all_bands or col.kind == "sar" else eng.needed_bands(col, prods)
    if not bands:
        return False, "nothing to make for this image"
    base = f"{layer['date']}_{gc.safe_name(layer['source'].split(' (')[0])}"
    od = os.path.join(out_dir, base)
    paths, rep = eng.clip_from_cloud(cfg, col, its, bands, aoi_geom, od, base, sink)
    if not paths:
        return False, "; ".join(rep) or "nothing could be read"
    scale = {b: eng.band_scale(its[0], col, b) for b in paths}
    if prods:
        rep += eng.make_products(paths, col, prods, od, base, scale)
    return True, f"{len(paths)} band(s) -> {od}" + ("; " + "; ".join(rep) if rep else "")


# ============================================================ everything together
def search_all(aoi_geom, start, end, sources, max_cloud=90, max_dates=12, workers=6, log=None, prog=None, bh=None,
               log_path=None):
    """Search every chosen source and read each date over the area. Returns (layers, notes, grid, summary).
    summary: one row per source (dates found, shown, skipped, failed, first problem); the same, with every
    image's outcome, is written to log_path when given."""
    import traceback
    from shapely.geometry import shape
    grid = make_grid(aoi_geom)
    lines = [f"All portals run {time.strftime('%Y-%m-%d %H:%M:%S')} · {start} to {end} · max scene cloud {max_cloud} · "
             f"grid {grid['W']}x{grid['H']} @ {grid['res']:.1f} m EPSG:{grid['epsg']}"]
    def say(t):
        lines.append(t)
        if log and not t.startswith("  "):
            log(t)
    summ = {sid: {"Images from": f"{SOURCES[sid]['label']} · {SOURCES[sid]['portal']}", "Dates found": 0, "Shown": 0,
                  "Skipped": 0, "Failed": 0, "First problem": ""} for sid in sources}
    def problem(sid, txt):
        if not summ[sid]["First problem"]:
            summ[sid]["First problem"] = txt[:200]
    jobs, notes = [], []
    for sid in sources:
        spec = SOURCES[sid]
        try:
            if spec.get("bh"):
                if bh is None:
                    notes.append(f"{spec['label']}: save your Bhoonidhi login in 🔐 My logins to search it.")
                    continue
                feats = bh.search(BH_COLS[spec["bh"]], shape(aoi_geom).bounds, start, end, max_items=max_dates)
                say(f"{spec['label']} (Bhoonidhi): {len(feats)} scene(s)")
                summ[sid]["Dates found"] = len(feats)
                jobs += [("bh", sid, f) for f in feats]
            else:
                if spec["login"] == "nasa" and not _cfg(spec["cfg"]).auth.ready():
                    notes.append("HLS: log in to NASA Earthdata (🔐 My logins) to read it.")
                    problem(sid, "not logged in")
                    continue
                ds = stac_dates(sid, aoi_geom, start, end, max_cloud, max_dates, log=say)
                say(f"{spec['label']} ({spec['portal']}): {len(ds)} date(s)")
                summ[sid]["Dates found"] = len(ds)
                if not ds:
                    problem(sid, "no image in these dates (or every scene cloudier than the limit)")
                jobs += [("stac", sid, d) for d in ds]
        except Exception as e:
            notes.append(f"{spec['label']} ({spec['portal']}): search failed – {str(e)[:140]}")
            problem(sid, f"search failed: {e}")
            lines.append(traceback.format_exc())
    layers, done = [], 0

    def run(job):
        how, sid, x = job
        if how == "stac":
            return stac_layer(sid, *x, grid)
        spec = SOURCES[sid]
        for u in Bhoonidhi.quicklooks(x):
            jpg = bh.get(u)
            if jpg:
                return quicklook_layer(x, jpg, grid, spec["label"], spec["portal"])
        return {"skip": "no quick-look could be read"}

    t0 = time.time()
    ex = ThreadPoolExecutor(max_workers=workers)
    futs = {ex.submit(run, j): j for j in jobs}
    try:
        for f in as_completed(futs):
            done += 1
            j = futs[f]
            sid = j[1]
            when = j[2][2][:10] if j[0] == "stac" else str((j[2].get("properties") or {}).get("datetime", ""))[:10]
            try:
                lay = f.result()
                if lay and not lay.get("skip"):
                    layers.append(lay)
                    summ[sid]["Shown"] += 1
                    lines.append(f"  {sid} {when}: shown, {lay['aoi_cloud']}% cloud over the area")
                else:
                    why = (lay or {}).get("skip", "no result")
                    summ[sid]["Skipped"] += 1
                    problem(sid, f"{when}: {why}")
                    lines.append(f"  {sid} {when}: skipped – {why}")
            except Exception as e:
                summ[sid]["Failed"] += 1
                msg = str(e)
                if sid == "hls" and "not recognized" in msg:
                    msg = "Earthdata did not accept the login for the files (token expired?). Save the NASA login again in 🔐 My logins."
                problem(sid, f"{when}: {msg}")
                lines.append(f"  {sid} {when}: FAILED – {e}\n" + traceback.format_exc())
            if prog:
                prog(done / max(1, len(jobs)), f"Reading your area: {done}/{len(jobs)} images ({time.time() - t0:.0f} s)")
    except BaseException:                      # the page was left or stopped: do not wait for the running reads
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    ex.shutdown(wait=False)
    order(layers, "clear")
    for sid, r in summ.items():
        lines.append(f"SUMMARY {sid}: {r}")
    if log_path:
        try:
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        except OSError:
            pass
    return layers, notes, grid, list(summ.values())


def order(layers, how="clear"):
    """clear: optical and quick-looks by cloud over the area (radar last); new: newest first."""
    if how == "new":
        layers.sort(key=lambda l: l["date"], reverse=True)
    else:
        layers.sort(key=lambda l: (l["kind"] == "radar", l["aoi_cloud"], -int(("".join(c for c in l["date"] if c.isdigit()) or "0")[:8])))
    return layers

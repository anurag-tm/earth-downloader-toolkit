"""
Time-series & change: one clear image per year for your area, read straight from the
cloud (only your area's pixels are fetched, no full scenes are downloaded).

For every year it
  1. searches the catalogue in the chosen season (e.g. Aug-Oct),
  2. tries the least cloudy dates until one is clear over YOUR area (scene mask:
     Sentinel-2 SCL, Landsat QA_PIXEL or HLS Fmask),
  3. maps water / snow & ice / vegetation with an index threshold,
  4. turns the map into outlines and measures their area.

Outputs (in one folder): CSV table, area chart (PNG 300 dpi + PDF), timelapse GIF,
outlines GeoPackage (one feature per year), yearly mask GeoTIFFs and frame PNGs.
"""
import calendar
import csv
import os
import shutil
import tempfile
from datetime import date

import numpy as np

from core import geo_common as gc
from providers.stac import engine as eng

# what can be measured: label -> (index bands a, b, default threshold, unit word, outline colour)
TARGETS = {
    "Water / glacial lakes (NDWI)": (("green", "nir"), 0.25, "Water", (0, 229, 255)),
    "Snow & ice (NDSI)": (("green", "swir1"), 0.40, "Snow & ice", (255, 214, 10)),
    "Vegetation (NDVI)": (("nir", "red"), 0.30, "Vegetation", (255, 64, 129)),
}
MIN_COVER = 98          # % of the area the image must cover


# ============================================================ cloud masks
def mask_band(col):
    """Which cloud-mask band this dataset has (common name) or None."""
    for b in ("scl", "fmask", "qa"):
        if b in col.bands:
            return b
    return None


def clear_mask(kind, m):
    """True where the scene's own mask says the pixel is clear (not cloud/shadow)."""
    m = m.astype(np.int64)
    if kind == "scl":            # Sentinel-2 L2A scene classification
        return ~np.isin(m, (0, 1, 3, 8, 9, 10))     # nodata, saturated, shadow, cloud med/high, cirrus
    if kind == "qa":             # Landsat C2 QA_PIXEL bits: 0 fill, 1 dilated cloud, 2 cirrus, 3 cloud, 4 shadow
        bad = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4)
        return (m & bad) == 0
    if kind == "fmask":          # HLS Fmask bits: 0 cirrus, 1 cloud, 2 adjacent, 3 shadow; 255 fill
        bad = (1 << 1) | (1 << 2) | (1 << 3)
        return ((m & bad) == 0) & (m != 255)
    return np.ones(m.shape, bool)


# ============================================================ choosing dates
def candidates(items, aoi_geom, col):
    """Dates (all tiles of a day joined) that cover the area, least cloudy first."""
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union
    out = []
    for d, its in eng.group_by_date(items, col).items():
        fps = [shape(i["footprint"]) for i in its if i.get("footprint")]
        cov = gc.cover_pct(mapping(unary_union(fps)), aoi_geom) if fps else 100
        if cov is not None and cov < MIN_COVER:
            continue
        cl = [i["cloud"] for i in its if i["cloud"] is not None]
        out.append((sum(cl) / len(cl) if cl else 50.0, d, its))
    out.sort(key=lambda x: (x[0], x[1]))
    return out


# ============================================================ one year
def _read(path):
    from osgeo import gdal
    ds = gdal.Open(path)
    a = ds.GetRasterBand(1).ReadAsArray()
    return a, ds.GetGeoTransform(), ds.GetProjection()


def _polygons(mask, gt, wkt, min_km2):
    """Raster mask -> list of shapely polygons (map units = metres) bigger than min_km2."""
    from osgeo import gdal, ogr, osr
    from shapely import wkb
    drv = gdal.GetDriverByName("MEM")
    src = drv.Create("", mask.shape[1], mask.shape[0], 1, gdal.GDT_Byte)
    src.SetGeoTransform(gt)
    src.SetProjection(wkt)
    b = src.GetRasterBand(1)
    b.WriteArray(mask.astype(np.uint8))
    vds = ogr.GetDriverByName("Memory").CreateDataSource("p")
    srs = osr.SpatialReference()
    srs.ImportFromWkt(wkt)
    lyr = vds.CreateLayer("p", srs, ogr.wkbPolygon)
    lyr.CreateField(ogr.FieldDefn("v", ogr.OFTInteger))
    gdal.Polygonize(b, b, lyr, 0, [], callback=None)
    polys = []
    for f in lyr:
        g = wkb.loads(bytes(f.GetGeometryRef().ExportToWkb()))
        if g.area / 1e6 >= min_km2:
            polys.append(g)
    return polys


def _pick_centre(polys, centre, max_dist=500):
    """Only the body at (or nearest to, within max_dist m) the centre of the area."""
    if not polys:
        return []
    inside = [p for p in polys if p.contains(centre)]
    if inside:
        return inside[:1]
    near = min(polys, key=lambda p: p.distance(centre))
    return [near] if near.distance(centre) <= max_dist else []


def run_year(cfg, col, aoi_geom, year, months, max_cloud, max_local, target, thr, min_km2,
             centre_only, out_dir, sink=None, tries=4, extra_bands=(), refine=None):
    """Best clear image of one year. Returns a result dict (or raises with a reason).
    extra_bands: more bands to read (common names, if the dataset has them); refine: optional
    function(refl, clear, idx, gt, wkt, item) -> (mask, note[, keep_all]) that replaces "index > thr"
    (keep_all: the mask already holds only the wanted body, so every piece of it is kept)."""
    from shapely.geometry import shape
    from pyproj import Transformer
    m0, m1 = months
    d0 = date(year, m0, 1)
    d1 = min(date(year, m1, calendar.monthrange(year, m1)[1]), date.today())
    if d0 > d1:
        raise RuntimeError("season not reached yet")
    if sink:
        sink.write(f"searching {d0:%b}–{d1:%b %Y}...")
    items = eng.search(cfg, col, aoi_geom, d0, d1, max_cloud)
    cands = candidates(items, aoi_geom, col)
    if not cands:
        raise RuntimeError(f"no image covering your area with ≤{max_cloud}% cloud in {d0:%b}–{d1:%b}")
    (ia, ib), _, word, _ = TARGETS[target]
    mk = mask_band(col)
    bands = [b for b in ("red", "green", "blue", ia, ib) if b in col.bands]
    bands = list(dict.fromkeys(bands + [b for b in extra_bands if b in col.bands] + ([mk] if mk else [])))
    g = shape(aoi_geom)
    epsg = gc.utm_epsg(g.centroid.x, g.centroid.y)
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True).transform
    aoi_utm = gc.reproject(g, to_utm)
    aoi_area = aoi_utm.area
    centre = aoi_utm.centroid
    tried = []
    for k, (cl, d, its) in enumerate(cands[:tries]):
        if sink:
            sink.write(f"{d}: reading your area from the cloud (try {k + 1})...")
            sink.progress(0.1 + 0.8 * k / tries)
        tmp = tempfile.mkdtemp(prefix=f"ts{year}_", dir=out_dir)
        try:
            paths, rep = eng.clip_from_cloud(cfg, col, its, bands, aoi_geom, tmp, f"{d}")
            if not all(b in paths for b in (ia, ib, "red", "green", "blue")):
                tried.append(f"{d}: bands missing")
                continue
            arr, scale = {}, {}
            for b, p in paths.items():
                a, gt, wkt = _read(p)
                arr[b] = a
                scale[b] = eng.band_scale(its[0], col, b)
            inside = arr["green"] != 0
            n_in = int(inside.sum())
            px = abs(gt[1] * gt[5])
            if n_in * px < 0.95 * aoi_area:
                tried.append(f"{d}: image has gaps over your area")
                continue
            clear = inside & (clear_mask(mk, arr[mk]) if mk else True)
            cloud_pct = 100.0 * (1 - clear.sum() / max(n_in, 1))
            if cloud_pct > max_local:
                tried.append(f"{d}: {cloud_pct:.0f}% cloud over your area")
                continue
            refl = {b: arr[b].astype(np.float32) * scale[b][0] + scale[b][1]
                    for b in dict.fromkeys((ia, ib, "red", "green", "blue") + tuple(extra_bands)) if b in arr}
            s = refl[ia] + refl[ib]
            idx = np.where(clear & (np.abs(s) > 1e-6), (refl[ia] - refl[ib]) / np.where(s == 0, 1, s), np.nan)
            rule, keep_all = None, False
            if refine:
                got = refine(refl, clear, idx, gt, wkt, its[0])
                mask, rule = got[0], got[1]
                keep_all = len(got) > 2 and bool(got[2])
            else:
                mask = np.nan_to_num(idx, nan=-9) > thr
            polys = _polygons(mask, gt, wkt, min_km2)
            if centre_only and not keep_all:
                polys = _pick_centre(polys, centre)
            area = sum(p.area for p in polys) / 1e6
            # yearly mask GeoTIFF (only the measured bodies)
            os.makedirs(os.path.join(out_dir, "masks"), exist_ok=True)
            _save_mask(os.path.join(out_dir, "masks", f"{year}_{d}_{gc.safe_name(word)}.tif"),
                       polys, mask.shape, gt, wkt, inside)
            rgb = np.dstack([np.clip(refl[b], 0, 1) for b in ("red", "green", "blue")])
            rgb[~inside] = np.nan
            return {"year": year, "date": d, "area_km2": area, "n": len(polys),
                    "cloud_local": cloud_pct, "cloud_scene": cl, "polys": polys, "rgb": rgb,
                    "gt": gt, "wkt": wkt, "epsg": epsg, "ids": [i["id"] for i in its],
                    "platform": its[0]["platform"], "skipped": tried, "rule": rule}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    raise RuntimeError("no clear image: " + "; ".join(tried[:4]))


def _save_mask(path, polys, shape_, gt, wkt, inside):
    from osgeo import gdal, ogr, osr
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(path, shape_[1], shape_[0], 1, gdal.GDT_Byte, ["COMPRESS=DEFLATE"])
    ds.SetGeoTransform(gt)
    ds.SetProjection(wkt)
    b = ds.GetRasterBand(1)
    b.WriteArray(np.where(inside, 0, 255).astype(np.uint8))
    b.SetNoDataValue(255)
    if polys:
        vds = ogr.GetDriverByName("Memory").CreateDataSource("m")
        srs = osr.SpatialReference()
        srs.ImportFromWkt(wkt)
        lyr = vds.CreateLayer("m", srs, ogr.wkbPolygon)
        for p in polys:
            f = ogr.Feature(lyr.GetLayerDefn())
            f.SetGeometry(ogr.CreateGeometryFromWkb(p.wkb))
            lyr.CreateFeature(f)
        gdal.RasterizeLayer(ds, [1], lyr, burn_values=[1])
    ds = None


# ============================================================ outputs
def trend(rows):
    """Least-squares slope (km² per year), R², and change first->last."""
    if len(rows) < 2:
        return None
    x = np.array([r["year"] + (date.fromisoformat(r["date"]).timetuple().tm_yday - 1) / 365.25 for r in rows])
    y = np.array([r["area_km2"] for r in rows])
    a, b = np.polyfit(x, y, 1)
    pred = a * x + b
    ss = ((y - y.mean()) ** 2).sum()
    r2 = 1 - ((y - pred) ** 2).sum() / ss if ss > 0 else 1.0
    first, last = y[0], y[-1]
    pct = (last - first) / first * 100 if first > 0 else None
    return {"slope": a, "intercept": b, "r2": r2, "first": first, "last": last, "pct": pct,
            "years": (rows[0]["year"], rows[-1]["year"])}


def write_csv(rows, path, word):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "date", f"{word.lower().replace(' & ', '_').replace(' ', '_')}_area_km2",
                    "n_bodies", "cloud_in_area_pct", "scene_cloud_pct", "platform", "scene_ids"])
        for r in rows:
            w.writerow([r["year"], r["date"], f"{r['area_km2']:.4f}", r["n"], f"{r['cloud_local']:.1f}",
                        "" if r["cloud_scene"] is None else f"{r['cloud_scene']:.1f}", r["platform"],
                        " ".join(r["ids"])])


def write_gpkg(rows, path, word):
    from osgeo import ogr, osr
    if os.path.exists(path):
        os.remove(path)
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(path)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(rows[0]["epsg"])
    lyr = ds.CreateLayer(gc.safe_name(word).lower() + "_outlines", srs, ogr.wkbMultiPolygon)
    for n, t in (("year", ogr.OFTInteger), ("date", ogr.OFTString), ("area_km2", ogr.OFTReal),
                 ("n_bodies", ogr.OFTInteger), ("cloud_pct", ogr.OFTReal)):
        lyr.CreateField(ogr.FieldDefn(n, t))
    from shapely.geometry import MultiPolygon
    for r in rows:
        if not r["polys"]:
            continue
        f = ogr.Feature(lyr.GetLayerDefn())
        f.SetField("year", r["year"])
        f.SetField("date", r["date"])
        f.SetField("area_km2", round(r["area_km2"], 5))
        f.SetField("n_bodies", r["n"])
        f.SetField("cloud_pct", round(r["cloud_local"], 1))
        f.SetGeometry(ogr.CreateGeometryFromWkb(MultiPolygon(r["polys"]).wkb))
        lyr.CreateFeature(f)
    ds = None


def plot(rows, tr, word, dataset, path_png, title=None):
    """Publication-style area chart (PNG 300 dpi + PDF next to it)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator, MultipleLocator
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.linewidth": 0.8,
                         "xtick.major.width": 0.8, "ytick.major.width": 0.8,
                         "xtick.direction": "out", "ytick.direction": "out", "pdf.fonttype": 42})
    x = [r["year"] + (date.fromisoformat(r["date"]).timetuple().tm_yday - 1) / 365.25 for r in rows]
    y = [r["area_km2"] for r in rows]
    fig, ax = plt.subplots(figsize=(6.3, 3.4))
    ax.plot(x, y, "-", color="#1f5fa8", lw=1.4, zorder=2)
    ax.plot(x, y, "o", ms=5, mfc="white", mec="#1f5fa8", mew=1.4, zorder=3)
    if tr and len(rows) >= 3:
        xx = np.array([min(x), max(x)])
        sign = "+" if tr["slope"] >= 0 else "−"
        ax.plot(xx, tr["slope"] * xx + tr["intercept"], "--", color="#c0392b", lw=1.1, zorder=1,
                label=f"Trend {sign}{abs(tr['slope']):.4f} km² yr⁻¹ (R² = {tr['r2']:.2f})")
        ax.legend(frameon=False, loc="best", fontsize=8)
    ax.set_xlabel("Year")
    ax.set_ylabel(f"{word} area (km²)")
    span = rows[-1]["year"] - rows[0]["year"]
    ax.xaxis.set_major_locator(MultipleLocator(1 if span <= 12 else 2 if span <= 24 else 5))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    lo, hi = min(y), max(y)
    pad = (hi - lo) * 0.15 or max(hi * 0.1, 0.001)
    ax.set_ylim(max(0, lo - pad), hi + pad)
    ax.set_xlim(rows[0]["year"] - 0.3, rows[-1]["year"] + 1.3)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color="#d9d9d9", lw=0.6, zorder=0)
    ax.set_axisbelow(True)
    if title:
        ax.set_title(title, fontsize=10, loc="left", pad=8)
    fig.text(0.99, 0.01, dataset, ha="right", va="bottom", fontsize=7, color="#666666")
    fig.tight_layout()
    fig.savefig(path_png, dpi=300)
    fig.savefig(os.path.splitext(path_png)[0] + ".pdf")
    plt.close(fig)


def _font(size):
    from PIL import ImageFont
    try:
        import matplotlib.font_manager as fm
        return ImageFont.truetype(fm.findfont(fm.FontProperties(family="DejaVu Sans", weight="bold")), size)
    except Exception:
        return ImageFont.load_default()


def frames_and_gif(rows, word, colour, dataset, out_dir, ms=900, max_side=720):
    """True-colour frames with the outlines drawn on; one stretch for all years so
    brightness changes are real. Returns the GIF path."""
    from PIL import Image, ImageDraw
    lo = np.nanpercentile(np.concatenate([r["rgb"][::4, ::4].reshape(-1, 3) for r in rows]), 2, axis=0)
    hi = np.nanpercentile(np.concatenate([r["rgb"][::4, ::4].reshape(-1, 3) for r in rows]), 98, axis=0)
    lo = np.maximum(np.minimum(lo, hi - 0.15), 0)          # keep at least 0.15 reflectance of range
    hi = np.maximum(hi, lo + 0.15)
    fdir = os.path.join(out_dir, "frames")
    os.makedirs(fdir, exist_ok=True)
    frames = []
    for r in rows:
        rgb = r["rgb"]
        h, w = rgb.shape[:2]
        k = max_side / max(h, w)
        W, H = max(2, int(round(w * k))), max(2, int(round(h * k)))
        a = np.clip((rgb - lo) / (hi - lo), 0, 1) ** 0.9
        a = np.nan_to_num(a, nan=0.08)
        img = Image.fromarray((a * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)
        dr = ImageDraw.Draw(img)
        gt = r["gt"]
        for p in r["polys"]:
            for ring in [p.exterior] + list(p.interiors):
                pts = [((x - gt[0]) / gt[1] * k, (y - gt[3]) / gt[5] * k) for x, y in ring.coords]
                dr.line(pts, fill=colour, width=max(2, int(W / 300)), joint="curve")
        # header bar
        bar = max(44, H // 12)
        can = Image.new("RGB", (W, H + bar), (11, 18, 32))
        can.paste(img, (0, bar))
        d = ImageDraw.Draw(can)
        f1, f2 = _font(int(bar * 0.42)), _font(int(bar * 0.30))
        d.text((12, bar / 2), r["date"], font=f1, fill=(255, 255, 255), anchor="lm")
        d.text((W - 12, bar / 2), f"{word}: {r['area_km2']:.3f} km²", font=f1, fill=colour, anchor="rm")
        d.text((W - 8, H + bar - 8), dataset, font=f2, fill=(255, 255, 255), anchor="rd",
               stroke_width=2, stroke_fill=(0, 0, 0))
        can.save(os.path.join(fdir, f"{r['year']}_{r['date']}.png"))
        frames.append(can)
    gif = os.path.join(out_dir, f"timelapse_{gc.safe_name(word).lower()}.gif")
    durs = [ms] * len(frames)
    durs[-1] = ms * 2
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=durs, loop=0, optimize=False)
    return gif


# ============================================================ page section
def render(pid, cfg, CFG, aoi_geom):
    """Streamlit section 'Time-series & change'."""
    import streamlit as st
    K = f"{pid}_ts_"
    opt = [c for c in cfg.collections if c.kind == "optical"]
    if not opt:
        st.info("Time-series need optical images; this provider has none.")
        return
    st.subheader("2. What to track")
    st.caption("One clear image per year, read straight from the cloud for your area only - "
               "nothing big is downloaded. You get a table, an area chart, a timelapse GIF and outlines.")
    labels = [c.label for c in opt]
    c1, c2 = st.columns([2, 1])
    lab = c1.selectbox("Dataset", labels, key=K + "col",
                       index=labels.index(CFG.get("ts_col")) if CFG.get("ts_col") in labels else 0)
    col = opt[labels.index(lab)]
    tnames = [t for t, v in TARGETS.items() if all(b in col.bands for b in v[0])]
    tsel = c2.selectbox("Measure", tnames, key=K + "target",
                        index=tnames.index(CFG.get("ts_target")) if CFG.get("ts_target") in tnames else 0)
    CFG.set(ts_col=lab, ts_target=tsel)
    first = max(date.fromisoformat(col.start).year, 1982)
    last = date.today().year
    c1, c2 = st.columns(2)
    y0, y1 = c1.select_slider("Years", options=list(range(first, last + 1)),
                              value=tuple(CFG.get("ts_years", [max(first, last - 8), last])) if
                              all(first <= v <= last for v in CFG.get("ts_years", [first, last])) else (first, last),
                              key=K + "years")
    mnames = list(calendar.month_abbr)[1:]
    sm = CFG.get("ts_months", [8, 10])
    ma, mb = c2.select_slider("Season (same months every year)", options=mnames,
                              value=(mnames[sm[0] - 1], mnames[sm[1] - 1]), key=K + "months",
                              help="For glacial lakes and glaciers use late summer (Aug–Oct): least seasonal snow "
                                   "and lakes are not frozen.")
    months = (mnames.index(ma) + 1, mnames.index(mb) + 1)
    CFG.set(ts_years=[y0, y1], ts_months=list(months))
    with st.expander("Settings", expanded=False):
        c1, c2, c3 = st.columns(3)
        thr = c1.number_input("Index threshold", -1.0, 1.0, float(CFG.get(f"ts_thr_{tsel}", TARGETS[tsel][1])), 0.05,
                              key=K + "thr", help="Pixels above this value are counted. NDWI 0.2–0.3 for lakes, "
                                                  "NDSI 0.4 for snow & ice, NDVI 0.3 for vegetation.")
        max_cloud = c2.slider("Max scene cloud (%)", 0, 100, int(CFG.get("ts_cloud", 40)), key=K + "cloud")
        max_local = c3.slider("Max cloud over my area (%)", 0, 50, int(CFG.get("ts_local", 5)), key=K + "local",
                              help="Checked with the image's own cloud mask, pixel by pixel. Clouds hide area, so keep low.")
        c1, c2, c3 = st.columns(3)
        min_km2 = c1.number_input("Smallest body to count (km²)", 0.0, 10.0, float(CFG.get("ts_min", 0.01)), 0.005,
                                  format="%.3f", key=K + "min", help="0.01 km² is common in glacial lake inventories.")
        centre_only = c2.checkbox("Only the body at the centre of my area (one lake / glacier)",
                                  value=CFG.get("ts_centre", True), key=K + "centre",
                                  help="Put your point on the lake. Off = add up every body in the area.")
        n_par = c3.number_input("Years at the same time", 1, cfg.max_parallel, int(CFG.get("ts_par", 4)), 1, key=K + "par")
        CFG.set(**{f"ts_thr_{tsel}": thr, "ts_cloud": max_cloud, "ts_local": max_local, "ts_min": min_km2,
                   "ts_centre": centre_only, "ts_par": int(n_par)})
    out_root = st.text_input("Save to folder", value=CFG.get("ts_out", os.path.join(os.getcwd(), f"{pid}_timeseries")),
                             key=K + "out")
    CFG.set(ts_out=out_root)
    if not gc.gdal_ok():
        st.error("This needs GDAL: run install_windows.bat again.")
        return
    word, colour = TARGETS[tsel][2], TARGETS[tsel][3]
    if st.button(f"📈 Make time-series ({y1 - y0 + 1} years)", type="primary", disabled=not aoi_geom, key=K + "go"):
        if not cfg.auth.ready():
            st.error("Log in from the sidebar first - this provider needs a login to read files.")
            return
        cshort = gc.safe_name(lab.split(" – ")[0].split("(")[0])
        out_dir = os.path.join(out_root, f"{gc.safe_name(word)}_{cshort}_{y0}-{y1}_{ma}-{mb}")
        os.makedirs(out_dir, exist_ok=True)
        gc.write_aoi(aoi_geom, out_dir)
        got = {}
        jobs = []
        for y in range(y0, y1 + 1):
            def fn(sink, y=y):
                r = run_year(cfg, col, aoi_geom, y, months, max_cloud, max_local, tsel, thr, min_km2,
                             centre_only, out_dir, sink)
                got[y] = r
                extra = f" (skipped {len(r['skipped'])} cloudy)" if r["skipped"] else ""
                return True, f"{r['date']}: {r['area_km2']:.3f} km², cloud {r['cloud_local']:.1f}%{extra}"
            jobs.append((str(y), fn))
        res = gc.run_jobs(jobs, int(n_par), "Reading one clear image per year")
        rows = [got[y] for y in sorted(got)]
        if not rows:
            st.error("No clear image in any year. Try a longer season, a higher cloud limit or another dataset.")
            return
        tr = trend(rows)
        dataset = f"{lab.split(' (')[0]} · {cfg_name(pid)}"
        write_csv(rows, os.path.join(out_dir, "area_timeseries.csv"), word)
        write_gpkg(rows, os.path.join(out_dir, "outlines.gpkg"), word)
        plot(rows, tr, word, dataset, os.path.join(out_dir, "area_chart.png"))
        gif = frames_and_gif(rows, word, colour, dataset, out_dir)
        st.session_state[K + "last"] = {"dir": out_dir, "gif": gif, "rows": [
            {k: r[k] for k in ("year", "date", "area_km2", "n", "cloud_local")} for r in rows],
            "trend": tr, "word": word, "missing": [k for k, (ok, _) in res.items() if not ok]}
    last = st.session_state.get(K + "last")
    if last:
        show_result(last)


def cfg_name(pid):
    from core import registry
    try:
        return registry.get(pid).name
    except Exception:
        return pid


def show_result(last):
    import pandas as pd
    import streamlit as st
    tr, word = last["trend"], last["word"]
    st.subheader("3. Result")
    if tr:
        c1, c2, c3 = st.columns(3)
        c1.metric(f"{word} area {tr['years'][0]}", f"{tr['first']:.3f} km²")
        c2.metric(f"{word} area {tr['years'][1]}", f"{tr['last']:.3f} km²",
                  None if tr["pct"] is None else f"{tr['pct']:+.1f}%")
        c3.metric("Trend", f"{tr['slope']:+.4f} km²/yr", f"R² {tr['r2']:.2f}", delta_color="off")
    c1, c2 = st.columns(2)
    c1.image(os.path.join(last["dir"], "area_chart.png"), width="stretch")
    c2.image(last["gif"], width="stretch")
    df = pd.DataFrame(last["rows"]).rename(columns={"year": "Year", "date": "Image date", "area_km2": "Area km²",
                                                    "n": "Bodies", "cloud_local": "Cloud in area %"})
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"Area km²": st.column_config.NumberColumn(format="%.4f"),
                                "Cloud in area %": st.column_config.NumberColumn(format="%.1f")})
    if last["missing"]:
        st.caption("No clear image for: " + ", ".join(last["missing"]) + " (see the table above for why).")
    st.success(f"Saved in {last['dir']}: area_timeseries.csv, area_chart.png/.pdf, timelapse GIF, "
               "outlines.gpkg (open in QGIS/ArcGIS), masks/ and frames/.")
    st.caption("Check the outlines on the frames: mountain shadows and dirty ice can look like water, "
               "frozen lakes like snow. Change the threshold or season if needed.")

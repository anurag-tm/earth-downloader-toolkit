"""
Terrain helpers for Lake 3D: FABDEM tile addresses, and the lake's catchment with its
sub-catchments (the area draining into each stream that enters the lake).

The catchment uses the same method as the 3D viewer: priority-flood fill of the DEM
(+0.01 m on flats, Barnes et al. 2014) with the map edge and the lake as outlets, then D8
steepest descent on the filled surface; each cell is followed down to the lake.
"""
import heapq
import math
import os

import numpy as np

# FABDEM V1-2 (Hawker et al. 2022, University of Bristol), 1x1 degree Cloud-Optimized GeoTIFFs
# from a public mirror; only the lake area is read (HTTP range requests). Non-commercial licence.
FABDEM_URL = os.environ.get(
    "EIT_FABDEM_URL",
    "https://huggingface.co/buckets/links-ads/fabdem/resolve/tiles/{group}/{tile}_FABDEM_V1-2.tif")
FABDEM_CREDIT = ("FABDEM V1-2, Hawker et al. (2022), University of Bristol, made from Copernicus WorldDEM-30 "
                 "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018. Non-commercial use only.")
DIRECT = 99          # label: direct slopes and small inflows
MAX_SUBS = 12        # named sub-catchments at most (the rest go to DIRECT)


def _ns(v):
    return f"{'N' if v >= 0 else 'S'}{abs(v):02d}"


def _ew(v):
    return f"{'E' if v >= 0 else 'W'}{abs(v):03d}"


def fabdem_urls(bounds):
    """URLs of the FABDEM tiles covering (lon0, lat0, lon1, lat1). Tiles are named by their
    south-west corner and kept in 10x10 degree folders (e.g. N30E070-N40E080)."""
    x0, y0, x1, y1 = bounds
    out = []
    for la in range(math.floor(y0), math.floor(y1 - 1e-9) + 1):
        for lo in range(math.floor(x0), math.floor(x1 - 1e-9) + 1):
            ga, go = math.floor(la / 10) * 10, math.floor(lo / 10) * 10
            group = f"{_ns(ga)}{_ew(go)}-{_ns(ga + 10)}{_ew(go + 10)}_FABDEM_V1-2"
            out.append(FABDEM_URL.format(group=group, tile=_ns(la) + _ew(lo)))
    return out


def lake_mask(shape, gt, geom):
    """Cells whose centre is inside the lake outline (UTM)."""
    import shapely
    H, W = shape
    xs = gt[0] + (np.arange(W) + 0.5) * gt[1]
    ys = gt[3] + (np.arange(H) + 0.5) * gt[5]
    X, Y = np.meshgrid(xs, ys)
    return shapely.contains_xy(geom, X, Y)


def catchment(dem, lake, dx, dy, min_km2=0.05, frac=0.02):
    """Lake catchment and sub-catchments.

    Returns (lab, subs, cut):
      lab  int32 grid: -1 drains elsewhere, 0 lake, 1..n sub-catchment (largest first), 99 direct slopes
      subs list of dicts {id, km2, inflow: (row, col)} for the named sub-catchments
      cut  True if the catchment reaches the edge of the DEM (it may continue outside)
    """
    H, W = dem.shape
    Wp = W + 2
    z = np.where(np.isnan(dem), np.nanmin(dem) - 1.0, dem).astype(np.float64)
    F = np.full((H + 2, Wp), np.inf)
    F[1:-1, 1:-1] = z
    F = F.ravel().tolist()
    done = bytearray((H + 2) * Wp)
    for c in range(Wp):
        done[c] = done[(H + 1) * Wp + c] = 1
    for r in range(H + 2):
        done[r * Wp] = done[r * Wp + Wp - 1] = 1
    heap = []
    for r in range(1, H + 1):                                    # the DEM edge drains out ...
        for c in ((1, W) if 1 < r < H else range(1, W + 1)):
            i = r * Wp + c
            if not done[i]:
                done[i] = 1
                heap.append((F[i], i))
    for r, c in zip(*np.nonzero(lake)):                          # ... and so does the lake: water that reaches
        i = (r + 1) * Wp + c + 1                                 # it is caught, it does not skirt round it
        if not done[i]:
            done[i] = 1
            heap.append((F[i], i))
    heapq.heapify(heap)
    NB = (-Wp - 1, -Wp, -Wp + 1, -1, 1, Wp - 1, Wp, Wp + 1)
    order, pop, push = [], heapq.heappop, heapq.heappush
    while heap:
        f, i = pop(heap)
        order.append(i)
        for o in NB:
            j = i + o
            if done[j]:
                continue
            done[j] = 1
            if F[j] <= f:
                F[j] = f + 0.01
            push(heap, (F[j], j))
    Fa = np.array(F).reshape(H + 2, Wp)
    rcv = np.full((H, W), -1, np.int64)                          # D8 on the filled surface
    best = np.zeros((H, W))
    rr, cc = np.mgrid[0:H, 0:W]
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr or dc:
                s = (Fa[1:-1, 1:-1] - Fa[1 + dr:H + 1 + dr, 1 + dc:W + 1 + dc]) / math.hypot(dr * dy, dc * dx)
                m = s > best
                best[m] = s[m]
                rcv[m] = ((rr + dr) * W + cc + dc)[m]
    rcv[0, :] = rcv[-1, :] = -1
    rcv[:, 0] = rcv[:, -1] = -1
    o = np.array(order)
    r0, c0 = o // Wp - 1, o % Wp - 1
    o = (r0 * W + c0)[(r0 >= 0) & (r0 < H) & (c0 >= 0) & (c0 < W)]    # ascending filled height
    lk = lake.ravel().astype(bool).tolist()
    rl = rcv.ravel().tolist()
    ent = [-1] * (H * W)                                         # inflow cell each cell drains through
    for i in o.tolist():
        if lk[i]:
            ent[i] = -2
            continue
        r = rl[i]
        if r >= 0:
            ent[i] = i if lk[r] else ent[r]
    ent = np.array(ent)
    cnt = np.bincount(ent[ent >= 0], minlength=H * W)
    cell = dx * dy / 1e6
    thr = max(min_km2, frac * (ent >= 0).sum() * cell)
    infl = np.nonzero(cnt)[0]
    infl = infl[np.argsort(-cnt[infl], kind="stable")]
    subs, gid = [], {}
    for i in infl.tolist():
        a = cnt[i] * cell
        ri, ci = divmod(i, W)
        if a >= thr and len(subs) < MAX_SUBS:
            subs.append({"id": len(subs) + 1, "km2": a, "inflow": (ri, ci)})
            gid[i] = len(subs)
            continue
        g = DIRECT                                               # small: join a big inflow next to it
        for s in subs:
            if max(abs(ri - s["inflow"][0]), abs(ci - s["inflow"][1])) <= 3:
                g = s["id"]
                s["km2"] += a
                break
        gid[i] = g
    lab = np.full(H * W, -1, np.int32)
    m = ent >= 0
    lab[m] = np.vectorize(gid.get, otypes=[np.int32])(ent[m]) if m.any() else []
    lab[ent == -2] = 0
    lab = lab.reshape(H, W)
    ring = np.zeros((H, W), bool)
    ring[:2] = ring[-2:] = True
    ring[:, :2] = ring[:, -2:] = True
    cut = bool(((lab > 0) & ring).any())
    return lab, subs, cut


def summary(lab, subs, dx, dy):
    """Areas (km²) of the lake, each sub-catchment, direct slopes and the whole catchment."""
    cell = dx * dy / 1e6
    lake = float((lab == 0).sum() * cell)
    direct = float((lab == DIRECT).sum() * cell)
    rows = [{"id": s["id"], "name": f"Sub-catchment {s['id']}", "km2": float((lab == s["id"]).sum() * cell)} for s in subs]
    total = lake + direct + sum(r["km2"] for r in rows)
    if direct:
        rows.append({"id": DIRECT, "name": "Direct slopes and small inflows", "km2": direct})
    rows.append({"id": 0, "name": "Lake surface", "km2": lake})
    for r in rows:
        r["pct"] = 100 * r["km2"] / total if total else 0
    return {"total_km2": total, "lake_km2": lake, "rows": rows}


def polygons(lab, gt, epsg, path, sm):
    """Write the sub-catchments (and the lake) as polygons with their areas (GeoJSON, WGS84)."""
    from osgeo import gdal, ogr, osr
    H, W = lab.shape
    mem = gdal.GetDriverByName("MEM").Create("", W, H, 1, gdal.GDT_Int32)
    mem.SetGeoTransform(gt)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    mem.SetProjection(srs.ExportToWkt())
    b = mem.GetRasterBand(1)
    b.WriteArray(np.where(lab < 0, -1, lab).astype(np.int32))
    b.SetNoDataValue(-1)
    drv = ogr.GetDriverByName("MEM") if int(gdal.VersionInfo()) >= 3110000 else None
    vds = (drv or ogr.GetDriverByName("Memory")).CreateDataSource("")
    lyr = vds.CreateLayer("c", srs, ogr.wkbPolygon)
    lyr.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
    gdal.Polygonize(b, b.GetMaskBand(), lyr, 0)
    import geopandas as gpd
    from shapely import wkb
    geoms, ids = [], []
    for f in lyr:
        geoms.append(wkb.loads(bytes(f.GetGeometryRef().ExportToWkb())))
        ids.append(f.GetField("id"))
    g = gpd.GeoDataFrame({"id": ids}, geometry=geoms, crs=epsg).dissolve(by="id", as_index=False)
    names = {r["id"]: r for r in sm["rows"]}
    g["name"] = [names[i]["name"] for i in g["id"]]
    g["area_km2"] = [round(names[i]["km2"], 4) for i in g["id"]]
    g["pct"] = [round(names[i]["pct"], 2) for i in g["id"]]
    g = g.sort_values("id", key=lambda s: s.map(lambda v: (v == 0, v)))
    g.to_crs(4326).to_file(path, driver="GeoJSON")
    outline = g.dissolve().assign(name="Whole catchment (incl. lake)", area_km2=round(sm["total_km2"], 4))[["name", "area_km2", "geometry"]]
    outline.to_crs(4326).to_file(path.replace("_catchments.geojson", "_catchment_outline.geojson"), driver="GeoJSON")
    return g


def downstream(dem, lake, dx, dy, max_steps=40000):
    """Steepest-descent path from the lowest cell on the lake shore, as the 3D view draws it.

    Returns (edge, length_m): edge is "W", "E", "N" or "S" when the path leaves the grid there, else None."""
    H, W = dem.shape
    z = np.where(np.isnan(dem), np.inf, dem)
    ring = np.zeros_like(lake)
    ring[1:] |= lake[:-1]; ring[:-1] |= lake[1:]; ring[:, 1:] |= lake[:, :-1]; ring[:, :-1] |= lake[:, 1:]
    ring &= ~lake
    if not ring.any():
        return None, 0.0
    r, c = np.unravel_index(np.argmin(np.where(ring, z, np.inf)), z.shape)
    seen = np.zeros_like(lake)
    length = 0.0
    nb = [(dr, dc, np.hypot(dr * dy, dc * dx)) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if dr or dc]
    for _ in range(max_steps):
        seen[r, c] = True
        if r == 0 or c == 0 or r == H - 1 or c == W - 1:
            return ("N" if r == 0 else "S" if r == H - 1 else "W" if c == 0 else "E"), length
        best, bs, low, lz = None, 0.0, None, np.inf
        for dr, dc, d in nb:
            rr, cc = r + dr, c + dc
            if seen[rr, cc] or lake[rr, cc]:
                continue
            s = (z[r, c] - z[rr, cc]) / d
            if s > bs:
                best, bs = (rr, cc, d), s
            if z[rr, cc] < lz:
                low, lz = (rr, cc, d), z[rr, cc]
        step = best or low
        if step is None:
            return None, length
        r, c, d = step
        length += d
    return None, length

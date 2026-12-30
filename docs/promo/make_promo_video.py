"""14-second vertical promo for Satellite Data Downloader (1080x1920, 30 fps)."""
import math, sys, subprocess, os, wave
import numpy as np, cv2, cairocffi as cairo

W, H, FPS = 1080, 1920, 30
DUR = 14.0
NF = int(DUR * FPS)
BG = (0.043, 0.071, 0.125)
INK = (0.96, 0.97, 1.0)
MUTED = (0.62, 0.68, 0.78)
YEL = (1.0, 0.80, 0.24)
GREEN = (0.30, 0.85, 0.55)
RED = (1.0, 0.33, 0.33)

def hexc(h):
    h = h.lstrip("#"); return tuple(int(h[i:i+2], 16) / 255 for i in (0, 2, 4))

PROV = [("Bhoonidhi", "ISRO  ·  LISS-IV", "BH", hexc("E8731C")),
        ("Copernicus", "Sentinel 1 · 2 · 3 · 5P", "CDSE", hexc("2F86D6")),
        ("USGS", "Landsat  ·  DEMs", "USGS", hexc("3FA046")),
        ("AWS", "Sentinel-2  ·  DEM", "AWS", hexc("F29A13")),
        ("Planetary", "Landsat · S1 RTC · S2", "MPC", hexc("7C80F0")),
        ("NASA", "HLS  ·  30 m", "NASA", hexc("3D7BE8"))]

# ---------------------------------------------------------------- helpers
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, a, b): return clamp((t - a) / (b - a))
def eo(x): return 1 - (1 - x) ** 3                       # ease out cubic
def eio(x): return 3 * x * x - 2 * x * x * x
def back(x, s=1.7):                                     # ease out back (overshoot)
    x -= 1; return x * x * ((s + 1) * x + s) + 1

def rrect(c, x, y, w, h, r):
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0); c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi); c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()

def font(c, size, weight="Bold"):
    fam = {"Black": "Inter Black", "ExtraBold": "Inter ExtraBold", "Bold": "Inter",
           "Semi": "Inter SemiBold", "Med": "Inter Medium", "Reg": "Inter"}[weight]
    c.select_font_face(fam, cairo.FONT_SLANT_NORMAL,
                       cairo.FONT_WEIGHT_BOLD if weight == "Bold" else cairo.FONT_WEIGHT_NORMAL)
    c.set_font_size(size)

def text(c, s, x, y, size, col=INK, a=1.0, weight="Bold", align="c"):
    font(c, size, weight)
    xb, yb, tw, th, xa, ya = c.text_extents(s)
    if align == "c": x -= xa / 2
    elif align == "r": x -= xa
    c.set_source_rgba(*col, a); c.move_to(x, y); c.show_text(s)
    return xa

def text_w(c, s, size, weight="Bold"):
    font(c, size, weight); return c.text_extents(s)[4]

def pop_text(c, s, y, size, t0, t, col=INK, weight="Black", dy=40):
    p = eo(prog(t, t0, t0 + 0.35))
    if p <= 0: return
    text(c, s, W / 2, y + (1 - p) * dy, size, col, p, weight)

def chip(c, s, cx, cy, size, fg, bg, a=1.0, pad=26, weight="Bold"):
    tw = text_w(c, s, size, weight); w, h = tw + 2 * pad, size * 1.9
    rrect(c, cx - w / 2, cy - h / 2, w, h, h / 2); c.set_source_rgba(*bg, a); c.fill()
    text(c, s, cx, cy + size * 0.36, size, fg, a, weight)

def surf_from_rgb(rgb):
    h, w = rgb.shape[:2]
    a = np.empty((h, w, 4), np.uint8); a[..., 0] = rgb[..., 2]; a[..., 1] = rgb[..., 1]
    a[..., 2] = rgb[..., 0]; a[..., 3] = 255
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    buf = s.get_data(); stride = s.get_stride()
    arr = np.ndarray((h, stride // 4, 4), np.uint8, buffer=buf); arr[:, :w] = a
    s.mark_dirty(); return s

# ---------------------------------------------------------------- synthetic scene
def make_scene(n=1800, seed=7):
    rng = np.random.default_rng(seed)
    h = np.zeros((n, n), np.float32)
    for k, amp in [(4, 1.0), (8, .5), (16, .25), (32, .11), (64, .045), (128, .018)]:
        g = rng.random((k + 1, k + 1)).astype(np.float32)
        h += amp * cv2.resize(g, (n, n), interpolation=cv2.INTER_CUBIC)
    yy, xx = np.mgrid[0:n, 0:n] / n
    h += 0.9 * (1 - xx) * 0.6 + 0.25 * np.sin(yy * 5)          # high mountains to the west
    h = (h - h.min()) / (h.max() - h.min())
    # pick an AOI centre that holds snow, rock and vegetation together
    m = 120; hs = cv2.resize(h.astype(np.float32), (m, m))
    best = (-1, 0.5, 0.5)
    for gy in range(30, 90, 3):
        for gx in range(30, 90, 3):
            yy0, xx0 = np.mgrid[0:m, 0:m]
            win = hs[(np.hypot(xx0 - gx, yy0 - gy) < 0.11 * m)]
            f = (np.mean(win > 0.58), np.mean(win < 0.33), np.mean((win >= 0.33) & (win <= 0.58)))
            sc = min(f[0], f[1] * 1.5, f[2])
            if sc > best[0]: best = (sc, gx / m, gy / m)
    cx, cy = best[1], best[2]
    d = np.hypot(xx - cx, (yy - cy) * 1.4)
    h = h - 0.06 * np.exp(-(d / 0.05) ** 2)
    h = h.astype(np.float32)
    lake = (np.hypot((xx - cx) * 1.0, (yy - cy) * 1.5) < 0.04 + 0.006 *
            cv2.resize(rng.random((9, 9)).astype(np.float32), (n, n)))
    dx = cv2.Sobel(h, cv2.CV_32F, 1, 0, ksize=5); dy = cv2.Sobel(h, cv2.CV_32F, 0, 1, ksize=5)
    shade = np.clip(0.8 + (-dx + dy) * 9, 0.45, 1.2)
    nz = cv2.resize(rng.random((60, 60)).astype(np.float32), (n, n))
    snow = (h + 0.04 * nz > 0.58) & ~lake
    veg = (h + 0.08 * nz < 0.33) & ~lake
    rock = ~(snow | veg | lake)
    def compose(cs, cr, cv, cw, shading=True):
        img = np.zeros((n, n, 3), np.float32)
        for m, col in [(snow, cs), (rock, cr), (veg, cv), (lake, cw)]:
            img[m] = col
        img *= (shade if shading else 1)[..., None] * 0.9 + (0.1 if shading else 0)
        img += (nz[..., None] - .5) * 0.06
        return np.clip(img * 255, 0, 255).astype(np.uint8)
    tcc = compose((.93, .95, .98), (.50, .45, .40), (.25, .38, .20), (.22, .55, .62))
    fcc = compose((.90, .95, 1.0), (.55, .52, .56), (.80, .16, .18), (.05, .12, .30))
    def ramp(v, stops):
        v = np.clip(v, 0, 1); out = np.zeros(v.shape + (3,), np.float32)
        xs = [s[0] for s in stops]
        for i in range(3):
            out[..., i] = np.interp(v, xs, [s[1][i] for s in stops])
        return out
    sm = cv2.GaussianBlur(snow.astype(np.float32), (0, 0), 6)
    lm = cv2.GaussianBlur(lake.astype(np.float32), (0, 0), 4)
    vm = cv2.GaussianBlur(veg.astype(np.float32), (0, 0), 6)
    def idx(v, stops):
        return np.clip(ramp(v, stops) * (0.8 + 0.2 * shade[..., None] / 1.25) * 255, 0, 255).astype(np.uint8)
    ndsi = idx(0.2 + 0.75 * sm + 0.35 * lm + 0.06 * nz,
               [(0, (.35, .25, .18)), (.4, (.70, .62, .55)), (.7, (.75, .9, 1)), (1, (.15, .45, .95))])
    ndvi = idx(0.35 + 0.6 * vm - 0.3 * lm - 0.15 * sm + 0.1 * nz,
               [(0, (.2, .3, .7)), (.3, (.85, .82, .72)), (.6, (.65, .8, .35)), (1, (.05, .45, .12))])
    ndwi = idx(0.15 + 0.85 * lm + 0.15 * sm + 0.08 * nz,
               [(0, (.12, .10, .08)), (.4, (.45, .42, .38)), (.7, (.4, .75, .95)), (1, (.05, .30, .90))])
    return dict(tcc=tcc, fcc=fcc, ndsi=ndsi, ndvi=ndvi, ndwi=ndwi), (cx, cy)

IMGS, (LCX, LCY) = make_scene()
SURF = {k: surf_from_rgb(v) for k, v in IMGS.items()}
NSRC = IMGS["tcc"].shape[0]
AOI_R = 0.11                                   # radius, fraction of scene width
# square crops of the AOI for the product scene
def crop_surf(k):
    n = NSRC; r = int(AOI_R * 1.12 * n); cx, cy = int(LCX * n), int(LCY * n)
    cr = IMGS[k][cy - r:cy + r, cx - r:cx + r]
    cr = cv2.resize(cr, (900, 900), interpolation=cv2.INTER_CUBIC)
    return surf_from_rgb(cr)
CROP = {k: crop_surf(k) for k in IMGS}

# ---------------------------------------------------------------- scenes
S = [0.0, 2.6, 5.6, 9.0, 11.6, DUR]

def bg(c, t):
    c.set_source_rgb(*BG); c.paint()
    g = cairo.RadialGradient(W * 0.5, H * 0.35, 50, W * 0.5, H * 0.35, 1100)
    g.add_color_stop_rgba(0, 0.16, 0.24, 0.45, 0.55); g.add_color_stop_rgba(1, 0, 0, 0, 0)
    c.set_source(g); c.paint()
    # faint lat/long grid drifting
    c.set_line_width(1.2); c.set_source_rgba(1, 1, 1, 0.045)
    off = (t * 18) % 120
    for x in np.arange(-120, W + 120, 120): c.move_to(x + off, 0); c.line_to(x + off, H)
    for y in np.arange(-120, H + 120, 120): c.move_to(0, y + off); c.line_to(W, y + off)
    c.stroke()

def scene1(c, t):
    cards = [("Bhoonidhi", -8, 210, 1180, 0.10), ("EarthExplorer", 6, 560, 1250, 0.30),
             ("Copernicus", 4, 330, 1420, 0.50), ("Earthdata", -6, 700, 1480, 0.70),
             ("AWS console", 9, 300, 1640, 0.90), ("Planetary", -4, 690, 1690, 1.05)]
    out = eio(prog(t, 2.25, 2.6))
    c.save(); c.translate(-out * W, 0)
    pop_text(c, "5 portals.", 430, 120, 0.05, t)
    pop_text(c, "5 logins.", 580, 120, 0.45, t)
    pop_text(c, "Hours of GIS work.", 730, 96, 0.85, t)
    for name, ang, x, y, t0 in cards:
        p = clamp((t - t0) / 0.4)
        if p <= 0: continue
        yy = y - (1 - back(p)) * 700
        shake = math.sin(t * 40 + x) * 6 * prog(t, 1.5, 1.7)
        c.save(); c.translate(x + shake, yy); c.rotate(math.radians(ang))
        rrect(c, -190, -70, 380, 140, 22); c.set_source_rgba(0.13, 0.17, 0.26, 0.97); c.fill_preserve()
        c.set_source_rgba(1, 1, 1, 0.15); c.set_line_width(2); c.stroke()
        for i, col in enumerate([RED, YEL, GREEN]):
            c.arc(-160 + i * 26, -45, 8, 0, 2 * math.pi); c.set_source_rgb(*col); c.fill()
        text(c, name, 0, 20, 40, INK, 1, "Semi")
        rrect(c, -150, 38, 300, 14, 7); c.set_source_rgba(1, 1, 1, 0.12); c.fill()
        c.restore()
    p = eo(prog(t, 1.55, 1.85))
    if p > 0:
        sc = 1.4 - 0.4 * p
        c.save(); c.translate(W / 2, 945); c.scale(sc, sc)
        rrect(c, -430, -85, 860, 150, 34); c.set_source_rgba(*YEL, p); c.fill()
        text(c, "...for ONE image?!", 0, 22, 82, BG, p, "Black")
        c.restore()
    c.restore()

def app_window(c, t, sel):
    x0, y0, w, h = 90, 640, 900, 1060
    p = eo(prog(t, 0.15, 0.55))
    c.save(); c.translate(0, (1 - p) * 200)
    acc = PROV[sel][3]
    rrect(c, x0, y0, w, h, 36); c.set_source_rgba(0.10, 0.13, 0.20, p); c.fill_preserve()
    c.set_source_rgba(*acc, 0.9 * p); c.set_line_width(4); c.stroke()
    # header coloured by provider (dynamic branding)
    c.save(); rrect(c, x0, y0, w, h, 36); c.clip()
    g = cairo.LinearGradient(x0, 0, x0 + w, 0)
    g.add_color_stop_rgba(0, *acc, p); g.add_color_stop_rgba(1, *[v * 0.55 for v in acc], p)
    c.rectangle(x0, y0, w, 150); c.set_source(g); c.fill(); c.restore()
    rrect(c, x0 + 40, y0 + 35, 80, 80, 18); c.set_source_rgba(1, 1, 1, 0.95 * p); c.fill()
    tag = PROV[sel][2]
    text(c, tag, x0 + 80, y0 + 85, 30 if len(tag) < 4 else 23, acc, p, "Black")
    text(c, PROV[sel][0] + " Downloader", x0 + 145, y0 + 92, 46, INK, p, "ExtraBold", "l")
    # dropdown
    text(c, "SATELLITE DATA PROVIDER", x0 + 50, y0 + 215, 26, MUTED, p, "Semi", "l")
    rrect(c, x0 + 45, y0 + 240, w - 90, 100, 20); c.set_source_rgba(1, 1, 1, 0.07 * p); c.fill_preserve()
    c.set_source_rgba(*acc, p); c.set_line_width(3); c.stroke()
    text(c, PROV[sel][0], x0 + 80, y0 + 305, 44, INK, p, "Bold", "l")
    c.move_to(x0 + w - 110, y0 + 280); c.line_to(x0 + w - 85, y0 + 305); c.line_to(x0 + w - 60, y0 + 280)
    c.set_source_rgba(*INK, p); c.set_line_width(5); c.stroke()
    # tiles
    for i, (name, sub, tg, col) in enumerate(PROV):
        q = clamp((t - 0.35 - i * 0.08) / 0.35)
        if q <= 0: continue
        s = back(q)
        cx = x0 + 45 + 140 + (i % 2) * 450 - 20 + (i % 2) * 0
        cx = x0 + 240 + (i % 2) * 420
        cy = y0 + 470 + (i // 2) * 200
        c.save(); c.translate(cx, cy); c.scale(s, s)
        on = i == sel
        rrect(c, -195, -80, 390, 160, 26)
        c.set_source_rgba(*(col if on else (1, 1, 1)), 0.95 if on else 0.06); c.fill()
        rrect(c, -170, -45, 90, 90, 18); c.set_source_rgba(*((1, 1, 1) if on else col), 1); c.fill()
        text(c, tg, -125, 12, 30 if len(tg) < 4 else 22, col if on else (1, 1, 1), 1, "Black")
        text(c, name, -60, -2, 38, INK, 1, "ExtraBold", "l")
        text(c, sub, -60, 38, 22, INK if on else MUTED, 0.9, "Med", "l")
        c.restore()
    c.restore()

def scene2(c, t):
    pop_text(c, "ONE app.", 330, 130, 0.05, t)
    pop_text(c, "6 satellite data sources.", 470, 70, 0.3, t, YEL, "ExtraBold")
    sel = int(clamp((t - 0.9) / 0.33, 0, 5.999))
    app_window(c, t, sel)
    p = eo(prog(t, 1.0, 1.3))
    if p > 0:
        text(c, "Switch with one click — the whole app re-brands", W / 2, 1790, 34, MUTED, p, "Med")

def draw_image_box(c, t, x0, y0, sz, zoom, dim):
    n = NSRC; base = sz / n
    cxp, cyp = x0 + LCX * sz, y0 + LCY * sz          # AOI centre on screen (unzoomed)
    rpx = AOI_R * sz
    c.save(); rrect(c, x0, y0, sz, sz, 30); c.clip()
    # zoom about AOI centre, moving it to box centre
    tx = cxp + (x0 + sz / 2 - cxp) * zoom[1]; ty = cyp + (y0 + sz / 2 - cyp) * zoom[1]
    c.translate(tx, ty); c.scale(zoom[0], zoom[0]); c.translate(-cxp, -cyp)
    c.translate(x0, y0); c.scale(base, base)
    c.set_source_surface(SURF["tcc"], 0, 0); c.get_source().set_filter(cairo.FILTER_GOOD); c.paint()
    c.identity_matrix()
    c.restore()
    return cxp, cyp, rpx

def scene3(c, t):
    pop_text(c, "Download ONLY", 300, 110, 0.05, t)
    pop_text(c, "your area.", 430, 110, 0.25, t, YEL)
    x0, y0, sz = 90, 560, 900
    pin = eo(prog(t, 0.0, 0.4))
    c.save(); c.translate(0, (1 - pin) * 300)
    zp = eio(prog(t, 1.75, 2.75))
    zmax = sz / (2 * AOI_R * sz * 1.12)
    z = 1 + (zmax - 1) * zp
    n = NSRC; base = sz / n
    cxp, cyp = x0 + LCX * sz, y0 + LCY * sz
    rpx = AOI_R * sz
    c.save(); rrect(c, x0, y0, sz, sz, 30); c.clip()
    tx = cxp + (x0 + sz / 2 - cxp) * zp; ty = cyp + (y0 + sz / 2 - cyp) * zp
    c.translate(tx, ty); c.scale(z, z); c.translate(-cxp, -cyp)
    c.save(); c.translate(x0, y0); c.scale(base, base)
    c.set_source_surface(SURF["tcc"], 0, 0); c.get_source().set_filter(cairo.FILTER_GOOD); c.paint()
    c.restore()
    dim = eo(prog(t, 1.2, 1.6))
    if dim > 0:   # darken outside circle
        c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        c.rectangle(x0 - 2000, y0 - 2000, sz + 4000, sz + 4000)
        c.arc(cxp, cyp, rpx, 0, 2 * math.pi)
        c.set_source_rgba(0.02, 0.03, 0.06, 0.72 * dim); c.fill()
        c.set_fill_rule(cairo.FILL_RULE_WINDING)
    ap = eio(prog(t, 0.55, 1.15))
    if ap > 0:
        c.arc(cxp, cyp, rpx, -math.pi / 2, -math.pi / 2 + 2 * math.pi * ap)
        c.set_source_rgb(*YEL); c.set_line_width(6 / z); c.stroke()
        c.arc(cxp, cyp, 7 / z, 0, 2 * math.pi); c.fill()
    c.restore()
    rrect(c, x0, y0, sz, sz, 30); c.set_source_rgba(1, 1, 1, 0.18); c.set_line_width(3); c.stroke()
    if ap > 0.3 and zp < 0.2:
        text(c, "20 km", cxp, cyp - rpx - 22, 34, YEL, clamp((ap - .3) * 3) * (1 - zp * 5), "Bold")
    c.restore()
    # size counter
    v = math.exp(math.log(1200) + (math.log(4) - math.log(1200)) * eio(prog(t, 1.8, 2.75)))
    lab = f"{v/1000:.1f} GB" if v >= 1000 else f"{v:.0f} MB"
    done = t > 2.75
    col = GREEN if done else (0.85, 0.30, 0.30)
    pc = eo(prog(t, 0.2, 0.5))
    if pc > 0:
        chip(c, ("Clipped:  " if t > 1.8 else "Full scene:  ") + lab, W / 2, 1580, 52, (1, 1, 1), col, pc, 40, "ExtraBold")
    if done:
        q = eo(prog(t, 2.75, 3.05))
        text(c, "300x smaller · read straight from the cloud", W / 2, 1720, 34, INK, q, "Semi")

PRODS = [("tcc", "True colour"), ("fcc", "False colour"), ("ndsi", "NDSI · snow & ice"),
         ("ndvi", "NDVI · vegetation"), ("ndwi", "NDWI · glacial lakes")]

def scene4(c, t):
    pop_text(c, "Maps, ready-made.", 300, 96, 0.0, t)
    pop_text(c, "No GIS steps.", 420, 80, 0.2, t, YEL, "ExtraBold")
    x0, y0, sz = 90, 520, 900
    step = 0.46
    k = int(clamp(t / step, 0, len(PRODS) - 0.001))
    frac = (t - k * step) / step
    c.save(); rrect(c, x0, y0, sz, sz, 30); c.clip()
    prev = PRODS[k - 1][0] if k > 0 else "tcc"
    c.set_source_surface(CROP[prev], x0, y0); c.paint()
    wipe = eio(clamp(frac / 0.35)) if k > 0 else 1
    c.rectangle(x0, y0, sz, sz * wipe); c.clip()
    c.set_source_surface(CROP[PRODS[k][0]], x0, y0); c.paint()
    c.restore()
    if k > 0 and wipe < 1:
        c.rectangle(x0, y0 + sz * wipe - 3, sz, 6); c.set_source_rgba(*YEL, 0.9); c.fill()
    rrect(c, x0, y0, sz, sz, 30); c.set_source_rgba(1, 1, 1, 0.18); c.set_line_width(3); c.stroke()
    chip(c, PRODS[k][1], W / 2, 1530, 50, BG, YEL, 1, 40, "ExtraBold")
    for i in range(len(PRODS)):
        c.arc(W / 2 + (i - 2) * 44, 1640, 11 if i == k else 8, 0, 2 * math.pi)
        c.set_source_rgba(*(YEL if i <= k else (1, 1, 1)), 1 if i <= k else 0.25); c.fill()
    text(c, "+ hillshade, slope, SAR dB, FCC/TCC", W / 2, 1750, 34, MUTED, eo(prog(t, 0.6, 0.9)), "Med")

def satellite(c, cx, cy, s, ang):
    c.save(); c.translate(cx, cy); c.rotate(ang); c.scale(s, s)
    for sx in (-1, 1):
        c.rectangle(sx * 70 - (60 if sx < 0 else 0), -28, 60, 56) if False else None
        rrect(c, (-150 if sx < 0 else 58), -30, 92, 60, 8); c.set_source_rgb(0.25, 0.55, 0.95); c.fill()
        c.set_source_rgba(1, 1, 1, 0.35); c.set_line_width(2)
        for k in range(1, 4):
            xx = (-150 if sx < 0 else 58) + k * 23; c.move_to(xx, -30); c.line_to(xx, 30)
        c.stroke()
        c.move_to(sx * 40, 0); c.line_to(sx * 58, 0); c.set_source_rgb(*INK); c.set_line_width(6); c.stroke()
    rrect(c, -40, -42, 80, 84, 14); c.set_source_rgb(*YEL); c.fill()
    c.arc(0, 0, 16, 0, 2 * math.pi); c.set_source_rgb(*BG); c.fill()
    c.restore()

def scene5(c, t):
    p = back(clamp(t / 0.5))
    satellite(c, W / 2, 470, 1.6 * p, math.sin(t * 2.2) * 0.12)
    # orbit ring
    c.save(); c.translate(W / 2, 470); c.scale(1, 0.32)
    c.arc(0, 0, 400, 0, 2 * math.pi); c.restore()
    c.set_source_rgba(1, 1, 1, 0.15 * clamp(t * 3)); c.set_line_width(3); c.stroke()
    pop_text(c, "Satellite Data", 830, 108, 0.2, t)
    pop_text(c, "Downloader", 960, 108, 0.3, t, YEL)
    pills = [("6 providers", 0.55), ("Resume downloads", 0.65), ("Compare 4 images", 0.75)]
    ys = [1110, 1210, 1310]
    for (s, t0), y in zip(pills, ys):
        q = eo(prog(t, t0, t0 + 0.3))
        if q > 0:
            chip(c, s, W / 2 + (1 - q) * 300, y, 40, INK, (0.18, 0.24, 0.38), q, 34, "Semi")
    q = eo(prog(t, 0.95, 1.25))
    if q > 0:
        pulse = 1 + 0.03 * math.sin(t * 9) * prog(t, 1.3, 1.6)
        c.save(); c.translate(W / 2, 1520); c.scale(pulse, pulse)
        rrect(c, -460, -70, 920, 140, 70); c.set_source_rgba(*GREEN, q); c.fill()
        text(c, "Free  ·  Open source  ·  No coding", 0, 16, 46, BG, q, "ExtraBold")
        c.restore()
        text(c, "github.com/anurag-tm/Bhoonidhi-Downloader", W / 2, 1700, 38, INK, q, "Semi")
        text(c, "Star it  ·  Share it with your lab", W / 2, 1770, 32, MUTED, q, "Med")

SCENES = [scene1, scene2, scene3, scene4, scene5]

def draw(fi):
    t = fi / FPS
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); c = cairo.Context(s)
    c.set_antialias(cairo.ANTIALIAS_BEST)
    bg(c, t)
    i = max(j for j in range(5) if S[j] <= t)
    lt = t - S[i]
    SCENES[i](c, lt)
    # flash on scene cuts
    if i > 0 and lt < 0.12:
        c.set_source_rgba(1, 1, 1, 0.35 * (1 - lt / 0.12)); c.paint()
    # progress bar keeps viewers watching
    c.rectangle(0, 0, W * t / DUR, 10); c.set_source_rgb(*YEL); c.fill()
    return s

def audio(path):
    sr = 44100; n = int(DUR * sr); a = np.zeros(n, np.float32); tt = np.arange(n) / sr
    def add(sig, t0):
        i = int(t0 * sr); j = min(n, i + len(sig)); a[i:j] += sig[:j - i]
    kt = np.arange(int(0.35 * sr)) / sr
    kick = np.sin(2 * np.pi * (45 + 90 * np.exp(-kt * 30)) * kt) * np.exp(-kt * 9) * 0.55
    hat_t = np.arange(int(0.05 * sr)) / sr
    rng = np.random.default_rng(1)
    hat = rng.standard_normal(len(hat_t)).astype(np.float32) * np.exp(-hat_t * 90) * 0.08
    hat = np.diff(hat, prepend=0) * 2
    beat = 60 / 118
    b = 0.0
    while b < DUR - 0.3:
        add(kick, b); add(hat, b + beat / 2); b += beat
    wt = np.arange(int(0.45 * sr)) / sr
    for st in S[1:-1]:
        nse = rng.standard_normal(len(wt)).astype(np.float32)
        env = np.sin(np.pi * wt / wt[-1]) ** 2
        k = int(sr * 0.002)
        sw = np.convolve(nse, np.ones(k) / k, mode="same") * env * 0.35
        add(sw, st - 0.3)
    pt = np.arange(int(0.12 * sr)) / sr
    for f0, t0 in [(880, S[1] + 0.35 + i * 0.08) for i in range(6)] + [(660, S[2] + 1.2), (990, S[2] + 2.75)]:
        add(np.sin(2 * np.pi * f0 * pt) * np.exp(-pt * 35) * 0.18, t0)
    # warm pad
    pad = sum(np.sin(2 * np.pi * f * tt) for f in (110, 164.8, 220, 277.2)) * 0.03
    a += pad * np.clip(tt / 1.0, 0, 1) * np.clip((DUR - tt) / 1.0, 0, 1)
    a /= max(1e-6, np.abs(a).max()) / 0.85
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((a * 32767).astype(np.int16).tobytes())

if __name__ == "__main__":
    if sys.argv[1] == "frames":
        for t in map(float, sys.argv[2:]):
            draw(int(t * FPS)).write_to_png(f"/home/claude/video/f_{t:05.2f}.png")
    else:
        tmp = "/home/claude/video/v_tmp.mp4"
        p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
                              "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "18",
                              "-preset", "veryfast", "-pix_fmt", "yuv420p", tmp], stdin=subprocess.PIPE)
        for fi in range(NF):
            s = draw(fi); p.stdin.write(bytes(s.get_data()))
        p.stdin.close(); assert p.wait() == 0
        audio("/home/claude/video/a.wav")
        out = "/home/claude/video/out_tmp.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-i", "/home/claude/video/a.wav",
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        "-shortest", "-movflags", "+faststart", out], check=True)
        os.replace(out, "/mnt/user-data/outputs/Satellite-Data-Downloader-promo.mp4")
        print("ok")

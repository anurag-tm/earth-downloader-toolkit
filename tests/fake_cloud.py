import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""Local fake cloud: a range-capable HTTP file server (real HTTP for GDAL /vsicurl/)
plus simulated STAC APIs (patched into requests) for AWS, Planetary Computer and NASA."""
import http.server, io, json, os, re, socketserver, threading, time
import numpy as np
from osgeo import gdal, osr
gdal.UseExceptions()
LOG = []; LOCK = threading.Lock()
ROOT = TESTS + "/cogs"; os.makedirs(ROOT, exist_ok=True)

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _check(self):
        path, _, q = self.path.partition("?")
        if path.startswith("/mpc/") and "sig=" not in q: return 403, "no SAS token"
        if path.startswith("/nasa/") and self.headers.get("Authorization") != "Bearer EDL-TOKEN": return 401, "no bearer"
        return None, path
    def do_HEAD(self): self._serve(head=True)
    def do_GET(self): self._serve()
    def _serve(self, head=False):
        err, path = self._check()
        if err:
            self.send_response(err); self.end_headers(); return
        f = os.path.join(ROOT, path.lstrip("/"))
        if not os.path.isfile(f):
            self.send_response(404); self.end_headers(); return
        data = open(f, "rb").read(); n = len(data)
        rng = self.headers.get("Range")
        with LOCK: LOG.append((path, rng, self.headers.get("Authorization")))
        if rng:
            ranges = []
            for part in rng.split("=")[1].split(","):
                a, b = part.split("-"); a = int(a); b = int(b) if b else n - 1
                ranges.append((a, min(b, n - 1)))
            a, b = ranges[0]                     # GDAL handles single-range replies
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
            self.send_header("Content-Length", str(b - a + 1)); self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if not head: self.wfile.write(data[a:b + 1])
        else:
            self.send_response(200); self.send_header("Content-Length", str(n)); self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if not head: self.wfile.write(data)

class TS(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
def start():
    s = TS(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}"

def cog(path, arr, gt, epsg, nodata=None, dtype=gdal.GDT_UInt16):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mem = gdal.GetDriverByName("MEM").Create("", arr.shape[1], arr.shape[0], 1, dtype)
    mem.SetGeoTransform(gt); s = osr.SpatialReference(); s.ImportFromEPSG(epsg); mem.SetProjection(s.ExportToWkt())
    mem.GetRasterBand(1).WriteArray(arr)
    if nodata is not None: mem.GetRasterBand(1).SetNoDataValue(nodata)
    gdal.Translate(path, mem, format="COG", creationOptions=["COMPRESS=DEFLATE", "BLOCKSIZE=256"])

class R:
    def __init__(s, code, js=None, content=b"", headers=None):
        s.status_code = code; s._js = js; s.content = content; s.headers = headers or {}
        s.text = json.dumps(js) if js is not None else ""
    def json(s):
        if s._js is None: raise ValueError
        return s._js
    def iter_content(s, n): yield s.content
    def close(s): pass
    def __enter__(s): return s
    def __exit__(s, *a): pass

CATALOG = {}   # (api_root, collection) -> list of STAC features
REAL_GET = None; REAL_POST = None

def post(url, json=None, headers=None, timeout=None, **k):
    for root in {r for r, _ in CATALOG}:
        if url == root + "/search" or url.startswith(root + "/search"):
            cid = json["collections"][0]
            with LOCK: LOG.append(("search", root, cid, json.get("query"), json.get("token")))
            if (root, cid) not in CATALOG: return R(404, {"code": "NotFound", "description": f"Collection {cid} not found"})
            feats = CATALOG[(root, cid)]
            dt = json.get("datetime")
            if dt and "/" in dt:
                a, b = dt.split("/")
                feats = [f for f in feats if a <= f["properties"].get("datetime", a) <= b]
            q = json.get("query")
            if q:
                (prop, cond), = q.items(); feats = [f for f in feats if f["properties"].get(prop, 0) <= cond["lte"]]
            page = 2; start = int(json.get("token") or 0)
            body = {"type": "FeatureCollection", "features": feats[start:start + page], "links": []}
            if start + page < len(feats):
                body["links"].append({"rel": "next", "href": root + "/search", "method": "POST",
                                      "body": {**json, "token": str(start + page)}})
            return R(200, body)
    return REAL_POST(url, json=json, headers=headers, timeout=timeout, **k)

def get(url, headers=None, timeout=None, **k):
    if "/api/sas/v1/token/" in url:
        with LOCK: LOG.append(("sas", url.rsplit("/", 1)[1], (headers or {}).get("Ocp-Apim-Subscription-Key")))
        return R(200, {"msft:expiry": "2099-01-01T00:00:00Z", "token": "st=2026&se=2099&sp=rl&sig=FAKE"})
    return REAL_GET(url, headers=headers, timeout=timeout, **k)

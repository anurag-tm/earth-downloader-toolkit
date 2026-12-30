import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
import os, json, time, shutil, datetime, requests
from unittest import mock
from osgeo import gdal
import fake_cloud as F, fixtures as X
BASE = F.start()
F.REAL_GET, F.REAL_POST = requests.get, requests.post
ES = "https://earth-search.aws.element84.com/v1"
K = {"blue": "blue", "green": "green", "red": "red", "nir": "nir", "nir08": "nir08", "swir1": "swir16", "swir2": "swir22"}
H = 12000
west = X.s2_tile(BASE, "/aws/A", X.CX - H, X.CX, "veg", K, half=H)
east = X.s2_tile(BASE, "/aws/B", X.CX, X.CX + H, "water", K, half=H)
from PIL import Image; Image.new("RGB", (40, 40), (20, 120, 40)).save(os.path.join(F.ROOT, "aws/thumb.jpg"))
west = dict(west, thumbnail={"href": BASE + "/aws/thumb.jpg"})
def feat(i, date, x0, x1, assets, cloud, tile):
    return {"type": "Feature", "id": f"S2B_T{tile}_{date.replace('-','')}_L2A_{i}", "collection": "sentinel-2-c1-l2a",
            "geometry": X.ll_poly(x0, X.CY - H, x1, X.CY + H), "assets": assets,
            "properties": {"datetime": f"{date}T05:36:41Z", "eo:cloud_cover": cloud, "grid:code": f"MGRS-{tile}", "platform": "sentinel-2b"}}
F.CATALOG[(ES, "sentinel-2-c1-l2a")] = [feat(1, "2024-07-10", X.CX - H, X.CX, west, 5.0, "43SFT"),
                                        feat(2, "2024-07-10", X.CX, X.CX + H, east, 8.0, "43SGT"),
                                        feat(3, "2024-07-05", X.CX - H, X.CX, west, 60.0, "43SFT")]
os.chdir(REPO)
for f in ("app_settings.json", "aws_settings.json", "aws_last_search.json", "aws_last_aoi.json"):
    if os.path.exists(f): os.remove(f)
from streamlit.testing.v1 import AppTest
out = TESTS + "/out_aws"; shutil.rmtree(out, ignore_errors=True)
with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=900).run()
    at.sidebar.selectbox[0].set_value("aws").run()
    print("AWS page exc:", list(at.exception), "| login panel:", [s.value for s in at.sidebar.success])
    at.number_input(key="aws_size").set_value(8.0).run()
    at.date_input(key="aws_d0").set_value(datetime.date(2024, 7, 1)).run()
    at.date_input(key="aws_d1").set_value(datetime.date(2024, 7, 31)).run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    s = [x for x in F.LOG if x[0] == "search"]
    print("search requests:", len(s), "| cloud filter sent:", s[0][3], "| page tokens:", [x[4] for x in s])
    print("table:", at.data_editor[0].value[["Date", "Location", "AOI covered %", "Cloud %"]].to_dict("records"))
    at.checkbox(key="aws_all").check().run()
    at.multiselect(key="aws_prods").set_value(["TCC – true colour", "NDSI – snow & glaciers", "NDVI – vegetation"]).run()
    at.text_input(key="aws_out").input(out).run()
    btn = [b for b in at.button if b.label.startswith("⬇️")][0]; print("button:", btn.label)
    t = time.time(); btn.click().run(); el = time.time() - t
    print("exc:", list(at.exception), "| errors:", [e.value for e in at.error], f"| {el:.1f}s")
    print("result:", [m.value for m in at.success if "finished" in m.value])
    d = os.path.join(out, "2024-07-10_Sentinel_2_L2A"); print("folder:", sorted(os.listdir(d)))
    nd = gdal.Open(os.path.join(d, "2024-07-10_Sentinel_2_L2A_NDSI.tif")); w, hh = nd.RasterXSize, nd.RasterYSize
    a = nd.ReadAsArray()
    print(f"NDSI {w}x{hh} px ({w*10/1000:.0f} km) EPSG {nd.GetSpatialRef().GetAuthorityCode(None)} | west {a[hh//2, w//4]:.3f} (expect -0.429) | east {a[hh//2, 3*w//4]:.3f} (expect 0.818) | corner {a[0,0]}")
    ndvi = gdal.Open(os.path.join(d, "2024-07-10_Sentinel_2_L2A_NDVI.tif")).ReadAsArray(); print(f"NDVI west {ndvi[hh//2, w//4]:.3f} (expect 0.750)")
    reads = [(p, r) for p, r, _ in [x for x in F.LOG if len(x) == 3 and isinstance(x[0], str) and x[0].startswith("/aws/")] if r]
    got = sum(int(r.split('=')[1].split('-')[1]) - int(r.split('=')[1].split('-')[0]) + 1 for p, r in reads)
    full = sum(os.path.getsize(os.path.join(F.ROOT, p.lstrip('/'))) for p in {p for p, _ in reads})
    print(f"bytes read from cloud: {got/1e6:.2f} MB of {full/1e6:.2f} MB stored in the files touched")
    at.toggle(key="aws_prev").set_value(True).run()
    print("preview exc:", list(at.exception))

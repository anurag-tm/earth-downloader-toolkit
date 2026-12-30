import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""Follow docs/ADDING_A_PROVIDER.md literally in a temp copy of the app."""
import os, re, shutil, sys, datetime, requests
from unittest import mock
APP = TESTS + "/app_copy"; shutil.rmtree(APP, ignore_errors=True)
shutil.copytree(REPO, APP, ignore=shutil.ignore_patterns(".git", "tests", "*_settings.json", "*_last_*.json"))
doc = open(f"{APP}/docs/ADDING_A_PROVIDER.md").read()
blocks = re.findall(r"```python\n(.*?)```", doc, re.S)
os.makedirs(f"{APP}/providers/example"); open(f"{APP}/providers/example/__init__.py", "w").close()
open(f"{APP}/providers/example/config.py", "w").write(blocks[0])          # step 1: config exactly as in the doc
reg = open(f"{APP}/core/registry.py").read()                               # step 3: registry entry exactly as in the doc
reg = reg.replace("\n]\n\n_BY_ID", "\n    " + blocks[1].strip().replace("\n", "\n    ") + "\n]\n\n_BY_ID", 1)
open(f"{APP}/core/registry.py", "w").write(reg)
import fake_cloud as F, fixtures as X
BASE = F.start(); F.REAL_GET, F.REAL_POST = requests.get, requests.post
K = {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir1": "B11", "swir2": "B12"}
assets = X.s2_tile(BASE, "/ex/A", X.CX - 12000, X.CX + 12000, "veg", K, scale=1e-4, offset=0.0, half=12000, meta=False)
F.CATALOG[("https://example.org/stac/v1", "sentinel-2-l2a")] = [{"type": "Feature", "id": "EX1", "collection": "sentinel-2-l2a",
    "geometry": X.ll_poly(X.CX - 12000, X.CY - 12000, X.CX + 12000, X.CY + 12000), "assets": assets,
    "properties": {"datetime": "2024-07-10T05:00:00Z", "eo:cloud_cover": 2, "s2:mgrs_tile": "43SFT"}}]
os.chdir(APP)
from streamlit.testing.v1 import AppTest
with mock.patch("requests.post", F.post), mock.patch("requests.get", F.get):
    at = AppTest.from_file(f"{APP}/app.py", default_timeout=300).run()
    print("dropdown:", at.sidebar.selectbox[0].options[-1])
    at.sidebar.selectbox[0].set_value("example").run()
    print("header:", [m.value.split("<h1>")[1].split("</h1>")[0] for m in at.markdown if 'class="sd-head"' in m.value], "| exc:", list(at.exception))
    at.number_input(key="example_size").set_value(5.0).run()
    at.date_input(key="example_d0").set_value(datetime.date(2024, 7, 1)).run()
    [b for b in at.button if "Search" in b.label][0].click().run()
    at.checkbox(key="example_all").check().run()
    at.multiselect(key="example_prods").set_value(["NDVI – vegetation"]).run()
    at.text_input(key="example_out").input(f"{APP}/out").run()
    [b for b in at.button if b.label.startswith("⬇️")][0].click().run()
    from osgeo import gdal
    d = os.path.join(f"{APP}/out", os.listdir(f"{APP}/out")[0]); f = [x for x in os.listdir(d) if "NDVI" in x][0]
    a = gdal.Open(os.path.join(d, f)).ReadAsArray()
    print("example provider:", [m.value for m in at.success if "finished" in m.value], "| NDVI", round(float(a[a.shape[0]//2, a.shape[1]//2]), 3), "(veg with scale 1e-4, offset 0: (0.35-0.05)/(0.40) = 0.75)")

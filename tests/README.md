# Tests

These tests run the **whole app** (Streamlit `AppTest`) against simulated provider
catalogues and a local HTTP file server, so they need **no internet and no logins**.
They check real numbers: index values, areas, dates picked, files written.

| File | What it checks |
|---|---|
| `test_timeseries.py` | Time-series tab: a lake that grows every year; season filter, cloud fallback (SCL), missing year, areas within 3 % of truth, CSV / chart / GIF / GeoPackage. Prints `ALL PASS` and exits 1 on failure. |
| `test_lake3d.py` | Lake 3D page: only a shapefile given; DEM tiles fetched and joined, area = CWC calculator, clearest image picked, 3D HTML written. |
| `test_aws.py` | AWS: two tiles of one day joined, cloud filter, NDSI / NDVI values, only small range reads. |
| `test_mpc.py` | Planetary Computer: SAS token, Landsat clip + full mode, Sentinel-1 dB, DEM hillshade / slope. |
| `test_nasa.py` | NASA HLS: collection-id fallback, login required, bearer token on every read. |
| `test_regress.py` | Bhoonidhi, Copernicus and USGS still work inside the app (login, search, download, clip, products). |
| `test_isolation.py` | A broken provider shows a message on its own page only. |
| `test_doc_example.py` | Following `docs/ADDING_A_PROVIDER.md` word for word adds a working provider. |
| `fake_cloud.py`, `fixtures.py` | The simulated servers and test images. |

## Run

From the repo folder, in the app's conda environment:

```
conda activate bhoonidhi
set NO_PROXY=127.0.0.1,localhost        (Linux/macOS: export NO_PROXY=127.0.0.1,localhost)
python tests/test_timeseries.py
python tests/test_aws.py
```

Outputs go to `tests/out_*` (ignored by git). Except `test_timeseries.py`, the tests print
their results with the expected value next to each one; read them, they do not yet stop with an error
(see `IMPROVEMENT_PLAN.md`, item 2).

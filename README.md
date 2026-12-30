# 🌍 Earth Imagery Toolkit

**One app to search, preview, download and clip satellite data from six providers**, no coding needed. Pick the provider in a dropdown; the steps are the same everywhere.

*Includes Bhoonidhi, Copernicus, USGS, AWS Open Data, Microsoft Planetary Computer, and NASA Earthdata workflows.*

![Start page of the Earth Imagery Toolkit](docs/screenshot-start.jpg)

▶ **[See the Lake 3D & GLOF viewer in action](#lake-3d)**

| Provider | Main data | Login | Special |
|---|---|---|---|
| 🛰️ **ISRO Bhoonidhi** | Resourcesat-2/2A LISS-IV (5.8 m), LISS-III, AWiFS | Free Bhoonidhi account | Compare window, processing of old ZIPs |
| 🌍 **Copernicus (CDSE)** | Sentinel-1/2/3/5P, Copernicus DEM | Free account (+ free API client) | Ready-made products made on Copernicus servers |
| 🗺️ **USGS EarthExplorer** | Landsat 1–9 since 1972, ASTER, SRTM, declassified … | Free ERS account + M2M token | Single-band downloads |
| ☁️ **AWS Open Data** | Sentinel-2 L2A (Collection 1), Copernicus DEM 30/90 m | **None** | Clip straight from the cloud |
| 🪐 **MS Planetary Computer** | Sentinel-2 L2A, Landsat 4–9 C2 L2, Sentinel-1 RTC, Copernicus DEM | **None** | Clip straight from the cloud, radar dB, DEM hillshade/slope |
| 🚀 **NASA Earthdata (HLS)** | Harmonized Landsat-Sentinel 30 m | Free Earthdata login | Landsat + Sentinel-2 on one grid |

> Not affiliated with NRSC/ISRO, ESA/EU, USGS, Amazon, Microsoft or NASA. Each provider's own terms of use apply. Badges in the app are simple monograms, not the providers' logos.

---

## What it can do

**Everywhere**

- **Provider dropdown** at the top of the sidebar. The window title, icon, colours, header and login panel change with it. The app opens with the provider you used last, and each provider has its own address (e.g. `/aws`) that you can bookmark.
- **Area of interest:** a point with a radius (circle) or size (square) in km, a bounding box, or your own shapefile / GeoJSON / GeoPackage in any projection. Your last file is remembered.
- **Results table** with date, location (tile, path/row or orbit), % of your area covered and cloud %, plus previews before downloading.
- **Products:** TCC (true colour), FCC (false colour), SWIR (snow/ice), NDVI, NDSI (snow & glaciers) and NDWI (water & glacial lakes). Values are converted to reflectance first, using each provider's scale and offset.
- **Parallel, resumable downloads** with live progress. Click again after an interruption: finished files are skipped.
- **Remembers everything:** settings, last area and last results per provider, and optional "Remember me" logins stored in Windows Credential Manager.

**Per provider**

- **Bhoonidhi:** cloud cover from the metadata file or estimated from the quick-look, any date range (split into yearly searches), a compare window, and processing of old ZIPs. See [ISRO Bhoonidhi](#isro-bhoonidhi).
- **AWS / Planetary Computer / NASA:** *clip straight from the cloud*. The app reads only your area out of Cloud-Optimised GeoTIFFs, so 20 km around a glacier is a few MB, not a 1 GB scene. Tiles from the same day are joined into one image. Radar gets dB and colour composites; DEMs get hillshade and slope.
- **Copernicus:** ready-made images processed on Copernicus servers, or full SAFE products.
- **USGS:** full product bundles or only the bands you need.

---

## 1. Before you start

1. **An account for the providers you want** (all free; AWS and Planetary Computer need none). See each provider's guide below: [Bhoonidhi](#isro-bhoonidhi) · [Copernicus](#copernicus) · [USGS](#usgs-earthexplorer) · [AWS](#aws-open-data) · [Planetary Computer](#microsoft-planetary-computer) · [NASA](#nasa-earthdata-hls).
2. **Miniconda or Miniforge (free).** If you have neither, install Miniforge (about 400 MB, smaller than Anaconda's 3+ GB): <https://conda-forge.org/download/>, or Miniconda: <https://docs.conda.io/en/latest/miniconda.html>. The default options are fine.
3. **A normal PC is enough:** Windows 10/11 64-bit, 4 GB RAM (8 GB is comfortable), about 2 GB of disk for the app's environment, and internet.
   The 3D view needs WebGL, which any graphics from the last 8–10 years has (Intel built-in graphics are fine); on a slow PC lower *Mesh detail*.

---

## 2. Install (Windows, the easy way)

1. On this page click the green **`Code`** button → **`Download ZIP`**, then unzip it (for example to `C:\Users\<you>\earth-downloader-toolkit`).
2. Open the folder and **double-click `install_windows.bat`**.
   The first install takes 5–15 minutes. Wait until it says *"Install finished"*. At the end it deletes conda's copies of the
   downloaded packages (`conda clean --tarballs`), which frees about 1 GB.
3. **Double-click `run_windows.bat`.** The app opens in your web browser.
   Keep the black window open while you use the app; close it to stop the app.

That's it. From now on you only need **`run_windows.bat`**.

> 💡 Right-click `run_windows.bat` → *Send to* → *Desktop (create shortcut)* to get a desktop icon.

<details>
<summary><b>Install using Anaconda Prompt instead (if the .bat files don't work)</b></summary>

Open **Anaconda Prompt** and run:

```bat
cd C:\Users\<you>\earth-downloader-toolkit
conda env create -f environment.yml
conda activate bhoonidhi
streamlit run app.py
```

Next time:

```bat
conda activate bhoonidhi
cd C:\Users\<you>\earth-downloader-toolkit
streamlit run app.py
```

If Streamlit asks for an email, just press **Enter**.
</details>

<details>
<summary><b>Linux / macOS</b></summary>

```bash
git clone https://github.com/anurag-tm/earth-downloader-toolkit.git
cd earth-downloader-toolkit
./install.sh     # one time
./run.sh         # every time
```
</details>

<details>
<summary><b>Using pip instead of conda</b></summary>

```bash
pip install -r requirements.txt
streamlit run app.py
```

GDAL is not installed this way, so **"Unzip and clip"** stays off. Everything else works. To enable clipping, install GDAL (easiest: `conda install -c conda-forge gdal`).
</details>

### Optional: check your Bhoonidhi account first

```bat
conda activate bhoonidhi
python test_connection.py
```

It logs in, lists a few scenes and logs out. If you see *"Everything works"*, the app will work too.

---

## 3. How to use

The app opens on a **start page** with an icon for every provider and tool (or *Continue with* the one you used last).

**🔐 My logins** (start page and sidebar): type each provider's login once and press *Save all*. The logins go into
this computer's own password store (Windows Credential Manager / macOS Keychain), encrypted with your Windows login,
so only you on this computer can read them; nothing is written into the app folder. From then on every page logs
itself in when you open it, and Bhoonidhi renews its 20-minute session by itself. *Forget* removes a login again.

1. **Choose the provider** on the start page or in the dropdown at the top of the sidebar.
2. **Log in** in the sidebar if that provider needs it.
3. Follow the numbered steps on the page: **1. Area of interest → 2. Which data → 3. Results → 4. Download & process.**

The details for each provider follow.

---

## Provider guides

### ISRO Bhoonidhi

Register at <https://bhoonidhi.nrsc.gov.in>; the app uses the same user ID and password.

| Step | What to do |
|---|---|
| **Login** (left sidebar) | Enter your Bhoonidhi user ID and password. Keep *"Log in again automatically"* ticked. Tick *"Remember me on this PC"* if you want automatic login next time. |
| **1. Area of interest** | *Point + size*: enter `latitude, longitude`, choose **Circle** (radius) or **Square** (side length) in km. Or enter a *Bounding box*, or upload a *Shapefile* (`.zip`, or `.shp` + `.shx` + `.dbf` + `.prj` together). |
| **2. Filters** | Pick **Start date** and **End date**, the collections (LISS-IV by default) and the **max cloud cover %**. Click **🔍 Search**. |
| **3. Results** | Each scene shows its **Location** (path / row / subscene), **AOI covered %** and **Cloud %**. Choose scenes with **100 % AOI covered**, and tick the ones you want. |
| **4. Compare** *(optional)* | Pick a **Location**, then 2–4 dates. Choose *Quick-look* to preview before downloading, and turn on **Open comparison viewer**. Pan or zoom one window and the others follow. |
| **5. Download & process** | Check the **download folder** and **Parallel downloads** (1–5). Under **After download** choose: *Unzip* (off = ZIP only), *Clip to my AOI* (off = full scene), *Stack bands*, *Make FCC*, *Make TCC*, *Keep / Delete* the ZIP, and *Keep the unzipped full scene*. Click **⬇️ Download**. Step 1 downloads everything; step 2 does the processing. |
| **6. Process ZIP files already on your PC** *(optional)* | Enter the folder with your ZIPs, choose the same options, and click **⚙️ Process ZIP files**. No login needed. |
| **Finish** | Click **Logout** in the sidebar, then close the black window. |

#### Where your files go

```
liss4_downloads/
├── <scene>.zip                  full scene as downloaded (removed if "Delete" is chosen)
├── <scene>/                     unzipped full scene
├── <scene>_FCC.tif              full-scene composites (when "Clip" is off)
├── <scene>_TCC.tif
└── <scene>_clip/                (when "Clip" is on)
    ├── BAND2_clip.tif           each band clipped to your area
    ├── BAND3_clip.tif
    ├── BAND4_clip.tif
    ├── <scene>_stack_clip.tif   all bands in one file (if "Stack" is ticked)
    ├── <scene>_FCC_clip.tif     clipped false colour
    └── <scene>_TCC_clip.tif     clipped true colour
```

Composites are 8-bit RGB GeoTIFFs (2–98 % stretch, 0 = no data, with overviews), ready for QGIS or ArcGIS.

#### FCC and TCC for LISS-IV: how they are made

LISS-IV has three bands: **B2 Green, B3 Red, B4 NIR**. There is **no blue band**.

| Composite | Red | Green | Blue |
|---|---|---|---|
| **FCC** (standard false colour) | NIR (B4) | Red (B3) | Green (B2) |
| **TCC** (simulated true colour) | Red (B3) | (3·Green + NIR) / 4 | (3·Green − NIR) / 4 |

Because the blue band is missing, the TCC is a *simulated* natural colour. It uses the band combination long used for SPOT, which has the same three bands ([CRISP, NUS: Interpretation of optical images](https://crisp.nus.edu.sg/~research/tutorial/opt_int.htm)). Vegetation looks green and water blue, but colours are approximate. More advanced methods predict the blue band with a regression model ([ISPRS Archives XLII-5, 2018](https://isprs-archives.copernicus.org/articles/XLII-5/643/2018/)).

#### Good to know (Bhoonidhi)

- **Only "online" scenes can be downloaded through the API.** Offline scenes must be ordered on the Bhoonidhi website.
- **The API gives only full scenes.** The app downloads the full scene, then clips it on your PC.
- **Cloud % estimated from quick-looks counts snow and glaciers as cloud.** In winter or over glaciers, set the cloud limit higher and check scenes in the Compare window.
- **Quick-looks are low-resolution** and placed approximately on the map. Downloaded and clipped images are placed exactly, shown as false colour (NIR-Red-Green).
- **Bhoonidhi's limits:** max 5 downloads at once and about 20 logins per hour. Log out when you're done.
- **If downloading stops** (internet cut, PC sleep), click **Download** again: finished scenes are skipped and half-done ones resume.

### Copernicus

Choose **🌍 Copernicus (CDSE)** in the provider dropdown.

#### One-time setup (free)

1. **Account.** Register at <https://dataspace.copernicus.eu>. Log in on the Copernicus page sidebar (*1 · Your account*). This is needed for **full product downloads**.
2. **API client**, for *ready-made* data. In the [Copernicus dashboard](https://shapps.dataspace.copernicus.eu/dashboard/) go to **User settings → OAuth clients → + Create**, then copy the **Client ID** and **Client secret** into the sidebar (*2 · API client*). The secret is shown only once.

Tick *Remember me* to save both in Windows Credential Manager.

#### Two ways to get data

| | **Ready-made for my area** | **Full original products** |
|---|---|---|
| What you get | Only your area, already processed, as GeoTIFF | The complete scene (SAFE/ZIP, often 1 GB+) |
| Processing | Done on Copernicus servers | On your PC (unzip, clip, composites for Sentinel-2) |
| Needs | API client | Account (or API client) |
| Best for | Quick maps, time series, large date ranges | Your own processing in SNAP, QGIS, Python |

**Ready-made products**

| Data | Products |
|---|---|
| Sentinel-2 L2A / L1C (10 m) | True colour, False colour (NIR-Red-Green), SWIR snow/ice (B12-B8A-B4), NDVI, NDSI (snow & glaciers), NDWI (water & glacial lakes), all bands as reflectance, Scene classification (L2A) |
| Sentinel-1 GRD (10 m) | Backscatter in dB (VV+VH or HH+HV), SAR colour composite. Terrain-flattened γ⁰ (best for mountains) or σ⁰, optional speckle filter, ascending/descending pass |
| Copernicus DEM (30 m) | Elevation in metres |

Choose **one image per date** (search, tick dates, preview) or **one mosaic of the whole period**. For Sentinel-2 the mosaic uses the least-cloudy image first, a quick way to get a cloud-free picture of a glacier.

Large areas are split into several requests automatically and joined into one file. Bigger pixels (20–100 m) use less of your free monthly processing allowance; check what's left on the dashboard.

**Full products:** Sentinel-2 L2A/L1C, Sentinel-1 GRD/SLC/RTC, Sentinel-3 OLCI/SLSTR, Sentinel-5P, Copernicus DEM, the Landsat copies on CDSE, global mosaics, or any other CDSE collection (*Other collection…*). Up to 4 downloads at once, with resume. For Sentinel-2 the app can unzip, clip to your area and make TCC, FCC, SWIR, NDVI, NDSI and NDWI. Reflectance offsets for processing baseline 04.00+ (2022 onward) are handled. Other products are unzipped only; for example, SAR GRD/SLC needs SNAP for calibration and terrain correction.

#### Output files

- Colour images: 8-bit RGB GeoTIFF, 0 = no data.
- Indices, bands, SAR dB, DEM: Float32 GeoTIFF, -9999 = no data.
- All files are in the local UTM zone and open directly in QGIS / ArcGIS.

### USGS EarthExplorer

Choose **🗺️ USGS EarthExplorer** in the provider dropdown.

#### One-time setup (free)

1. Create a USGS account at <https://ers.cr.usgs.gov/register>.
2. In your ERS profile, open **Access Request** and ask for **Machine-to-Machine (M2M)** access. Approval can take a few days.
3. Create an **Application Token** in your ERS profile ([USGS guide](https://www.usgs.gov/media/files/m2m-application-token-documentation)).
4. On the USGS page sidebar, enter your **username** and the **token** (not your password). Tick *Remember me* to save it in Windows Credential Manager.

#### How to use

| Step | What to do |
|---|---|
| **1. Area** | Point + radius/square, bounding box, or shapefile (your last file is remembered). |
| **2. Data** | Pick a Landsat dataset: 8–9 OLI/TIRS, 7 ETM+, 4–5 TM (Level-1 or Level-2), or 1–5 MSS. Or choose **Other USGS dataset…**, type a word (e.g. *aster*, *srtm*, *declass*) and pick from the list. Set dates (from 1972) and max cloud cover, then **Search**. |
| **3. Results** | Each scene shows date, **WRS path/row**, % of your area covered and cloud %. Filter by path/row, tick scenes, and optionally show previews. |
| **4. Download & process** | Choose **Full product** (one .tar with all bands) or **Only the bands I choose** (smaller and faster; the default is exactly the bands the products need). Then: unpack, clip to your area, make **TCC, FCC, SWIR, NDVI, NDSI, NDWI**, optional band stack, keep/delete the archive. Up to 6 downloads at once, with resume. |

Notes:

- Level-2 values are converted to **surface reflectance** (DN × 0.0000275 − 0.2) before NDVI / NDSI / NDWI.
- Band combinations are chosen automatically per sensor (OLI vs TM/ETM+ vs MSS).
- If USGS needs time to prepare a file, the app waits and continues by itself.
- Non-Landsat datasets are unpacked and clipped; products like TCC/NDVI are for Landsat.

### AWS Open Data, Planetary Computer and NASA: common steps

These three use the same page because their catalogues follow the same standard (STAC).

| Step | What to do |
|---|---|
| **1. Area** | As everywhere. |
| **2. Which data?** | Pick the dataset, dates and max cloud cover, then **🔍 Search**. DEMs have no dates; all tiles over your area are used. |
| **3. Results** | Tick scenes. Filter by location (same tile / path-row / orbit = same area). Previews are optional. |
| **4. Download & process** | **Only my area – clipped straight from the cloud** (recommended): reads just your area; tiles from the same day become one image in the local UTM zone. Or **Full files – whole scenes**: downloads complete band files, then optional clip and products on your PC. Choose **products** and any **extra bands** to save, then click the button. |

Output: `<folder>/<date>_<dataset>/` with one GeoTIFF per band plus the products. Colour images are 8-bit (0 = no data); indices, radar dB and DEM files are Float32 (−9999 = no data).

### 📈 Time-series & change (AWS, Planetary Computer, NASA)

A second tab on these pages. It answers "how did this lake / glacier / vegetation change over the years?" **without downloading scenes**: for each year only your area's pixels are read from the cloud.

| Setting | What it does |
|---|---|
| **Dataset** | Sentinel-2 (2015–), Landsat 4–9 (1982–, Planetary Computer) or HLS (NASA). |
| **Measure** | Water / glacial lakes (NDWI), snow & ice (NDSI) or vegetation (NDVI). |
| **Years** and **Season** | One image per year, from the same months every year. For glacial lakes and glaciers use **Aug–Oct** (least seasonal snow, lakes not frozen). |
| **Settings** | Index threshold, max scene cloud, **max cloud over my area** (checked pixel by pixel with the image's own mask: Sentinel-2 SCL, Landsat QA_PIXEL, HLS Fmask), smallest body to count, and **only the body at the centre of my area** (put your point on the lake). |

For each year the app tries the least cloudy dates until one is clear over your area; if none is, that year is skipped and the reason shown.

Output folder `<what>_<dataset>_<years>_<season>/`:

| File | Content |
|---|---|
| `area_timeseries.csv` | year, image date, area (km²), number of bodies, cloud % over your area, scene IDs |
| `area_chart.png` / `.pdf` | area per year with linear trend (km² per year, R²), 300 dpi |
| `timelapse_<what>.gif` | true-colour frames, same brightness stretch every year, outlines drawn, date and area on each frame |
| `outlines.gpkg` | one (multi)polygon per year with year, date and area: open in QGIS / ArcGIS |
| `masks/`, `frames/` | yearly mask GeoTIFFs and frame PNGs (for slides) |

> Check the outlines on the frames. Mountain shadows and dirty ice can look like water; frozen lakes look like snow. Adjust the threshold or season if needed. Areas are only as good as the threshold and the image resolution (10 m Sentinel-2, 30 m Landsat/HLS).

### 🧭 All portals at once

Give a point (with a radius), a box or a shapefile, a date range, and tick the portals. **One button** searches them all,
reads each image **only over your area** onto **one common grid**, and shows them as layers on top of each other, the
**clearest over your area first** (cloud % from each scene's own mask: Sentinel-2 SCL, Landsat QA_PIXEL, HLS Fmask; for
Bhoonidhi quick-looks, the white cloud/snow pixels). **Click the picture** to take the top image away and see the one below
(right-click or ◀ puts it back), or click a row to bring that image to the top; sort by clearest / newest / portal, hide
images above a cloud %, fade the top image, save a PNG or the whole comparison as one HTML file.

| Portal | What | Login |
|---|---|---|
| AWS Open Data | Sentinel-2 L2A, 10 m, true colour | none |
| Planetary Computer | Landsat 8/9, 30 m; Sentinel-1 radar (sees through cloud) | none |
| NASA Earthdata | HLS 30 m | Earthdata (🔐 My logins) |
| ISRO Bhoonidhi | LISS-IV / LISS-III quick-look, placed with the scene corners (approximate) | Bhoonidhi (🔐 My logins) |

Copernicus Data Space and USGS EarthExplorer hold the same Sentinel-2 and Landsat scenes, so they are not searched twice.
**Download chosen images:** tick the ones you want below the viewer: only your area is read at full resolution (Sentinel-2 10 m,
Landsat 30 m, Sentinel-1 10 m, HLS 30 m) and saved as GeoTIFFs in UTM: true colour, false colour, NDWI, NDSI (radar: colour
composite and dB), and every band if you tick it. Bhoonidhi gives whole scenes only, so the full LISS-IV scene is downloaded
**only for the scenes you choose**. Above the viewer a small table shows, for each portal, the dates found, shown, skipped
(e.g. the image does not cover the area) and failed, with the first problem; every image's outcome is written to
`compare_last_run.log` in the app folder.

<a id="lake-3d"></a>

### 🏔️ Lake 3D & GLOF

<p align="center">
  <img src="docs/media/lake3d-terrain.gif" width="49%" alt="Lake 3D: the terrain around the lake turning, with the sun path, streams and catchment">
  <img src="docs/media/lake3d-lake.gif" width="49%" alt="3D Lake: the modelled lake with depth lines, the long profile and the elevation–area–volume curve">
</p>
<p align="center"><sub>Left: terrain, streams, catchment and the sun path. Right: the 🌊 3D Lake view with the long profile and the
elevation–area–volume curve. Full-quality videos: <a href="docs/media/lake3d-terrain.mp4">terrain</a> ·
<a href="docs/media/lake3d-lake.mp4">lake</a></sub></p>

Give **only the lake outline** (shapefile, .zip, GeoJSON or GPKG, uploaded or as a path on your PC), or just the
**lake's coordinates**: the outline is then found on the clearest Sentinel-2 image of the season, and the water body at
the point is kept. Water = NDWI above the threshold and MNDWI > 0; snow and ice (MNDWI > 0.4 with bright NIR) are
removed; in terrain shadow, worked out from the DEM and the sun position of that image (self shadow and cast shadow),
only a strong water signal counts (NDWI ≥ 0.35 and MNDWI > 0.2), so dark shadowed slopes are not taken as lake.
*NDWI only* is still there as a simple option.
The page fetches the **DEM** for the lake area straight from the cloud (Copernicus GLO-30 from AWS or Planetary Computer,
ALOS AW3D30, NASADEM, FABDEM) or uses **your own DEM file** (e.g. HMA 8 m; only the lake area is read), and, if you tick it,
the **clearest Sentinel-2 true-colour image** of a season (cloud checked over the area with SCL).

It then opens an interactive 3D model:
- lake volume from the four CWC 2025 area–volume formulas (Huggel 2002, Canadian IWD, Khanal 2015, Cook & Quincey 2015) and their average,
  mean depth and HEC-RAS volume;
- a modelled lake bed whose volume equals that average (shape slider), and a water-level slider;
- breach width (Froehlich 1995/2008/2017, FERC, Von Thun & Gillette), breach time, Froehlich peak outflow, the outlet found automatically,
  a breach animation with an outflow hydrograph, and the downstream flow path;
- terrain block with scale box, live sun shadows for any date and time, slope / aspect colours, contours;
- **Layers** panel (block, box, contours, shadows, lake water + opacity, lake bed, streams, GLOF path, flood, villages and roads, sun, solar, wind) and **Explode**:
  terrain, lake bed, water body, water surface and drainage pulled apart into labelled plates (spacing slider), each with its own
  on/off switch next to its label (and contours, depth lines and flood switches);
- **🌊 3D Lake**: the lake alone, built on the lake outline itself (not the DEM cells): the shore is smoothed (pixel steps removed),
  the bed is a smooth membrane over the outline (Poisson ∇²u = −1, u = 0 on the shore; a paraboloid for a round lake), shaped by the
  bed-shape slider and scaled so its volume is the formula average (or your bathymetry). Shown as a solid block with depth colours,
  depth lines, hillshade and caustics, and water that is clear in the shallows and dark where deep (Beer–Lambert absorption,
  Fresnel sky reflection, ripples, sun glints, shore foam), with the depth exaggerated automatically, a long profile and the
  elevation–area–volume curve. The terrain under the lake, the volume curve and the breach use the same bed;
- **Lake depth survey (optional)**: give measured bathymetry as survey points (CSV with lon/lat/depth, a shapefile, GeoJSON) or a
  depth/bed-elevation GeoTIFF. It is gridded onto the DEM (inverse-distance weighting, depth 0 on the shore), and the bed, depth
  colours and lines, volume and breach then use it; the four formulas are still shown for comparison;
- **Flood below the breach**, two models: *quick screening* (seconds: Manning's equation at cross-sections every ~60 m on the DEM,
  speed capped at critical flow, Jarrett's n for steep streams, water level spread to the connected lower ground, arrival time from
  the kinematic wave speed) or a **2D flood model** using the local inertial equations of LISFLOOD-FP (Bates et al. 2010), fed with the
  weir-model breach hydrograph in a 3 km corridor along the flow path (minutes; play the flood as an animation). Both give flooded
  area, depth and arrival time. With **OpenStreetMap** villages, buildings, roads and bridges loaded, those in the flood turn red and
  are counted. These are for showing and screening; use HEC-RAS 2D with surveyed cross-sections for design;
- **Follow the flood down the valley (km)**: the DEM area is made larger on the side where the flow path leaves it, up to 50 km;
- **Sun hours** look: sun hours and clear-sky radiation per day with real terrain shadows, for the year, the melt season, summer or winter;
- **Live water**: streaks flowing down the stream network worked out from the DEM (filled, D8 flow accumulation), and the GLOF flood front during the breach;
  with a **climate timeline** of last year's daily ERA5 data (Open-Meteo): temperature corrected to the lake's height, rain and snowfall.
  Play the year or click a day: streams grow with rain and degree-day melt, snow covers the slopes above that day's 0 °C level,
  and the lake freezes after cold spells (simple indicators, not a hydrological model);
- **Live wind** and the **Wind** look: a year of ERA5 10 m wind from Open-Meteo (season by season), adjusted for terrain shelter and ridges
  (Winstral-type upwind shelter, not a CFD model); set by hand when no data is loaded;
- exports: elevation–volume CSV for HEC-RAS, report, PNG, **3D model GLB** (true heights in metres, place written inside; opens in
  Blender, Windows 3D Viewer, PowerPoint, Sketchfab), **STL** for 3D printing (100–200 mm, current vertical exaggeration),
  **lake depth GeoTIFF**, **depth lines GeoJSON** and a **flood GeoTIFF** (band 1 depth m, band 2 arrival minutes) that open in place in
  QGIS / ArcGIS. The whole model is also saved as one HTML file you can open or share.
- **⛶ Full screen** button in the bottom bar (Esc to leave), and a *Height of the 3D window* setting on the page.

**FABDEM** (forests and buildings removed Copernicus DEM, Hawker et al. 2022) is also offered: its 1° tiles are read from a
public cloud copy, only the lake area. It is free for **non-commercial** use only (research is fine); cite Hawker et al. (2022).
Above the tree line (glacial lakes) it is almost the same as Copernicus GLO-30; it differs in forested valleys downstream.

**Catchment:** the land draining into the lake is mapped from the DEM (priority-flood fill with the map edge and the lake as
outlets, then D8 flow) and split into **sub-catchments**, one per stream entering the lake (C1 = largest), plus the direct
slopes. If the catchment reaches the edge of the area, the area is made larger by itself (up to 25 km around the lake; untick
*Grow it to hold the whole catchment* to stop this). Areas are shown in the 3D view (*Catchments* look, outline layer) and
saved as `_catchments.geojson`, `_catchment_outline.geojson` and `_catchments.csv`.

### AWS Open Data

![AWS provider](docs/screenshot-aws.png)

- **No login.** Data come from the AWS Registry of Open Data, found through Element 84's *Earth Search* catalogue.
- **Datasets:** Sentinel-2 L2A Collection 1 (recommended; the consistently re-processed archive), Sentinel-2 L2A original catalogue, and Copernicus DEM 30 m / 90 m (with hillshade and slope).
- Data that AWS charges for ("requester pays": Landsat, Sentinel-1 GRD, Sentinel-2 L1C on AWS) are not included. Get Landsat from **USGS** or **Planetary Computer**, and Sentinel-1 from **Copernicus** or **Planetary Computer**.

### Microsoft Planetary Computer

- **No login.** The app fetches the free short-lived access tokens itself. An optional subscription key (sidebar) only raises the speed limits.
- **Datasets:**
  - Sentinel-2 L2A
  - Landsat 4–9 Collection 2 Level-2 (1982–today, one collection with harmonised band names, so TCC / NDSI work the same for every sensor: ideal for long glacier records)
  - Sentinel-1 RTC (radiometrically terrain-corrected radar: dB per polarisation and a colour composite)
  - Copernicus DEM 30 m (with hillshade and slope)

### NASA Earthdata (HLS)

- **Free Earthdata login** needed to read files (searching is open). Register at <https://urs.earthdata.nasa.gov>. In the sidebar, log in with **username + password** (the app gets a token for you), or paste a token from *Generate Token* in your Earthdata profile.
- **Datasets:** HLS Sentinel-2 (S30) and HLS Landsat (L30). Both are 30 m surface reflectance on the **same grid and scale**, so Landsat 8/9 and Sentinel-2 together give an image every 2–3 days.
- Cloud filtering is done by the app, because NASA's catalogue doesn't support it.

---

## 4. Problems?

| Message / problem | What to do |
|---|---|
| `401` Session expired | The app logs in again by itself. If it keeps happening, log out and log in. |
| `403` Max sessions | Too many open sessions. Log out on the Bhoonidhi website and wait a few minutes. |
| `404` / *No scenes found* | Widen the dates or the area, or untick *"Online scenes only"*. |
| `412` Too many downloads | Lower *Parallel downloads* to 3 or less. |
| *FCC/TCC skipped: bands 2, 3 and 4 not all found* | The ZIP is not a LISS-IV multispectral product (e.g. LISS-III has B5 too, which is fine; PAN has one band). |
| `429` Rate limit | Wait ~1 hour (too many logins or searches). |
| *Clipping needs GDAL* | Run `install_windows.bat` again, or `conda install -c conda-forge gdal`. |
| Copernicus: *cannot read Sentinel-2 JPEG2000 bands* | Run `install_windows.bat` again (adds `libgdal-jp2openjpeg`). |
| Copernicus: *needs an API client* | Create one in the Copernicus dashboard (see [Copernicus page](#copernicus)). |
| USGS: *AUTH_INVALID* or *AUTH_UNAUTHORIZED* | Use the **application token**, not your password, and check that M2M access is approved in your ERS profile. |
| AWS / Planetary / NASA: *HTTP 403* while reading | Planetary: wait a minute and retry (token renewed automatically). NASA: log in again; Earthdata tokens expire after 60 days. |
| NASA: *Earthdata Login refused* | Check username/password at <https://urs.earthdata.nasa.gov>, or use the *Token* option. |
| *This provider could not be loaded* | Only that provider is affected; the others keep working. Update the app or open an issue. |
| *Remember me* is greyed out | `conda install -c conda-forge keyring`, then restart the app. |
| Streamlit asks for an email | Press **Enter** (leave it blank). |
| Logged out after a reload | Update to the latest version. Login now survives page reloads. |
| Page reset, shapefile gone | Update to the latest version and start the app with `run_windows.bat` (or from the app folder). Your last area and results now come back by themselves. |

Still stuck? Open an issue: <https://github.com/anurag-tm/earth-downloader-toolkit/issues>

---

## 5. Update to a new version

Download the new ZIP (or run `git pull`), replace the old files, then run `install_windows.bat` once more. Your settings and downloads are kept.

---

## Privacy

- Passwords and tokens are kept only in the app's memory while it runs. Each provider has its own login.
- With *"Remember me on this PC"* they are saved in **Windows Credential Manager** (or the macOS Keychain), never in a text file. *"Log out and forget me"* removes them.
- Per provider, `<provider>_settings.json` (options), `<provider>_last_aoi.json` (your last uploaded area) and `<provider>_last_search.json` (last results) are saved in the app folder on your PC. They never contain passwords and are never uploaded. Delete them to start fresh.
- The app talks only to the provider you are using (and loads a basemap for Bhoonidhi's Compare window).

---

---

## For developers: how the app is built

```
app.py                    shell: provider dropdown, navigation, branding
core/registry.py          the list of providers (name, title, colour, login, page)
core/branding.py          title, tab icon, header badge and accent colour
core/geo_common.py        shared: area input, resumable downloads, progress table, GDAL tools
providers/bhoonidhi/      page.py                (the original app, unchanged logic)
providers/copernicus/     page.py + api.py
providers/usgs/           page.py + api.py
providers/stac/           engine.py + page.py    generic STAC search, cloud clipping, products
                          timeseries.py          time-series & change tab (yearly areas, chart, GIF)
providers/lake3d/         page.py + viewer.html  Lake 3D & GLOF: DEM/image fetch + 3D viewer
providers/compare/        engine.py + page.py + viewer.html  All portals at once: search, common grid, layered viewer
providers/aws/            config.py              datasets + (no) login
providers/planetary/      config.py              datasets + SAS-token login
providers/nasa/           config.py              datasets + Earthdata login
```

Each provider is independent: its own code, login and settings file. STAC providers are loaded only when opened, so a broken provider cannot break the others. **Adding a provider** usually means one config file and one registry entry; see [docs/ADDING_A_PROVIDER.md](docs/ADDING_A_PROVIDER.md).

**Tests:** `tests/` runs the whole app against simulated catalogues and a local file server (no internet, no logins). See [tests/README.md](tests/README.md).

---

## Author

Made by **Anurag Sharma** · GitHub [@anurag-tm](https://github.com/anurag-tm)

## License

[MIT](LICENSE) © 2026 Anurag Sharma
Data © NRSC / ISRO, provided through Bhoonidhi.

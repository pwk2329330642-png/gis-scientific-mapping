# Optional native desktop export / 可选桌面 GIS 工程

**Default: off. These adapters have not been tested against live GIS installations.**
Use the ordinary Python map workflow unless the user specifically asks for an editable
desktop project. A reference image, an ordinary map export request, or an executable found
on the machine is **not** such a request. Without the user's installation details and an
appropriate genuine editable base project, report “not run”; do not create placeholder
project/style files or install or probe desktop software.

## What this profile supports

One pre-authored, single-page layout; one unrotated 2D map frame; one or more local,
source-linked shapefile feature layers (points, lines or polygons); named editable native
layout text. The template supplies page geometry, symbols, classes, labels, frame, ticks,
legend, scale and orientation. The adapter binds the supplied data and text **in memory**,
saves a **new** project, reopens it by path, checks the native objects and exports the page
from the reopened project. It does not convert an SVG or screenshot into a project.

| Backend key | User-supplied runtime and base | Native outputs and checks |
|---|---|---|
| `qgis` | QGIS **3.40+ within 3.x**, configured PyQGIS Python 3, genuine `.qgz` with a print layout. Set `qgis_prefix` to the actual prefix containing `python\qgis`, not the distribution root. | `map.qgz`, `layout.qpt`, one `.qml` per layer. Clears and reads the saved project; reloads the QPT against that project and checks its frame/layers/text; reloads QML onto the corresponding real data and checks renderer type. |
| `arcmap` | ArcGIS Desktop **10.1–10.8.x**, matching licensed **32-bit Python 2.7** and `arcpy.mapping`, genuine base `.mxd`. Set `layout` to `PAGE_LAYOUT`. 10.0/Python 2.6 and 64-bit background geoprocessing are not supported. | `map.mxd`, one `.lyr` per layer via native `SaveToLayerFile`. Opens the saved MXD with `MapDocument`, checks data frame and layout objects, opens each layer file and checks its actual source. The MXD itself is the editable layout template. No ArcGIS Pro substitution. |
| `pro` | ArcGIS Pro **3.3+ within 3.x**, desktop license and initialized matching ArcGIS Python 3 environment with `arcpy.mp`, genuine `.aprx`. | `map.aprx`, `layout.pagx`, one `.lyrx` per layer. Opens the new APRX, requires a writable project, verifies links and editable elements, opens each layer file, and imports the PAGX **without** reusing an existing map to check its independent links. The temporary duplicate layout is not saved. |

These are API target ranges, **not** a tested-version matrix. A missing property, incompatible
file version, unavailable license, or unsupported native export results in failure, not a
fallback. `.qpt/.qml`, `.lyr` and `.pagx/.lyrx` are reusable outputs, not substitutes for the
base project. The layer files reference the original data; they are not data packages.

### Prepare the template in the intended desktop application

1. Use a trusted project with no macros, startup actions, remote services, live database
   connections, plugins, external pictures or other opaque dependencies. Close it before
   running. Use simple editable graphics, native text and native feature symbols. No picture
   maps, geodatabases, rasters, atlas/data-driven pages/map series, web basemaps, multiple
   maps/frames, joined tables, definition filters, or scale-dependent layer visibility.
2. Set the physical page size and map extent correctly. Give the layout, frame, **all**
   layers and layout items unique nonempty names (QGIS: set item IDs). Keep the editable
   text objects visible, unlocked, and plain text. Set up genuine map-linked legends/scale
   bars as needed. QGIS: **Lock layers** on the map item with all requested layers present;
   leave **Lock styles for layers**, map themes, and data-defined map overrides off.
3. Keep the template placeholders' shapefiles intact. Each replacement must have the same
   geometry/fields/CRS as its placeholder and the same CRS as the frame. Include `.shp`,
   `.shx`, `.dbf` and `.prj` at minimum. No data are reprojected or silently fitted. The
   frame must cover the whole named `study_layer`; context layers must intersect the frame.
   The manifest must name **every** map layer, exactly. Do not add a dummy text box solely
   for validation: designate existing meaningful text, e.g. a units label or a panel letter.
4. Ensure fonts, native classes, class breaks, colors, symbol semantics, true north and
   scale are already appropriate for the replacement data. Schema compatibility is not
   semantic compatibility. If a complex raster/multipanel layout is necessary, this
   profile is not the right exporter. Report the limitation instead of flattening the map.

## Configuration and safe validation

From the skill root, run **only** the following to check the packaged adapter syntax and
configuration rules in ordinary Python 3 (no vendor modules, discovery, license checkout,
project creation or desktop subprocess):

```powershell
python -B .\backends\validate_adapters.py
```

For an explicitly requested job, copy `job.example.json` to your own UTF-8 `job.json`.
Fill in the full paths to the trusted desktop executable (`qgis[-ltr]-bin.exe`, `ArcMap.exe`
or `ArcGISPro.exe`), its real `python.exe`/`python3.exe`, and the genuine base project.
Use absolute local drive paths, properly escaped as JSON. Do not use shell, batch, `py.exe`,
or environment activation commands as path values. Use an existing licensed vendor
environment (for QGIS, dependencies such as provider DLLs and Qt must already be visible).
This tool does not discover installations or modify the environment. For Esri remove
`qgis_prefix` entirely. Supply the **exact** installed numeric version (QGIS: the numeric
prefix of `Qgis.QGIS_VERSION`; Esri: `GetInstallInfo()["Version"]`).

Pin the SHA-256 digests of the **independently trusted** `software`, `interpreter` and
`template` (`Get-FileHash -Algorithm SHA256 -LiteralPath 'actual path'`). Hashes establish
file identity across the launch; hashing an untrusted executable does not authenticate it.
Set `output` to a **nonexistent** directory under an existing parent. Set `layers` to
`{"exact template layer name": "absolute source .shp path", ...}`; `study_layer` is one
of these names. `editable_text` maps exact native item names/IDs to final literal text.
Set `desktop_requested: true` **only** when the user has in fact requested that backend.

```powershell
python -B .\backends\desktop.py validate .\job.json
```

`validate` checks schema, existence, digests, sidecars and output availability only.
It **does not execute** the supplied interpreter or certify a valid project/version/license.
The unfilled example deliberately fails closed. No genuine sample project is bundled.

## Live run and handoff (only after the user requests it)

```powershell
python -B .\backends\desktop.py run .\job.json --confirm-desktop-export
```

Both opt-ins are required. The launcher passes the validated configuration to the exact
interpreter without a shell. Before opening the template, the worker rechecks pinned files,
interpreter path, exact runtime release and its association with the desktop install.
It will not overwrite the template or an existing output directory. A failed/interrupted
attempt may leave an `INCOMPLETE` folder: **do not deliver it**; use a new directory after
fixing the error. Vendor libraries may create ordinary profile caches, license state and
transient data locks; run only in the user's trusted configured environment.

Success produces `map.png` and `map.svg` at the native page size with 500 DPI export settings.
The worker checks the PNG header/image data presence and DPI metadata; for this vector-only
profile it rejects SVG `<image>` nodes, checks for vector geometry, and requires the designated
labels as actual `<text>`. Other vector features can become paths in SVG; the **native project**
is the source-layer-editable deliverable. There is no SVG-to-native reconstruction, nor any
promise every glyph or symbol remains individually editable. Fonts are not supplied.

`run.json` records the job, approved paths and version, native layout inventory, style-file
mapping, source/output hashes and structural export results. It is local provenance and may
contain private file paths. Require `run.json`, **absence** of `INCOMPLETE`, and zero exit status.
Then open the **actual PNG and SVG** at final size and compare them against the reopened layout:
check correct data/legend/CRS, whole study area, final physical size, text/fonts, scale, north,
line weights and collisions. Check/edit the live project and style files in the exact desktop
release before claiming acceptance. Structural verification is not visual or scientific QA.

Vendor references: [PyQGIS projects](https://docs.qgis.org/latest/en/docs/pyqgis_developer_cookbook/loadproject.html),
[QGIS layout exporter](https://api.qgis.org/api/3.40/classQgsLayoutExporter.html),
[ArcMap MapDocument](https://desktop.arcgis.com/en/arcmap/latest/analyze/arcpy-mapping/mapdocument-class.htm),
[ArcMap export](https://desktop.arcgis.com/en/arcmap/latest/analyze/arcpy-mapping/exporttosvg.htm),
[Pro ArcGISProject](https://pro.arcgis.com/en/pro-app/3.3/arcpy/mapping/arcgisproject-class.htm),
[Pro Layout](https://pro.arcgis.com/en/pro-app/3.3/arcpy/mapping/layout-class.htm).

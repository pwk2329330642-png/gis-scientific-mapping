# Third-Party Notices

Skill: `gis-scientific-mapping`  
Compiled: 2026-11-29 from live public sources (see `references/sources.json` for URLs, access dates, and limitations).

## Scope statement

This skill **does not bundle, vendor, or redistribute** code, colour-map data, style sheets, or figures from the resources below. `references/cases.json` and `references/sources.json` contain citations, short paraphrases of figure captions, and verification metadata only. If any resource is later copied into this skill (for example colour tables, `.mplstyle` files, palette JSON, or images), add its full licence text and copyright notice here at that time.

Nothing here is legal advice; confirm terms against the linked primary sources before redistribution.

The supplemental `references/visual-observations.json` records a separate visual inspection of six actual publisher figures. Only original observations, not the figures, are supplied. The examples use palettes through the installed Matplotlib API, including ColorBrewer designs credited to Cynthia Brewer (https://colorbrewer2.org/). Rendered examples and their provenance logs necessarily show the selected colours; no standalone palette library is vendored. Times New Roman and SimSun remain the user's licensed system fonts and are not embedded or redistributed.

## Tooling and colour resources

| Resource | Verified licence | Copyright holder(s) as seen | Primary URL | Version/maintenance snapshot (2026-11-29) |
|---|---|---|---|---|
| K-Dense Scientific Visualization skill | MIT (repo `LICENSE.md`; skill front matter `license: MIT`) | K-Dense Inc. (c) 2025 | https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/scientific-visualization | Repo release v2.72.0 (2026-10-01); skill version 1.4, last-reviewed 2026-10-01; last commit on repo 2026-11-23. Repo was reached via the older name `claude-scientific-skills` redirect. |
| SciencePlots | MIT (`LICENSE`) | John Garrett (c) 2018 | https://github.com/garrettj403/SciencePlots | Release 2.2.2 (2026-06-23); last commit 2026-06-23. |
| Scientific Colour Maps (upstream) | MIT (Zenodo record licence id `mit-license`) | Fabio Crameri | https://doi.org/10.5281/zenodo.1243862 | Version 9.0.0, 2026-11-18. |
| cmcrameri (Python packaging) | MIT (`LICENSE.txt`) | Colormaps (c) 2020 Fabio Crameri; Python scripts and packaging (c) 2020 Callum Rollo | https://github.com/callumrollo/cmcrameri | Release v1.10 (2026-08-04); README says it is based on Scientific colour maps 8.0 (2023), which is older than upstream 9.0.0. |
| ColorBrewer (colorbrewer2.org / axismaps repo) | Apache-2.0 (`LICENCE.txt`; the Apache appendix was not read in full) | Colour specifications and designs by Cynthia Brewer; site footer credits Cynthia Brewer, Mark Harrower and The Pennsylvania State University; tool built by Axis Maps | https://github.com/axismaps/colorbrewer and https://colorbrewer2.org/ | No releases or tags; last master commit 2021-05-03. |
| Color for Geoscience / GeoPalettes | README states original content is CC BY 4.0; no `LICENSE` file in the repository (GitHub reports no licence). Third-party palettes inside keep their own licences per the README: MIT (Crameri), Apache-2.0 (ECMWF), BSD-3-Clause (pysteps) | Maintainer dominicroye and contributors; third-party palette owners | https://github.com/dominicroye/color-for-geoscience | No releases or tags; last commit 2026-03-25; README version badge 1.3.0. |

### Attribution wording to use if material is later included

- **Scientific colour maps / cmcrameri:** cite Crameri, F. (2018), Scientific colour maps, Zenodo, https://doi.org/10.5281/zenodo.1243862; if using cmcrameri, retain its MIT notice (colormaps (c) 2020 Fabio Crameri; packaging (c) 2020 Callum Rollo). The project page also asks readers to cite Crameri, Shephard and Heron (2020), Nature Communications 11, 5444, https://doi.org/10.1038/s41467-020-19160-7.
- **ColorBrewer:** the scheme file header states "This product includes color specifications and designs developed by Cynthia Brewer (http://colorbrewer.org/)". Keep that credit and the Apache-2.0 notice with any copied scheme data.
- **SciencePlots:** MIT notice must accompany copies of the software. The README says citation is optional but appreciated.
- **K-Dense:** MIT notice (K-Dense Inc., 2025) must accompany any copied skill files, scripts or style sheets.
- **Color for Geoscience:** preserve CC BY 4.0 attribution and the per-palette `license` and `source` fields; verify the licence of every imported palette individually because the repository has no `LICENSE` file.

## Published articles cited in `references/cases.json`

Articles are cited for figure numbering and design rationale. **No figure images, figure files, or verbatim caption blocks are reproduced.** Where a Creative Commons link was detected in the publisher page, it is noted; reuse of any figure still requires following that licence's attribution terms and checking each figure's rights statement.

| Article | URL / DOI | Licence signal found |
|---|---|---|
| GDEMM2024 global merged elevation model (Scientific Data, 2024) | https://www.nature.com/articles/s41597-024-03920-x | CC BY 4.0 link found |
| Cox et al., GeoMAP Antarctica (Scientific Data 10, 250, 2023) | https://www.nature.com/articles/s41597-023-02152-9 | CC BY 4.0 link found |
| Stanimirova et al., GLanCE training dataset (Scientific Data, 2023) | https://www.nature.com/articles/s41597-023-02798-5 | CC BY 4.0 link found |
| Brown et al., Dynamic World (Scientific Data, 2022) | https://www.nature.com/articles/s41597-022-01307-4 | CC BY 4.0 link found |
| Linke et al., HydroATLAS (Scientific Data, 2019) | https://www.nature.com/articles/s41597-019-0300-6 | CC BY 4.0 link found |
| Surface Water Transitions 1984-2022 (Scientific Data, 2025) | https://www.nature.com/articles/s41597-025-06013-5 | CC BY 4.0 link found |
| Potapov et al., cropland extent and change (Nature Food, 2021) | https://www.nature.com/articles/s43016-021-00429-z | **Not confirmed** - treat as all rights reserved unless the publisher page says otherwise |
| Crameri, Shephard and Heron, The misuse of colour in science communication (Nature Communications, 2020) | https://www.nature.com/articles/s41467-020-19160-7 | CC BY 4.0 link found |

Imagery credits noted in captions (for example "Map data: Google, Maxar Technologies" in the GLanCE figure) belong to their respective owners and are not reused here.

## Known gaps in this notice

- The full Apache-2.0 appendix of ColorBrewer's `LICENCE.txt` and the full SciencePlots `LICENSE` body were not read to the end; SPDX metadata (GitHub, PyPI) was relied on.
- Licence terms of individual palettes within Color for Geoscience (`app/palettes.json`) were not audited.
- Licence of the Potapov et al. article is unconfirmed.
- The candidate-resource audit used metadata endpoints and repository files, not installation of those optional resources. Required Python rendering libraries were executed; their runtime versions are in each map's `qa.json`. The installation pulls distributions under their own licences (pandas, GeoPandas, Shapely, Rasterio and affine: BSD-family; NumPy: BSD and additional component notices; PyProj and pyogrio: MIT; Matplotlib: Matplotlib licence; Pillow: MIT-CMU; resvg-py and its Rust components: see the installed distribution and upstream notices). No dependency wheels or bundled GDAL/PROJ binaries are distributed in this skill.

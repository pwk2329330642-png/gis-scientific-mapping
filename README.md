# gis-scientific-mapping｜GIS 科研制图

输入空间数据、表达内容和输出目录，生成可重跑的科研地图。**先看成品：**[研究区与嵌图](examples/outputs/locator/reopened.png) · [地形与等高线](examples/outputs/terrain/reopened.png) · [地质／水位图组](examples/outputs/panels/reopened.png) · [三期共享分级](examples/outputs/time-series/reopened.png)。这些预览保留初版验收记录。每张预览左边是真 PNG，右边是真 SVG 的独立渲染；旁边有正式 `map.png`、`map.svg` 和 `qa.json`。数据均为合成，不可作实测或行政边界使用。

## 在本地使用

安装到 Codex 个人技能目录后，可在 Codex 中用 `$gis-scientific-mapping` 调用。独立 Python 3.12 环境在进程内使用 Rasterio 自带的 PROJ 和 GDAL 数据目录，以避开系统 PostGIS 的旧版投影库。手动运行示例：

```powershell
Set-Location (Join-Path $env:USERPROFILE '.agents/skills/gis-scientific-mapping')
$python = Join-Path $env:USERPROFILE '.codex/envs/gis-scientific-mapping/Scripts/python.exe'
& $python ./scripts/render.py ./examples/locator.json ./my-locator
```

要让 **Codex 在某项目中自动发现**，将整个 `gis-scientific-mapping` 目录复制到该项目的 `.agents\skills\` 下，确保 `SKILL.md` 直接位于 `.agents\skills\gis-scientific-mapping\`。不要覆盖同名 Skill。其他宿主使用其支持的本地 skills 目录。[Skill 规范](https://agentskills.io/specification) · [Codex 本地安装说明](https://developers.openai.com/codex/skills/)。

在新机器上，进入 Skill 目录，用 Python 3.11+ 创建自己的环境（示例为 Windows）：

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
& .\.venv\Scripts\python.exe .\scripts\render.py .\examples\time-series.json .\my-series
& .\.venv\Scripts\python.exe -m unittest discover -s .\tests -v
```

所需库含 GeoPandas、Rasterio、PyProj、Shapely、Matplotlib、Pillow 与独立 SVG 渲染器 resvg-py。必须能找到 Times New Roman（含粗体）和 SimSun（宋体）；字体缺失时停止，由用户通过合法渠道安装，不悄悄替换或打包字体。Python 制图在依赖就绪后可离线运行。

## 调用示例

> 用 `$gis-scientific-mapping` 将 `sites.gpkg` 中的采样点和流域边界画成区位图，标出站号，输出到 `D:\paper\fig1`。
>
> 把三期覆盖率图做成一排，共用百分比分级和图例；年份放在题注里。参考图只借鉴版式。输出 PNG 和可编辑文字的 SVG。

仅下载数据、计算流量或画普通统计图不会触发；先分析后制图的任务只在制图阶段触发。真实任务由智能体读字段、选投影和符号、生成任务配方；用户不必手写。**替换数据时不要只替换路径**，还要核对单位、字段、合法边界、数据含义和研究范围。

| 场景 | 可修改配方 | 可核对的效果 |
|---|---|---|
| 单图 | `examples\terrain.json` | DEM 分层设色、多向晕渲、等高线、内部缺测斑块 |
| 区位图 | `examples\locator.json` | 点／线／面，宋体与英文混排，避让、引线与主图范围指示 |
| 2×2 图组 | `examples\panels.json` | 名义地质纹理与正负异常各有其图例，每图一枚真北针，优先在图框内统一摆放比例尺 |
| 多期比较 | `examples\time-series.json` | 跨期使用统一阈值，图例可自动分列。框内空间不足时，图外附件可与图例对齐中轴 |

支持 GeoPackage、GeoJSON、带 CRS 的 Shapefile 等本机 GDAL/pyogrio 可读的简单矢量，以及 Rasterio 可读的地理栅格（逐波段，如 GeoTIFF）。本次示例实测 GPKG 和 GeoTIFF；并不保证所有 GDAL 驱动均已安装或实测。输入、配方、分类、参考图与限制详见 [制图手册](references/authoring.md)。

`examples\make_examples.py` 可**重建并替换内置合成数据与四份配方**。一般无需运行；原始示例数据已随包附上。再次导出到已有成品目录须加 `--replace`，仅替换四个命名结果，不清空目录。复现时保留同版本依赖和字体，逐图对照 `qa.json` 的环境、配方和哈希。

## 验证边界

[实测结果与视觉检查](references/acceptance.md) · [案例与来源](references/cases.json) · [第三方声明](THIRD_PARTY_NOTICES.md) · [代码许可](LICENSE)。QGIS、ArcMap、ArcGIS Pro 只在用户明确指定、提供匹配的安装路径、解释器、版本及真实模板后才走[原生后端](backends/README.md)。适配器不是本机实测过的工程；本包不含伪造的 `.qgz`、`.mxd` 或 `.aprx`。

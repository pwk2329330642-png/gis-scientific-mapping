---
name: gis-scientific-mapping
description: Produce publication-quality GIS maps (GIS 科研制图、专题地图、研究区区位图、参考地图复刻、多期地图对比、GIS 工程布局输出) from spatial data, an output path, a scientific message and optionally a reference image. Use only for the map-making stage; not for standalone spatial analysis, downloads, ordinary statistical charts or 3D model training.
license: MIT; see LICENSE and THIRD_PARTY_NOTICES.md
metadata:
  compatibility: Python 3.11+ with the packages in requirements.txt, licensed Times New Roman and SimSun. Desktop GIS is optional and requires a separately approved, matching native installation and template.
---

# GIS 科研制图

用户提供空间数据、输出位置、表达内容即可开始。你负责读数据、选模板、编写本次 JSON 配方并执行，不要求用户学习 JSON。只在无法从可信元数据确定 CRS、单位、时间对应、法定边界或关键科学含义时暂停相关部分。**成功标准是实际地图和证据，而非代码能运行。**

1. **定范围。** 确认主变量、研究区和保护要素；区分底图与专题、NoData 与零。读取矢量图层/字段/类型/几何、栅格波段/掩膜/比例偏移/单位、CRS 和范围。中国及相关区域须核实权威边界、适用审核和法定标识；填写 `boundary_review` 不是审核本身。不猜测 CRS、不改源数据。
2. **选证据。** 按领域查询 [期刊案例](references/cases.json)，再按 ID 查 [图版观察](references/visual-observations.json)。工具和色图来源另见 [资源审计](references/sources.json)。只读相关条目。根据测量尺度、单位、分布、行业规范、灰度与色觉辨识需要选候选，记录案例 ID、选择理由、范围及断点。相关系数不等于绝对量，类别编号不等于连续变量。
3. **组织版面。** 从 `examples/terrain.json`、`locator.json`、`panels.json`、`time-series.json` 中选择最接近的配方，另存到用户项目，数据路径相对于**配方**。设最终物理宽度，必要时指定高度。每个变量/单位/符号组合单独定义 style；同一变量跨期引用同一 style、通常共享范围。按需要配置标注、嵌图和保护层。排版按 [五项制图设计原则](references/authoring.md#制图设计原则) 检查易读性、视觉对比、主体与背景、视觉层级及比例。图内不要加入标题、时期、年份或解释段落。图号与时期映射写到 `caption_key`，不绘入地图。
   - 同向子图共用一枚白底真北针，优先图框左上、右上，避开子图编号及保护要素。比例尺优先在图框内各子图的同一底角（左下优先），其白底应包住刻度、单位和文字并留 5 pt。先尝试另一底角，再找其他空位；确实无空位时外置。角落留白充足时适度放大指北针、比例尺和读数，按最终物理尺寸控制视觉重量，并重算地面比例尺。
   - 先适度平移或非对称留边腾出空间，检查核心面、线、点、有效栅格及范围指示框无裁切和遮盖。定位框须取对应子图最终视窗，完整显示四边。仅在子图右下角、左下角或右上角能完整容纳该子图所需的全部图例时，才在同一角内置整组图例。按右下、左下、右上的顺序试放，实测白底及所有条目，避开要素、标注、比例尺和指北针。三角都放不下或组图有交叉共享的图例时，整组沿用图框外排版。图例标题加粗，字号略大于条目。
   - 经度和纬度用真实经纬线与图框的交点标注，按尺度选度、分、秒。四边绘制刻度，注记只选一条横边与一条竖边。根据图例、比例尺和留白选择上下、左右的组合，使布局协调紧凑。横边文字横排，竖边文字整串旋转 90°、与侧边平行。各轴显示 2–4 个标注，按类似 Flex `space-around` 的位置分布，相邻标注约等距，两端约留半个标注间距。先选理想位置附近的整角值，再按实际经纬线交点定位。同一行、相同视窗的图组把纬度标注留在该行左右外缘。
   - 连续色条只标低端、色条中点和高端，各配一根指引短线，横竖按版面决定。类别或研究定义的阈值使用离散图例。缺测只在地图中呈灰色或留白，所有图例省略缺测项，保留有效零值。叠在栅格上的关键边界须同时与底图及其他边界区分。组合使用色相、明度、线型或衬线，并核对成品深浅背景和灰度下的辨识度。
4. **复刻而非复制。** 有参考图时先按 [参考判断与配置](references/authoring.md) 记录比例、结构、符号与取舍。识别真实数据不能支持的元素，不从截图取地理数值、背景或图例位图。冲突顺序：真实地理、科学语义与法律 → 用户明确要求 → 强制制图规范 → 参考风格 → 期刊经验和默认设置。对于本渲染器不实现的例外，明确说明，不声称已执行。
5. **执行。** 在 PowerShell 中进入本 Skill 目录后运行 `& (Join-Path $env:USERPROFILE '.codex/envs/gis-scientific-mapping/Scripts/python.exe') .\scripts\render.py "<配方.json>" "<输出目录>"`。不要用真实任务的输入替换内置示例。默认输出 PNG 500 DPI、可编辑 SVG、双格式读回预览、`qa.json`。保留配方、源数据路径、脚本、日志。仅在明确要求原生工程时，加载 [原生后端前置条件](backends/README.md)。
6. **交付前验图。** 打开实际输出的 `reopened.png`（左为真 PNG、右为独立渲染真 SVG），并在最终物理尺寸/必要的局部放大下检查源文件。逐项核对 [QA 清单](references/acceptance.md)。修正问题后重新导出，不能把自动检查当作目视检查。交付文件、配置、未验证项及其原因；绝不把扁平图称为可编辑 GIS 工程。

修改本机安装的 Skill 时，按[维护约定](AGENTS.md)同步 GitHub。

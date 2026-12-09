"""PyQGIS 3 native worker; imports QGIS only after the external-run gate."""
import os
import re
import sys

from contract import require, same, named, check_extent


def runtime(job):
    require(sys.version_info.major == 3, "QGIS requires the matching Python 3 environment")
    prefix = os.path.realpath(job["qgis_prefix"])
    root = os.path.dirname(os.path.dirname(prefix))
    exe = job["software"]
    require(same(os.path.dirname(exe), os.path.join(prefix, "bin")) or
            (os.path.basename(os.path.dirname(prefix)).lower() == "apps" and
             same(os.path.dirname(exe), os.path.join(root, "bin")) and
             os.path.basename(exe).lower() == os.path.basename(prefix).lower() + "-bin.exe"),
            "The supplied executable and prefix must be from the same QGIS installation")
    from qgis import core
    expected = os.path.join(prefix, "python", "qgis")
    require(same(os.path.commonpath([os.path.realpath(core.__file__), expected]), expected),
            "Imported PyQGIS does not belong to the supplied prefix")
    version = re.match(r"^(\d+\.\d+(?:\.\d+)?)(?:-|$)", core.Qgis.QGIS_VERSION)
    require(version and version.group(1) == job["version"], "QGIS exact version mismatch")
    core.QgsApplication.setPrefixPath(prefix, True)
    app = core.QgsApplication([], False)
    app.initQgis()
    require(same(core.QgsApplication.prefixPath(), prefix) and
            "ogr" in core.QgsProviderRegistry.instance().providerList(), "Invalid QGIS provider environment")
    return app


def run(job):
    from qgis import core as q
    from qgis.PyQt.QtCore import QByteArray
    from qgis.PyQt.QtXml import QDomDocument

    project = q.QgsProject.instance()
    path = os.path.join(job["output"], "map.qgz")

    def layout_from_project():
        layouts = project.layoutManager().layouts()
        require(len(layouts) == 1 and isinstance(layouts[0], q.QgsPrintLayout) and
                layouts[0].name() == job["layout"], "Expected exactly one named native print layout")
        return layouts[0]

    def inspect(layout, update):
        require(layout.pageCollection().pageCount() == 1 and not layout.atlas().enabled(),
                "Only a single page without atlas is supported")
        items = [i for i in layout.items() if isinstance(i, q.QgsLayoutItem)
                 and not isinstance(i, q.QgsLayoutItemPage)]
        allowed = (q.QgsLayoutItemMap, q.QgsLayoutItemLabel, q.QgsLayoutItemLegend,
                   q.QgsLayoutItemScaleBar, q.QgsLayoutItemShape, q.QgsLayoutItemPolygon,
                   q.QgsLayoutItemPolyline)
        require(all(isinstance(i, allowed) and i.isVisible() and not i.excludeFromExports() for i in items),
                "Use visible native map/text/surround/geometry items, not pictures or HTML frames")
        by_id = named(items, lambda i: i.id())
        frames = [i for i in items if isinstance(i, q.QgsLayoutItemMap)]
        require(len(frames) == 1 and frames[0].id() == job["map_frame"], "Missing named native map item")
        frame = frames[0]
        require(frame.keepLayerSet() and not frame.keepLayerStyles() and not frame.followVisibilityPreset()
                and frame.mapRotation() == 0 and frame.itemRotation() == 0 and frame.crs().isValid()
                and not frame.rect().isEmpty() and not frame.dataDefinedProperties().hasActiveProperties(),
                "Lock the frame layer LIST only; use a fixed unrotated map with a known CRS")
        layers = named(project.mapLayers().values(), lambda l: l.name())
        require(set(layers) == set(job["layers"]) and
                sorted(l.id() for l in frame.layers()) == sorted(l.id() for l in layers.values()),
                "Project and map frame must include precisely the configured layers")
        for item in items:
            if isinstance(item, (q.QgsLayoutItemLegend, q.QgsLayoutItemScaleBar)):
                require(item.linkedMap() == frame, "Legend and scale bar must link to the named map")
        for label, value in job["editable_text"].items():
            item = by_id.get(label)
            require(isinstance(item, q.QgsLayoutItemLabel) and not item.isLocked() and
                    item.mode() == q.QgsLayoutItemLabel.ModeFont, "Need unlocked plain-text label: " + label)
            if not update:
                require(item.text() == value, "QGIS text did not persist: " + label)
                item.setText("Edit probe")
                require(item.text() == "Edit probe", "Reopened label is not editable")
            item.setText(value)
            require(item.text() == value, "QGIS label update failed")

        def bb(r):
            return (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())

        def signature(layer):
            return (layer.wkbType(), layer.crs(), [(f.name(), f.type(), f.length(), f.precision())
                                                   for f in layer.fields()])

        registry = q.QgsProviderRegistry.instance()
        for name, layer in layers.items():
            target = job["layers"][name]
            require(isinstance(layer, q.QgsVectorLayer) and layer.providerType() == "ogr" and
                    layer.isValid() and not layer.vectorJoins() and not layer.subsetString() and
                    not layer.hasScaleBasedVisibility() and layer.renderer() is not None, "Invalid layer: " + name)
            old = registry.decodeUri("ogr", layer.source()).get("path", "")
            require(old.lower().endswith(".shp") and os.path.isfile(old), "Invalid template placeholder: " + name)
            if update and not same(old, target):
                new = q.QgsVectorLayer(target, name, "ogr")
                require(new.isValid() and signature(new) == signature(layer), "Replacement schema/CRS mismatch")
                renderer_type = layer.renderer().type()
                layer.setDataSource(target, name, "ogr", q.QgsDataProvider.ProviderOptions())
                require(layer.isValid() and layer.renderer() and layer.renderer().type() == renderer_type,
                        "Changing the source invalidated native styling")
            actual = registry.decodeUri("ogr", layer.source()).get("path", "")
            require(same(actual, target) and layer.featureCount() > 0 and layer.crs() == frame.crs(),
                    "Wrong source, empty layer or map/layer CRS mismatch: " + name)
            check_extent(bb(frame.extent()), bb(layer.extent()), name == job["study_layer"])
        require(not q.QgsLayoutExporter.requiresRasterization(layout) and
                not q.QgsLayoutExporter.containsAdvancedEffects(layout), "Layout requires rasterization")
        return sorted((i.id(), i.type()) for i in items), layers

    require(project.read(job["template"]), "QGIS could not open the supplied base project")
    before, layers = inspect(layout_from_project(), True)
    project.setFilePathStorage(q.Qgis.FilePathType.Absolute)
    require(project.write(path), "QGIS could not write the new QGZ")
    del layers
    project.clear()
    require(project.read(path) and same(project.fileName(), path), "Could not reopen the written QGZ")
    layout = layout_from_project()
    inventory, layers = inspect(layout, False)
    require(before == inventory, "Layout inventory changed on reopening QGZ")
    styles = {}
    for index, name in enumerate(sorted(layers), 1):
        basename = "layer-%02d.qml" % index
        style = os.path.join(job["output"], basename)
        msg, ok = layers[name].saveNamedStyle(style)
        require(ok, "QML write failed: " + msg)
        probe = q.QgsVectorLayer(job["layers"][name], name, "ogr")
        msg, ok = probe.loadNamedStyle(style)
        require(probe.isValid() and ok and probe.renderer() and
                probe.renderer().type() == layers[name].renderer().type(), "QML read failed: " + msg)
        styles[name] = basename
    context = q.QgsReadWriteContext()
    context.setPathResolver(project.pathResolver())
    qpt = os.path.join(job["output"], "layout.qpt")
    require(layout.saveAsTemplate(qpt, context), "QPT write failed")
    doc = QDomDocument()
    with open(qpt, "rb") as f:
        parsed = doc.setContent(QByteArray(f.read()))
    require(parsed[0] if isinstance(parsed, tuple) else parsed, "Unreadable QPT XML")
    restored = q.QgsPrintLayout(project)
    _, ok = restored.loadFromTemplate(doc, context)
    require(ok and inspect(restored, False)[0] == inventory, "QPT layout did not round-trip")
    exporter = q.QgsLayoutExporter(layout)
    image = exporter.ImageExportSettings()
    image.dpi = 500
    svg = exporter.SvgExportSettings()
    svg.dpi = 500
    svg.textRenderFormat = q.Qgis.TextRenderFormat.AlwaysText
    svg.simplifyGeometries = False
    require(exporter.exportToImage(os.path.join(job["output"], "map.png"), image) == exporter.Success,
            "QGIS PNG export failed")
    require(exporter.exportToSvg(os.path.join(job["output"], "map.svg"), svg) == exporter.Success,
            "QGIS SVG export failed")
    return {"project": "map.qgz", "layout_file": "layout.qpt", "items": inventory, "style_files": styles}

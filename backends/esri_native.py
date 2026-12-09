"""Called only by the gated worker. ArcMap code must remain Python 2.7 compatible."""
from __future__ import unicode_literals

import os
import struct
import sys

from contract import require, same, named, check_extent


def runtime(job):
    pro = job["backend"] == "pro"
    require((pro and sys.version_info[0] == 3) or
            (not pro and sys.version_info[:2] == (2, 7) and struct.calcsize("P") == 4),
            "Use the product's matching interpreter (ArcMap requires 32-bit Python 2.7)")
    import arcpy
    info = arcpy.GetInstallInfo()
    require(info["ProductName"].lower() == ("arcgispro" if pro else "desktop") and
            info["Version"] == job["version"], "ArcPy installation product or exact version mismatch")
    require(same(os.path.join(info["InstallDir"], "bin", os.path.basename(job["software"])), job["software"]),
            "ArcPy does not belong to the supplied desktop installation")
    require(arcpy.ProductInfo().lower() in ("arcinfo", "arceditor", "arcview"),
            "A usable desktop license is required")
    return arcpy


def bounds(extent):
    return (extent.XMin, extent.YMin, extent.XMax, extent.YMax)


def crs_wkt(sr):
    # ArcMap's SpatialReference wrappers need not compare by value. Omit XY storage domains
    # appended after the WKT by Esri, not parts of the projection or vertical coordinate system.
    wkt, end, _domains = sr.exportToString().rpartition("]")
    require(wkt and end and sr.name not in ("", "Unknown"), "Unspecified spatial reference")
    return wkt + end


def schema(api, path):
    d = api.Describe(path)
    require(d.dataType.lower() == "shapefile" and d.spatialReference.name not in ("", "Unknown"),
            "A shapefile with known CRS is required: " + path)
    return (d.shapeType, d.hasZ, d.hasM, crs_wkt(d.spatialReference),
            [(f.name, f.type, f.length, f.precision, f.scale) for f in api.ListFields(path)])


def inspect_layers(api, job, layers, crs, extent, update, pro):
    by_name = named(layers, lambda layer: layer.name)
    require(set(by_name) == set(job["layers"]), "Map layer names must match the manifest exactly")
    require(crs.name not in ("", "Unknown"), "Unknown map spatial reference")
    for name, layer in by_name.items():
        target = job["layers"][name]
        require(layer.isFeatureLayer and not layer.isGroupLayer and not layer.isBroken and
                layer.visible and layer.supports("DATASOURCE") and not layer.definitionQuery,
                "Only visible, unfiltered simple feature layers: " + name)
        scales = (layer.minThreshold, layer.maxThreshold) if pro else (layer.minScale, layer.maxScale)
        require(scales == (0, 0), "Scale-dependent layers are unsupported: " + name)
        current = layer.dataSource
        require(current.lower().endswith(".shp") and os.path.isfile(current),
                "Need an intact, source-linked shapefile placeholder: " + name)
        target_schema = schema(api, target)
        require(same(current, target) or schema(api, current) == target_schema,
                "Replacement geometry, fields or CRS differ from template: " + name)
        if pro:
            cp = layer.connectionProperties
            require(cp.get("workspace_factory") == "Shape File" and "source" not in cp
                    and "destination" not in cp and not layer.getSelectionSet(),
                    "Joined or selected layers are not supported: " + name)
        else:
            require(not layer.isRasterizingLayer and not api.Describe(layer).FIDSet and
                    len(api.ListFields(layer)) == len(api.ListFields(current)),
                    "Rasterizing, joined or selected layers are not supported: " + name)
        if update and not same(current, target):
            folder, filename = os.path.split(target)
            if pro:
                replacement = {"workspace_factory": "Shape File", "connection_info": {"database": folder},
                               "dataset": filename}
                layer.updateConnectionProperties(cp, replacement, validate=True)
            else:
                for dataset in (filename, os.path.splitext(filename)[0]):
                    try:
                        layer.replaceDataSource(folder, "SHAPEFILE_WORKSPACE", dataset, True)
                    except (RuntimeError, ValueError):
                        continue
                    if not layer.isBroken and same(layer.dataSource, target):
                        break
        require(not layer.isBroken and same(layer.dataSource, target), "Source mismatch: " + name)
        desc = api.Describe(target)
        require(crs_wkt(desc.spatialReference) == crs_wkt(crs) and int(api.GetCount_management(layer).getOutput(0)) > 0,
                "Empty layer or layer CRS differs from frame: " + name)
        check_extent(extent, bounds(desc.extent), name == job["study_layer"])
    return by_name


def editable(job, elements, update):
    by_name = named(elements, lambda e: e.name)
    for name, value in job["editable_text"].items():
        require(name in by_name and by_name[name].type == "TEXT_ELEMENT", "Missing native text: " + name)
        item = by_name[name]
        if job["backend"] == "pro":
            require(item.visible and not item.locked, "Need visible and unlocked native text: " + name)
        if not update:
            require(item.text == value, "Text did not persist on reopen: " + name)
            item.text = "Edit probe"
            require(item.text == "Edit probe", "Reopened text is not editable")
        item.text = value
        require(item.text == value, "Cannot set native text: " + name)
        if job["backend"] == "pro":
            require(not item.isOverflowing, "Native text overflows: " + name)
    require(not any(e.type == "PICTURE_ELEMENT" for e in elements), "Picture layouts are unsupported")
    return sorted((e.name, e.type) for e in elements)


def layer_files(api, job, layers, pro):
    output = {}
    for index, name in enumerate(sorted(layers), 1):
        basename = ("layer-%02d" % index) + (".lyrx" if pro else ".lyr")
        path = os.path.join(job["output"], basename)
        if pro:
            api.management.SaveToLayerFile(layers[name], path, "ABSOLUTE")
            stored = api.mp.LayerFile(path)
            candidates = stored.listLayers()
            require(len(candidates) == 1 and not stored.listBrokenDataSources(), "Invalid LYRX")
            loaded = candidates[0]
        else:
            api.SaveToLayerFile_management(layers[name], path, "ABSOLUTE")
            loaded = api.mapping.Layer(path)
        require(loaded.isFeatureLayer and not loaded.isBroken and loaded.name == name and
                same(loaded.dataSource, job["layers"][name]), "Layer file lost source or identity")
        output[name] = basename
    return output


def arcmap(api, job):
    mp = api.mapping
    path = os.path.join(job["output"], "map.mxd")

    def inspect(doc, update):
        frames = mp.ListDataFrames(doc)
        require(len(frames) == 1 and frames[0].name == job["map_frame"] and
                not doc.isDDPEnabled and not mp.ListBrokenDataSources(doc), "Invalid MXD frames/links or DDP")
        frame = frames[0]
        require(frame.rotation == 0 and not mp.ListTableViews(doc, "", frame),
                "Rotated frames and tables are unsupported")
        elements = mp.ListLayoutElements(doc)
        inventory = editable(job, elements, update)
        for item in elements:
            if item.type in ("LEGEND_ELEMENT", "MAPSURROUND_ELEMENT"):
                require(item.parentDataFrameName == frame.name, "Unlinked MXD map surround")
        require((frame.name, "DATAFRAME_ELEMENT") in inventory and frame.elementWidth > 0 and frame.elementHeight > 0,
                "Missing native data frame in layout")
        layers = inspect_layers(api, job, mp.ListLayers(doc, "", frame), frame.spatialReference,
                                bounds(frame.extent), update, False)
        return inventory, layers

    base = mp.MapDocument(job["template"])
    before, _layers = inspect(base, True)
    del _layers
    base.activeView = "PAGE_LAYOUT"
    base.saveACopy(path)
    del base
    reopened = mp.MapDocument(path)
    require(same(reopened.filePath, path), "Not reading the output MXD")
    inventory, layers = inspect(reopened, False)
    require(before == inventory, "Layout inventory changed on reopening MXD")
    styles = layer_files(api, job, layers, False)
    mp.ExportToPNG(reopened, os.path.join(job["output"], "map.png"), "PAGE_LAYOUT", resolution=500)
    mp.ExportToSVG(reopened, os.path.join(job["output"], "map.svg"), "PAGE_LAYOUT",
                   resolution=500, image_quality="BEST", compress_document=False, embed_fonts=False)
    return {"project": "map.mxd", "items": inventory, "style_files": styles}


def pro(api, job):
    path = os.path.join(job["output"], "map.aprx")

    def inspect(layout, update):
        require(not layout.mapSeries, "Map series are unsupported")
        elements = layout.listElements()
        inventory = editable(job, elements, update)
        frames = layout.listElements("MAPFRAME_ELEMENT")
        require(len(frames) == 1 and frames[0].name == job["map_frame"], "Expected the named native map frame")
        frame = frames[0]
        require(frame.visible and frame.elementWidth > 0 and frame.elementHeight > 0 and
                frame.elementRotation == 0 and frame.camera.mode == "MAP" and frame.camera.heading == 0 and
                frame.map.mapType == "MAP" and not frame.map.listTables(), "Unsupported map or frame")
        for item in elements:
            if item.type in ("LEGEND_ELEMENT", "MAPSURROUND_ELEMENT"):
                require(item.mapFrame and item.mapFrame.name == frame.name, "Unlinked APRX map surround")
        layers = inspect_layers(api, job, frame.map.listLayers(), frame.map.spatialReference,
                                bounds(frame.camera.getExtent()), update, True)
        return inventory, layers

    def project_layout(project):
        layouts, maps = project.listLayouts(), project.listMaps()
        require(len(layouts) == 1 and layouts[0].name == job["layout"] and len(maps) == 1 and
                not project.listBrokenDataSources(), "Expected one intact map and the named layout")
        return layouts[0]

    base = api.mp.ArcGISProject(job["template"])
    before, _layers = inspect(project_layout(base), True)
    del _layers
    base.saveACopy(path)
    del base
    reopened = api.mp.ArcGISProject(path)
    require(not reopened.isReadOnly and same(reopened.filePath, path), "Reopened APRX is not editable")
    layout = project_layout(reopened)
    inventory, layers = inspect(layout, False)
    require(inventory == before, "Layout inventory changed on reopening APRX")
    styles = layer_files(api, job, layers, True)
    pagx = os.path.join(job["output"], "layout.pagx")
    layout.exportToPAGX(pagx)
    layout.exportToPNG(os.path.join(job["output"], "map.png"), resolution=500)
    layout.exportToSVG(os.path.join(job["output"], "map.svg"), resolution=500, image_quality="BEST",
                       embed_fonts=False, output_as_image=False, convert_markers=False)
    # Import without reusing maps: a broken PAGX must not borrow a healthy map from the APRX.
    imported = reopened.importDocument(pagx, reuse_existing_maps=False, log_files=False)
    roundtrip, _layers = inspect(imported, False)
    require(roundtrip == inventory, "Layout inventory changed in PAGX")
    # Never save the in-memory imported duplicate layout/map back into the deliverable.
    return {"project": "map.aprx", "layout_file": "layout.pagx", "items": inventory, "style_files": styles}

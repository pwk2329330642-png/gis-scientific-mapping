"""Private native-runtime entry point; no GIS import during discovery/validation."""
from __future__ import print_function, unicode_literals

import json
import os
import struct
import sys
import xml.etree.ElementTree as ET

from contract import require, unique_keys, validate, same, digest


def export_evidence(job):
    with open(os.path.join(job["output"], "map.png"), "rb") as f:
        require(f.read(8) == b"\x89PNG\r\n\x1a\n", "Not a PNG")
        dims, dpi, pixels = None, None, False
        while True:
            length, tag = struct.unpack(">I4s", f.read(8))
            if tag == b"IHDR":
                require(length == 13, "Invalid PNG header")
                dims = struct.unpack(">II", f.read(8))
                f.seek(5, 1)
            elif tag == b"pHYs":
                require(length == 9, "Invalid PNG resolution chunk")
                x, y, unit = struct.unpack(">IIB", f.read(length))
                require(unit == 1, "PNG resolution has no physical units")
                dpi = [x * .0254, y * .0254]
            else:
                pixels = pixels or (tag == b"IDAT" and length > 0)
                f.seek(length, 1)
            require(len(f.read(4)) == 4, "Truncated PNG")
            if tag == b"IEND":
                break
    require(pixels and dims and min(dims) > 0 and dpi and all(abs(v - 500) < 1 for v in dpi),
            "PNG lacks expected dimensions, image data or 500 DPI metadata")
    root = ET.parse(os.path.join(job["output"], "map.svg")).getroot()
    require(root.tag == "{http://www.w3.org/2000/svg}svg", "Not an SVG")
    texts, vectors = [], 0
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        require(tag not in ("image", "foreignObject", "script"), "Raster or non-native SVG content")
        for key, value in node.attrib.items():
            if key.rsplit("}", 1)[-1] == "href":
                require(value.startswith("#"), "External SVG resource")
        if tag == "text":
            texts.append("".join(node.itertext()).strip())
        if tag in ("path", "polygon", "polyline", "circle", "ellipse", "rect", "line"):
            vectors += 1
    require(vectors and all(v in texts for v in job["editable_text"].values()),
            "SVG did not retain vector geometry and configured labels as editable text")
    return {"png_pixels": dims, "png_dpi": dpi, "svg_text_nodes": len(texts), "svg_vector_nodes": vectors}


def main():
    require(sys.argv[1:] == ["--confirmed-desktop-export"], "Use desktop.py; no default native action")
    job = json.load(sys.stdin, object_pairs_hook=unique_keys)
    validate(job)
    require(same(sys.executable, job["interpreter"]), "Worker interpreter differs from approved interpreter")
    qgis = job["backend"] == "qgis"
    if qgis:
        import qgis_native
        app = qgis_native.runtime(job)
    else:
        import esri_native
        api = esri_native.runtime(job)
    try:
        os.mkdir(job["output"])
        marker = os.path.join(job["output"], "INCOMPLETE")
        with open(marker, "wb") as f:
            f.write(b"Not a deliverable. Native export and/or structural checks have not completed.\n")
        if qgis:
            report = qgis_native.run(job)
        else:
            run = esri_native.pro if job["backend"] == "pro" else esri_native.arcmap
            report = run(api, job)
        report["exports"] = export_evidence(job)
    finally:
        if qgis:
            from qgis.core import QgsProject
            QgsProject.instance().clear()
            app.exitQgis()
    report["config"] = job
    report["checks"] = "Native reopen, source/layout/text/style checks and structural export checks completed."
    report["limitations"] = ("Vector-only template profile; designated SVG text retained; no font embedding requested. "
                             "Not a visual QA result. Inspect actual exports before publication.")
    outputs = [report["project"], "map.png", "map.svg"] + list(report["style_files"].values())
    if "layout_file" in report:
        outputs.append(report["layout_file"])
    report["output_sha256"] = {name: digest(os.path.join(job["output"], name)) for name in outputs}
    report["source_sha256"] = {}
    for layer_name, path in job["layers"].items():
        stem = os.path.splitext(path)[0]
        report["source_sha256"][layer_name] = {ext: digest(stem + ext)
                                               for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg")
                                               if os.path.isfile(stem + ext)}
    with open(os.path.join(job["output"], "run.json"), "wb") as f:
        f.write(json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True).encode("ascii"))
    os.remove(marker)
    print("Native reopen and structural export checks completed; visual review still required.")


if __name__ == "__main__":
    main()

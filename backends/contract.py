"""Desktop job contract; standard library only, including on ArcMap Python 2.7."""
from __future__ import unicode_literals

import hashlib
import ntpath
import os
import re

try:
    string_types = (basestring,)
except NameError:
    string_types = (str,)

PRODUCTS = {
    "qgis": ((".qgz",), ("qgis-bin.exe", "qgis-ltr-bin.exe")),
    "arcmap": ((".mxd",), ("arcmap.exe",)),
    "pro": ((".aprx",), ("arcgispro.exe",)),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    return (isinstance(value, string_types) and value.strip() == value and
            bool(value) and not any(ord(ch) < 32 for ch in value))


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key: " + key)
        result[key] = value
    return result


def same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def local_path(path):
    require(text(path) and re.match(r"^[A-Za-z]:[\\/]", path) and
            not re.search(r'[<>:"|?*]', path[2:]) and
            not any(x in (".", "..") for x in re.split(r"[\\/]", path)),
            "Use an absolute local Windows drive path (no URI, wildcard or traversal)")


def validate(job, check_files=True):
    keys = set(("backend", "desktop_requested", "software", "interpreter", "version",
                "template", "sha256", "output", "layout", "map_frame",
                "study_layer", "layers", "editable_text"))
    require(isinstance(job, dict), "Expected a JSON object")
    backend = job.get("backend")
    require(isinstance(backend, string_types) and backend in PRODUCTS, "Unknown desktop backend")
    if backend == "qgis":
        keys.add("qgis_prefix")
    require(keys == set(job), "Missing or unexpected config keys: " +
            ", ".join(sorted(keys.symmetric_difference(job))))
    require(job["desktop_requested"] is True, "An explicit user desktop project request is required")
    for key in ("software", "interpreter", "template", "output"):
        local_path(job[key])
    require(ntpath.basename(job["software"]).lower() in PRODUCTS[backend][1],
            "Expected the selected product's native desktop executable")
    require(re.match(r"^python(?:3(?:\.\d+)?)?\.exe$", ntpath.basename(job["interpreter"]).lower()),
            "Expected an explicit Python executable, not an environment launcher or shell")
    require(os.path.splitext(job["template"])[1].lower() in PRODUCTS[backend][0],
            "Wrong base project extension for backend")
    version = job["version"]
    require(text(version) and re.match(r"^\d+\.\d+(?:\.\d+)?$", version),
            "Supply the exact numeric product version, not a range")
    major, minor = [int(x) for x in version.split(".")[:2]]
    require({"qgis": major == 3 and minor >= 40, "pro": major == 3 and minor >= 3,
             "arcmap": major == 10 and 1 <= minor <= 8}[backend],
            "Unsupported product release (QGIS 3.40+, Pro 3.3+, ArcMap 10.1-10.8.x)")
    for key in ("layout", "map_frame", "study_layer"):
        require(text(job[key]), "Missing or invalid name: " + key)
    require(backend != "arcmap" or job["layout"] == "PAGE_LAYOUT", "ArcMap uses PAGE_LAYOUT")
    for key in ("layers", "editable_text"):
        value = job[key]
        require(isinstance(value, dict) and value and all(text(k) and text(v) for k, v in value.items()),
                key + " must map unique nonempty names to nonempty strings")
    require(job["study_layer"] in job["layers"], "study_layer must name a configured layer")
    for value in job["editable_text"].values():
        require(not any(x in value for x in ("<", ">", "[%", "%]")), "Use plain literal layout text")
    for source in job["layers"].values():
        local_path(source)
        require(source.lower().endswith(".shp"), "Only simple local shapefile layers are supported")
    hashes = job["sha256"]
    require(isinstance(hashes, dict) and set(hashes) == set(("software", "interpreter", "template")) and
            all(text(v) and re.match(r"^[0-9a-fA-F]{64}$", v) for v in hashes.values()),
            "Pin trusted SHA-256 digests for software, interpreter and template")
    if backend == "qgis":
        local_path(job["qgis_prefix"])
    if not check_files:
        return
    require(os.name == "nt", "These adapters target configured Windows desktop installations")
    for key in hashes:
        require(os.path.isfile(job[key]) and digest(job[key]) == hashes[key].lower(),
                "File missing or SHA-256 mismatch: " + key)
    if backend == "qgis":
        require(os.path.isdir(os.path.join(job["qgis_prefix"], "python", "qgis")),
                "Expected the actual QGIS application prefix containing python\\qgis")
    for source in job["layers"].values():
        for ext in (".shp", ".shx", ".dbf", ".prj"):
            require(os.path.isfile(os.path.splitext(source)[0] + ext),
                    "Incomplete shapefile: " + source + " (needs " + ext + ")")
    require(os.path.isdir(os.path.dirname(job["output"])) and not os.path.lexists(job["output"]),
            "Output must be a NEW folder in an existing parent; no overwrite or resume")


def named(objects, get_name):
    result = {}
    for obj in objects:
        name = get_name(obj)
        require(text(name) and name not in result, "Missing or duplicate native object name: " + repr(name))
        result[name] = obj
    return result


def check_extent(frame, source, full):
    """Bounds are (xmin,ymin,xmax,ymax) in the same CRS, unrotated frame."""
    import math
    require(all(not math.isnan(x) and not math.isinf(x) for x in frame + source) and
            frame[0] < frame[2] and frame[1] < frame[3] and
            source[0] <= source[2] and source[1] <= source[3], "Invalid extent")
    tol = max(frame[2] - frame[0], frame[3] - frame[1]) * 1e-8
    if full:
        require(all(frame[i] <= source[i] + tol for i in (0, 1)) and
                all(frame[i] >= source[i] - tol for i in (2, 3)),
                "Study layer is cropped by the authored frame; adjust the template")
    else:
        require(not (source[0] > frame[2] or source[1] > frame[3] or
                     source[2] < frame[0] or source[3] < frame[1]), "Layer is outside the frame")

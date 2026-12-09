"""Read-only input checks and map-plane/geodesic transformations."""
import hashlib
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from affine import Affine
from pyproj import CRS, Geod, Transformer
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds
from shapely import affinity, get_coordinates
from shapely.ops import transform

GEOD = Geod(ellps="WGS84")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(spec, base):
    path = (base / spec["path"]).resolve(strict=True)
    kind = spec["kind"]
    if kind == "raster":
        with rasterio.open(path) as src:
            crs = src.crs
            band = spec.get("band", 1)
            if not 1 <= band <= src.count or src.width * src.height > 32_000_000:
                raise ValueError(f"{path}: invalid band or >32M cells; prepare a regional subset")
            if src.transform.is_degenerate:
                raise ValueError(f"{path}: non-invertible raster transform")
            if not crs:
                raise ValueError(f"{path}: unknown raster CRS; supply authoritative georeferencing")
            a = src.read(band, masked=True).astype("float64").filled(np.nan)
            a = a * src.scales[band-1] + src.offsets[band-1]
            if np.isinf(a).any():
                raise ValueError(f"{path}: infinite samples")
            footprint = [src.transform * p for p in ((0, 0), (src.width, 0),
                                                       (src.width, src.height), (0, src.height))]
            from shapely.geometry import Polygon
            item = dict(values=a, transform=src.transform, footprint=Polygon(footprint),
                        native_unit=src.units[band-1], nodata=str(src.nodatavals[band-1]),
                        bounds=tuple(src.bounds))
    elif kind in ("point", "line", "polygon"):
        frame = gpd.read_file(path, layer=spec.get("layer"), engine="pyogrio")
        crs = frame.crs
        if not crs:
            raise ValueError(f"{path}: unknown vector CRS; do not infer from coordinates")
        if (frame.empty or frame.geometry.isna().any() or frame.geometry.is_empty.any()
                or not frame.is_valid.all() or not np.isfinite(get_coordinates(frame.geometry)).all()):
            raise ValueError(f"{path}: empty, invalid or non-finite geometry")
        types = {"point": ["Point", "MultiPoint"], "line": ["LineString", "MultiLineString"],
                 "polygon": ["Polygon", "MultiPolygon"]}
        if not frame.geom_type.isin(types[kind]).all():
            raise ValueError(f"{path}: geometry types do not match {kind}")
        for field in [spec.get(k) for k in ("field", "label", "priority")]:
            if field and field not in frame.columns:
                raise ValueError(f"{path}: missing field {field}")
        item = dict(frame=frame, values=frame[spec["field"]].to_numpy() if "field" in spec else [],
                    bounds=tuple(frame.total_bounds), native_unit=None)
    else:
        raise ValueError(f"Unknown layer kind: {kind}")
    west, south, east, north = transform_bounds(crs, "EPSG:4326", *item["bounds"], densify_pts=41)
    if (not np.isfinite([west, south, east, north]).all() or west > east or east-west > 180
            or west < -180 or east > 180 or south < -90 or north > 90 or north < south):
        raise ValueError(f"{path}: unbounded/antimeridian footprint; split or reproject explicitly")
    return dict(item, crs=CRS(crs), path=path, ll=(west, south, east, north), spec=spec)


def union_bounds(bounds):
    a = np.array(list(bounds))
    return (a[:, 0].min(), a[:, 1].min(), a[:, 2].max(), a[:, 3].max())


class Plane:
    def __init__(self, crs, rotation=0):
        self.crs = CRS(crs)
        if not self.crs.is_projected:
            raise ValueError("Choose a projected display CRS with known linear units")
        self.to_ll = Transformer.from_crs(self.crs, 4326, always_xy=True)
        self.from_ll = Transformer.from_crs(4326, self.crs, always_xy=True)
        self.rotation = float(rotation)
        self.turn = Affine.rotation(self.rotation)
        self.m_per_unit = self.crs.axis_info[0].unit_conversion_factor
        if not np.isfinite([self.m_per_unit, self.rotation]).all() or self.m_per_unit <= 0:
            raise ValueError("Invalid plane units or rotation")

    def ll(self, x, y):
        return self.to_ll.transform(*((~self.turn) * (x, y)), errcheck=True)

    def xy(self, lon, lat):
        return self.turn * self.from_ll.transform(lon, lat, errcheck=True)

    def north(self, x, y):
        lon, lat = self.ll(x, y)
        lon2, lat2, _ = GEOD.fwd(lon, lat, 0, 100)
        xx, yy = self.xy(lon2, lat2)
        return math.atan2(xx-x, yy-y)

    def distance(self, x, y, width):
        return GEOD.inv(*self.ll(x, y), *self.ll(x+width, y))[2]

    def scale(self, x, y, maxwidth, multiples=(1, 2, 5)):
        distance = self.distance(x, y, maxwidth)
        power = 10 ** math.floor(math.log10(distance))
        target = max(n * power for n in multiples if n * power <= distance)
        lo, hi = 0., maxwidth
        for _ in range(45):
            mid = (lo + hi) / 2
            if self.distance(x, y, mid) < target:
                lo = mid
            else:
                hi = mid
        return target, (lo+hi)/2


def choose_plane(items, config):
    w, s, e, n = union_bounds(x["ll"] for x in items)
    legal = config.get("boundary_review", {})
    if w < 135.2 and e > 73.4 and s < 53.7 and n > 3.5:
        if not all(legal.get(k) for k in ("source", "decision", "reviewer")):
            raise ValueError("Possible China coverage (conservative bbox): require boundary_review "
                             "with authoritative source, applicability decision, reviewer and applicable mark")
        if legal.get("mark_required", True) and not legal.get("mark"):
            raise ValueError("Applicable legal map mark is missing")
    crs = config.get("crs")
    if not crs:
        if e-w > 6 or n-s > 8 or s < -80 or n > 84:
            raise ValueError("Auto UTM is regional only; choose an appropriate projected CRS")
        zone = min(60, max(1, math.floor(((w+e)/2+180)/6)+1))
        crs = (32600 if n+s >= 0 else 32700) + zone
    plane=Plane(crs, config.get("rotation_deg", 0))
    area=plane.crs.area_of_use
    if area and area.west<=area.east and not (
            area.west<=w and e<=area.east and area.south<=s and n<=area.north
            ) and not config.get("projection_justification"):
        raise ValueError("Outside published projection area of use: choose an appropriate CRS or give projection_justification")
    return plane


def project(item, plane):
    if "frame" in item:
        f = item["frame"].to_crs(plane.crs)
        f.geometry = f.geometry.rotate(plane.rotation, origin=(0, 0))
        if not np.isfinite(get_coordinates(f.geometry)).all() or not f.is_valid.all():
            raise ValueError(f"Projection invalid for {item['path']}")
        item.update(projected=f, extent=tuple(f.total_bounds))
    else:
        tx = Transformer.from_crs(item["crs"], plane.crs, always_xy=True)
        poly = item["footprint"]
        dense = poly.segmentize(max(poly.bounds[2]-poly.bounds[0], poly.bounds[3]-poly.bounds[1])/128)
        shape = affinity.rotate(transform(tx.transform, dense), plane.rotation, origin=(0, 0))
        if not shape.is_valid or not np.isfinite(shape.bounds).all():
            raise ValueError(f"Unrepresentable raster footprint {item['path']}")
        item.update(extent=shape.bounds, shape=shape)


def padded(bounds, margin=.07):
    x, y, X, Y = bounds
    span = max(X-x, Y-y)
    if span <= 0:
        raise ValueError("Single coincident location: supply a non-degenerate context feature/extent")
    dx, dy = max(X-x, span*.18), max(Y-y, span*.18)
    return ((x+X)/2-dx*(.5+margin), (y+Y)/2-dy*(.5+margin),
            (x+X)/2+dx*(.5+margin), (y+Y)/2+dy*(.5+margin))


def fit_bounds(bounds, aspect):
    x, y, X, Y = bounds
    dx, dy = max(X-x, (Y-y)*aspect), max(Y-y, (X-x)/aspect)
    return ((x+X-dx)/2, (y+Y-dy)/2, (x+X+dx)/2, (y+Y+dy)/2)


def warp(item, plane, bounds, width, height):
    x, y, X, Y = bounds
    grid = Affine.translation(x, Y)*Affine.scale((X-x)/width, -(Y-y)/height)
    out = np.full((height, width), np.nan, "float64")
    reproject(item["values"], out, src_transform=item["transform"], src_crs=item["crs"],
              dst_transform=(~plane.turn)*grid, dst_crs=plane.crs, src_nodata=np.nan,
              dst_nodata=np.nan, resampling=Resampling.nearest)
    return out, grid

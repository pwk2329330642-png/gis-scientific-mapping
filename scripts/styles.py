"""Fit one style to the full population of every comparable variable."""
import matplotlib as mpl
from matplotlib import colors as mc
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.path import Path
from matplotlib import patheffects
import numpy as np
import pandas as pd


def key(value):
    if pd.isna(value):
        return None
    if isinstance(value, (np.number, int, float)) and float(value).is_integer():
        return str(int(value))
    return str(value)


def palette_score(rgb, sem):
    rgb = np.asarray(rgb)[:, :3]
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055)/1.055)**2.4)
    lum = linear @ [.2126, .7152, .0722]
    proxy = linear @ np.array([[.37, .28, 0], [.86, .67, .04], [-.23, .05, .96]])
    pairs = ([(i, j) for i in range(len(rgb)) for j in range(i)]
             if sem == "categorical" else [(i, i-1) for i in range(1, len(rgb))])
    if not pairs:
        return 0.
    sep = min(np.linalg.norm(proxy[i]-proxy[j]) for i, j in pairs)
    gray = min(abs(lum[i]-lum[j]) for i, j in pairs)
    score = float(sep + gray)
    if sem in ("continuous", "graded"):
        score += abs(lum[-1]-lum[0]) - np.abs(np.diff(lum)).sum() + abs(lum[-1]-lum[0])
    return score


class Style:
    def __init__(self, spec, layers):
        self.spec = spec
        kinds={item["spec"]["kind"] for item in layers}
        if len(kinds)!=1:
            raise ValueError(f"{spec['name']}: each style needs source layers of one symbol geometry")
        self.kind=kinds.pop()
        self.sem = spec["semantics"]
        self.unit = spec.get("unit", "")
        self.title = spec["name"] + (f" ({self.unit})" if self.unit else "")
        self.alpha = float(spec.get("alpha",1))
        if not 0 < self.alpha <= 1:
            raise ValueError(f"{self.title}: alpha must be greater than zero and at most one")
        self.marker = spec.get("marker","o")
        if "marker_vertices" in spec:
            pts=np.asarray(spec["marker_vertices"],float)
            if pts.ndim!=2 or pts.shape[1]!=2 or len(pts)<3 or not np.isfinite(pts).all():
                raise ValueError("marker_vertices must be an original polygon of finite XY vertices")
            self.marker=Path(np.vstack([pts,pts[0]]),closed=True)
        self.missing = spec.get("nodata_color", "#cfcfcf")
        self.entries = []
        self.report = {"name": spec["name"], "unit": self.unit, "semantics": self.sem,
                       "rationale": spec.get("rationale", ""), "kind": self.kind}
        if self.sem == "symbol":
            if self.kind == "raster" or any("field" in l["spec"] for l in layers):
                raise ValueError("Constant symbol is a vector style without an attribute field")
            self.color = spec.get("color", "#414141")
            self.entries = [(self.title, self.color, "")]
            return
        if any(self.kind != "raster" and "field" not in l["spec"] for l in layers):
            raise ValueError(f"{self.title}: thematic vector requires a field")
        if any(l["native_unit"] and l["native_unit"] != self.unit for l in layers):
            raise ValueError(f"{self.title}: input band unit differs; convert explicitly")
        values = np.concatenate([np.ravel(l["values"]) for l in layers])
        null = pd.isna(values)
        self.has_null = bool(null.any())
        self.report["has_missing_values"] = self.has_null
        values = values[~null]
        if not len(values):
            raise ValueError(f"{self.title}: no observed values across panels")
        if self.sem == "categorical":
            present = sorted({key(v) for v in pd.unique(values)})
            self.keys = list(map(str, spec.get("categories", present)))
            if set(present)-set(self.keys) or len(self.keys) != len(set(self.keys)):
                raise ValueError(f"{self.title}: unknown or duplicate category")
            self.report["absent_by_layer"] = [
                sorted(set(self.keys)-{key(v) for v in pd.unique(l["values"].ravel())})
                for l in layers]
            default = ["tab10", "Set2", "Dark2", "Paired"]
            n = len(self.keys)
        elif self.sem in ("continuous", "diverging", "cyclic", "graded"):
            nums = values.astype(float)
            if not np.isfinite(nums).all():
                raise ValueError(f"{self.title}: non-finite numeric values")
            low, high = map(float, spec.get("range", [nums.min(), nums.max()]))
            if self.sem == "diverging":
                center = float(spec["center"])
                if "range" not in spec:
                    d = max(abs(low-center), abs(high-center))
                    low, high = center-d, center+d
                self.norm = mc.TwoSlopeNorm(center, low, high)
            else:
                self.norm = mc.Normalize(low, high)
            if low >= high or nums.min() < low or nums.max() > high:
                raise ValueError(f"{self.title}: range must be nonconstant and include all values")
            if self.sem == "cyclic" and "range" not in spec:
                raise ValueError("Cyclic variable needs an explicit full-period range")
            self.report.update(range=[low, high], observed=[float(nums.min()), float(nums.max())])
            if self.sem!="graded":
                middle=float(self.norm.inverse(.5))
                self.report["legend_ticks"]=[low,middle,high]
                self.legend_orientation=spec.get("legend_orientation","auto")
                if self.legend_orientation not in ("auto","horizontal","vertical"):
                    raise ValueError(f"{self.title}: legend_orientation must be auto, horizontal or vertical")
            if self.sem == "graded":
                n = int(spec.get("classes", 5))
                method = spec.get("method", "quantile")
                if not 2 <= n <= 16:
                    raise ValueError("Use 2-16 readable classes")
                if method == "quantile":
                    edges = np.unique(np.quantile(nums, np.linspace(0, 1, n+1)))
                    edges[0], edges[-1] = low, high
                elif method == "equal":
                    edges = np.linspace(low, high, n+1)
                elif method == "thresholds":
                    edges = np.asarray(spec["breaks"], float)
                else:
                    raise ValueError(f"Unknown classification method {method}")
                if (len(edges) < 2 or not np.isfinite(edges).all() or np.any(np.diff(edges) <= 0)
                        or edges[0] != low or edges[-1] != high):
                    raise ValueError("Breaks must be increasing and cover the configured range")
                self.edges = edges
                n = len(edges)-1
                self.report.update(breaks=edges.tolist(), method=method,
                                   interval="left closed; final upper limit included")
            else:
                n = 9
            default = {"diverging": ["BrBG", "PuOr", "RdBu"], "cyclic": ["twilight", "twilight_shifted"]
                       }.get(self.sem, ["cividis", "viridis", "magma", "Blues"])
        else:
            raise ValueError(f"Unknown semantics {self.sem}")
        if "colors" in spec:
            colors = list(map(mc.to_rgba, spec["colors"]))
            if self.sem in ("categorical", "graded") and len(colors) != n:
                raise ValueError("Specify exactly one color per class")
            self.cmap = mc.LinearSegmentedColormap.from_list("specified", colors) if len(colors)>1 else mc.ListedColormap(colors)
            choice = "explicit"
            score = palette_score(colors, self.sem)
        else:
            choices = []
            for name in spec.get("candidates", default):
                cmap = mpl.colormaps[name]
                if self.sem == "categorical" and cmap.N < n:
                    continue
                rgb = cmap(np.linspace(0, 1, n))
                choices.append((palette_score(rgb, self.sem), name, cmap, rgb))
            if not choices:
                raise ValueError("No suitable palette; specify a verified class palette")
            score, choice, self.cmap, colors = max(choices, key=lambda x:x[0])
        self.report.update(palette=choice, screening_score=score,
                           colors=[mc.to_hex(c) for c in colors])
        self.colors = [mc.to_hex(c) for c in colors]
        if self.sem == "categorical":
            self.entries = [(spec.get("names", {}).get(k, k), c, spec.get("hatches", {}).get(k, ""))
                            for k, c in zip(self.keys, self.colors)]
        if self.sem == "graded":
            self.entries = [(f"[{a:g}, {b:g}{']' if i == n-1 else ')'}", self.colors[i], "")
                            for i,(a,b) in enumerate(zip(self.edges, self.edges[1:]))]

    def index(self, values):
        idx = np.searchsorted(self.edges, values, side="right")-1
        return np.clip(idx, 0, len(self.colors)-1)

    def paint(self, value):
        if self.sem == "symbol":
            return self.color, ""
        if pd.isna(value):
            return self.missing, ""
        if self.sem == "categorical":
            i = self.keys.index(key(value))
            return self.entries[i][1:]
        if self.sem == "graded":
            return self.colors[self.index(float(value))], ""
        return self.cmap(self.norm(float(value))), ""

    def image(self, data):
        ok = np.isfinite(data)
        if self.sem == "graded":
            rgba = np.asarray([mc.to_rgba(c) for c in self.colors])[self.index(data)]
        elif self.sem == "categorical":
            if self.spec.get("hatches"):
                raise ValueError("Hatched raster classes require a vectorized input")
            rgba = np.zeros((*data.shape, 4))
            for k, c in zip(self.keys, self.colors):
                rgba[data == float(k)] = mc.to_rgba(c)
        else:
            rgba = self.cmap(self.norm(data))
        rgba[~ok] = mc.to_rgba(self.missing)
        return rgba

    def casing(self):
        if self.spec.get("halo_width"):
            return [patheffects.withStroke(linewidth=self.spec["halo_width"],
                                           foreground=self.spec.get("halo_color","white"))]
        return []

    def handle(self, color, hatch):
        s = self.spec
        if self.kind == "point":
            return Line2D([], [], linestyle="none", marker=self.marker, markerfacecolor=color,alpha=self.alpha,
                          markeredgecolor=s.get("edge",".15"), markeredgewidth=s.get("linewidth",.45),
                          markersize=s.get("size",4.8))
        if self.kind == "line":
            return Line2D([], [], color=color, linewidth=s.get("linewidth",1.),alpha=self.alpha,
                          linestyle=s.get("linestyle","-"),path_effects=self.casing())
        return Patch(facecolor=color, edgecolor=s.get("edge",".25"), linewidth=s.get("linewidth",.5),alpha=self.alpha,
                     hatch=hatch,path_effects=self.casing())

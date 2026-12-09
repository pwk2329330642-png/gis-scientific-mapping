"""Reopen both final artifacts; fail closed on structural or geographic mismatches."""
import base64
import io
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageStat
from resvg_py import svg_to_bytes
from shapely import box

from layout import LEGEND_CORNERS
from spatial import GEOD

SVG="{http://www.w3.org/2000/svg}"
LINK="{http://www.w3.org/1999/xlink}href"


def ensure(ok, message):
    if not ok:
        raise ValueError(f"QA failed: {message}")


def matrix(value):
    mat=np.eye(3)
    for op,args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)",value):
        a=[float(v) for v in re.split(r"[\s,]+",args.strip())]
        t=np.eye(3)
        if op=="matrix":
            t[:2]=np.array(a).reshape(3,2).T
        elif op=="scale":
            t[0,0],t[1,1]=a[0],a[-1]
        elif op=="translate":
            t[0,2],t[1,2]=a[0],a[1] if len(a)>1 else 0
        elif op=="rotate" and len(a)==1:
            c,s=math.cos(math.radians(a[0])),math.sin(math.radians(a[0]))
            t[:2,:2]=[[c,-s],[s,c]]
        else:
            raise ValueError(f"Unverified SVG transform {op}({args})")
        mat=mat@t
    return mat


def image_dpis(root):
    dpis=[]
    def walk(el,transform):
        if el.tag==SVG+"image" or any(n.tag==SVG+"image" for n in el.iter() if n is not el):
            transform=transform@matrix(el.get("transform",""))
        if el.tag==SVG+"image":
            href=el.get(LINK,el.get("href",""))
            ensure(href.startswith("data:image/png;base64,"),"external/non-PNG SVG image")
            with Image.open(io.BytesIO(base64.b64decode(href.split(",",1)[1]))) as im:
                im.load()
                w,h=im.size
            px_pt=float(el.get("width"))*np.linalg.norm(transform[:2,0])
            py_pt=float(el.get("height"))*np.linalg.norm(transform[:2,1])
            dpis.append([w*72/px_pt,h*72/py_pt])
        for ch in el:
            walk(ch,transform)
    walk(root,np.eye(3))
    return dpis


def region_checks(report, plane):
    frames=[]
    north_count=0
    for panel in report["panels"]:
        bounds=panel["extent"]
        frame=box(*panel["bbox_pt"])
        ensure(all(box(*bounds).buffer(1e-6).covers(box(*ext))
                   for ext in panel["source_extents"]), "incomplete source extent")
        for side,info in panel["graticule"].items():
            count=len(info["ticks"])
            ensure(2<=count<=4,"expected 2-4 geographic ticks per edge")
            ensure(len(info["labels"])==(count if info["label"] else 0),"missing or redundant labels")
            fractions=sorted(t[0] for t in info["ticks"])
            ensure(all(abs(f-(i+.5)/count)<=.120001/count for i,f in enumerate(fractions)),
                   "geographic ticks exceed the space-around envelope")
            for f,_,value in info["ticks"]:
                x,y,X,Y=bounds
                p=(x+(X-x)*f, y if side=="bottom" else Y) if side in ("bottom","top") else (
                    x if side=="left" else X, y+(Y-y)*f)
                ensure(abs(plane.ll(*p)[int(info["axis"]=="lat")]-value)<2e-7,"geographic tick value")
        g=panel["graticule"]
        ensure(sum(g[s]["label"] for s in ("top","bottom"))==1
               and sum(g[s]["label"] for s in ("left","right"))==int(not panel["latitude_labels_shared"]),
               "tick sides")
        for leg in report["legend_boxes_pt"]:
            ensure(not frame.intersects(box(*leg)), "legend inside map")
        internal=[legend for legend in report["inside_legends"] if legend["panel"]==panel["id"]]
        ensure(len(internal)<=1,"split legend groups in one map")
        for legend in internal:
            ensure(legend["anchor"] in LEGEND_CORNERS,"in-frame legend is not in a permitted corner")
            ensure(legend["styles"]==panel["legend_styles"],"in-frame legend omits styles from its map")
            rect=box(*legend["bbox_pt"])
            ensure(frame.contains_properly(rect),"in-frame legend outside owning map")
            ensure(not any(rect.intersects(box(*tool["bbox_pt"])) for tool in panel["furniture"].values()),
                   "legend overlaps furniture")
        if panel["locator"]:
            loc=panel["locator"]
            ensure(loc["extent"]==report["panels"][loc["panel"]-1]["extent"],"locator does not match child view")
            ensure(box(*bounds).contains_properly(box(*loc["extent"])),"locator rectangle clipped")
        for name,info in panel["furniture"].items():
            ensure(info["white_padding_pt"]==5,"furniture white backing padding")
            if info["placement"]=="inside":
                ensure(frame.contains_properly(box(*info["bbox_pt"])),"furniture is not within frame")
            if name=="scale":
                l1,l2=info["reference_lonlat"],info["endpoint_lonlat"]
                ensure(abs(GEOD.inv(*l1,*l2)[2]-info["metres"])<.02,"scale ground distance")
            else:
                north_count+=1
                x,y=plane.xy(*info["reference_lonlat"])
                theta=math.radians(info["clockwise_from_page_up_deg"])
                az=GEOD.inv(*info["reference_lonlat"],*plane.ll(x+math.sin(theta),y+math.cos(theta)))[0]
                ensure(abs((az+180)%360-180)<.02,"geodetic north")
        frames.append(frame)
    ensure(north_count==1,"expected one true-north arrow per plate")
    ensure(not any(a.intersects(b) for i,a in enumerate(frames) for b in frames[:i]),"map overlap")
    if "shared_footer" in report:
        strip=report["shared_footer"]
        keys=[box(*r) for r in report["legend_boxes_pt"]]
        tools=[box(*v["bbox_pt"]) for v in report["panels"][-1]["furniture"].values()
               if v.get("shared_footer")]
        blocks=tools+keys
        ensure(all(b.bounds[3]<min(f.bounds[1] for f in frames) for b in blocks),"footer not below maps")
        ensure(not any(b.intersects(a) for i,b in enumerate(blocks) for a in blocks[:i]),"footer blocks overlap")
        centers=[b.centroid.y for b in tools]
        if strip["layout"]=="inline":
            centers.append((min(b.bounds[1] for b in keys)+max(b.bounds[3] for b in keys))/2)
            if strip["legend_group_rows"]==1:
                centers.extend(b.centroid.y for b in keys)
        ensure(all(abs(c-strip["center_y_pt"])<.1 for c in centers),"footer centerlines differ")


def reopen(folder, report, paths):
    with Image.open(folder/"map.png") as im:
        im.load()
        size=im.size
        dpi=im.info.get("dpi",(0,0))
        expected=[n*500/72 for n in report["physical_pt"]]
        ensure(all(abs(a-b)<=1 for a,b in zip(size,expected)), "PNG final physical size")
        ensure(all(abs(d-500)<.05 for d in dpi),"PNG DPI metadata")
        png=im.convert("RGB")
        png.thumbnail((1100,850),Image.Resampling.LANCZOS)
    root=ET.parse(folder/"map.svg").getroot()
    ensure(all(abs(float(root.get(k).removesuffix("pt"))-v)<1e-4 for k,v in
               zip(("width","height"),report["physical_pt"])),"SVG physical page")
    words=list(root.iter(SVG+"text"))
    ensure(words and list(root.iter(SVG+"path")),"editable SVG text and paths")
    for t in words:
        ensure("Times New Roman" in t.get("style","") and "SimSun" in t.get("style",""),
               "SVG font declaration missing")
    for p in report["panels"]:
        gids=[(p["id"],1.)]
        if p.get("inset"):
            gids.append(("inset-"+p["id"],.75))
        for gid,weight in gids:
            for side in ("left","right","top","bottom"):
                node=root.find(f".//*[@id='{gid}-frame-{side}']/{SVG}path")
                ensure(node is not None, f"missing {gid} frame")
                props=dict(s.strip().split(": ",1) for s in node.get("style","").split(";") if s.strip())
                ensure(props.get("stroke")=="#000000" and float(props.get("stroke-width",1))==weight,
                       f"{gid} incorrect physical frame width/color")
    dpis=image_dpis(root)
    ensure(all(min(d)>=500 for d in dpis),"embedded bitmap under 500 DPI")
    with Image.open(io.BytesIO(svg_to_bytes(svg_path=str(folder/"map.svg"),width=png.width,dpi=72,
                              font_files=paths,skip_system_fonts=True))) as im:
        rgba=im.convert("RGBA")
        svg=Image.new("RGB",rgba.size,"white")
        svg.paste(rgba,mask=rgba.getchannel("A"))
    ensure(abs(svg.height-png.height)<=2,"reopened SVG aspect ratio")
    svg=svg.resize(png.size,Image.Resampling.LANCZOS)
    for img in (png,svg):
        ensure(ImageStat.Stat(img.convert("L")).stddev[0]>9,"empty or near-blank export")
    mae=float(np.mean(ImageStat.Stat(ImageChops.difference(png,svg)).mean))
    ensure(mae<12,"PNG and independently rendered SVG disagree materially")
    preview=Image.new("RGB",(png.width*2+8,png.height),"#eeeeee")
    preview.paste(png,(0,0));preview.paste(svg,(png.width+8,0))
    preview.save(folder/"reopened.png")
    return {"png_px":size,"png_dpi":dpi,"svg_text_nodes":len(words),
            "embedded_raster_dpi":dpis,"rgb_mean_absolute_error":mae,
            "preview":"reopened.png: PNG left, independently rendered SVG right",
            "visual_review":"Inspect preview and full-size originals; automatic agreement is not human approval."}

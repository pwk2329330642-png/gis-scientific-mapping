"""Usage: python scripts/render.py CONFIG.json OUTPUT_DIRECTORY [--replace]."""
import argparse
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import tempfile

from layout import (NORTH_CORNERS, OTHER_SPOTS, SCALE_CORNERS, bb, draw_ticks, furniture,
                    furniture_slot, inside_legends, labels, legend_height, legends, place_legends, shared_footer,
                    setup, text, tick_plan, validate_chars)
import matplotlib.pyplot as plt
from matplotlib.text import Text
import numpy as np
from shapely import box

from layers import OutsideInset, axes, display_geom, inset, raster, vector
from spatial import choose_plane, digest, fit_bounds, load, padded, project, union_bounds
from styles import Style
from verify import ensure, region_checks, reopen

ROOT=Path(__file__).resolve().parents[1]
OUTPUTS=("map.png","map.svg","reopened.png","qa.json")


def build(config,items,styles,plane,fonts,external,reserved=None,strip_height=None,
          outside_keys=None,replans=0):
    if replans>10:
        raise ValueError("Accessory layout did not settle; increase the physical map size")
    panels=config["panels"]
    cols=int(config.get("columns",len(panels)))
    if not 1<=cols<=len(panels)<=26:
        raise ValueError("Expected 1-26 independent panels and a valid column count")
    rows=math.ceil(len(panels)/cols)
    width=float(config.get("width_mm",180))*72/25.4
    extents=[]
    locators={}
    for i,p in enumerate(panels):
        if "extent" in p:
            extent=tuple(map(float,p["extent"]))
            if len(extent)!=4 or not np.isfinite(extent).all() or extent[0]>=extent[2] or extent[1]>=extent[3]:
                raise ValueError("Panel extent must be finite, in display coordinates and non-degenerate")
        else:
            extent=union_bounds(items[k]["extent"] for k in p["layers"])
            extent=padded(extent,config.get("margin",.085))
        view_pad=np.asarray(p.get("view_padding",config.get("view_padding",[0]*4)),dtype=float)
        if view_pad.shape!=(4,) or not np.isfinite(view_pad).all() or (view_pad<0).any():
            raise ValueError("view_padding needs four non-negative fractions: left, bottom, right, top")
        x,y,X,Y=extent
        extents.append(tuple(np.array(extent)+view_pad*np.array([x-X,y-Y,X-x,Y-y])))
        if "locator" in p:
            loc=p["locator"]
            target=loc["panel"]-1
            if target==i or not 0<=target<len(panels) or "locator" in panels[target]:
                raise ValueError("Locator must reference a different child panel with no locator of its own")
            locators[i]=(target,loc["style"])
    if config.get("common_extent",len(panels)>1):
        extents=[union_bounds(extents)]*len(panels)
    fig=plt.figure(figsize=(width/72,4),dpi=72)
    try:
        panel_styles=[{items[k]["spec"]["style"] for k in p["layers"]+p.get("inset",{}).get("layers",[])}
                      for p in panels]
        for i,(_,style_key) in locators.items():
            panel_styles[i].add(style_key)
        ordered=dict.fromkeys(items[k]["spec"]["style"] for p in panels for k in
                              p["layers"]+p.get("inset",{}).get("layers",[]))
        ordered.update(dict.fromkeys(k for _,k in locators.values()))
        shown={k:styles[k] for k in ordered if styles[k].spec.get("legend",True)}
        if outside_keys is None:
            outside_keys=tuple(shown)
        keys=[shown[k] for k in outside_keys]
        groups=legends(fig,keys,width) if strip_height is None else []
        legal=config.get("boundary_review",{}).get("mark","")
        bottom=7+(15 if legal else 0)
        base=bottom+(legend_height(groups) if strip_height is None else strip_height)
        # Measure actual tick typography; vertical strings rotate, so tick offset
        # uses glyph height rather than unrotated string length.
        sample=text(fig,0,0,"123°45′30″W")
        glyph_height=bb(sample,fig).bounds[3]-bb(sample,fig).bounds[1]
        sample.remove()
        gutter=math.ceil(glyph_height)+10
        side=8+gutter
        gap=gutter+5 if cols>=3 else 13
        sidebar=max((p.get("inset",{}).get("width_pt",78)+gutter+6 for p in panels if "inset" in p),
                    default=0) if external else 0
        panel_w=(width-2*side-(cols-1)*gap)/cols-sidebar
        if panel_w<105:
            raise ValueError("Map too narrow at final size; increase width or reduce column count")
        ratio=config.get("panel_aspect",float(np.median([(b[2]-b[0])/(b[3]-b[1]) for b in extents])))
        if ratio<=0:
            raise ValueError("Invalid panel aspect")
        row_gap=10
        footers=reserved if reserved is not None else [0]*rows
        tops=[gutter if r==0 and rows>1 else 6 for r in range(rows)]
        bottoms=[6 if r==0 and rows>1 else gutter for r in range(rows)]
        overhead=base+sum(footers)+sum(tops)+sum(bottoms)+(rows-1)*row_gap+7
        panel_h=panel_w/ratio
        if "height_mm" in config:
            panel_h=(float(config["height_mm"])*72/25.4-overhead)/rows
        if panel_h<75:
            raise ValueError("Map too short at final size; increase page height")
        height=overhead+panel_h*rows
        if max(width,height)>1250 or width*height>700000:
            raise ValueError("Final page too large for this in-memory exporter; split into plates")
        fig.set_size_inches(width/72,height/72)
        if legal:
            text(fig,width/2,8,legal,fontsize=9)
        leg_boxes=place_legends(fig,groups,bottom)
        occupied=list(leg_boxes)
        report={"physical_pt":[width,height],"display_crs":plane.crs.to_string(),
                "rotation_deg":plane.rotation,"legend_boxes_pt":[r.bounds for r in leg_boxes],
                "panels":[]}
        pending=[]
        legend_masks=[]
        fitted=[fit_bounds(e,panel_w/panel_h) for e in extents]
        for i,(target,_) in locators.items():
            x,y,X,Y=fitted[target]
            # Stroke breathing room in the overview, even when its own layers are smaller.
            fitted[i]=fit_bounds(union_bounds([fitted[i],padded((x,y,X,Y),.16)]),panel_w/panel_h)
        for i,p in enumerate(panels):
            row,col=divmod(i,cols)
            x=side+col*(gap+panel_w+sidebar)
            y=height-7-sum(tops[:row+1])-sum(bottoms[:row])-sum(footers[:row])-panel_h*(row+1)-row*row_gap
            rect=(x,y,x+panel_w,y+panel_h)
            bounds=fitted[i]
            gid=f"panel-{i+1}"
            ax=axes(fig,rect,bounds,1,gid)
            core,requests=[],[]
            legend_masks.append([])
            for j,k in enumerate(p["layers"]):
                item=items[k]
                style=styles[item["spec"]["style"]]
                g,l=(vector(ax,item,style,j+1) if "projected" in item
                     else raster(ax,item,style,plane,j+1,legend_masks[i]))
                core.extend(g)
                requests.extend(l)
            locator=None
            if i in locators:
                target,style_key=locators[i]
                child=fitted[target]
                style=styles[style_key]
                path=box(*child).boundary
                stroke=style.spec.get("linewidth",1)
                ax.plot(*path.xy,color=style.color,linewidth=stroke,
                        linestyle=style.spec.get("linestyle","-"),path_effects=style.casing(),
                        gid=f"{gid}-locator",zorder=len(p["layers"])+1)
                core.append(display_geom(ax,path).buffer(max(stroke,style.spec.get("halo_width",0))/2+.5))
                locator={"panel":target+1,"extent":child}
            horizontal="top" if row==0 and rows>1 else "bottom"
            row_extents=fitted[row*cols:(row+1)*cols]
            equal_row=all(np.allclose(e,bounds,atol=1e-8,rtol=0) for e in row_extents)
            vertical="right" if col>0 and col==len(row_extents)-1 else "left"
            sides=(horizontal,) if equal_row and 0<col<len(row_extents)-1 else (horizontal,vertical)
            plan=tick_plan(fig,plane,bounds,panel_w,panel_h,sides)
            draw_ticks(fig,ax,plan,occupied)
            if len(panels)>1:
                letter=text(fig,x+4,y+panel_h-3,f"({chr(97+i)})",va="top",ha="left",
                            fontsize=13,fontweight="bold")
                b=bb(letter,fig,1)
                if any(b.intersects(g) for g in core):
                    raise ValueError("Panel letter touches a core feature: expand margin or panel size")
                occupied.append(b)
            x0,y0,x1,y1=bounds
            samples=[plane.distance(x0,refy,x1-x0) for refy in (y0,(y0+y1)/2,y1)]
            info={"id":gid,"caption_key":p.get("caption_key",""),"extent":bounds,"bbox_pt":rect,
                  "geodesic_frame_width_m_south_middle_north_page":samples,
                  "frame_pt":1,"graticule":plan,"layers":p["layers"],
                  "legend_styles":[k for k in shown if k in panel_styles[i]],
                  "source_extents":[items[k]["extent"] for k in p["layers"]
                                    if not items[k]["spec"].get("allow_crop",False)],
                  "latitude_labels_shared":len(sides)==1,
                  "locator":locator,
                  "labels":labels(fig,ax,requests,core,occupied)}
            report["panels"].append(info)
            pending.append((ax,core,(x,y-bottoms[row]-footers[row],x+panel_w,y-bottoms[row]),info,p))
        # Place insets first so furniture has complete collision information.
        for ax,core,_,info,p in pending:
            info["furniture"]={}
            if "inset" in p:
                spot=(ax.bbox.x1+gutter+5,ax.bbox.y0+3) if external else None
                info["inset"]=inset(fig,ax,p["inset"],items,styles,core,occupied,spot)

        north_order=list(range(len(pending)))
        if "north_panel" in config:
            first=int(config["north_panel"])-1
            if first not in north_order:
                raise ValueError("north_panel must be a valid one-based panel index")
            north_order.remove(first)
            north_order.insert(0,first)
        north=None
        for anchors in (NORTH_CORNERS, tuple((fx,.98) for fx in (.09,.91,.17,.83,.33,.67,.5))):
            for i in north_order:
                ax,core,_,info,_=pending[i]
                slot=furniture_slot(fig,ax,plane,"north",core,occupied,anchors)
                if slot:
                    info["furniture"]["north"]=furniture(fig,ax,plane,occupied,"north",slot)
                    north=i
                    break
            if north is not None:
                break

        common=next((corner for corner in SCALE_CORNERS if all(
            furniture_slot(fig,ax,plane,"scale",core,occupied,(corner,)) for ax,core,*_ in pending)),None)
        scale_positions=(common,) if common else SCALE_CORNERS+OTHER_SPOTS
        outside=[]
        for i,(ax,core,_,info,_) in enumerate(pending):
            slot=furniture_slot(fig,ax,plane,"scale",core,occupied,scale_positions)
            if slot:
                info["furniture"]["scale"]=furniture(fig,ax,plane,occupied,"scale",slot)
            else:
                outside.append(i)

        placed_keys=inside_legends(fig,shown,panel_styles,pending,legend_masks,occupied)
        report["inside_legends"]=placed_keys
        used={name for leg in placed_keys for name in leg["styles"]}
        remaining=tuple(name for name in shown if name not in used)
        if remaining!=outside_keys:
            plt.close(fig)
            return build(config,items,styles,plane,fonts,external,footers,None,remaining,replans+1)

        needed=list(footers)
        shared_scale=len(pending)>1 and len(outside)==len(pending) and all(
            np.allclose(fitted[0],e,atol=1e-8,rtol=0) for e in fitted)
        parts=[]
        if shared_scale:
            outside=outside[-1:]
        for i in outside:
            ax,_,foot,info,_=pending[i]
            if shared_scale and keys:
                info["furniture"]["scale"]=furniture(fig,ax,plane,occupied,"scale",strip_parts=parts)
            else:
                needed[i//cols]=max(needed[i//cols],31)
                if footers[i//cols]>=31:
                    info["furniture"]["scale"]=furniture(fig,ax,plane,occupied,"scale",footer=foot)
        if north is None:
            i=len(pending)-1
            ax,_,foot,info,_=pending[i]
            if len(pending)>1 and keys:
                info["furniture"]["north"]=furniture(fig,ax,plane,occupied,"north",strip_parts=parts)
            else:
                needed[i//cols]=max(needed[i//cols],48)
                if footers[i//cols]>=48:
                    right=(foot[2]-42,foot[1],foot[2],foot[3])
                    info["furniture"]["north"]=furniture(fig,ax,plane,occupied,"north",footer=right)
        report["shared_furniture"]=shared_scale
        if parts:
            for row in groups:
                for leg,_,_ in row:
                    leg.remove()
            del occupied[:len(leg_boxes)]
            band,leg_boxes,report["shared_footer"]=shared_footer(fig,keys,parts,bottom)
            if strip_height is None or band>strip_height+.01 or needed!=footers:
                plt.close(fig)
                return build(config,items,styles,plane,fonts,external,needed,band,outside_keys,replans+1)
            report["legend_boxes_pt"]=[r.bounds for r in leg_boxes]
            for rect in [*leg_boxes,*(box(*v["bbox_pt"]) for v,_ in parts)]:
                ensure(not any(rect.intersects(z) for z in occupied),"shared footer overlaps another element")
                occupied.append(rect)
        elif needed!=footers or strip_height is not None:
            plt.close(fig)
            return build(config,items,styles,plane,fonts,external,needed,None,outside_keys,replans+1)
        # Check actual text, including legend handles/labels, at the composed page size.
        fig.canvas.draw()
        texts=[t for t in fig.findobj(Text) if t.get_visible() and t.get_text()]
        validate_chars([t.get_text() for t in texts],fonts)
        text_boxes=[]
        page=box(0,0,width,height)
        for t in texts:
            b=bb(t,fig)
            ensure(page.covers(b),f"text clipped: {t.get_text()}")
            for name,prev in text_boxes:
                inter=b.intersection(prev)
                ensure(inter.area<.5,f"text overlaps: {name!r}, {t.get_text()!r}")
            text_boxes.append((t.get_text(),b))
        ensure(all(page.covers(o) for o in occupied),"accessory outside page")
        report["text_boxes_pt"]=[(s,b.bounds) for s,b in text_boxes]
        region_checks(report,plane)
        return fig,report
    except BaseException:
        plt.close(fig)
        raise


def run(config_path,output,replace=False):
    config_path=Path(config_path).resolve(strict=True)
    config=json.loads(config_path.read_text(encoding="utf-8-sig"))
    base=config_path.parent
    out=Path(output).resolve()
    if any((out/n).exists() for n in OUTPUTS) and not replace:
        raise FileExistsError(f"{out}: artifacts exist; choose a fresh directory or --replace")
    fonts=setup()
    items={k:load(s,base) for k,s in config["layers"].items()}
    if any(i["path"] in [out/n for n in OUTPUTS] for i in items.values()):
        raise ValueError("Output would overwrite input")
    plane=choose_plane(items.values(),config)
    for item in items.values():
        project(item,plane)
    styles={k:Style(s,[i for i in items.values() if i["spec"]["style"]==k])
            for k,s in config["styles"].items() if any(i["spec"]["style"]==k for i in items.values())}
    for p in config["panels"]:
        if "locator" in p:
            k=p["locator"]["style"]
            if k not in styles:
                styles[k]=Style(config["styles"][k],[{"spec":{"kind":"line"}}])
            if styles[k].sem!="symbol" or styles[k].kind!="line":
                raise ValueError("Locator uses a constant line symbol")
    for k,s in styles.items():
        contours={tuple(i["spec"].get("contours",[])) for i in items.values() if i["spec"]["style"]==k}
        if len(contours)>1:
            raise ValueError(f"{k}: different contour symbols require separate legend groups")
        if contours and next(iter(contours)):
            s.report["contours"]=list(next(iter(contours)))
    case_file=ROOT/"references"/"cases.json"
    refs=config.get("case_ids",[])
    if refs:
        catalogue=json.loads(case_file.read_text(encoding="utf-8-sig"))
        records=catalogue if isinstance(catalogue,list) else catalogue["cases"]
        missing=set(refs)-{r["id"] for r in records}
        if missing:
            raise ValueError(f"Unknown journal case IDs: {missing}")
    try:
        fig,report=build(config,items,styles,plane,fonts,False)
    except OutsideInset:
        fig,report=build(config,items,styles,plane,fonts,True)
    try:
        out.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out,prefix=".render-") as tmp:
            folder=Path(tmp)
            fig.savefig(folder/"map.png",dpi=500,facecolor="white")
            fig.savefig(folder/"map.svg",dpi=525,facecolor="white",metadata={"Date":None})
            evidence=reopen(folder,report,fonts)
            inputs={}
            for k,i in items.items():
                path=i["path"]
                components=[path]
                if path.suffix.lower()==".shp":
                    components=[p for p in path.parent.glob(path.stem+".*") if p.is_file()]
                inputs[k]={"path":i["spec"]["path"],"crs":i["crs"].to_string(),
                    "crs_units":[a.unit_name for a in i["crs"].axis_info],
                    "source_bounds":i["bounds"],"nodata":i.get("nodata"),
                    "render_grid":i.get("render_grid"),
                    "field_or_band":i["spec"].get("field",i["spec"].get("band",1) if "transform" in i else None),
                    "source_sha256":{p.name:digest(p) for p in components}}
            report.update(inputs=inputs,styles={k:s.report for k,s in styles.items()},fonts=fonts,
                export=evidence,python=platform.python_version(),environment={p:importlib.metadata.version(p)
                    for p in ("matplotlib","numpy","geopandas","rasterio","pyproj","shapely","resvg-py",
                              "Pillow","pyogrio","pandas","affine")},
                config_sha256=digest(config_path),config=config,case_ids=refs,
                outputs_sha256={n:digest(folder/n) for n in OUTPUTS[:3]})
            (folder/"qa.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),
                                         encoding="utf-8")
            for n in OUTPUTS:
                os.replace(folder/n,out/n)
        return report
    finally:
        plt.close(fig)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("config",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--replace",action="store_true",help="replace only the four named output artifacts")
    args=cli.parse_args()
    result=run(args.config,args.output,args.replace)
    print(f"{args.output}: {len(result['panels'])} panel(s), PNG {result['export']['png_px']}, editable SVG")

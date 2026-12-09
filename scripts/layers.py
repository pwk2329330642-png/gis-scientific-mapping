import math

import numpy as np
from matplotlib.path import Path
from matplotlib.patches import PathPatch, Rectangle
from rasterio.features import rasterize, shapes
from shapely import affinity, box
from shapely.geometry import shape
from shapely.geometry.polygon import orient

from layout import candidates, free
from spatial import fit_bounds, padded, union_bounds, warp


def axes(fig, rect, bounds, linewidth, gid):
    w,h=fig.get_size_inches()*72
    x,y,X,Y=rect
    ax=fig.add_axes((x/w,y/h,(X-x)/w,(Y-y)/h),gid=gid)
    ax.set(xlim=(bounds[0],bounds[2]),ylim=(bounds[1],bounds[3]),aspect="equal",
           xticks=[],yticks=[],facecolor="white")
    ax.set_autoscale_on(False)
    for side,spine in ax.spines.items():
        spine.set(color="black",linewidth=linewidth,zorder=100,gid=f"{gid}-frame-{side}")
    return ax


def vector(ax,item,style,z):
    spec=item["spec"]
    kw=style.spec
    occupied=[]
    labels=[]
    for _,row in item["projected"].iterrows():
        geom=row.geometry
        color,hatch=style.paint(row[spec["field"]] if "field" in spec else None)
        parts=geom.geoms if geom.geom_type.startswith("Multi") else [geom]
        for g in parts:
            if g.geom_type=="Point":
                ax.plot(g.x,g.y,marker=style.marker,markersize=kw.get("size",4.8),alpha=style.alpha,
                        linestyle="none",markerfacecolor=color,markeredgecolor=kw.get("edge",".15"),
                        markeredgewidth=kw.get("linewidth",.45),zorder=z)
                buffer=kw.get("size",4.8)/2+.7
            elif g.geom_type=="LineString":
                ax.plot(*g.xy,color=color,linewidth=kw.get("linewidth",1.),
                        linestyle=kw.get("linestyle","-"),alpha=style.alpha,zorder=z,
                        path_effects=style.casing())
                buffer=kw.get("linewidth",1.)/2+.5
            else:
                p=orient(g)
                rings=[Path(np.array(r.coords)[:,:2],closed=True) for r in [p.exterior,*p.interiors]]
                ax.add_patch(PathPatch(Path.make_compound_path(*rings),facecolor=color,
                             edgecolor=kw.get("edge",".25"),linewidth=kw.get("linewidth",.5),
                             hatch=hatch,alpha=style.alpha,zorder=z,path_effects=style.casing()))
                buffer=kw.get("linewidth",.5)/2+.5
            if spec.get("core",True):
                buffer=max(buffer,kw.get("halo_width",0)/2+.5)
                footprint=display_geom(ax,g).buffer(buffer).intersection(box(*ax.bbox.extents))
                if not footprint.is_empty:
                    occupied.append(footprint)
        if "label" in spec:
            import pandas as pd
            if pd.isna(row[spec["label"]]):
                continue
            p=geom.representative_point()
            priority=float(row[spec["priority"]]) if spec.get("priority") else 0
            labels.append((priority,str(row[spec["label"]]),p.x,p.y,spec.get("required_labels",True)))
    return occupied,labels


def display_geom(ax,g):
    a,b,c,d,e,f=ax.transData.get_affine().to_values()
    return affinity.affine_transform(g,[a,c,b,d,e,f])


def raster(ax,item,style,plane,z,legend_masks):
    x,y,X,Y=item["extent"]
    band_extent=(x,y,X,Y)
    config=item["spec"]
    native_h,native_w=item["values"].shape
    aspect=(X-x)/(Y-y)
    # Nearest-neighbour reprojection at a documented work resolution. SVG/PNG placement
    # resolution is independent of the scientific sampling resolution.
    pt=abs(ax.transData.transform((X,Y))-ax.transData.transform((x,y)))
    n=min(max(128,math.ceil(max(pt)*525/72)),max(128,math.ceil(math.hypot(native_w,native_h))))
    w,h=(n,max(3,round(n/aspect))) if aspect>=1 else (max(3,round(n*aspect)),n)
    if w*h>13_000_000:
        raise ValueError("Display warp exceeds 13M samples; use a smaller physical page or separate plates")
    data,grid=warp(item,plane,band_extent,w,h)
    item["render_grid"]={"width":w,"height":h,"resampling":"nearest","native_width":native_w,
                         "native_height":native_h,"hillshade":config.get("hillshade")}
    footprint=rasterize([(item["shape"],1)],out_shape=(h,w),transform=grid).astype(bool)
    rgba=style.image(data)
    rgba[~footprint,3]=0
    visible=np.isfinite(data)&footprint
    policy=config.get("nodata_exterior","show")
    if policy=="transparent":
        missing=(~visible).astype("uint8")
        border=box(x,y,X,Y).boundary
        exterior=[(g,1) for g,_ in shapes(missing,mask=missing.astype(bool),transform=grid)
                  if shape(g).distance(border)<max(grid.a,abs(grid.e))*.01]
        if exterior:
            rgba[rasterize(exterior,out_shape=(h,w),transform=grid).astype(bool),3]=0
    elif policy!="show":
        raise ValueError(f"Unknown nodata_exterior policy: {policy}")
    relief=config.get("hillshade")
    if relief:
        if style.sem in ("categorical","cyclic") or relief not in ("single","multi"):
            raise ValueError("Hillshade requires a quantitative DEM and single/multi mode")
        zfactor=config.get("vertical_m_per_unit",{"m":1,"km":1000,"ft":.3048}.get(style.unit))
        if not zfactor or zfactor <= 0:
            raise ValueError("Hillshade needs a declared positive vertical unit conversion")
        dy,dx=np.gradient(data*zfactor,(Y-y)/h*plane.m_per_unit,(X-x)/w*plane.m_per_unit)
        normal=np.sqrt(dx*dx+dy*dy+1)
        lights=[]
        north=plane.north((x+X)/2,(y+Y)/2)
        for azi in ([315] if relief=="single" else [225,270,315,360]):
            angle=math.radians(azi)+north
            lights.append((1-dx*np.sin(angle)+dy*np.cos(angle))/(math.sqrt(2)*normal))
        shade=np.nan_to_num(np.mean(lights,axis=0),nan=1/math.sqrt(2))
        rgba[visible,:3]=np.clip(rgba[visible,:3]*(.8+.28*shade[visible,None]),0,1)
    ax.imshow(rgba,extent=(x,X,y,Y),origin="upper",interpolation="nearest",alpha=style.alpha,zorder=z)
    levels=config.get("contours",[])
    if levels:
        if style.sem in ("categorical","cyclic") or np.any(np.diff(levels)<=0):
            raise ValueError("Contours require increasing physical elevation/measurement levels")
        if all(v<np.nanmin(data) or v>np.nanmax(data) for v in levels):
            raise ValueError("No requested contour intersects the observed range")
        xx=x+(np.arange(w)+.5)*(X-x)/w
        yy=Y-(np.arange(h)+.5)*(Y-y)/h
        ax.contour(xx,yy,np.ma.masked_invalid(data),levels=levels,colors=[".22"],
                   linewidths=.38,alpha=.72,zorder=z+.1)
    core=[]
    if config.get("core",True):
        for geom,_ in shapes(visible.astype("uint8"),mask=visible,transform=grid):
            core.append(display_geom(ax,shape(geom)).buffer(.5))
    else:
        # A legend should use actual white space even when the lower-priority
        # raster is allowed behind smaller accessories.
        painted=rgba[...,3]>0
        for geom,_ in shapes(painted.astype("uint8"),mask=painted,transform=grid):
            legend_masks.append(display_geom(ax,shape(geom)).buffer(.5))
    return core,[]


class OutsideInset(Exception):
    """Request a fresh layout with a dedicated locator column."""


def inset(fig,ax,config,items,styles,core,occupied,external):
    mode=config.get("mode","locator")
    layers=[items[k] for k in config["layers"]]
    parent=(*ax.get_xlim(),*ax.get_ylim())
    parent=(parent[0],parent[2],parent[1],parent[3])
    if mode=="locator":
        scope=padded(union_bounds([parent,*[i["extent"] for i in layers]]),.04)
    elif mode=="zoom":
        scope=config["extent"]
        if not box(*parent).covers(box(*scope)):
            raise ValueError("Detail extent must lie within the parent map")
    else:
        raise ValueError("Unknown inset mode")
    ratio=min(1.7,max(.8,(scope[2]-scope[0])/(scope[3]-scope[1])))
    width=config.get("width_pt",78.)
    if not 44<=width<=170:
        raise ValueError("Inset width must be 44-170 pt")
    height=width/ratio
    boundary=box(*ax.bbox.extents).buffer(-2)
    for x,y in candidates(boundary.bounds,width,height):
        rect=box(x,y,x+width,y+height)
        if free(rect.buffer(3.375),boundary,core+occupied):
            inside=True
            break
    else:
        if external is None:
            raise OutsideInset()
        x,y=external
        inside=False
        rect=box(x,y,x+width,y+height)
        if any(rect.buffer(3.375).intersects(g) for g in occupied):
            raise ValueError("External inset clashes with page elements")
    actual=fit_bounds(scope,width/height)
    a=axes(fig,rect.bounds,actual,.75,f"inset-{ax.get_gid()}")
    for i,item in enumerate(layers):
        if "projected" not in item:
            raise ValueError("Locator/detail context must be vector; use a separate raster panel")
        vector(a,item,styles[item["spec"]["style"]],i+1)
    target=parent if mode=="locator" else scope
    host=a if mode=="locator" else ax
    host.add_patch(Rectangle(target[:2],target[2]-target[0],target[3]-target[1],fill=False,
                             edgecolor="black",linestyle="--",linewidth=.85,zorder=95))
    guard=rect.buffer(3.375)
    occupied.append(guard)
    area=sum(guard.intersection(g).area for g in core)
    if any(guard.intersects(g) for g in core):
        raise ValueError("Inset intersects core geometry or its rendered stroke")
    return {"mode":mode,"placement":"inside" if inside else "outside","bbox_pt":rect.bounds,
            "frame_pt":.75,"clearance_pt":3,"core_intersection_pt2":area,
            "indicator_extent":target,"extent":actual}

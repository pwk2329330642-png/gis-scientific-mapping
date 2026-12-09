"""Page geometry in physical points; solve ticks and placements on the real frame."""
import json
import math
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
from matplotlib import font_manager as fm, ft2font
from matplotlib.legend_handler import HandlerBase
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon, Rectangle
from matplotlib.text import Text
from matplotlib.transforms import Bbox, ScaledTranslation
import numpy as np
from shapely import box
from shapely.geometry import LineString

from spatial import GEOD

FAMILIES = ["Times New Roman", "SimSun"]
TITLE_FAMILIES = FAMILIES.copy()
ARROW = json.loads((Path(__file__).resolve().parents[1]/"assets"/"north-arrow.json").read_text())


def setup():
    paths = [fm.findfont(fm.FontProperties(family=family, weight=weight), fallback_to_default=False)
             for family, weight in [(FAMILIES[0],"normal"), (FAMILIES[0],"bold"), (FAMILIES[1],"normal")]]
    try:
        cjk_bold=fm.findfont(fm.FontProperties(family="Microsoft YaHei", weight="bold"),
                             fallback_to_default=False)
    except ValueError:
        TITLE_FAMILIES[:]=FAMILIES
    else:
        TITLE_FAMILIES[:]=["Microsoft YaHei","Times New Roman","SimSun"]
        paths.append(cjk_bold)
    mpl.rcParams.update({"font.family": FAMILIES, "svg.fonttype": "none", "text.usetex": False,
                         "svg.hashsalt": "gis-scientific-mapping", "hatch.linewidth": .45,
                         "text.parse_math": False, "path.simplify": False})
    return paths


def validate_chars(texts, paths):
    maps = [set(ft2font.FT2Font(p).get_charmap()) for p in paths]
    missing = {c for s in texts for c in s if not c.isspace() and not any(ord(c) in m for m in maps)}
    if missing:
        raise ValueError(f"Uncovered glyphs in required fonts: {sorted(missing)}")


def bb(artist, fig, pad=0):
    return box(*artist.get_window_extent(fig.canvas.get_renderer()).padded(pad).extents)


def text(fig, x, y, s, **kwargs):
    w, h = fig.get_size_inches()*72
    return fig.text(x/w, y/h, s, fontsize=kwargs.pop("fontsize",9.5),
                    ha=kwargs.pop("ha","center"), va=kwargs.pop("va","center"), **kwargs)


def line(fig, pts, **props):
    wh = fig.get_size_inches()*72
    xy = np.array(pts) / wh
    obj = Line2D(*xy.T, transform=fig.transFigure, solid_capstyle="butt", **props)
    fig.add_artist(obj)
    return obj


def poly(fig, pts, **props):
    shape = Polygon(np.asarray(pts)/(fig.get_size_inches()*72), transform=fig.transFigure,
                    closed=True, joinstyle="miter", **props)
    fig.add_artist(shape)
    return shape


def degree(v, step, lon):
    sec = abs(v)*3600
    suffix = ("E" if v>0 else "W") if lon else ("N" if v>0 else "S")
    if abs(v)<1e-10:
        suffix = ""
    if step >= 3600 and step % 3600 == 0:
        return f"{round(sec/3600)}°{suffix}"
    if step >= 60 and step % 60 == 0:
        minutes = round(sec/60)
        return f"{minutes//60}°{minutes%60:02}′{suffix}"
    digits = max(0, -math.floor(math.log10(step)))
    sec = round(sec,digits)
    return f"{int(sec//3600)}°{int(sec//60)%60:02}′{sec%60:0{2+(digits+1 if digits else 0)}.{digits}f}″{suffix}"


# Coarse angular values are preferred when they keep the printed spacing regular.
ANGULAR_UNITS=(3600,1800,900,600,300,60,30,15,10,5,1,.5,.1,.01,.001,.0001,.00001)


def axis_ticks(plane, edges, lon, count):
    targets=(np.arange(count)+.5)/count
    slop=.12/count

    def coordinates(edge,fractions):
        a,b=np.asarray(edge)
        x,y=a[:,None]+(b-a)[:,None]*np.atleast_1d(fractions)
        return np.asarray(plane.ll(x,y)[0 if lon else 1])*3600

    endpoints=[]
    limits=[]
    values=[]
    for edge in edges:
        samples=coordinates(edge,np.linspace(0,1,97))
        sign=np.sign(samples[-1]-samples[0])
        if not sign or not (np.diff(samples)*sign>0).all() or (lon and np.abs(np.diff(samples)).max()>180*3600):
            raise ValueError("Graticule not monotone on frame edge; change regional projection or rotation")
        endpoints.append(sign)
        limits.append(np.sort([coordinates(edge,targets-slop),coordinates(edge,targets+slop)],axis=0))
        values.append(coordinates(edge,targets))

    def rounded(values,low,high):
        for unit in ANGULAR_UNITS:
            first=np.ceil(low/unit)
            last=np.floor(high/unit)
            if np.all(first<=last):
                return np.clip(np.round(values/unit),first,last)*unit,unit
        return None

    # Share geographic values on opposite edges when their true crossings fit
    # the same spacing envelope. A strongly oblique frame may need independent values.
    lowers,uppers=np.asarray(limits).transpose(1,0,2)
    shared=rounded(np.mean(values,axis=0),lowers.max(axis=0),uppers.min(axis=0))
    ticks=[]
    for edge,sign,loc,limit in zip(edges,endpoints,values,limits):
        solution=shared or rounded(loc,*limit)
        if solution is None:
            raise ValueError("Frame too geographically narrow to label with supported DMS precision")
        grid,unit=solution
        rendered=[]
        for value in grid:
            lo,hi=0.,1.
            for _ in range(38):
                mid=(lo+hi)/2
                if (coordinates(edge,mid)[0]-value)*sign<0:
                    lo=mid
                else:
                    hi=mid
            rendered.append(((lo+hi)/2,degree(value/3600,unit,lon),float(value/3600)))
        ticks.append(rendered)
    return ticks


def tick_plan(fig, plane, extent, w, h, sides):
    x,y,X,Y=extent
    lon_h=abs(math.cos(math.radians(plane.rotation)))>=.7071
    pairs=[(("bottom","top"), [((x,y),(X,y)),((x,Y),(X,Y))],lon_h,w),
           (("left","right"), [((x,y),(x,Y)),((X,y),(X,Y))],not lon_h,h)]
    renderer=fig.canvas.get_renderer()
    font=fm.FontProperties(family=FAMILIES,size=9.5)

    def fits(ticks,length):
        widths=[renderer.get_text_width_height_descent(label,font,False)[0] for _,label,_ in ticks]
        distances=np.diff([position*length for position,_,_ in ticks])
        return all(d>=(a+b)/2+1.4 for d,a,b in zip(distances,widths,widths[1:]))

    plan={}
    for names,edges,lon,length in pairs:
        for count in range(min(4,max(2,math.floor(length/57))),1,-1):
            pair=axis_ticks(plane,edges,lon,count)
            if all(fits(ticks,length) for ticks in pair):
                break
        else:
            raise ValueError("Two geographic labels need more space; increase the physical map size")
        for side,ticks in zip(names,pair):
            plan[side]={"axis":"lon" if lon else "lat","label":side in sides,"ticks":ticks}
    return plan


def draw_ticks(fig, ax, plan, obstacles):
    x,y,X,Y = ax.bbox.extents
    for side, info in plan.items():
        horiz = side in ("bottom","top")
        rendered=[]
        for frac,label,_ in info["ticks"]:
            pos = np.array([x+(X-x)*frac,y if side=="bottom" else Y] if horiz
                           else [x if side=="left" else X, y+(Y-y)*frac])
            unit=np.array({"left":(-1,0),"right":(1,0),"bottom":(0,-1),"top":(0,1)}[side])
            line(fig,[pos,pos+unit*3.1],color="black",linewidth=.65)
            if info["label"]:
                t = text(fig,*(pos+unit*5.2),label,rotation=0 if horiz else 90,
                         ha={"left":"right","right":"left"}.get(side,"center"),
                         va={"bottom":"top","top":"bottom"}.get(side,"center"))
                rect=bb(t,fig,.35)
                if any(rect.intersects(z) for z in obstacles):
                    raise ValueError(f"Tick label {label!r} overlaps another element; increase physical spacing")
                obstacles.append(rect)
                rendered.append(label)
        info["labels"]=rendered


class Gradient(HandlerBase):
    def __init__(self,fig,style,orientation):
        super().__init__()
        self.orientation=orientation
        self.labels=[f"{v:g}" for v in style.report["legend_ticks"]]
        if len(set(self.labels))<3:
            self.labels=[repr(v) for v in style.report["legend_ticks"]]
        font=fm.FontProperties(family=FAMILIES,size=9)
        renderer=fig.canvas.get_renderer()
        widths=[renderer.get_text_width_height_descent(label,font,False)[0] for label in self.labels]
        self.pad=max(widths[0],widths[-1])/2+1.5
        if orientation=="horizontal":
            self.length=max(62,2*self.pad+max(a+b+6 for a,b in zip(widths,widths[1:])))
            self.height=2.5
        else:
            self.length=17+max(widths)
            self.height=6

    def create_artists(self,legend,orig,x,y,w,h,fontsize,trans):
        horizontal=self.orientation=="horizontal"
        if horizontal:
            start=-x+self.pad
            span=w-2*self.pad
            cross=-y+h*.61
        else:
            start=-y+6
            span=h-12
            cross=-x+2
        artists=[]
        for i in range(64):
            offset=start+span*i/64
            thick=span/64+(.4 if i<63 and orig.alpha==1 else 0)
            rect=(offset,cross,thick,6) if horizontal else (cross,offset,8,thick)
            artists.append(Rectangle(rect[:2],*rect[2:],transform=trans,edgecolor="none",
                          facecolor=orig.cmap((i+.5)/64),alpha=orig.alpha))
        for i,label in enumerate(self.labels):
            position=start+span*i/2
            if horizontal:
                xx,yy=(position,position),(cross,cross-2.8)
                label_x,label_y=position,cross-4.3
            else:
                xx,yy=(cross+8,cross+10.8),(position,position)
                label_x,label_y=cross+12.3,position
            artists.append(Line2D(xx,yy,color=".18",linewidth=.65,solid_capstyle="butt",transform=trans))
            artists.append(Text(label_x,label_y,label,ha="center" if horizontal else "left",
                                va="top" if horizontal else "center",
                                fontsize=9,fontfamily=FAMILIES,transform=trans))
        return artists


def legend_title(fig,title,width,wrap):
    families=TITLE_FAMILIES if any("\u3400"<=c<="\u9fff" for c in title) else FAMILIES
    font=fm.FontProperties(family=families,weight="bold",size=11)
    if not wrap:
        return title,font
    renderer=fig.canvas.get_renderer()
    lines=[]
    words=title.split()
    for word in words:
        candidate=f"{lines[-1]} {word}" if lines else word
        if lines and renderer.get_text_width_height_descent(candidate,font,False)[0]<=width-18:
            lines[-1]=candidate
        else:
            lines.append(word)
    return "\n".join(lines),font


def legends(fig, styles, width, *, join=False, stacked=False, record=True, wrap_titles=False):
    choices=[]
    shown=[]
    for s in styles:
        if not s.spec.get("legend",True):
            continue
        handles=[s.handle(c,h) for _,c,h in s.entries]
        labels=[name for name,_,_ in s.entries]
        gradient=s.sem in ("continuous","cyclic","diverging")
        orientations=(None,)
        if gradient:
            handles.insert(0,s)
            labels.insert(0,"")
            orientations=("horizontal","vertical") if s.legend_orientation=="auto" else (s.legend_orientation,)
        if s.report.get("contours"):
            handles.append(Line2D([],[],color=".22",alpha=.72,linewidth=.38))
            labels.append(", ".join(f"{v:g}" for v in s.report["contours"]))
        title,title_font=legend_title(fig,s.title,width,wrap_titles or not join)
        options=[]
        for orientation in orientations:
            handler=Gradient(fig,s,orientation) if gradient else None
            for cols in ((1,) if stacked else range(len(handles),0,-1)):
                leg=fig.legend(handles,labels,title=title if s.sem!="symbol" else None,
                               ncols=cols,loc="lower left",bbox_to_anchor=(0,0),frameon=False,
                               handlelength=handler.length/9.5 if handler else 2.2 if s.sem!="symbol" else 1.55,
                               handleheight=handler.height if handler else .7,
                               borderaxespad=0,borderpad=0,fontsize=9.5,
                               title_fontproperties=title_font,
                               columnspacing=1.1,handletextpad=.45,handler_map={s:handler} if handler else {})
                bw,bh=leg.get_window_extent(fig.canvas.get_renderer()).size
                if bw<=width-18:
                    options.append((leg,bw,bh))
                    if not join:
                        break
                else:
                    leg.remove()
        if not options:
            if join:
                for opts in choices:
                    for leg,_,_ in opts:
                        leg.remove()
                return []
            raise ValueError(f"Legend entry too wide for page: {s.title}")
        choices.append(options)
        shown.append(s)
    chosen=[opts[0] for opts in choices]
    if join and choices:
        # Try the shallowest single row first using the actual size of each key.
        for limit in sorted({h for opts in choices for _,_,h in opts}):
            eligible=[[v for v in opts if v[2]<=limit] for opts in choices]
            if all(eligible):
                row=[min(opts,key=lambda v:v[1]) for opts in eligible]
                if sum(v[1] for v in row)+13*(len(row)-1)<=width-18:
                    chosen=row
                    break
    elif choices:
        row_width=row_height=0.
        for i,opts in enumerate(choices):
            first=opts[0]
            if row_width and row_width+13+first[1]>width-18:
                fit=next((v for v in opts[1:] if row_width+13+v[1]<=width-18
                          and v[2]<=row_height+first[2]+7),None)
                if fit:
                    chosen[i]=fit
                else:
                    row_width=row_height=0.
            row_width+=chosen[i][1]+(13 if row_width else 0)
            row_height=max(row_height,chosen[i][2])
    for s,opts,selected in zip(shown,choices,chosen):
        handler=selected[0].get_legend_handler_map().get(s)
        if handler and record:
            s.report["legend_orientation"]=handler.orientation
        for v in opts:
            if v is not selected:
                v[0].remove()
    rows=[[]]
    for leg,bw,bh in chosen:
        if rows[-1] and (stacked or sum(k[1]+13 for k in rows[-1])+bw>width-18):
            rows.append([])
        rows[-1].append((leg,bw,bh))
    return [r for r in rows if r]


def legend_height(rows):
    return sum(max(entry[2] for entry in row)+7 for row in rows)


def place_legends(fig,rows,bottom,center_x=None,align_left=False,row_gap=7):
    width,height=fig.get_size_inches()*72
    boxes=[]
    row_widths=[sum(v[1] for v in row)+13*(len(row)-1) for row in rows]
    for row,row_w in zip(reversed(rows),reversed(row_widths)):
        row_h=max(entry[2] for entry in row)
        centre=width/2 if center_x is None else center_x
        left=centre-(max(row_widths) if align_left else row_w)/2
        for leg,w,h in row:
            y=bottom if center_x is None else bottom+(row_h-h)/2
            leg.set_bbox_to_anchor((left/width,y/height),transform=fig.transFigure)
            boxes.append(bb(leg,fig,.6))
            left+=w+13
        bottom+=row_h+row_gap
    return boxes


def inside_legends(fig, styles, panel_styles, pending, legend_masks, occupied):
    """Place a complete panel legend once, without splitting a shared set."""
    groups={}
    for i,used in enumerate(panel_styles):
        names=tuple(name for name in styles if name in used)
        if names:
            groups.setdefault(names,[]).append(i)

    placed=[]
    fig_w,fig_h=fig.get_size_inches()*72
    for names,members in groups.items():
        # Overlapping, unequal sets stay together in the shared exterior legend.
        if any(set(names).intersection(other) for other in groups if other!=names):
            continue
        keys=[styles[name] for name in names]
        for i in members:
            ax,core,*_=pending[i]
            x,y,X,Y=box(*ax.bbox.extents).buffer(-6).bounds
            boundary=box(x,y,X,Y).buffer(1e-6)
            obstacles=core+legend_masks[i]+occupied
            variants=[]
            for fraction,stacked in ((.62,False),(.50,False),(.39,False),(.62,True)):
                rows=legends(fig,keys,(X-x)*fraction+18,join=True,stacked=stacked,record=False)
                if not rows:
                    continue
                legends_here=[leg for row in rows for leg,_,_ in row]
                place_legends(fig,rows,8,fig_w/2,align_left=stacked or len(rows)>1,row_gap=4)
                renderer=fig.canvas.get_renderer()
                for leg in legends_here:
                    leg.draw(renderer)  # Resolve glyph and custom colourbar offsets before measuring.
                boxes=[leg.get_window_extent(renderer) for leg in legends_here]
                boxes.extend(t.get_window_extent(renderer) for leg in legends_here
                             for t in leg.findobj(Text) if t.get_text())
                footprint=Bbox.union(boxes).padded(5)
                variants.append((legends_here,footprint))

            result=None
            for spot in LEGEND_CORNERS:
                fx,fy=CORNERS[spot]
                for group,bounds in variants:
                    left=x+max(0,X-x-bounds.width)*fx
                    low=y+max(0,Y-y-bounds.height)*fy
                    rect=box(left,low,left+bounds.width,low+bounds.height)
                    if free(rect,boundary,obstacles):
                        result=(group,bounds,rect,spot)
                        break
                if result:
                    break
            for group,_ in variants:
                if not result or group is not result[0]:
                    for leg in group:
                        leg.remove()
            if not result:
                continue

            group,bounds,rect,spot=result
            lo,bot,hi,top=rect.bounds
            dx,dy=lo-bounds.x0,bot-bounds.y0
            for leg in group:
                anchor=leg.get_bbox_to_anchor()
                leg.set_bbox_to_anchor(((anchor.x0+dx)/fig_w,(anchor.y0+dy)/fig_h),
                                       transform=fig.transFigure)
                leg.set_zorder(10)
                for key in keys:
                    handler=leg.get_legend_handler_map().get(key)
                    if handler:
                        key.report["legend_orientation"]=handler.orientation
            poly(fig,[(lo,bot),(hi,bot),(hi,top),(lo,top)],
                 facecolor="white",edgecolor="none",zorder=9,
                 gid=f"{ax.get_gid()}-legend-backing-{len(placed)+1}")
            occupied.append(rect)
            placed.append({"panel":ax.get_gid(),"styles":list(names),"anchor":spot,
                           "bbox_pt":rect.bounds,"white_padding_pt":5})
            break
    return placed


def free(rect, boundary, obstacles):
    return boundary.covers(rect) and not any(rect.intersects(g) for g in obstacles)


def candidates(bounds,w,h):
    x,y,X,Y=bounds
    for fy in (.04,.96,.5,.25,.75):
        for fx in (.04,.96,.5,.25,.75):
            yield x+(X-x-w)*fx,y+(Y-y-h)*fy


def labels(fig,ax,requests,core,occupied):
    panel=box(*ax.bbox.extents).buffer(-2)
    result=[]
    for priority,s,x,y,required in sorted(requests,key=lambda r:-r[0]):
        anchor=ax.transData.transform((x,y))
        done=False
        for d in (6,12,22,32,46,62):
            for dx,dy in ((1,1),(1,-1),(-1,1),(-1,-1),(0,1),(0,-1),(1,0),(-1,0)):
                p=anchor+np.array((dx,dy))*d
                t=text(fig,*p,s,fontsize=9,ha={1:"left",-1:"right",0:"center"}[dx],
                       va={1:"bottom",-1:"top",0:"center"}[dy])
                rect=bb(t,fig,1.3)
                leader=LineString([anchor,p])
                if free(rect,panel,core+occupied) and not any(leader.crosses(g) or leader.within(g)
                        for g in occupied):
                    if d>12:
                        line(fig,[anchor,p],color=".28",linewidth=.4)
                        occupied.append(leader.buffer(.35))
                    occupied.append(rect)
                    result.append({"text":s,"priority":priority,"bbox_pt":rect.bounds,"leader":d>12})
                    done=True
                    break
                t.remove()
            if done:
                break
        if not done:
            if required:
                raise ValueError(f"Required label {s!r} has no collision-free position; expand the map or add a detail panel")
            result.append({"text":s,"omitted":"no free position"})
    return result


# Corner order can be shared across panels while independent scales keep local distances.
LEGEND_CORNERS=("lower-right","lower-left","upper-right")
SCALE_CORNERS=("lower-left","lower-right")
NORTH_CORNERS=("upper-left","upper-right")
OTHER_SPOTS=tuple((fx,fy) for fy in (.12,.88,.28,.72,.5) for fx in (.04,.96,.25,.75,.5))
CORNERS={"lower-left":(0,0),"lower-right":(1,0),"upper-left":(0,1),"upper-right":(1,1)}


def furniture_width(ax,name):
    return min(134,(ax.bbox.width-12)*.56) if name=="scale" else 36


def furniture_slot(fig,ax,plane,name,core,occupied,positions):
    x,y,X,Y=box(*ax.bbox.extents).buffer(-6).bounds
    nominal_w=furniture_width(ax,name)
    sizes=[(nominal_w,1.)]
    if min(X-x,Y-y)>=210:
        large_w=min(210,max(nominal_w*1.23,.40*ax.bbox.width)) if name=="scale" else nominal_w*1.3
        sizes.insert(0,(large_w,1.20 if name=="scale" else 1.3))
    if name=="scale" and nominal_w>=110:
        sizes.append((nominal_w*.70,1.))
    h=28 if name=="scale" else 46
    boundary=box(x-1,y-1,X+1,Y+1)
    for spot in positions:
        fx,fy=CORNERS.get(spot,spot)
        for w,factor in sizes:
            left,bottom=x+(X-x-w)*fx,y+(Y-y-h*factor)*fy
            slot=(left,bottom,w,spot,factor)
            _,rect,artists=draw_furniture(fig,ax,plane,name,slot)
            for artist in artists:
                artist.remove()
            lo,bot,hi,top=rect.bounds
            # Snap the complete white backing to the desired in-frame anchor.
            slot=(left+x+(X-x-hi+lo)*fx-lo,bottom+y+(Y-y-top+bot)*fy-bot,w,spot,factor)
            _,rect,artists=draw_furniture(fig,ax,plane,name,slot)
            for artist in artists:
                artist.remove()
            if free(rect,boundary,core+occupied):
                return slot
    return None


def draw_furniture(fig,ax,plane,name,slot=None,footer=None):
    x,y,X,Y=ax.bbox.extents
    inside=slot is not None
    default_w=furniture_width(ax,name)
    left,bottom,w,spot,factor=slot if inside else (*((footer[0]+3,footer[1]+4)
        if footer else (8,8)),default_w,"footer",1.)
    # Reference the ground inside the panel even when the printed symbol is external.
    ref=(left+8,bottom+5) if name=="scale" else (left+w/2,bottom+17*factor)
    mx,my=ax.transData.inverted().transform(ref if inside else ((x+X)/2,(y+Y)/2))
    info={"placement":"inside" if inside else "outside","reference_lonlat":plane.ll(mx,my),
          "anchor":spot,"white_padding_pt":5,"size_factor":factor}
    artists=[]
    if name=="scale":
        unit_per_pt=np.diff(ax.get_xlim())[0]/(X-x)
        multiples=(1,2,3,4,5) if factor>1 else (1,2,5)
        dist,delta=plane.scale(mx,my,(w-32*factor)*unit_per_pt,multiples)
        length=delta/unit_per_pt
        unit="km" if dist>=1000 else "m"
        val=dist/(1000 if unit=="km" else 1)
        step_class=round(dist/10**math.floor(math.log10(dist)))
        segments=step_class if step_class in (3,4) else 2
        sx,sy=ref
        bar_h=3.6*factor
        for i in range(segments):
            x0=sx+length*i/segments
            x1=sx+length*(i+1)/segments
            artists.append(poly(fig,[(x0,sy),(x1,sy),(x1,sy+bar_h),(x0,sy+bar_h)],
                 facecolor="black" if i%2==0 else "white",edgecolor="black",linewidth=.65,zorder=12))
        for i in range(segments+1):
            artists.append(text(fig,sx+length*i/segments,sy+6*factor,f"{val*i/segments:g}",va="bottom",
                                fontsize=9*factor,zorder=12))
        artists.append(text(fig,sx+length+4*factor,sy+.5*bar_h,unit,ha="left",fontsize=9*factor,zorder=12))
        info.update(metres=dist,length_pt=length,segment_count=segments,endpoint_lonlat=plane.ll(mx+delta,my),
                    measured_m=plane.distance(mx,my,delta),
                    method="WGS84 inverse geodesic; horizontal endpoint solved by bisection")
    else:
        theta=plane.north(mx,my)
        rot=np.array([[math.cos(theta),math.sin(theta)],[-math.sin(theta),math.cos(theta)]])
        for side,color in (("left","black"),("right","white")):
            pts=(np.array(ARROW[side])-[0,.5])*(23*factor)
            artists.append(poly(fig,pts@rot.T+ref,facecolor=color,edgecolor="black",linewidth=.75,zorder=12))
        artists.append(text(fig,left+w/2,bottom+34*factor,"N",fontsize=11*factor,zorder=12))
        info.update(clockwise_from_page_up_deg=math.degrees(theta),
                    method="projected WGS84 geodesic initial azimuth 0, 100 m; includes page rotation")
    renderer=fig.canvas.get_renderer()
    content=Bbox.union([a.get_window_extent(renderer).padded(
        a.get_linewidth()/2 if isinstance(a,Polygon) else 0) for a in artists])
    lo,bot,hi,top=content.padded(5).extents
    backing=poly(fig,[(lo,bot),(hi,bot),(hi,top),(lo,top)],
                 facecolor="white",edgecolor="none",zorder=11,gid=f"{ax.get_gid()}-{name}-backing")
    return info,box(lo,bot,hi,top),[backing,*artists]


def furniture(fig,ax,plane,occupied,name,slot=None,footer=None,strip_parts=None):
    info,rect,artists=draw_furniture(fig,ax,plane,name,slot,footer)
    if strip_parts is not None:
        info["shared_footer"]=True
        strip_parts.append((info,artists))
    else:
        boundary=box(*ax.bbox.extents) if slot else box(0,0,fig.bbox.width,fig.bbox.height)
        if not free(rect,boundary,occupied):
            raise ValueError(f"{name} backing does not fit its reserved space")
        info["bbox_pt"]=rect.bounds
        occupied.append(rect)
    return info


def shared_footer(fig,styles,parts,bottom):
    width=fig.get_figwidth()*72
    renderer=fig.canvas.get_renderer()
    gap=15

    def bounds(artists):
        return Bbox.union([a.get_window_extent(renderer).padded(
            a.get_linewidth()/2 if isinstance(a,Polygon) else 0) for a in artists])

    sizes=[bounds(artists) for _,artists in parts]
    tools_w=sum(b.width for b in sizes)+gap
    tools_h=max(b.height for b in sizes)
    rows=legends(fig,styles,width-tools_w-gap,join=True)
    alongside=bool(rows)
    if not alongside:
        rows=legends(fig,styles,width,join=True,wrap_titles=True)
        if not rows:
            raise ValueError("Legend too wide for page at publication font size")
    key_h=legend_height(rows)-7
    key_w=max(sum(v[1] for v in row)+13*(len(row)-1) for row in rows)
    if alongside:
        height=max(key_h,tools_h)
        left=(width-tools_w-gap-key_w)/2
        axis=bottom+height/2
        key_cx=left+tools_w+gap+key_w/2
        key_bottom=axis-key_h/2
    else:
        height=key_h+7+tools_h
        left=(width-tools_w)/2
        axis=bottom+height-tools_h/2
        key_cx,key_bottom=width/2,bottom
    boxes=place_legends(fig,rows,key_bottom,key_cx)
    for (info,artists),b in zip(parts,sizes):
        shift=ScaledTranslation((left-b.x0)/72,(axis-(b.y0+b.y1)/2)/72,fig.dpi_scale_trans)
        for artist in artists:
            artist.set_transform(artist.get_transform()+shift)
        info["bbox_pt"]=tuple(bounds(artists).extents)
        left+=b.width+gap
    return height+7,boxes,{"layout":"inline" if alongside else "stacked",
                           "center_y_pt":axis,"legend_group_rows":len(rows)}

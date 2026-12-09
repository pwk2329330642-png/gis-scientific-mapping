"""Rebuild only the named, synthetic inputs and JSON recipes beside this file."""
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely import affinity, box
from shapely.geometry import LineString, Point, Polygon

HERE=Path(__file__).resolve().parent
DATA=HERE/"data"
CRS="EPSG:32611"
CX,CY=452000,4202000


def save(name,geoms,**fields):
    dest=DATA/(name+".gpkg")
    frame=gpd.GeoDataFrame(fields,geometry=[affinity.translate(g,CX,CY) for g in geoms],crs=CRS)
    frame.to_file(dest,layer=name,driver="GPKG",index=False)


def recipe(name,width,styles,layers,panels,**opts):
    config=dict(dataset_notice="Synthetic training geography; not an observation or authoritative boundary.",
                width_mm=width,crs=CRS,styles=styles,layers=layers,panels=panels,**opts)
    (HERE/(name+".json")).write_text(json.dumps(config,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")


def layer(name,kind,style,**options):
    return dict(path="data/"+name+".gpkg",kind=kind,style=style,**options)


def main():
    DATA.mkdir(exist_ok=True)
    a=np.linspace(0,2*np.pi,201)
    r=1+.1*np.sin(3*a+.8)+.055*np.cos(5*a)
    basin=Polygon(np.c_[10100*r*np.cos(a),6650*r*np.sin(a)+1250*np.sin(2*a)])
    save("basin",[basin])
    region=affinity.scale(basin,xfact=4.8,yfact=4.1,origin=(0,0))
    save("region",[affinity.translate(region,-4100,2700)])
    x=np.arange(-12000,12000,90)+45
    y=np.arange(8550,-8550,-90)-45
    xx,yy=np.meshgrid(x,y)
    from shapely import contains_xy
    mask=contains_xy(basin,xx,yy)
    def peak(x,y,sx,sy):
        return np.exp(-((xx-x)/sx)**2-((yy-y)/sy)**2)
    dem=(330+560*peak(-4000,1900,3800,2900)+720*peak(3300,-450,3700,2600)
         +215*peak(200,4600,5500,1900)+56*np.sin(xx/900+np.sin(yy/750))+
         42*np.cos(yy/570+xx/1800)).astype("float32")
    dem[~mask | (((xx+2600)**2+(yy+2900)**2)<520**2)]=-9999
    with rasterio.open(DATA/"relief.tif","w",driver="GTiff",width=len(x),height=len(y),count=1,
                       dtype=dem.dtype,crs=CRS,transform=from_origin(CX-12000,CY+8550,90,90),
                       nodata=-9999,compress="deflate") as dst:
        dst.write(dem,1); dst.set_band_unit(1,"m")
    # Trim the rectangular DEM to a real irregular survey footprint in the example
    # display via an explicit alpha policy; its internal missing patch remains NoData.
    river=LineString([(-9300,1700),(-7100,1150),(-5800,1280),(-4100,400),(-2700,650),
                      (-1100,-200),(420,-100),(2400,-950),(4100,-850),(5800,-1540),(8800,-1810)])
    save("stream",[river])
    save("sites",[Point(-8500,2150),Point(8850,-2300),Point(-2000,-6100)],
         site=["A1","东站 B2","C3"],rank=[3,2,1])
    cells=[];unit=[];early=[];late=[];series=[[],[],[]]
    for j in range(7):
        for i in range(10):
            x0,y0=-13500+i*2700,-9100+j*2600
            geom=box(x0,y0,x0+2700,y0+2600).intersection(basin)
            if geom.area<2000:
                continue
            cells.append(geom);unit.append(["K","J","Q"][(i//3+j//3)%3])
            early.append(round((i-4.5)*.8+np.sin(j),2))
            late.append(round((i-4.5)*.65+1.6*np.cos(j*.8),2))
            for t in range(3):
                series[t].append(round(max(0,(i-1)*3+2*j+5*np.sin(i*.65+j*.9+t)+3*t),1))
    series[0][len(cells)//2]=None
    save("survey",cells,unit=unit,first=early,last=late,t0=series[0],t1=series[1],t2=series[2])
    elev=dict(name="Elevation",semantics="graded",unit="m",method="equal",classes=5,
              range=[200,1200],candidates=["cividis","viridis","Blues"],
              rationale="Ordered physical elevation; equal height increments and restrained multidirectional relief.")
    terrain=dict(path="data/relief.tif",kind="raster",style="elev",hillshade="multi",
                 contours=[400,600,800,1000],nodata_exterior="transparent")
    recipe("terrain",170,{"elev":elev},{"dem":terrain},[dict(layers=["dem"])],
           case_ids=["relief-01-global-bedrock-grid"],
           reference_decisions={"source":"development brief, figures 1-2 (layout evidence only)",
            "retain":"Subtle relief, independent geographic frame and vector wings; no borrowed pixels.",
            "change":"Use the synthetic DEM's actual bounds and a new quantitative palette."})
    locator_styles={"area":dict(name="Survey area",semantics="symbol",color="#efebd8"),
                    "river":dict(name="Stream",semantics="symbol",color="#386580",linewidth=1.05),
                    "site":dict(name="Station",semantics="symbol",marker="^",color="#953e2f",size=5.8),
                    "context":dict(name="Region",semantics="symbol",color="#dce4df",legend=False)}
    locator_layers={"area":layer("basin","polygon","area"),"river":layer("stream","line","river"),
                    "sites":layer("sites","point","site",label="site",priority="rank"),
                    "region":layer("region","polygon","context")}
    recipe("locator",175,locator_styles,locator_layers,
           [dict(layers=["area","river","sites"],inset=dict(layers=["region"],width_pt=94))],
           margin=.11,case_ids=["geology-02-detail-extract"])
    styles={"unit":dict(name="Mapped unit",semantics="categorical",categories=["K","J","Q"],
              names={"K":"Sandstone","J":"Shale","Q":"Alluvium"},hatches={"K":"//","J":"..","Q":""},
              candidates=["Set2","Paired"],rationale="Nominal units; redundant texture for grayscale."),
            "change":dict(name="Level anomaly",semantics="diverging",unit="m",center=0,range=[-6,6],
              candidates=["BrBG","PuOr"],rationale="Anomalies change sign at zero; identical symmetric scale.")}
    layers={"units":layer("survey","polygon","unit",field="unit"),
            "d1":layer("survey","polygon","change",field="first"),
            "d2":layer("survey","polygon","change",field="last"),
            "stream":layer("stream","line","stream")}
    styles["stream"]=dict(name="Stream",semantics="symbol",color="#304e61",linewidth=1.2)
    recipe("panels",182,styles,layers,[dict(layers=["units"],caption_key="Lithology"),
            dict(layers=["units","stream"],caption_key="Lithology and drainage"),
            dict(layers=["d1"],caption_key="Initial anomaly"),dict(layers=["d2"],caption_key="Final anomaly")],
            columns=2,panel_aspect=1.48,case_ids=["geology-02-detail-extract","hydrology-01-runoff-and-discharge"])
    styles={"index":dict(name="Canopy cover",semantics="graded",unit="%",method="thresholds",
             range=[0,55],breaks=[0,10,20,30,40,55],candidates=["viridis","cividis","Blues"],
             rationale="Fixed percentage bins are directly comparable across surveys; true zero is in first bin.")}
    layers={f"p{i}":layer("survey","polygon","index",field=f"t{i}") for i in range(3)}
    recipe("time-series",200,styles,layers,[dict(layers=[f"p{i}"],caption_key=str(2015+5*i))
            for i in range(3)],columns=3,panel_aspect=1.12,
            case_ids=["remote-sensing-01-time-series-with-imagery","land-cover-02-hillshaded-categorical-confidence"])


if __name__=="__main__":
    main()

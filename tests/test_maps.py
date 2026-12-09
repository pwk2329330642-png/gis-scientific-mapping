import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely import box

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from render import run
from spatial import GEOD, Plane, choose_plane, digest, load
from styles import Style


class Cartography(unittest.TestCase):
    def test_scale_and_true_north_in_oblique_frame(self):
        plane=Plane("EPSG:3035",31)
        x,y=plane.xy(16,54)
        az=plane.north(x,y)
        self.assertGreater(abs(math.degrees(az)),15)
        tip=plane.ll(x+10*math.sin(az),y+10*math.cos(az))
        self.assertAlmostEqual(GEOD.inv(16,54,*tip)[0],0,places=3)
        d,length=plane.scale(x,y,18700)
        self.assertAlmostEqual(GEOD.inv(16,54,*plane.ll(x+length,y))[2],d,places=3)

    def test_missing_crs_and_boundary_review_do_not_fall_back(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"unknown.tif"
            with rasterio.open(path,"w",driver="GTiff",width=3,height=3,count=1,dtype="uint8",
                               transform=from_origin(88,31,.1,.1)) as ds:
                ds.write(np.ones((3,3),dtype="uint8"),1)
            with self.assertRaisesRegex(ValueError,"unknown raster CRS"):
                load({"path":path.name,"kind":"raster"},path.parent)
        with self.assertRaisesRegex(ValueError,"boundary_review"):
            choose_plane([{"ll":[108,29,109,30]}],{})

    def test_cross_period_breaks_zero_nodata_and_absence(self):
        def part(v):
            return dict(spec={"kind":"polygon","field":"v"},native_unit=None,values=np.array(v))
        graded=Style(dict(name="Index",semantics="graded",method="quantile",classes=2),
                     [part([0.,1.,np.nan]),part([9.,10.])])
        self.assertEqual(graded.report["breaks"],[0,5,10])
        self.assertNotEqual(graded.paint(np.nan),graded.paint(0))
        self.assertEqual(graded.paint(5),graded.paint(10))
        units=Style(dict(name="Unit",semantics="categorical",categories=["A","B","C"]),
                    [part(["A","B"]),part(["C"])])
        self.assertEqual(units.report["absent_by_layer"],[["C"],["A","B"]])
        self.assertFalse(units.has_null)

    def test_dense_map_replans_external_locator_and_remains_reproducible(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            src=root/"s.gpkg"
            gpd.GeoDataFrame(geometry=[box(450000,4200000,460000,4210000)],
                             crs=32611).to_file(src,index=False)
            original=digest(src)
            config={"width_mm":165,"crs":"EPSG:32611","margin":0,
                    "layers":{"data":{"path":src.name,"kind":"polygon","style":"unit"}},
                    "styles":{"unit":{"name":"Unit","semantics":"symbol","color":"tan"}},
                    "panels":[{"layers":["data"],"inset":{"layers":["data"],"width_pt":84}}]}
            job=root/"job.json";job.write_text(json.dumps(config))
            qa=run(job,root/"out")
            panel=qa["panels"][0]
            self.assertEqual(panel["inset"]["placement"],"outside")
            self.assertEqual(panel["inset"]["core_intersection_pt2"],0)
            self.assertFalse(box(*panel["bbox_pt"]).intersects(box(*panel["inset"]["bbox_pt"])))
            self.assertEqual(panel["furniture"]["scale"]["placement"],"outside")
            with self.assertRaises(FileExistsError):
                run(job,root/"out")
            again=run(job,root/"out",True)
            self.assertEqual(qa["outputs_sha256"],again["outputs_sha256"])
            self.assertEqual(original,digest(src))

    def test_rotated_zoom_with_single_direction_relief(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            config=json.loads((ROOT/"examples"/"terrain.json").read_text(encoding="utf-8"))
            for layer in config["layers"].values():
                layer["path"]=str(ROOT/"examples"/layer["path"])
                layer["hillshade"]="single"
            config["rotation_deg"]=12
            config["styles"]["area"]={"semantics":"symbol","name":"Catchment","color":"tan"}
            config["layers"]["area"]={"path":str(ROOT/"examples"/"data"/"basin.gpkg"),
                                      "kind":"polygon","style":"area"}
            plane=Plane(32611,12)
            x,y=plane.turn*(452000,4202000)
            config["panels"][0]["inset"]={"mode":"zoom","layers":["area"],
                "extent":[x-3000,y-2000,x+3000,y+2000],"width_pt":60}
            path=root/"job.json";path.write_text(json.dumps(config),encoding="utf-8")
            qa=run(path,root/"out")
            self.assertEqual(qa["panels"][0]["inset"]["mode"],"zoom")
            self.assertGreaterEqual(min(qa["export"]["embedded_raster_dpi"][0]),500)

    def test_continuous_legends_show_both_ends_and_centre_with_three_leaders(self):
        config=json.loads((ROOT/"examples"/"terrain.json").read_text(encoding="utf-8"))
        for layer in config["layers"].values():
            layer["path"]=str(ROOT/"examples"/layer["path"])
        style_key=next(iter(config["styles"]))
        style=config["styles"][style_key]
        style.update(semantics="continuous",range=[200,1600])
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            job=root/"job.json"
            for orientation in ("horizontal","vertical"):
                with self.subTest(orientation=orientation):
                    style["legend_orientation"]=orientation
                    job.write_text(json.dumps(config),encoding="utf-8")
                    qa=run(job,root/orientation)
                    self.assertEqual(qa["styles"][style_key]["legend_ticks"],[200,900,1600])
                    self.assertEqual(qa["styles"][style_key]["legend_orientation"],orientation)
                    svg=ET.parse(root/orientation/"map.svg").getroot()
                    legend=next(el for el in svg.iter() if el.get("id")=="legend_1")
                    ticks=[el for el in legend.findall(".//{*}path")
                           if "stroke: #2e2e2e" in el.get("style","")]
                    self.assertEqual(len(ticks),3)
                    rendered=[el.text for el in legend.findall(".//{*}text")]
                    for label in ("200","900","1600"):
                        self.assertIn(label,rendered)

    def test_small_legend_and_larger_accessories_fit_clear_frame_corners(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            source=root/"data.gpkg"
            gpd.GeoDataFrame({"depth":[200]},geometry=[box(454000,4204000,458000,4208000)],
                             crs=32611).to_file(source,index=False)
            config={"width_mm":180,"crs":"EPSG:32611",
                    "layers":{"data":{"path":source.name,"kind":"polygon","style":"depth","field":"depth"}},
                    "styles":{"depth":{"name":"Depth","semantics":"continuous","unit":"m","range":[0,400]}},
                    "panels":[{"layers":["data"],"extent":[450000,4200000,462000,4212000]}]}
            job=root/"job.json"
            job.write_text(json.dumps(config))
            qa=run(job,root/"out")
            panel=qa["panels"][0]
            key=qa["inside_legends"][0]
            self.assertEqual(key["anchor"],"lower-right")
            self.assertFalse(qa["legend_boxes_pt"])
            self.assertTrue(box(*panel["bbox_pt"]).contains_properly(box(*key["bbox_pt"])))
            for name in ("north","scale"):
                self.assertGreater(panel["furniture"][name]["size_factor"],1)
            svg=ET.parse(root/"out"/"map.svg").getroot()
            title=next(el for el in svg.findall(".//{*}text") if el.text=="Depth (m)")
            self.assertIn("font-weight: 700",title.get("style",""))
            self.assertIn("font-size: 11px",title.get("style",""))

    def test_clear_centre_and_upper_left_do_not_qualify_for_an_inside_legend(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            source=root/"data.gpkg"
            occupied=box(450000,4200000,462000,4201500).union(box(460500,4201500,462000,4212000))
            gpd.GeoDataFrame(geometry=[occupied],crs=32611).to_file(source,index=False)
            config={"width_mm":180,"crs":"EPSG:32611",
                    "layers":{"data":{"path":source.name,"kind":"polygon","style":"unit"}},
                    "styles":{"unit":{"name":"Study area","semantics":"symbol","color":"tan"}},
                    "panels":[{"layers":["data"],"extent":[450000,4200000,462000,4212000]}]}
            job=root/"job.json"
            job.write_text(json.dumps(config))
            qa=run(job,root/"out")
            self.assertFalse(qa["inside_legends"])
            self.assertEqual(len(qa["legend_boxes_pt"]),1)

    def test_overlapping_panel_legend_sets_remain_together_outside(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            source=root/"data.gpkg"
            gpd.GeoDataFrame(geometry=[box(455000,4205000,457000,4207000)],crs=32611).to_file(source,index=False)
            keys=("shared","local","regional")
            config={"width_mm":220,"crs":"EPSG:32611",
                    "layers":{k:{"path":source.name,"kind":"polygon","style":k} for k in keys},
                    "styles":{k:{"name":k,"semantics":"symbol","color":"tan"} for k in keys},
                    "panels":[{"layers":["shared",k],"extent":[450000,4200000,462000,4212000]}
                              for k in ("local","regional")]}
            job=root/"job.json"
            job.write_text(json.dumps(config))
            qa=run(job,root/"out")
            self.assertEqual([pan["legend_styles"] for pan in qa["panels"]],
                             [["shared","local"],["shared","regional"]])
            self.assertFalse(qa["inside_legends"])
            self.assertEqual(len(qa["legend_boxes_pt"]),3)

    def test_external_footer_reflows_many_classes_without_shrinking_the_map(self):
        config=json.loads((ROOT/"examples"/"time-series.json").read_text(encoding="utf-8"))
        for layer in config["layers"].values():
            layer["path"]=str(ROOT/"examples"/layer["path"])
        config["styles"]["index"]["breaks"]=list(range(0,56,5))
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            job=root/"job.json";job.write_text(json.dumps(config),encoding="utf-8")
            qa=run(job,root/"out")
            blocks=[box(*v["bbox_pt"]) for v in qa["panels"][-1]["furniture"].values()]
            blocks.append(box(*qa["legend_boxes_pt"][0]))
            self.assertEqual(qa["shared_footer"]["layout"],"inline")
            self.assertLess(max(b.centroid.y for b in blocks)-min(b.centroid.y for b in blocks),.1)
            self.assertTrue(all(a.bounds[2]+10<b.bounds[0] for a,b in zip(blocks,blocks[1:])))
            self.assertFalse(any(s.casefold()=="nodata" for s,_ in qa["text_boxes_pt"]))
            entries=[box(*b) for s,b in qa["text_boxes_pt"] if s.startswith("[")]
            self.assertEqual(len(entries),11)
            self.assertGreater(len({round(b.bounds[0]) for b in entries}),1)
            self.assertGreater(len({round(b.bounds[1]) for b in entries}),1)
            self.assertTrue(all(blocks[-1].covers(b) for b in entries))
            for panel in qa["panels"]:
                x,y,X,Y=panel["bbox_pt"]
                self.assertAlmostEqual((X-x)/(Y-y),config["panel_aspect"])

    def test_wide_legend_falls_back_without_clipping_fixed_page(self):
        config=json.loads((ROOT/"examples"/"time-series.json").read_text(encoding="utf-8"))
        for layer in config["layers"].values():
            layer["path"]=str(ROOT/"examples"/layer["path"])
        config["height_mm"]=80
        config["styles"]["index"]["name"]=("Canopy cover by survey and observation class at monitored "
                                           "sample locations throughout the full regional survey area")
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); job=root/"job.json";job.write_text(json.dumps(config),encoding="utf-8")
            qa=run(job,root/"out")
            self.assertEqual(qa["shared_footer"]["layout"],"stacked")
            self.assertAlmostEqual(qa["physical_pt"][1]*25.4/72,80)
            key=box(*qa["legend_boxes_pt"][0])
            self.assertTrue(all(key.bounds[3]<v["bbox_pt"][1] for v in qa["panels"][-1]["furniture"].values()))


    def test_corner_furniture_shared_latitudes_and_exact_overview_locator(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            src=root/"point.gpkg"
            gpd.GeoDataFrame(geometry=[box(455000,4205000,457000,4207000).centroid],
                             crs=32611).to_file(src,index=False)
            local=[450000,4200000,462000,4212000]
            config={"width_mm":215,"crs":"EPSG:32611","columns":3,"panel_aspect":1,
                    "common_extent":False,
                    "layers":{"point":{"path":src.name,"kind":"point","style":"site"}},
                    "styles":{"site":{"name":"Site","semantics":"symbol","color":"black"},
                              "focus":{"name":"Inset frame","semantics":"symbol","color":"black"}},
                    "panels":[{"layers":["point"],"extent":local,"view_padding":[.02,.04,.02,.01]}
                              for _ in range(3)]+
                             [{"layers":["point"],"extent":[454000,4204000,458000,4208000],
                               "locator":{"panel":1,"style":"focus"}}]}
            job=root/"job.json"
            job.write_text(json.dumps(config))
            qa=run(job,root/"out")
            panels=qa["panels"]
            self.assertEqual(sum("north" in p["furniture"] for p in panels),1)
            for panel in panels[:3]:
                scale=panel["furniture"]["scale"]
                self.assertEqual(scale["anchor"],"lower-left")
                self.assertEqual(scale["white_padding_pt"],5)
                self.assertTrue(box(*panel["bbox_pt"]).contains_properly(box(*scale["bbox_pt"])))
            self.assertTrue(panels[0]["graticule"]["left"]["labels"])
            self.assertFalse(panels[1]["graticule"]["left"]["labels"])
            self.assertFalse(panels[1]["graticule"]["right"]["labels"])
            self.assertTrue(panels[2]["graticule"]["right"]["labels"])
            self.assertEqual(panels[-1]["locator"]["extent"],panels[0]["extent"])
            self.assertTrue(box(*panels[-1]["extent"]).contains_properly(box(*panels[0]["extent"])))
            svg=(root/"out"/"map.svg").read_text(encoding="utf-8")
            self.assertEqual(svg.count('-north-backing"'),1)
            self.assertIn('id="panel-4-locator"',svg)


if __name__=="__main__":
    unittest.main()

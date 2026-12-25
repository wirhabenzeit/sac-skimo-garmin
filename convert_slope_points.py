#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "ogr2osm>=1.2.0",
#   "typer>=0.12.3",
# ]
# ///
from __future__ import annotations

import logging
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import ogr2osm
import ogr2osm.ogr_datasource as ogr_datasource
import typer


ROOT = Path(__file__).resolve().parent


CLASS_TO_SLOPE = {
    "200": "45",
    "222": "40",
    "244": "35",
    "242": "30",
}


class SlopePointTranslation(ogr2osm.TranslationBase):
    def __init__(self):
        super().__init__()
        self.ways = None
        self.relations = None

    def filter_layer(self, layer):
        return layer

    def filter_feature(self, ogrfeature, layer_fields, reproject):
        return ogrfeature

    def filter_tags(self, tags):
        class_val = tags.get("class")
        grid_res = tags.get("grid_res")

        slope = CLASS_TO_SLOPE.get(str(class_val))
        if slope is None or grid_res is None:
            return {}

        return {
            "sac:slope": slope,
            "sac:slope_res": str(grid_res),
        }

    def merge_tags(self, geometry_type, tags_existing_geometry, tags_new_geometry):
        return {**tags_existing_geometry, **tags_new_geometry}


def run_ogr2osm(input_path: Path, output_path: Path) -> None:
    ogr2osmlogger = logging.getLogger("ogr2osm")
    ogr2osmlogger.setLevel(logging.ERROR)
    ogr2osmlogger.addHandler(logging.StreamHandler())

    orig_get_driver = ogr_datasource.ogr.GetDriverByName

    def get_driver(name: str):
        if name == "Memory":
            mem_driver = orig_get_driver("MEM")
            if mem_driver is not None:
                return mem_driver
        return orig_get_driver(name)

    ogr_datasource.ogr.GetDriverByName = get_driver

    translation = SlopePointTranslation()
    datasource = ogr2osm.OgrDatasource(translation)
    datasource.open_datasource(str(input_path))

    osmdata = ogr2osm.OsmData(translation)
    osmdata.process(datasource)

    datawriter = ogr2osm.OsmDataWriter(str(output_path))
    osmdata.output(datawriter)


def _convert_nodes_to_short_lines(input_path: Path, output_path: Path) -> None:
    tree = ET.parse(input_path)
    root = tree.getroot()

    ids = []
    for elem in root.iter():
        if "id" in elem.attrib:
            try:
                ids.append(int(elem.get("id")))
            except (TypeError, ValueError):
                continue
    next_id = min(ids) - 1 if ids else -1

    offset_deg = 0.00005
    nodes = root.findall("node")
    for node in nodes:
        tags = [t for t in list(node) if t.tag == "tag"]
        if not tags:
            continue

        tag_pairs = [(t.get("k"), t.get("v")) for t in tags]
        for t in tags:
            node.remove(t)

        try:
            lat = float(node.get("lat"))
            lon = float(node.get("lon"))
        except (TypeError, ValueError):
            continue

        new_node_id = str(next_id)
        next_id -= 1
        new_node = ET.Element(
            "node",
            id=new_node_id,
            lat=f"{lat:.7f}",
            lon=f"{(lon + offset_deg):.7f}",
            visible="true",
        )
        root.append(new_node)

        way_id = str(next_id)
        next_id -= 1
        way = ET.Element("way", id=way_id, visible="true")
        way.append(ET.Element("nd", ref=node.get("id")))
        way.append(ET.Element("nd", ref=new_node_id))
        for k, v in tag_pairs:
            if k is None or v is None:
                continue
            way.append(ET.Element("tag", k=k, v=v))
        root.append(way)

    tree.write(output_path, encoding="UTF-8", xml_declaration=True)


def convert(
    input_path: Path = typer.Option(
        ..., "-i", "--input", exists=True, help="Input slope points GPKG."
    ),
    output_path: Path = typer.Option(
        ..., "-o", "--output", help="Output OSM file."
    ),
    as_lines: bool = typer.Option(
        True,
        "--as-lines/--as-points",
        help="Render slope points as tiny line segments to avoid POI declutter.",
    ),
) -> None:
    input_path = (ROOT / input_path) if not input_path.is_absolute() else input_path
    output_path = (ROOT / output_path) if not output_path.is_absolute() else output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        raise typer.BadParameter(f"Missing {input_path}.")

    print(f"▶ Converting {input_path} -> {output_path}...")
    if as_lines:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / "slope_points.osm"
            run_ogr2osm(input_path, tmp_path)
            _convert_nodes_to_short_lines(tmp_path, output_path)
    else:
        run_ogr2osm(input_path, output_path)


if __name__ == "__main__":
    typer.run(convert)

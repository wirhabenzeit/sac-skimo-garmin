#!/usr/bin/env python3
"""Convert the Alps-wide ski route database (Alps.sqlite) to OSM XML for mkgmap.

Routes sharing the same track are merged, so each stretch is drawn only once and
is labelled with the targets it leads to, e.g. "Rinderhorn ZS".

Needs only the standard library and GDAL's `ogr2ogr` on the PATH.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import quoteattr

# `diff` codes, verified against `difficulty_de` in ski_routes_2056.gpkg. 0 = ungraded.
GRADES = ["", "L", "L+", "WS-", "WS", "WS+", "ZS-", "ZS", "ZS+", "S-", "S", "S+", "SS-", "SS"]
MAX_TARGETS = 3

Node = tuple[int, int]  # lon, lat in 1e-6 degrees
Edge = tuple[Node, Node]


def edge(a: Node, b: Node) -> Edge:
    return (a, b) if a < b else (b, a)


def load_routes(path: Path) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "alps.geojson"
        subprocess.run(
            ["ogr2ogr", "-f", "GeoJSON", "-t_srs", "EPSG:4326", "-dim", "XY",
             "-lco", "COORDINATE_PRECISION=6", str(out), str(path), "alps"],
            check=True,
        )
        return json.loads(out.read_text())["features"]


def label(routes: list[dict]) -> str:
    """Name the nearest targets first, each with its grade (or range of grades)."""
    grades: dict[str, set[int]] = {}
    for r in sorted(routes, key=lambda r: r["length"]):
        grades.setdefault(r["stop"], set()).add(r["diff"])
    parts = []
    for stop, codes in list(grades.items())[:MAX_TARGETS]:
        known = sorted(codes - {0})
        text = ""
        if known:
            text = GRADES[known[0]]
            if len(known) > 1:
                text += f"..{GRADES[known[-1]]}"
        parts.append(f"{stop} {text}".strip())
    if len(grades) > MAX_TARGETS:
        parts.append(f"+{len(grades) - MAX_TARGETS}")
    return ", ".join(parts)


def build_chains(features: list[dict]) -> list[tuple[list[Node], frozenset[int]]]:
    """Merge shared segments, then join them into lines with a constant route set."""
    users: dict[Edge, set[int]] = defaultdict(set)
    for i, f in enumerate(features):
        pts = [(round(x * 1e6), round(y * 1e6)) for x, y in f["geometry"]["coordinates"]]
        for a, b in zip(pts, pts[1:]):
            if a != b:
                users[edge(a, b)].add(i)

    neighbours: dict[Node, list[Node]] = defaultdict(list)
    for a, b in users:
        neighbours[a].append(b)
        neighbours[b].append(a)

    def is_break(n: Node) -> bool:
        nb = neighbours[n]
        return len(nb) != 2 or users[edge(n, nb[0])] != users[edge(n, nb[1])]

    seen: set[Edge] = set()
    chains = []

    def walk(start: Node, nxt: Node) -> None:
        line = [start, nxt]
        seen.add(edge(start, nxt))
        while not is_break(line[-1]):
            nb = neighbours[line[-1]]
            following = nb[1] if nb[0] == line[-2] else nb[0]
            e = edge(line[-1], following)
            if e in seen:
                break
            seen.add(e)
            line.append(following)
        chains.append((line, frozenset(users[edge(start, nxt)])))

    for n in list(neighbours):
        if is_break(n):
            for m in neighbours[n]:
                if edge(n, m) not in seen:
                    walk(n, m)
    for a, b in users:  # closed loops without any junction
        if (a, b) not in seen:
            walk(a, b)
    assert len(seen) == len(users)
    return chains


def write_osm(chains, features: list[dict], path: Path) -> None:
    ids: dict[Node, int] = {}
    for line, _ in chains:
        for n in line:
            ids.setdefault(n, len(ids) + 1)
    with path.open("w", encoding="utf-8") as out:
        out.write('<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6">\n')
        for (x, y), i in ids.items():
            out.write(f'<node id="{i}" version="1" lat="{y / 1e6:.6f}" lon="{x / 1e6:.6f}"/>\n')
        for i, (line, routes) in enumerate(chains, 1):
            name = label([features[r]["properties"] for r in routes])
            out.write(f'<way id="{i}" version="1">')
            out.writelines(f'<nd ref="{ids[n]}"/>' for n in line)
            out.write('<tag k="piste:type" v="skitour"/><tag k="sac:access" v="standard"/>')
            out.write(f'<tag k="name" v={quoteattr(name)}/></way>\n')
        out.write("</osm>\n")
    print(f"{len(features)} routes -> {len(chains)} lines, {len(ids)} points")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("-i", "--input", type=Path, required=True, help="Alps.sqlite")
    p.add_argument("-o", "--output", type=Path, required=True, help="OSM XML output")
    args = p.parse_args()
    features = load_routes(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_osm(build_chains(features), features, args.output)


if __name__ == "__main__":
    main()

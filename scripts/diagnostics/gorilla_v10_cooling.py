"""Recheck nominal V10 air corridors against every mesh in an assembled manifest.

All coordinates and areas use mm. These bounded witnesses test geometric
connectivity only. They are not CFD domains, leakage models or fan curves.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import build123d as bd
import manifold3d as m
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[2]
sys.path.extend([str(ROOT / "src"), str(ROOT / "scripts/cad/gorilla_v10")])
import inlets


def solid(mesh):
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces() & mesh.unique_faces())
    mesh.remove_unreferenced_vertices()
    shape = m.Manifold(
        m.Mesh64(
            np.array(mesh.vertices, dtype=np.float64),
            np.array(mesh.faces, dtype=np.uint64),
        )
    )
    if shape.status() != m.Error.NoError or shape.volume() <= 0:
        raise ValueError(f"Unusable specimen {shape.status()} {shape.volume()}")
    return shape


def tess(shape):
    vertices, faces = shape.tessellate(0.10, 0.12)
    return solid(trimesh.Trimesh([list(v) for v in vertices], faces, process=False))


def box(x, y, z, w, d, h):
    return m.Manifold.cube((w, d, h)).translate((x, y, z))


def passages():
    # Nominal cavity. The measured solids, including the actual fan blades,
    # core and louvers, are subtracted later using the assembly manifest.
    front = inlets._inlet_frame(
        bd.Solid.extrude(bd.Face(inlets._profile()), (0, 144, 0)).translate((0, -76, 0))
    )
    neck = [
        (-240, 113, 222, 2100, 2160),
        (-300, 114, 221, 2100, 2160),
        (-352, 131, 222, 2072, 2134),
        (-390, 139, 230, 2042, 2102),
        (-446, 143, 230, 2029, 2086),
    ]
    walls = [
        bd.Wire.make_polygon(
            [(x + 3, y, z + 3), (u - 3, y, z + 3), (u - 3, y, h - 3), (x + 3, y, h - 3)]
        )
        for y, x, u, z, h in neck
    ]
    upper = (
        tess(front)
        + tess(inlets._passage(True))
        + tess(bd.Solid.make_loft(walls, ruled=True))
        + box(146, -510, 2032, 81, 64, 51)
    )
    centre = (
        box(-28, -500, 1680, 56, 119, 60)
        .translate((0, 451, -2010))
        .rotate((8.5, 0, 0))
        .translate((0, -451, 2010))
        + box(-24, -380, 1710, 48, 43, 205)
        + box(0, -373, 1848, 302, 33, 78)
        + box(236, -396, 1837, 88, 45, 104)
        + box(238, -500, 1840, 96, 104, 98)
    )
    bottom = (
        box(230, -378, 1500, 99, 107, 299)
        + box(281.5, -374, 1795, 38, 63, 35)
        + box(281.5, -379, 1810, 44, 68, 99)
        + box(244, -396, 1840, 84, 18, 98)
        + box(238, -500, 1840, 96, 104, 98)
    )
    return {"upper": upper, "centre": centre, "bottom": bottom}


def measure(air, route, sign):
    # Independent endpoint sections on the same connected component.
    yz = air.rotate((-90, 0, 0))
    if route == "upper":
        local = air.translate((-310 * sign, -208, -1889)).rotate((0, 0, 20 * sign))
        local = local.rotate((-90, 0, 0))
        return {
            "entry": local.slice(-45).area(),
            "core": local.slice(61).area(),
            "rotor": yz.slice(197.25).area(),
            "grille": yz.slice(454).area(),
            "exit": yz.slice(503).area(),
        }
    outflow = (air ^ box(286 * sign - 60, -501, 1820, 120, 110, 135)).rotate(
        (-90, 0, 0)
    )
    result = {"exit": outflow.slice(492).area(), "fan": outflow.slice(403).area()}
    if route == "centre":
        # Clip to the centre intake so the rear grille is excluded.
        trim = air ^ box(-30, -490, 1650, 60, 130, 120)
        raw = (
            trim.translate((0, 451, -2010))
            .rotate((-8.5, 0, 0))
            .translate((0, -451, 2010))
        )
        local = raw.rotate((-90, 0, 0))
        result.update(entry=local.slice(481).area(), throat=local.slice(454).area())
    else:
        result.update(entry=air.slice(1505).area(), throat=air.slice(1804).area())
    return result


def audit(folder):
    manifest = (folder / "manifest.json").read_bytes()
    document = json.loads(manifest)
    rows = document["parts"]
    pose = document.get("metadata", {}).get("stance", {}).get("world_transforms_mm", {})
    # Transform all solids using the same rigid inverse. This preserves arm,
    # hip and waist posture relative to the air ducts.
    inverse = np.linalg.inv(np.asarray(pose.get("root", np.eye(4)), dtype=float))
    for part in rows:
        corners = trimesh.bounds.corners(np.array(part["bbox_mm"]))
        local = trimesh.transform_points(corners, inverse)
        part["bbox_mm"] = [local.min(axis=0), local.max(axis=0)]
    info = {
        "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "assembly_parts": len(rows),
        "world_to_probe": inverse.tolist(),
        "area_units": "mm2",
        "routes": {},
        "mesh_hashes": {},
        "conservative_boxes": [],
    }
    info["inlet_geometry_sha256"] = hashlib.sha256(
        Path(inlets.__file__).read_bytes()
    ).hexdigest()
    info["diagnostic_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    cache = {}
    for kind, right in passages().items():
        for tag, sign in (("R", 1), ("L", -1)):
            path = right if sign == 1 else right.mirror((1, 0, 0))
            lo, hi = np.array(path.bounding_box()).reshape(2, 3)
            tools = []
            for part in rows:
                a, b = np.array(part["bbox_mm"])
                if np.any(b < lo - 0.1) or np.any(a > hi + 0.1):
                    continue
                name = part["name"]
                if name not in cache:
                    src = folder / part["mesh_stl"]
                    info["mesh_hashes"][name] = hashlib.sha256(
                        src.read_bytes()
                    ).hexdigest()
                    try:
                        mesh = trimesh.load_mesh(src, process=False)
                        mesh.apply_transform(inverse)
                        cache[name] = solid(mesh)
                    except ValueError:
                        # Conservative substitution, recorded. A false blockage
                        # needs a native check before changing the part.
                        info["conservative_boxes"].append(name)
                        cache[name] = box(*(a - 0.01), *(b - a + 0.02))
                        print("Conservative enclosure", name, flush=True)
                tools.append(cache[name])
            air = m.Manifold.batch_boolean([path, *tools], m.OpType.Subtract)
            if air.status() != m.Error.NoError:
                raise RuntimeError(air.status())
            # Keep internal negative surfaces (rotor bores etc.) when
            # measuring the whole bounded passage. The two end probes must
            # both be in the same exterior-connected shell.
            main = max(air.decompose(), key=lambda s: s.volume())
            readings = measure(air, kind, sign)
            check = measure(main, kind, sign)
            result = {
                "candidates": len(tools),
                "bounded_volume_mm3": air.volume(),
                "sections": readings,
                "connected_entry": check["entry"],
                "connected_exit": check["exit"],
                "contiguous": min(check["entry"], check["exit"]) > 1.0,
            }
            print(kind, tag, result, flush=True)
            info["routes"][kind + "_" + tag] = result
    data = info["routes"]
    info["lower_combined_throat_mm2"] = data["centre_R"]["sections"]["throat"] + sum(
        data["bottom_" + tag]["sections"]["throat"] for tag in "RL"
    )
    info["all_routes_contiguous"] = all(rec["contiguous"] for rec in data.values())
    info["notes"] = [
        "Each path is bounded. An end section tests external reach, not actual aperture area.",
        "The common centre inlet is counted once.",
        "Static geometry only. No pressure, heat transfer, leakage or dynamic claims.",
    ]
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("assembly", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    args.output.write_text(json.dumps(audit(args.assembly), indent=2) + "\n")

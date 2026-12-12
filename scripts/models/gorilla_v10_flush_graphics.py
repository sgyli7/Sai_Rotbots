"""GORILLA lettering for the V10 flush assembly, world millimetres.

Only visual STL surfaces and their corner UVs are exported. Projection and
gap checks use the same CAD facet clipping as the previous stance.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from shapely import Polygon, affinity, box, union_all
import trimesh

if __package__:
    from .gorilla_v10_idle_graphics import COLORS, OFFSET, project
else:
    from gorilla_v10_idle_graphics import COLORS, OFFSET, project


def wordmark(width, height):
    """Draw seven individually spaced capitals, centered on the lettering box."""
    g = Polygon([(0, 4), (0, 18), (6, 24), (21, 24), (21, 19), (8, 19),
                 (6, 17), (6, 7), (8, 5), (15, 5), (15, 10), (10, 10),
                 (10, 14), (21, 14), (21, 0), (4, 0)])
    o = Polygon([(0, 4), (0, 18), (6, 24), (18, 24), (22, 20), (22, 6), (16, 0), (4, 0)],
                [[(6, 7), (8, 5), (14, 5), (16, 7), (16, 17), (14, 19), (8, 19), (6, 17)]])
    r = Polygon([(0, 0), (0, 24), (18, 24), (22, 20), (22, 13), (17, 8),
                 (23, 0), (15, 0), (9, 8), (6, 8), (6, 0)],
                [[(6, 13), (14, 13), (16, 15), (16, 18), (15, 19), (6, 19)]])
    i = box(0, 0, 6, 24)
    ell = Polygon([(0, 0), (0, 24), (6, 24), (6, 5), (18, 5), (18, 0)])
    a = Polygon([(0, 0), (9, 24), (17, 24), (26, 0), (19, 0), (17.5, 4.5),
                 (8.5, 4.5), (7, 0)], [[(10, 9), (13, 18), (16, 9)]])
    letters = [(g, 0), (o, 24), (r, 49), (i, 75), (ell, 84), (ell, 105), (a, 125)]
    glyphs = union_all([affinity.translate(glyph, x) for glyph, x in letters])
    glyphs = affinity.skew(glyphs, xs=12, origin=(0, 0))
    left, _, right, _ = glyphs.bounds
    glyphs = affinity.translate(glyphs, -(left + right) / 2, -12)
    return affinity.scale(glyphs, width / (right - left), height / 24, origin=(0, 0))


def layouts():
    # Projector right is screen right seen from +X,+Y. The number sits on the
    # continuous cheek between the outboard shoulder return and the roll bore.
    one = Polygon([(-65, 12), (-35, 52), (-15, 52), (-15, -36),
                   (-39, -36), (-39, 12), (-65, -16)])
    zero = box(10, -21, 47, 37).buffer(15, quad_segs=12)
    zero -= box(23, -12, 34, 28).buffer(5, quad_segs=8)
    zero -= Polygon([(-9, -18), (-9, -13), (66, 31), (66, 26)])
    # The complete name takes the space previously occupied by a short rule.
    micro = affinity.translate(wordmark(88, 14), 3, -50)
    # Single lime key inset into the stem of the numeral.
    key = Polygon([(-34, -30), (-20, -30), (-20, 3), (-34, -11)])
    legend = union_all([one - key, zero, micro])
    yield ("shoulder_roll_arch_R", "arm", (602, 112, 1955), (.6, .8, 0),
           [("unit_10", "ink_carbon", legend), ("key", "ink_lime", key)])
    badge = affinity.rotate(wordmark(114, 22), -13, origin=(0, 0))
    yield ("torso_crown_wing_R", "root", (160, 235, 2060), (.3, .85, .45),
           [("gorilla", "ink_carbon", badge)])
    rear = affinity.rotate(wordmark(106, 23), 8, origin=(0, 0))
    yield ("shoulder_roll_arch_L", "arm", (-602, -286, 1951), (-.42, -.91, 0),
           [("gorilla_rear", "ink_carbon", rear)])


def build(cad_dir, out):
    cad_dir, out = Path(cad_dir), Path(out)
    if out.resolve() == cad_dir.resolve():
        raise ValueError("Choose a separate output directory for the visual layer")
    source = (cad_dir / "manifest.json").read_bytes()
    data = json.loads(source)
    if data["units"] != "mm":
        raise ValueError("Expected CAD in millimetres")
    stance = data["metadata"].get("stance")
    hosts = {p["name"]: p for p in data["parts"]}
    materials = {m: {"rgba": [v / 255 for v in bytes.fromhex(h)] + [1.0]}
                 for m, h in COLORS.items()}
    parts = []
    (out / "meshes").mkdir(parents=True, exist_ok=True)
    for host, frame, origin, axis, designs in layouts():
        pose = np.eye(4) if stance is None else np.array(stance["world_transforms_mm"][frame])
        part = hosts[host]
        path = cad_dir / part["mesh_stl"]
        mesh = trimesh.load_mesh(path)
        for tag, color, ink, uv, gap in project(mesh, pose, origin, axis, designs):
            name = "ink_" + tag
            filename = f"meshes/{name}.stl"
            uv_file = f"meshes/{name}_uv.json"
            ink.export(out / filename)
            (out / uv_file).write_text(json.dumps(uv.round(7).tolist()) + "\n")
            parts.append(dict(name=name, material=color, rgba=materials[color]["rgba"],
                              link=part["link"], subassembly=part["subassembly"],
                              role="Visual silkscreen on " + host, mesh_stl=filename,
                              host=host, host_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                              uv_json=uv_file, pose_frame=frame, bbox_mm=ink.bounds.tolist(),
                              sampled_gap_mm=gap, area_mm2=round(float(ink.area), 4)))
            print(name, host, gap)
    layer = dict(units="mm", step_file=None, materials=materials, parts=parts,
                 metadata=dict(visual_only=True, robot_id="gorilla_v0_2", revision="v10_flush",
                               source_manifest_sha256=hashlib.sha256(source).hexdigest(),
                               uv_layout="STL triangle corners, u right, v up, one tile per host",
                               projection_offset_mm=OFFSET))
    (out / "manifest.json").write_text(json.dumps(layer, indent=2) + "\n")
    return layer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cad-dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    build(args.cad_dir, args.out)

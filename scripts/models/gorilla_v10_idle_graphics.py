"""Surface graphics for V10 compact. The layer is visual only, in world mm.

Use build(cad_dir, out) with either the neutral or a posed assembly directory.
UV arrays are in STL triangle-corner order (before vertex welding).
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import shapely
from shapely import Polygon, affinity, box, union_all
import trimesh

COLORS = {"ink_carbon": "101110", "ink_lime": "C9F329"}
# Offset only to prevent depth fighting. This is not a coating specification.
OFFSET = 0.1


def wordmark():
    """SAI lettering with matching diagonal cuts in the S and triangular A."""
    s = Polygon([(0, 0), (15, 0), (20, 5), (20, 12), (16, 16), (7, 16),
                 (7, 19), (17, 19), (22, 24), (5, 24), (0, 19), (0, 12),
                 (4, 8), (13, 8), (13, 5), (5, 5)])
    a = Polygon([(21, 0), (30, 24), (40, 24), (49, 0), (41, 0),
                 (40, 4), (30, 4), (29, 0)],
                [[(32, 9), (35, 18), (38, 9)]])
    i = box(51, 0, 58, 24)
    return affinity.skew(union_all([s, a, i]), xs=7, origin=(29, 12))


def layouts():
    # Projector right is screen right seen from +X,+Y. The number sits on the
    # continuous cheek between the outboard shoulder return and the roll bore.
    one = Polygon([(-65, 12), (-35, 52), (-15, 52), (-15, -36),
                   (-39, -36), (-39, 12), (-65, -16)])
    zero = box(10, -21, 47, 37).buffer(15, quad_segs=12)
    zero -= box(23, -12, 34, 28).buffer(5, quad_segs=8)
    zero -= Polygon([(-9, -18), (-9, -13), (66, 31), (66, 26)])
    micro = affinity.translate(affinity.scale(wordmark(), .5, .5, origin=(0, 0)), -38, -57)
    rule = Polygon([(-2, -54), (48, -54), (56, -46), (49, -46), (45, -50), (-2, -50)])
    # Single lime key inset into the stem of the numeral.
    key = Polygon([(-34, -30), (-20, -30), (-20, 3), (-34, -11)])
    legend = union_all([one - key, zero, micro, rule])
    yield ("shoulder_roll_arch_R", "arm", (602, 112, 1955), (.6, .8, 0),
           [("unit_10", "ink_carbon", legend), ("key", "ink_lime", key)])
    badge = affinity.translate(wordmark(), -29, -12)
    badge = affinity.scale(badge, 1.3, 1.3, origin=(0, 0))
    badge = affinity.rotate(badge, -13, origin=(0, 0))
    yield ("torso_crown_wing_R", "root", (160, 235, 2060), (.3, .85, .45),
           [("sai", "ink_carbon", badge)])
    # Rear left shoulder. With the projector facing aft, screen right is +X.
    rear = affinity.translate(wordmark(), -29, -12)
    rear = affinity.scale(rear, 1.65, 1.65, origin=(0, 0))
    rear = affinity.rotate(rear, 8, origin=(0, 0))
    yield ("shoulder_roll_arch_L", "arm", (-600, -286, 1954), (-.42, -.91, 0),
           [("sai_rear", "ink_carbon", rear)])


def project(mesh, pose, origin, axis, designs):
    """Clip each graphic against individual host facets in the posed frame."""
    z = np.asarray(axis) / np.linalg.norm(axis)
    x = np.cross([0, 0, 1], z)
    x /= np.linalg.norm(x)
    frame = np.array([x, np.cross(z, x), z]) @ pose[:3, :3].T
    center = pose[:3, :3] @ origin + pose[:3, 3]
    front = mesh.triangles[mesh.face_normals @ frame[2] > .55]
    local = (front - center) @ frame.T
    low, high = np.array(union_all([d for _, _, d in designs]).bounds).reshape(2, 2)
    faces = local[(local[:, :, 2].mean(axis=1) > -36)
                  & (local[:, :, :2].max(axis=1) >= low).all(axis=1)
                  & (local[:, :, :2].min(axis=1) <= high).all(axis=1)]
    for name, material, design in designs:
        triangles = []
        patches = []
        for face in faces:
            patch = design.intersection(Polygon(face[:, :2]))
            if patch.area < 1e-8:
                continue
            patches.append(patch)
            # Use affine depth on every triangle. A constant separation vector
            # keeps the ink continuous at folds and the two colors registered.
            plane = np.linalg.solve(np.column_stack([face[:, :2], np.ones(3)]), face[:, 2])
            for tri in shapely.constrained_delaunay_triangles(patch).geoms:
                if tri.area < 1e-8:
                    continue
                xy = np.array(shapely.orient_polygons(tri).exterior.coords[:3])
                depth = xy @ plane[:2] + plane[2] + OFFSET
                triangles.append(np.column_stack([xy, depth]) @ frame + center)
        missing = design.area - union_all(patches).area
        overlap = sum(p.area for p in patches) - design.area + missing
        if max(missing, overlap) > 1e-4:
            raise ValueError(f"{name}: uncovered {missing:.5g}, double projection {overlap:.5g} mm²")

        verts = np.array(triangles, dtype=np.float32).reshape(-1, 3)
        ink = trimesh.Trimesh(verts, np.arange(len(verts)).reshape(-1, 3))
        ink.update_faces(ink.nondegenerate_faces())
        area = ink.area_faces @ (ink.face_normals @ frame[2])
        if abs(area - design.area) > .02 or np.min(ink.face_normals @ frame[2]) < .5:
            raise ValueError(f"{name}: ink triangulation failed ({area} vs {design.area} mm²)")
        samples = np.vstack([ink.vertices, ink.triangles_center])
        nearest, dist, idx = trimesh.proximity.closest_point(mesh, samples)
        signed = np.sum((samples - nearest) * mesh.face_normals[idx], axis=1)
        if dist.max() > OFFSET + .001 or signed.min() < .05:
            raise ValueError(f"{name}: surface separation or reversed face {signed.min()}, {dist.max()}")
        uv = ((ink.triangles - center) @ frame[:2].T - low) / (high - low)
        gap = [round(float(t), 6) for t in (dist.min(), dist.max())]
        yield name, material, ink, np.clip(uv, 0, 1), gap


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
                 metadata=dict(visual_only=True, robot_id="gorilla_v0_2", revision="v10_idle",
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

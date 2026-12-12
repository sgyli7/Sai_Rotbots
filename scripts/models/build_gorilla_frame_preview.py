"""Generate the low-bandwidth visual derivative from the published Frame GLB.

Run under Python 3.12 with numpy 2.5.3, trimesh 4.11.1 and manifold3d 3.5.4.
The precision CAD and original render scene remain the design references.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct

import manifold3d as md
import numpy as np
import trimesh

MODEL = Path(__file__).resolve().parents[2] / "robots/gorilla_v0_2"
SOURCE = MODEL / "cad/exports/v10_frame/gorilla_frame.glb"
DEST = MODEL / "models/full/v10_frame/preview.glb"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_glb(src):
    with src.open("rb") as f:
        magic, version, length, size, kind = struct.unpack("<4sIII4s", f.read(20))
        if (magic, version, kind) != (b"glTF", 2, b"JSON") or length != src.stat().st_size:
            raise ValueError(f"{src} is not a GLB. Run git lfs pull first.")
        scene = json.loads(f.read(size))
        size, kind = struct.unpack("<I4s", f.read(8))
        data = f.read()
        if kind != b"BIN\0" or size != len(data):
            raise ValueError("Invalid binary payload")
    return scene, data


def array(scene, data, index):
    info = scene["accessors"][index]
    view = scene["bufferViews"][info["bufferView"]]
    dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}[info["componentType"]]
    width = {"SCALAR": 1, "VEC3": 3}[info["type"]]
    assert "byteStride" not in view
    offset = info.get("byteOffset", 0) + view.get("byteOffset", 0)
    return np.frombuffer(data, dtype, info["count"] * width, offset).reshape(-1, width)


def build(src, dst, revision="v10_frame", keep=()):
    label = {"v10_frame": "V10 Frame", "v10_1": "V10.1"}[revision]
    scene, blob = read_glb(src)
    if src.resolve() == dst.resolve():
        raise ValueError("Choose a separate preview path")
    views, buffers, accessors = [], bytearray(), []

    def store(values, indices=False):
        if indices:
            values = np.asarray(values, dtype="<u2" if np.max(values) < 65535 else "<u4").reshape(-1, 1)
        else:
            values = np.asarray(values, dtype="<f4")
        assert np.isfinite(values).all()
        desc = dict(
            bufferView=len(views), componentType=({2: 5123, 4: 5125}[values.itemsize] if indices else 5126),
            count=len(values), type="SCALAR" if indices else "VEC3",
            min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist(),
        )
        views.append(dict(buffer=0, byteLength=values.nbytes, byteOffset=len(buffers)))
        accessors.append(desc)
        buffers.extend(values.tobytes())
        buffers.extend(bytes(-len(buffers) % 4))
        return len(accessors) - 1

    before, after, altered = 0, 0, 0
    worst = 0.0
    for node in scene["meshes"]:
        node.pop("extras", None)
        prim, = node["primitives"]
        attrs = prim["attributes"]
        xyz = array(scene, blob, attrs["POSITION"])
        normals = array(scene, blob, attrs["NORMAL"])
        faces = array(scene, blob, prim["indices"]).reshape(-1, 3)
        before += len(faces)
        if len(faces) > 160 and node["name"] not in keep and not node["name"].startswith("ink_"):
            raw = trimesh.Trimesh(xyz * 1000., faces, process=True)
            raw.update_faces(raw.unique_faces() & raw.nondegenerate_faces())
            raw.remove_unreferenced_vertices()
            obj = md.Manifold(md.Mesh64(np.array(raw.vertices), np.array(raw.faces, dtype=np.uint64)))
            if obj.status() == md.Error.NoError and not obj.is_empty():
                tolerance = min(.38, max(.035, float(raw.extents.min()) * .018))
                simple = obj.simplify(tolerance)
                if simple.status() == md.Error.NoError and not simple.is_empty() and simple.num_tri() < .9 * len(faces):
                    mesh = simple.to_mesh64()
                    dec = trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=False)
                    change = np.max(abs(raw.bounds - dec.bounds))
                    if change < .5 and abs(dec.volume / raw.volume - 1) < .035 and dec.is_volume:
                        dec = trimesh.graph.smooth_shade(dec, angle=np.radians(26))
                        xyz, normals, faces = dec.vertices * .001, dec.vertex_normals, dec.faces
                        worst = max(worst, float(change))
                        altered += 1
        after += len(faces)
        prim["indices"] = store(faces, True)
        attrs["POSITION"] = store(xyz)
        attrs["NORMAL"] = store(normals)
    scene.update(bufferViews=views, accessors=accessors, buffers=[{"byteLength": len(buffers)}])
    scene["asset"]["generator"] = f"Sai_Rotbots / Gorilla {label} / visual preview"
    payload = json.dumps(scene, separators=(",", ":"), ensure_ascii=False).encode()
    payload += b" " * (-len(payload) % 4)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with dst.open("wb") as out:
        out.write(struct.pack("<4sIII4s", b"glTF", 2, 28+len(payload)+len(buffers), len(payload), b"JSON"))
        out.write(payload)
        out.write(struct.pack("<I4s", len(buffers), b"BIN\0"))
        out.write(buffers)
    actual = trimesh.load(dst, force="scene", process=False)
    assert set(actual.geometry) == {m["name"] for m in scene["meshes"]}
    assert sum(len(m.faces) for m in actual.geometry.values()) == after
    summary = dict(
        robot_id="gorilla_v0_2", revision=revision, units="m",
        purpose="Visual inspection only. No mass, collision or training contract.",
        source_sha256=digest(src), preview_sha256=digest(dst), meshes=len(scene["meshes"]),
        simplified_meshes=altered, source_triangles=before, triangles=after,
        largest_component_bounds_delta_mm=worst, bounds_m=actual.bounds.tolist(),
    )
    if keep:
        summary["unsimplified_surfaces"] = sorted(keep)
    dst.with_suffix(".json").write_text(json.dumps(summary, indent=2)+"\n")
    print(summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--out", type=Path, default=DEST)
    parser.add_argument("--revision", choices=("v10_frame", "v10_1"), default="v10_frame")
    args = parser.parse_args()
    if args.revision != "v10_frame" and (args.source == SOURCE or args.out == DEST):
        parser.error("Use a separate source and destination for a new revision")
    build(args.source, args.out, args.revision)

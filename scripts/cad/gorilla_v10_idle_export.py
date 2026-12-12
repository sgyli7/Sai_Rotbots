"""Export named Gorilla V10 STEP and GLB from a posed, millimetre manifest.

The source is the compact STEP assembly in its source stance. Both manifests
map neutral world coordinates into their respective posed world coordinates.
Optional same-name .brep replacements MUST be in neutral coordinates. GLB uses
the target's already-posed STLs. No hand, linkage or surface geometry is rebuilt.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gc
import hashlib
import json
import multiprocessing as mp
from pathlib import Path
import sys
import tempfile
import time

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/diagnostics"))

DEFAULT_SOURCE = ROOT / "artifacts/gorilla_v0_2/v10/compact"
TO_GLTF = np.array([[0.001, 0, 0, 0], [0, 0, 0.001, 0], [0, -0.001, 0, 0], [0, 0, 0, 1.0]])
# Allow manifest decimal rounding and the STEP integration budget used by
# gorilla_v10_occt.py. CAD centroids and transformed metadata are in mm.
REL = 1.0e-5
CENTRE_TOL = 0.03


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_manifest(directory):
    raw = (directory / "manifest.json").read_bytes()
    data = json.loads(raw)
    names = [p["name"] for p in data["parts"]]
    if (
        data["units"] != "mm"
        or not names
        or len(set(names)) != len(names)
        or len(names) != data["summary"]["part_count"]
        or not all(names)
    ):
        raise ValueError(f"Invalid names, units or part count in {directory}")
    return data, hashlib.sha256(raw).hexdigest()


def frames(data):
    result = {}
    for name, value in data["metadata"]["stance"]["world_transforms_mm"].items():
        m = np.asarray(value, dtype=float)
        if (
            m.shape != (4, 4)
            or not np.isfinite(m).all()
            or not np.allclose(m[3], [0, 0, 0, 1], rtol=0, atol=1.0e-9)
            or not np.allclose(m[:3, :3].T @ m[:3, :3], np.eye(3), rtol=0, atol=1.0e-8)
            or abs(np.linalg.det(m[:3, :3]) - 1) > 1.0e-8
        ):
            raise ValueError(f"Non-rigid transform: {name}")
        result[name] = m
    return result


def require_labels(parts, rows):
    actual = Counter(p.label for p in parts)
    expected = Counter(r["name"] for r in rows)
    if actual != expected:
        raise ValueError(
            f"STEP labels differ: missing={expected - actual}, extra={actual - expected}"
        )


def compose(source, target, step, replacements, dest, forward=False):
    import build123d as bd
    from gorilla_v10_idle_pose import frame_tag as source_frame

    if forward:
        from gorilla_v10_forward_pose import frame_tag as target_frame
    else:
        target_frame = source_frame
    from OCP.gp import gp_Trsf
    from OCP.TopLoc import TopLoc_Location

    original = bd.import_step(step)
    require_labels(original.children, source["parts"])
    by_name = {p.label: p for p in original.children}
    src_rows = {r["name"]: r for r in source["parts"]}
    src, dst = frames(source), frames(target)
    result = []
    print("Loaded STEP", len(by_name), flush=True)
    for row in target["parts"]:
        n = row["name"]
        matrix = dst[target_frame(row)]
        if n in replacements:
            solid = bd.import_brep(replacements[n])
        else:
            solid = by_name[n]
            matrix = matrix @ np.linalg.inv(src[source_frame(src_rows[n])])
        tr = gp_Trsf()
        tr.SetValues(*matrix[:3, :].ravel().tolist())
        part = bd.Compound.cast(solid.wrapped.Moved(TopLoc_Location(tr)))
        part.label = n
        part.color = bd.Color(*row["rgba"])
        result.append(part)
    model = bd.Compound(
        label="gorilla_v10_forward" if forward else "gorilla_v10_idle", children=result
    )
    if not bd.export_step(model, dest):
        raise RuntimeError(f"Failed to write {dest}")
    print("STEP written", len(result), flush=True)


# The Linux workers inherit the immutable STEP readback; OCCT objects are
# never pickled. The single-worker route works without fork.
_READBACK = []


def inspect(index):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box

    p = _READBACK[index]
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(p.wrapped, g, 1.0e-8)
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(p.wrapped, b, False, False)
    return dict(
        name=p.label,
        rgba=list(p.color) if p.color else None,
        volume_mm3=g.Mass(),
        com_mm=list(g.CentreOfMass().Coord()),
        bounds_mm=np.asarray(b.Get()).reshape(2, 3).tolist(),
        solids=len(p.solids()),
        valid=BRepCheck_Analyzer(p.wrapped).IsValid(),
    )


def verify_step(path, target, workers):
    import build123d as bd

    loaded = bd.import_step(path)
    require_labels(loaded.children, target["parts"])
    _READBACK[:] = loaded.children
    try:
        if workers == 1:
            rows = list(map(inspect, range(len(_READBACK))))
        else:
            with ProcessPoolExecutor(workers, mp_context=mp.get_context("fork")) as pool:
                rows = list(pool.map(inspect, range(len(_READBACK))))
    finally:
        _READBACK.clear()
    problems = []
    expected = {p["name"]: p for p in target["parts"]}
    for r in rows:
        n = r["name"]
        p = expected[n]
        rho = target["materials"][p["material"]]["density_kg_m3"]
        vol = r["volume_mm3"]
        mass = vol * rho * 1.0e-9
        dv = abs(vol - p["volume_mm3"])
        dm = abs(mass - p["mass_kg"])
        dc = float(np.linalg.norm(np.subtract(r["com_mm"], p["com_mm"])))
        db = float(np.abs(np.subtract(r["bounds_mm"], p["bbox_mm"])).max())
        r.update(
            mass_kg=mass,
            volume_error_mm3=dv,
            mass_error_kg=dm,
            centre_error_mm=dc,
            bounds_error_mm=db,
        )
        if (
            r["rgba"] is None
            or not np.allclose(r["rgba"], p["rgba"], atol=1.0e-5, rtol=0)
            or r["solids"] != 1
            or not r["valid"]
            or not np.isfinite([vol, rho, dv, dm, dc, db]).all()
            or vol <= 0
            or rho <= 0
            or dv > 0.005001 + REL * vol
            or dm > 0.000005001 + REL * mass
            or dc > CENTRE_TOL
        ):
            problems.append(n)
    mass = sum(r["mass_kg"] for r in rows)
    total_error = abs(mass - target["summary"]["total_mass_kg"])
    center = np.average([r["com_mm"] for r in rows], axis=0, weights=[r["mass_kg"] for r in rows])
    center_error = float(np.linalg.norm(center - target["summary"]["com_mm"]))
    if total_error > 0.00005001 + REL * mass or center_error > CENTRE_TOL:
        problems.append("assembly")
    return dict(
        parts=rows,
        part_count=len(rows),
        names_match=True,
        total_mass_kg=mass,
        mass_error_kg=total_error,
        com_mm=center.tolist(),
        com_error_mm=center_error,
        max_part_com_error_mm=max(r["centre_error_mm"] for r in rows),
        max_bounds_error_mm=max(r["bounds_error_mm"] for r in rows),
        problems=problems,
    )


def linear_factor(row):
    """glTF baseColorFactor is linear, the manifest colour is sRGB."""
    rgba = np.asarray(row["rgba"], dtype=float)
    if rgba.shape != (4,) or not np.isfinite(rgba).all() or np.any((rgba < 0) | (rgba > 1)):
        raise ValueError(f"Bad RGBA for {row['name']}")
    c = rgba[:3]
    rgb = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.r_[rgb, rgba[3]].tolist()


def graphics_parts(graphics, target, target_dir):
    if graphics is None:
        return [], None
    manifest = (graphics / "manifest.json" if graphics.is_dir() else graphics).resolve()
    data = json.loads(manifest.read_text())
    hosts = {p["name"]: p for p in target["parts"]}
    rows = []
    if data.get("units", "mm") != "mm":
        raise ValueError("Graphics must be posed in millimetres")
    for layer in data["parts"]:
        host = hosts[layer["host"]]
        if (
            layer.get("host_sha256")
            and digest(target_dir / host["mesh_stl"]) != layer["host_sha256"]
        ):
            raise ValueError(f"Stale graphics for {layer['host']}: host mesh changed")
        if layer.get("link", host["link"]) != host["link"]:
            raise ValueError(f"Graphics link mismatch on {layer['name']}")
        rows.append(dict(layer, link=host["link"], mesh_stl=manifest.parent / layer["mesh_stl"]))
    if not rows:
        raise ValueError("Empty graphics manifest")
    return rows, digest(manifest)


def write_materials(tree, rows):
    # trimesh packs PBR colour factors as 8-bit values. Write the sRGB
    # transfer in full precision, including near-black paint and lettering.
    materials = []
    remap = {}
    for mesh in tree["meshes"]:
        row = rows[mesh["name"]]
        rgba = linear_factor(row)
        metal = any(
            t in row["material"] for t in ("shaft", "titanium", "gunmetal", "steel", "bronze")
        )
        key = (row["material"], tuple(rgba))
        if key not in remap:
            remap[key] = len(materials)
            materials.append(
                dict(
                    name=row["material"],
                    doubleSided=True,
                    alphaMode="OPAQUE" if rgba[3] == 1 else "BLEND",
                    pbrMetallicRoughness=dict(
                        baseColorFactor=rgba,
                        metallicFactor=0.65 if metal else 0.16,
                        roughnessFactor=0.37,
                    ),
                )
            )
        for primitive in mesh["primitives"]:
            primitive["material"] = remap[key]
    tree["materials"] = materials


def verify_materials(dest, rows):
    with dest.open("rb") as f:
        f.seek(12)
        length = int.from_bytes(f.read(4), "little")
        if f.read(4) != b"JSON":
            raise ValueError("Missing GLB header")
        tree = json.loads(f.read(length))
    for mesh in tree["meshes"]:
        row = rows[mesh["name"]]
        for primitive in mesh["primitives"]:
            mat = tree["materials"][primitive["material"]]
            if mat["name"] != row["material"] or not np.allclose(
                mat["pbrMetallicRoughness"]["baseColorFactor"],
                linear_factor(row),
                atol=1.0e-7,
                rtol=0,
            ):
                raise ValueError(f"GLB colour mismatch for {mesh['name']}")


def export_glb(target_dir, target, dest, graphics=None):
    markings, graphics_sha = graphics_parts(graphics, target, target_dir)
    rows = {p["name"]: p for p in [*target["parts"], *markings]}
    if len(rows) != len(target["parts"]) + len(markings):
        raise ValueError("Duplicated geometry names in graphics manifest")
    scene = trimesh.Scene()
    hashes = hashlib.sha256()
    expected = {}
    for p in rows.values():
        n = p["name"]
        path = target_dir / p["mesh_stl"]
        hashes.update(n.encode() + b"\0" + bytes.fromhex(digest(path)))
        m = trimesh.load_mesh(path)
        m.update_faces(m.nondegenerate_faces() & m.unique_faces())
        m.remove_unreferenced_vertices()
        if not len(m.faces) or not np.isfinite(m.vertices).all():
            raise ValueError(f"Invalid mesh {n}")
        m = trimesh.graph.smooth_shade(m, angle=np.radians(26))
        m.apply_transform(TO_GLTF)
        scene.add_geometry(m, geom_name=n, node_name=n, parent_node_name=p["link"])
        expected[n] = m.bounds.copy(), len(m.faces)
    for link in {p["link"] for p in target["parts"]}:
        scene.graph.update(frame_to=link, frame_from=scene.graph.base_frame, matrix=np.eye(4))
    scene.export(
        dest, include_normals=True, tree_postprocessor=lambda tree: write_materials(tree, rows)
    )
    verify_materials(dest, rows)
    del scene
    reloaded = trimesh.load(dest, force="scene", process=False)
    if set(reloaded.geometry) != set(expected) or set(reloaded.graph.nodes_geometry) != set(
        expected
    ):
        raise ValueError("GLB readback part names do not match")
    errors = []
    for n, (bounds, count) in expected.items():
        transform, geom = reloaded.graph[n]
        mesh = reloaded.geometry[geom]
        if geom != n or len(mesh.faces) != count or not np.allclose(transform, np.eye(4)):
            raise ValueError(f"GLB placement or face count mismatch: {n}")
        errors.append(float(np.abs(mesh.bounds - bounds).max() * 1000))
    return dict(
        part_count=len(expected),
        graphics_count=len(markings),
        graphics_sha256=graphics_sha,
        colours_match=True,
        mesh_digest=hashes.hexdigest(),
        names_match=True,
        max_roundtrip_error_mm=max(errors),
        bounds_m=reloaded.bounds.tolist(),
        problems=[] if max(errors) < 0.001 else ["geometry"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Default compact, or flush with --forward")
    parser.add_argument(
        "--forward",
        action="store_true",
        help="Map source using idle frames and destination using forward-knee frames",
    )
    parser.add_argument("--target-dir", type=Path, required=True)
    parser.add_argument("--replace-dir", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--graphics", type=Path, help="Posed visual-only graphics manifest or containing directory"
    )
    parser.add_argument("--workers", type=int, default=2)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--step-only", action="store_true")
    mode.add_argument("--glb-only", action="store_true")
    args = parser.parse_args()
    start = time.monotonic()
    src = (
        args.source_dir or (DEFAULT_SOURCE.with_name("flush") if args.forward else DEFAULT_SOURCE)
    ).resolve()
    target_dir = args.target_dir.resolve()
    out = (args.out or target_dir).resolve()
    if out == src or args.workers < 1:
        parser.error("Choose an output different from the source directory and at least one worker")
    target, target_sha = read_manifest(target_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = dict(
        forward=args.forward,
        target_manifest_sha256=target_sha,
        exporter_sha256=digest(Path(__file__)),
        scope="Rigid export and readback only, no interference or motion test",
    )
    products = []
    with tempfile.TemporaryDirectory(dir=out, prefix="idle_export_") as tmp:
        tmp = Path(tmp)
        if not args.glb_only:
            source, src_sha = read_manifest(src)
            step = src / (source["step_file"] or "gorilla_v10.step")
            replacements = {}
            if args.replace_dir:
                if not args.replace_dir.is_dir():
                    parser.error("Invalid replacement directory")
                replacements = {p.stem: p for p in args.replace_dir.glob("*.brep")}
            names = {p["name"] for p in target["parts"]}
            replacements = {n: path for n, path in replacements.items() if n in names}
            missing = names - {p["name"] for p in source["parts"]} - set(replacements)
            if missing:
                raise ValueError(f"Missing native input for {sorted(missing)}")
            for name, mat in target["materials"].items():
                if name in source["materials"] and mat.get("density_kg_m3") != source["materials"][
                    name
                ].get("density_kg_m3"):
                    raise ValueError(f"Density changed for source material {name}")
            report.update(
                source_manifest_sha256=src_sha,
                source_step_sha256=digest(step),
                replacements={key: digest(p) for key, p in replacements.items()},
            )
            dest = tmp / "gorilla_v10.step"
            compose(source, target, step, replacements, dest, args.forward)
            gc.collect()
            report["step"] = verify_step(dest, target, args.workers)
            products.append(dest)
            print(
                "STEP checked",
                report["step"]["problems"][:10],
                round(time.monotonic() - start, 1),
                flush=True,
            )
        if not args.step_only:
            dest = tmp / "gorilla_v10.glb"
            report["glb"] = export_glb(target_dir, target, dest, args.graphics)
            products.append(dest)
            print(
                "GLB checked",
                report["glb"]["part_count"],
                round(time.monotonic() - start, 1),
                flush=True,
            )
        if not args.glb_only and (
            digest(step) != report["source_step_sha256"]
            or digest(src / "manifest.json") != src_sha
            or any(
                digest(path) != report["replacements"][name] for name, path in replacements.items()
            )
        ):
            raise RuntimeError("Source STEP, manifest or replacement changed during export")
        if digest(target_dir / "manifest.json") != target_sha:
            raise RuntimeError("Target manifest changed during export")
        report["passed"] = not any(report[k]["problems"] for k in ("step", "glb") if k in report)
        report["sha256"] = {p.name: digest(p) for p in products}
        report["elapsed_s"] = round(time.monotonic() - start, 2)
        receipt = tmp / "idle_export.json"
        receipt.write_text(json.dumps(report, indent=2, allow_nan=False))
        if not report["passed"]:
            receipt.replace(out / "idle_export_failed.json")
            raise RuntimeError("Readback failed. See idle_export_failed.json")
        for p in [*products, receipt]:
            p.replace(out / p.name)
    print("Verified", out, flush=True)


if __name__ == "__main__":
    main()

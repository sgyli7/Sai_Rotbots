"""Planar, grounded V10 forward-knee stance with a single ankle parallelogram.

Angles are in degrees. Knee flexion is negative, ankle pitch is positive and
forward trunk lean is positive. Use a neutral forward-leg manifest (both sides).
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

if __package__:
    from . import gorilla_v10_stance as stance
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gorilla_v10_stance as stance

mech = stance.mech
HIP = mech.HIP
KNEE = np.array([40.0, 745.0])
ANKLE = mech.ANKLE
DRIVE = np.array([55.0, 449.0])
RADIUS = 90.0
PIN_ANGLE = np.deg2rad(155.0)
PIN = RADIUS * np.array([np.cos(PIN_ANGLE), np.sin(PIN_ANGLE)])
SHOULDER = np.array(mech.AXES["shoulder_pitch"][1:], dtype=float)


def frame_tag(p):
    """Select the physical frame, including the two coaxial knee rotors."""
    n = p["name"]
    link = p["link"].removesuffix("_R").removesuffix("_L")
    for tag in ("forward_drive", "forward_tendon"):
        if n.startswith(tag + "_") or link == tag:
            return tag
    if n.startswith("forward_ankle_") or link in ("ankle_roll", "foot"):
        return "foot"
    if link in ("thigh", "shin"):
        return link
    if link in ("hip_yaw", "hip_roll", "pelvis", "shoulder_pitch"):
        return "root"
    if p["subassembly"].startswith("arm_"):
        return "arm"
    if p["subassembly"].startswith("leg"):
        raise ValueError(f"Unmapped forward-leg component: {n} ({link})")
    return "root"


def solve(parts, knee=-60.0, ankle=29.0, lean=3.0, arm=10.0):
    """Return (frames, transforms, metadata) with the original neutral world as datum."""
    return _solve(knee, ankle, lean, arm)


def _solve(knee, ankle, lean, arm):
    if not np.isfinite([knee, ankle, lean, arm]).all():
        raise ValueError("Non-finite pose")
    # Global +X is shared by the two legs. The original ankle/sole stays fixed.
    shin = np.deg2rad(-ankle)
    thigh = shin - np.deg2rad(knee)
    trunk = np.deg2rad(-lean)
    new_knee = ANKLE + mech.rot(shin) @ (KNEE - ANKLE)
    hip = new_knee + mech.rot(thigh) @ (HIP - KNEE)
    drive = ANKLE + mech.rot(shin) @ (DRIVE - ANKLE)
    # The upper crank translates with its shaft but remains parallel to the
    # lower crank. The tendon keeps the shank angle and pivots at the fixed pin.
    frames = {
        "foot": (ANKLE, ANKLE, 0.0),
        "shin": (ANKLE, ANKLE, shin),
        "thigh": (HIP, hip, thigh),
        "root": (HIP, hip, trunk),
        "arm": (SHOULDER, hip + mech.rot(trunk) @ (SHOULDER - HIP), trunk + np.deg2rad(arm)),
        "forward_drive": (DRIVE, drive, 0.0),
        "forward_tendon": (ANKLE + PIN, ANKLE + PIN, shin),
    }
    matrices = {t: stance.matrix(f) for t, f in frames.items()}

    def point(tag, p):
        u, v, t = frames[tag]
        return v + mech.rot(t) @ (p - u)

    errors = {}
    for tag1, tag2, p in [
        ("root", "thigh", HIP),
        ("thigh", "shin", KNEE),
        ("shin", "foot", ANKLE),
        ("shin", "forward_drive", DRIVE),
        ("forward_drive", "forward_tendon", DRIVE + PIN),
        ("foot", "forward_tendon", ANKLE + PIN),
        ("arm", "root", SHOULDER),
    ]:
        errors[tag1 + "_" + tag2] = float(np.linalg.norm(point(tag1, p) - point(tag2, p)))
    if max(errors.values()) > 1e-6:
        raise ValueError(f"Closed-chain assembly discrepancy: {errors}")
    rod_axis = mech.rot(shin) @ (DRIVE - ANKLE)
    normal = rod_axis / np.linalg.norm(rod_axis)
    moment_arm = abs(float(mech.cross(PIN, normal)))
    meta = {
        "reference": "V10 forward knee neutral, world +Y forward, +Z up. Pitch about +X.",
        "knee_ankle_deg": [knee, ankle],
        "trunk_pitch_deg": -lean,
        "hip_relative_pitch_deg": float(np.rad2deg(thigh - trunk)),
        "thigh_world_pitch_deg": float(np.rad2deg(thigh)),
        "shin_world_pitch_deg": -ankle,
        "waist_relative_pitch_deg": 0.0,
        "shoulder_relative_pitch_deg": arm,
        "hip_delta_yz_mm": (hip - HIP).tolist(),
        "knee_yz_mm": new_knee.tolist(),
        "motor_relative_deg": {"knee_inner": knee, "knee_outer": knee, "ankle": ankle},
        "rod_max_closure_error_mm": max(errors.values()),
        "closure_mm": errors,
        "ankle_moment_arm_mm": moment_arm,
        "world_transforms_mm": {tag: m.tolist() for tag, m in matrices.items()},
    }
    return frames, matrices, meta


class Assembly:
    def __init__(self, folder, replacements=None):
        self.folder = Path(folder)
        raw = (self.folder / "manifest.json").read_bytes()
        src = self.source = json.loads(raw)
        if src["units"] != "mm" or src.get("metadata", {}).get("stance"):
            raise ValueError("Supply neutral CAD, e.g. compact/neutral")
        self.sha = hashlib.sha256(raw).hexdigest()
        self.parts = {p["name"]: p for p in src["parts"]}
        self.names = list(self.parts)
        if len(self.names) != len(src["parts"]):
            raise ValueError("Duplicate part names")
        if len(self.parts) != src["summary"]["part_count"]:
            raise ValueError("Missing or duplicated parts")
        self.overlay = {}
        edited = {}
        if replacements:
            file = Path(replacements)
            blob = file.read_bytes()
            edited = json.loads(blob)
            if not edited.keys() <= self.parts.keys() or any(
                name != p["name"] for name, p in edited.items()
            ):
                raise ValueError("Replacement names do not match base CAD")
            self.overlay = {
                "file": str(file),
                "sha256": hashlib.sha256(blob).hexdigest(),
                "names": sorted(edited),
            }
            self.parts.update(edited)
        self.tags = np.array([frame_tag(p) for p in self.parts.values()])
        self.groups = {t: np.flatnonzero(self.tags == t) for t in np.unique(self.tags)}
        self.meshes = []
        dig = hashlib.sha256()
        for p in self.parts.values():
            path = (
                file.parent / (p["name"] + ".stl")
                if p["name"] in edited
                else self.folder / p["mesh_stl"]
            )
            dig.update(hashlib.sha256(path.read_bytes()).digest())
            mesh = trimesh.load(path, process=False)
            if mesh.is_empty or not np.isfinite(mesh.bounds).all():
                raise ValueError(p["name"])
            self.meshes.append(mesh)
        self.digest = dig.hexdigest()
        self.mid = np.array([m.bounds.mean(axis=0) for m in self.meshes])
        self.extent = np.array([m.extents / 2 for m in self.meshes])
        self.mass = np.array([p["mass_kg"] for p in self.parts.values()])
        self.centers = np.array([p["com_mm"] for p in self.parts.values()])
        i, j = np.triu_indices(len(self.tags), 1)
        keep = (self.tags[i] != self.tags[j]) & (
            abs(self.mid[i, 0] - self.mid[j, 0]) <= self.extent[i, 0] + self.extent[j, 0] + 1e-6
        )
        self.i, self.j = i[keep], j[keep]
        self.objects = {}
        self.models = {}

    def check(self, angles):
        import fcl

        if len(angles) != 4:
            raise ValueError("Expected knee, ankle, lean and arm in degrees")
        _, M, data = _solve(*angles)
        mid, extent, com = (np.empty_like(self.mid) for _ in range(3))
        for t, idx in self.groups.items():
            R, T = M[t][:3, :3], M[t][:3, 3]
            mid[idx] = self.mid[idx] @ R.T + T
            extent[idx] = self.extent[idx] @ abs(R.T)
            com[idx] = self.centers[idx] @ R.T + T
        a, b = self.i, self.j
        near = (np.abs(mid[a] - mid[b]) <= extent[a] + extent[b] + 1e-6).all(axis=1)
        i, j = a[near], b[near]
        for k in np.unique(np.r_[i, j]):
            if k not in self.objects:
                self.models[k] = trimesh.collision.mesh_to_BVH(self.meshes[k])
                self.objects[k] = fcl.CollisionObject(self.models[k])
            t = M[self.tags[k]]
            self.objects[k].setTransform(fcl.Transform(t[:3, :3].copy(), t[:3, 3].copy()))
        request = fcl.CollisionRequest(num_max_contacts=1, enable_contact=True)
        hits = []
        for a, b in zip(i, j):
            result = fcl.CollisionResult()
            if fcl.collide(self.objects[a], self.objects[b], request, result):
                hits.append(
                    {
                        "pair": [self.names[a], self.names[b]],
                        "hit_mm": result.contacts[0].pos.tolist(),
                    }
                )
        data.pop("world_transforms_mm")
        return {
            "angles_deg": list(angles),
            "pose": data,
            "com_mm": np.average(com, axis=0, weights=self.mass).tolist(),
            "narrow_pairs": len(i),
            "intersections": hits,
        }

    def sweep(self, angles, samples=25):
        """Synchronous linear interpolation of joint angles, recomputing rod closure at each sample."""
        import fcl

        if samples < 2:
            raise ValueError("Need neutral and target samples")
        records = [self.check(np.asarray(angles, float) * f) for f in np.linspace(0, 1, samples)]
        failures = [i for i, r in enumerate(records) if r["intersections"]]
        return {
            "schema": "gorilla_v10_forward_pose_sweep_v1",
            "source_dir": str(self.folder),
            "manifest_sha256": self.sha,
            "replacements": self.overlay,
            "mesh_digest_sha256": self.digest,
            "scripts_sha256": {
                Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
                for f in (__file__, stance.__file__, mech.__file__)
            },
            "fcl_version": fcl.__version__,
            "part_count": len(self.parts),
            "order": [
                "knee_deg",
                "ankle_deg",
                "lean_forward_deg",
                "arm_deg",
            ],
            "scope": "Static whole CAD mesh surface intersections between distinct motion groups. Discrete samples only, no containment or clearance proof. Nominal rigid soles, fixed waist and roll, no dynamics.",
            "motion_frame_by_part": dict(zip(self.names, self.tags.tolist())),
            "first_hit_index": failures[0] if failures else None,
            "intersecting_samples": len(failures),
            "sample_count": len(records),
            "max_closure_error_mm": max(r["pose"]["rod_max_closure_error_mm"] for r in records),
            "samples": records,
        }

    def export(self, out, angles, report):
        """Write every transformed STL and a fresh manifest, with no inherited STEP claim."""
        out = Path(out)
        if (
            out.resolve() == self.folder.resolve()
            or (out / "meshes").resolve() == (self.folder / "meshes").resolve()
        ):
            raise ValueError("Output must differ from neutral input")
        if (out / "inertias.json").exists() or any(out.glob("*.step")):
            raise ValueError("Use a dedicated diagnostic output without native files")
        (out / "meshes").mkdir(parents=True, exist_ok=True)
        _, M, data = _solve(*angles)
        parts = []
        for (name, p), mesh, tag in zip(self.parts.items(), self.meshes, self.tags):
            T = M[tag]
            posed = mesh.copy().apply_transform(T)
            rel = "meshes/" + name + ".stl"
            posed.export(out / rel)
            c = (T @ np.r_[p["com_mm"], 1.0])[:3]
            parts.append(
                {
                    **p,
                    "mesh_stl": rel,
                    "bbox_mm": posed.bounds.tolist(),
                    "com_mm": c.tolist(),
                }
            )
        lo = np.min([p["bbox_mm"][0] for p in parts], axis=0)
        hi = np.max([p["bbox_mm"][1] for p in parts], axis=0)
        centers = np.array([p["com_mm"] for p in parts])
        com = np.average(centers, axis=0, weights=self.mass)
        np.testing.assert_allclose(
            np.asarray(angles), report["samples"][-1]["angles_deg"], atol=1.0e-10
        )
        np.testing.assert_allclose(com, report["samples"][-1]["com_mm"], atol=1e-6)
        np.testing.assert_allclose(M["foot"], np.eye(4), atol=1e-12)
        summary = {
            "assembly_name": "gorilla_v10_forward_pose",
            "part_count": len(parts),
            "total_mass_kg": float(self.mass.sum()),
            "com_mm": com.tolist(),
            "bbox_min_mm": lo.tolist(),
            "bbox_max_mm": hi.tolist(),
            "size_mm": (hi - lo).tolist(),
        }
        for field in ("mass_by_link_kg", "mass_by_subassembly_kg"):
            if not self.overlay and field in self.source["summary"]:
                summary[field] = self.source["summary"][field]
        metadata = {
            "source_manifest_sha256": self.sha,
            "replacements": self.overlay,
            "source_dir": str(self.folder),
            "stance": data,
            "diagnostic_mesh_only": True,
            "sweep": "sweep.json",
            "intersecting_samples": report["intersecting_samples"],
        }
        manifest = {
            "units": "mm",
            "step_file": None,
            "summary": summary,
            "materials": self.source["materials"],
            "parts": parts,
            "metadata": metadata,
        }
        for filename, payload in [("sweep.json", report), ("manifest.json", manifest)]:
            (out / filename).write_text(
                json.dumps(payload, indent=2, allow_nan=False, default=lambda v: v.tolist()) + "\n"
            )
        return summary


def pose(a, knee=-60.0, ankle=29.0, lean=3.0, arm=10.0):
    """Apply the same transforms once to a neutral CraftAssembly, before inertia integration."""
    import build123d as bd

    parts = {p.name: vars(p) for p in a.parts}
    frames, M, meta = solve(parts, knee, ankle, lean, arm)
    locs = {
        tag: bd.Location(tuple(T[:3, 3]), (float(np.rad2deg(frames[tag][2])), 0, 0))
        for tag, T in M.items()
    }
    for p in a.parts:
        tag = frame_tag(parts[p.name])
        if tag == "foot":
            continue
        p.shape = bd.Compound.cast(p.shape.wrapped.Moved(locs[tag].wrapped))
        bb = p.shape.bounding_box()
        p.bbox_mm = [list(bb.min), list(bb.max)]
        p.com_mm = (M[tag] @ np.r_[p.com_mm, 1.0])[:3].tolist()
    return meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cad-dir", type=Path, required=True, help="Neutral CAD directory")
    parser.add_argument("--out", type=Path, required=True, help="Dedicated diagnostic directory")
    for key, default in zip(("knee", "ankle", "lean", "arm"), (-60.0, 29.0, 3.0, 10.0)):
        parser.add_argument("--" + key, type=float, default=default)
    parser.add_argument("--samples", type=int, default=25)
    parser.add_argument(
        "--replacements",
        type=Path,
        help="Optional edited part map beside its STL files",
    )
    parser.add_argument(
        "--render", action="store_true", help="Render a Forma side/front review sheet"
    )
    args = parser.parse_args()
    angles = [args.knee, args.ankle, args.lean, args.arm]
    scene = Assembly(args.cad_dir, args.replacements)
    report = scene.sweep(angles, args.samples)
    summary = scene.export(args.out, angles, report)
    print(
        summary["part_count"],
        "parts, height",
        summary["size_mm"][2],
        "COM",
        summary["com_mm"],
        "intersecting samples",
        report["intersecting_samples"],
        "of",
        args.samples,
        flush=True,
    )
    if args.render:
        from sai_agent.gorilla_v02_cad.common import render_forma_preview

        render_forma_preview(args.out, args.out / "review.png", size=1400, multi_oblique=False)
    if report["intersecting_samples"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""Planar, flat-foot Gorilla V10 closed-chain pose. Input must be the neutral assembly.

Use pose(a) after assembling all modules and before recomputing CAD inertias.
The CLI applies the identical transforms to exported neutral meshes as a quick review.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

if __package__:
    from . import gorilla_v10_mechanics as mech
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gorilla_v10_mechanics as mech


def frame_tag(p):
    if p["subassembly"].startswith("arm_") and not p["link"].startswith(
        "shoulder_pitch"
    ):
        return "arm"
    tag = mech.group(p)
    return "meta" if tag == "i_out" else tag


def matrix(frame):
    u, v, t = frame
    M = np.eye(4)
    M[1:3, 1:3] = mech.rot(t)
    M[1:3, 3] = v - mech.rot(t) @ u
    return M


def solve(parts, crouch_deg=12.0, arm_deg=20.0, full_hock_deg=24.0):
    if not 0 <= crouch_deg <= 12:
        raise ValueError(
            "crouch_deg is the knee flexion magnitude, supported range 0 to 12"
        )
    rods = mech.linkage(parts)
    if "l_out" in rods:
        raise ValueError("Use V10 with independent hock drive")
    q = np.deg2rad(
        np.array([-10.0, -12.0, full_hock_deg, 22.0 - full_hock_deg]) * crouch_deg / 12
    )
    frames, z, J = mech.transforms(rods, q)
    # The trunk follows the thigh (relative hip and waist pitch remain zero).
    # Position is obtained from the foot-fixed chain, not an extra root offset.
    frames["root"] = frames["thigh"]
    frames["foot"] = (mech.ANKLE, mech.ANKLE, 0.0)
    shoulder = np.array(mech.AXES["shoulder_pitch"][1:], float)
    _, new_hip, lean = frames["root"]
    frames["arm"] = (
        shoulder,
        new_hip + mech.rot(lean) @ (shoulder - mech.HIP),
        lean + np.deg2rad(arm_deg),
    )
    M = {tag: matrix(f) for tag, f in frames.items()}
    closure = max(d["error_mm"] for d in z.values())
    if closure > 1e-6 or abs(q.sum()) > 1e-10:
        raise ValueError("Linkage or foot constraint violated")
    data = {
        "reference": "V10 neutral, world +Y forward, +Z up. Pitch about +X.",
        "knee_hock_ankle_deg": np.rad2deg(q[1:]).tolist(),
        "trunk_pitch_deg": float(np.rad2deg(lean)),
        "hip_relative_pitch_deg": 0.0,
        "waist_relative_pitch_deg": 0.0,
        "shoulder_relative_pitch_deg": float(arm_deg),
        "hip_delta_yz_mm": (new_hip - mech.HIP).tolist(),
        "motor_relative_deg": {
            n: float(np.rad2deg(d["angle"]))
            for n, d in z.items()
            if not n.startswith("l_")
        },
        "distal_condition": float(np.linalg.cond(J)),
        "rod_max_closure_error_mm": float(closure),
        "world_transforms_mm": {k: v.tolist() for k, v in M.items()},
    }
    return frames, M, data


def pose(a, crouch_deg=12.0, arm_deg=20.0):
    """Pose every native solid once. Return JSON-serializable transform metadata."""
    import build123d as bd

    parts = {p.name: vars(p) for p in a.parts}
    frames, M, meta = solve(parts, crouch_deg, arm_deg)
    locs = {
        tag: bd.Location(tuple(m[:3, 3]), (float(np.rad2deg(frames[tag][2])), 0, 0))
        for tag, m in M.items()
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


def preview(folder, out, crouch_deg, arm_deg):
    import trimesh

    from sai_agent.gorilla_v02_cad.common import render_forma_preview

    raw = (folder / "manifest.json").read_bytes()
    source = json.loads(raw)
    parts = {p["name"]: p for p in source["parts"]}
    _, M, data = solve(parts, crouch_deg, arm_deg)
    data["source_manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    if folder.resolve() == out.resolve():
        raise ValueError("Output must differ from input")
    (out / "meshes").mkdir(parents=True, exist_ok=True)
    for p in parts.values():
        T = M[frame_tag(p)]
        m = trimesh.load(folder / p["mesh_stl"], process=False)
        m.apply_transform(T)
        m.export(out / p["mesh_stl"])
        p["bbox_mm"] = m.bounds.tolist()
        p["com_mm"] = (T @ np.r_[p["com_mm"], 1.0])[:3].tolist()
    summary = source["summary"]
    summary["com_mm"] = np.average(
        [p["com_mm"] for p in parts.values()],
        axis=0,
        weights=[p["mass_kg"] for p in parts.values()],
    ).tolist()
    lo = np.min([p["bbox_mm"][0] for p in parts.values()], axis=0)
    hi = np.max([p["bbox_mm"][1] for p in parts.values()], axis=0)
    summary.update(
        bbox_min_mm=lo.tolist(), bbox_max_mm=hi.tolist(), size_mm=(hi - lo).tolist()
    )
    source.update(step_file=None, metadata={"preview_only": True, "stance": data})
    (out / "manifest.json").write_text(json.dumps(source, indent=2) + "\n")
    print(summary["com_mm"], summary["size_mm"], flush=True)
    render_forma_preview(out, out / "stance.png", size=1400, multi_oblique=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cad-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--crouch-deg", type=float, default=12.0)
    parser.add_argument("--arm-deg", type=float, default=20.0)
    args = parser.parse_args()
    preview(args.cad_dir, args.out, args.crouch_deg, args.arm_deg)

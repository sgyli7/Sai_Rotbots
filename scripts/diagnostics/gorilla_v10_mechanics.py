"""Reconstruct Gorilla B planar linkage and double-support inverse dynamics from CAD exports.

Example: .venv/bin/python scripts/diagnostics/gorilla_v10_mechanics.py \
    --cad-dir artifacts/gorilla_v0_2/phase1_architecture/cand_b
Positive pitch is right-handed about +X, roll about +Y. Internal lengths in mm.
"""

import argparse
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import ConvexHull

ROOT = Path(__file__).resolve().parents[2]
ROBOT = ROOT / "robots/gorilla_v0_2"
CONTRACT = ROBOT / "design/v9_bionic_graphic_contract.json"
AXES = json.loads(CONTRACT.read_text())["kinematic_hardpoints_right_mm"]
PITCH = ["hip_pitch", "knee_pitch", "hock_pitch", "ankle_pitch"]
HIP, KNEE, HOCK, ANKLE = np.array([AXES[n][1:] for n in PITCH], float)
G = 9.80665


def rot(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s], [s, c]])


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def aggregate(rows):
    masses, centers, inertias = map(np.array, zip(*rows))
    center = np.average(centers, weights=masses, axis=0)
    d = (centers - center) / 1000
    second = (d.T * masses) @ d
    I = inertias.sum(axis=0) + np.eye(3) * second.trace() - second
    return {"mass_kg": masses.sum(), "com_mm": center, "inertia_com_kg_m2": I}


def group(p):
    """Split ideal pin joints independently of static drawing link labels."""
    n = p["name"]
    if not p["subassembly"].startswith("leg"):
        return "root"
    for k, tags in {
        "k_out": ("thigh_knee_motor_shaft", "thigh_knee_drive_crank"),
        "k_in": ("thigh_hock_motor_shaft", "thigh_hock_synergy_crank"),
        "u_out": ("tibia_ap_motor_shaft", "tibia_ap_drive_crank"),
        "u_in": ("tibia_ar_motor_shaft", "tibia_ar_drive_crank"),
        "k_out_rod": ("thigh_knee_pushrod",),
        "k_in_rod": ("thigh_hock_synergy_pushrod", "thigh_hock_pin"),
        "u_in_rod": ("tibia_to_hock_pushrod_in", "tibia_to_hock_pin_in"),
        "u_out_rod": ("tibia_to_hock_pushrod_out", "tibia_to_hock_pin"),
        "i_in": (
            "hock_achilles_bellcrank_in",
            "hock_idler_bushing",
        ),
        "i_out": ("hock_achilles_bellcrank_out",),
        "l_in_rod": ("achilles_bowstring_pushrod_in", "achilles_bowstring_pin_in"),
        "l_out_rod": ("achilles_bowstring_pushrod_out", "achilles_bowstring_pin"),
        "thigh": ("thigh_", "hip_pitch_", "hip_outer_", "knee_clevis_"),
        "shin": ("shin_", "knee_", "hock_clevis_"),
        "meta": ("ankle_bearing_bronze", "metatarsal_", "hock_", "achilles_tendon_"),
        "foot": ("foot_", "ankle_"),
        "root": ("hip_",),
    }.items():
        if n.startswith(tags):
            return k
    return {
        "shin": "shin",
        "metatarsal": "meta",
        "ankle_roll": "foot",
        "foot": "foot",
        "thigh": "thigh",
        "hip_roll": "root",
        "hip_yaw": "root",
    }[p["link"][:-2]]


def read_cad(folder):
    raw = (folder / "manifest.json").read_bytes()
    source = json.loads(raw)
    assert source["units"] == "mm"
    by_link, by_group, soles = defaultdict(list), defaultdict(list), defaultdict(list)
    parts, errors, open_meshes = {}, {}, []
    mesh_com_errors = {}
    sha = hashlib.sha256()
    for p in source["parts"]:
        n, m, c = p["name"], p["mass_kg"], np.array(p["com_mm"])
        assert n not in parts
        parts[n] = p
        data = (folder / p["mesh_stl"]).read_bytes()
        sha.update(hashlib.sha256(data).digest())
        mesh = trimesh.load(io.BytesIO(data), file_type="stl")
        v = mesh.vertices
        if v[:, 2].min() < 0.01:
            assert p["link"] in ("foot_R", "foot_L") and v[:, 2].min() >= -0.01
            soles[p["link"][-1]].extend(v[v[:, 2] <= 0.01, :2].copy())
        mesh.apply_translation(-c)
        mesh_com_errors[n] = np.linalg.norm(mesh.center_mass)
        if not mesh.is_volume:
            open_meshes.append(n)
        if mesh.volume <= 0 or np.linalg.eigvalsh(mesh.moment_inertia).min() <= 0:
            raise ValueError(f"Cannot estimate inertia for {n}")
        errors[n] = abs(mesh.volume / p["volume_mm3"] - 1)
        row = m, c, mesh.moment_inertia * m / mesh.volume * 1e-6
        by_link[p["link"]].append(row)
        by_group[group(p)].append(row)
    total = aggregate([item for block in by_link.values() for item in block])
    assert abs(total["mass_kg"] - source["summary"]["total_mass_kg"]) < 0.01
    assert np.linalg.norm(total["com_mm"] - source["summary"]["com_mm"]) < 0.05
    report = {
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "ordered_mesh_digest_sha256": sha.hexdigest(),
        "axes_sha256": hashlib.sha256(CONTRACT.read_bytes()).hexdigest(),
        "parts": len(parts),
        "whole": total,
        "link_ledger": {k: aggregate(v) for k, v in by_link.items()},
        "mesh_volume_relative_error_max": max(errors.values(), default=0),
        "mesh_volume_errors_above_3pct": {n: e for n, e in errors.items() if e > 0.03},
        "stl_failing_trimesh_is_volume": open_meshes,
        "mesh_com_errors_above_1mm": {
            k: v for k, v in mesh_com_errors.items() if v > 1
        },
    }
    return report, parts, soles, {k: aggregate(v) for k, v in by_group.items()}


class Rod:
    """Closed four-bar in the plane normal to X. Choose the assembly branch at CAD zero."""

    def __init__(self, base, distal, top, bottom):
        self.base, self.distal = base, distal
        self.a, self.b = top - base, bottom - distal
        self.length = np.linalg.norm(bottom - top)
        self.sign = np.sign(cross(bottom - base, self.a))
        if not self.sign:
            raise ValueError("input dead centre")

    def at(self, q):
        b = rot(q) @ self.b
        d = self.distal + b - self.base
        r = np.linalg.norm(self.a)
        cosine = (r * r + d @ d - self.length**2) / (2 * r * np.linalg.norm(d))
        if abs(cosine) > 1:
            raise ValueError("unreachable four-bar configuration")
        theta = np.arctan2(cross(self.a, d), self.a @ d) + self.sign * np.arccos(cosine)
        theta = (theta + np.pi) % (2 * np.pi) - np.pi
        a = rot(theta) @ self.a
        f = d - a
        u = f / self.length
        f0 = self.distal + self.b - self.base - self.a
        return {
            "angle": theta,
            "ratio": cross(b, u) / cross(a, u),
            "arm_in": cross(a, u),
            "arm_out": cross(b, u),
            "error_mm": abs(np.linalg.norm(f) - self.length),
            "rod_angle": np.arctan2(cross(f0, f), f0 @ f),
        }


def linkage(parts):
    # Axially symmetric cylindrical pins have their YZ centroid at the pin axis.
    def yz(n):
        return np.array(parts[n + "_R"]["com_mm"][1:])

    for name, pos in [
        ("hip_pitch_cross_axle", HIP),
        ("knee_pitch_axle", KNEE),
        ("hock_pitch_axle", HOCK),
        ("ankle_slim_shaft", ANKLE),
    ]:
        assert np.linalg.norm(yz(name) - pos) < 0.02, name
    rods = {}
    for key, base, distal, prefix, ends in [
        (
            "k_out",
            "thigh_knee_motor_shaft",
            KNEE,
            "thigh_knee_pushrod_pin_",
            ("top", "bot"),
        ),
        ("k_in", "thigh_hock_motor_shaft", KNEE, "thigh_hock_pin_", ("top", "bot")),
        ("u_out", "tibia_ap_motor_shaft", HOCK, "tibia_to_hock_pin_", ("top", "bot")),
        ("u_in", "tibia_ar_motor_shaft", HOCK, "tibia_to_hock_pin_in_", ("top", "bot")),
        (
            "l_in",
            "hock_pitch_axle",
            ANKLE,
            "achilles_bowstring_pin_in_",
            ("hock", "ankle"),
        ),
        (
            "l_out",
            "hock_pitch_axle",
            ANKLE,
            "achilles_bowstring_pin_",
            ("hock", "ankle"),
        ),
    ]:
        if key == "l_out" and "achilles_bowstring_pushrod_out_R" not in parts:
            continue
        rods[key] = Rod(yz(base), distal, *(yz(prefix + end) for end in ends))
        assert abs(rods[key].at(0)["angle"]) < 1e-8
    return rods


def solve(rods, q):
    _hip, k, h, a = q
    z = {n: r.at(k if n.startswith("k") else a) for n, r in rods.items() if n[0] != "u"}
    J = []
    for side in ["out", "in"]:
        lower = z.get("l_" + side, {"angle": 0, "ratio": 0})
        upper = rods["u_" + side].at(h + lower["angle"])
        z["u_" + side] = upper
        J.append([upper["ratio"], upper["ratio"] * lower["ratio"]])
    return z, np.array(J)


def transforms(rods, q):
    """Floating pelvis translation makes the ankle stationary. Feet level on the test path."""
    z, J = solve(rods, q)
    angles = np.cumsum(q)
    pos = ANKLE
    frames = {}
    for idx, (tag, joint, child) in reversed(
        list(
            enumerate(
                [("thigh", HIP, KNEE), ("shin", KNEE, HOCK), ("meta", HOCK, ANKLE)]
            )
        )
    ):
        pos = pos - rot(angles[idx]) @ (child - joint)
        frames[tag] = (joint, pos, angles[idx])
    frames["root"] = (HIP, pos, 0.0)
    frames["foot"] = (ANKLE, ANKLE, angles[-1])
    for n, r in rods.items():
        u, v, t = frames[{"k": "thigh", "u": "shin", "l": "meta"}[n[0]]]
        drive_pos = v + rot(t) @ (r.base - u)
        drive_angle = t + z[n]["angle"]
        drive_name = "i_" + n[2:] if n[0] == "l" else n
        frames[drive_name] = (r.base, drive_pos, drive_angle)
        frames[n + "_rod"] = (
            r.base + r.a,
            drive_pos + rot(drive_angle) @ r.a,
            t + z[n]["rod_angle"],
        )
    frames.setdefault("i_out", frames["meta"])
    return frames, z, J


def pose(rods, q, groups):
    frames, z, J = transforms(rods, q)
    out = []
    for tag, g in groups.items():
        u, v, t = frames[tag]
        out.append([*(v + rot(t) @ (g["com_mm"][1:] - u)), t])
    return np.array(out), z, J


def evaluate(rods, groups, q, dq, ddq):
    """D'Alembert balance for a prescribed symmetric path. Virtual work at fixed pelvis."""
    dt = 1e-4
    x, z, J = pose(rods, q, groups)
    forward, back = [
        pose(rods, q + dt * (sign * dq + dt * 0.5 * ddq), groups)[0] for sign in (-1, 1)
    ]
    acc = (forward + back - 2 * x) / dt**2
    m = np.array([g["mass_kg"] for g in groups.values()])
    I = np.array([g["inertia_com_kg_m2"][0, 0] for g in groups.values()])
    required = m[:, None] * (acc[:, :2] * 0.001 + [0, G])
    spin = acc[:, 2] * I
    force = required.sum(axis=0)
    cop = (
        np.sum(x[:, 0] * required[:, 1] - x[:, 1] * required[:, 0]) + 1000 * spin.sum()
    ) / force[1]
    # The finite differences of this foot-fixed FK need root translation removed.
    # Foot angular velocity is not clamped in these virtual displacements.
    torques = []
    for step in np.eye(4) * 1e-5:
        v = (pose(rods, q + step, groups)[0] - pose(rods, q - step, groups)[0]) / 2e-5
        v[:, :2] -= v[list(groups).index("root"), :2].copy()
        foot_vel = v[list(groups).index("foot"), :2] + rot(np.pi / 2) @ (
            np.array([cop, 0]) - x[list(groups).index("foot"), :2]
        )
        torques.append(
            ((v[:, :2] * required).sum() - foot_vel @ force) * 0.0005
            + v[:, 2] @ spin * 0.5
        )
    torques = np.array(torques)
    distal = np.linalg.solve(J.T, torques[2:])
    knee_ratios = np.array([z["k_out"]["ratio"], z["k_in"]["ratio"]])
    drives = np.r_[torques[1] * 0.5 / knee_ratios, distal]
    motor_speed = np.r_[knee_ratios * dq[1], J @ dq[2:]]
    motor_power = drives * motor_speed
    # Ground contact does no work along this no-slip path. Independently
    # compare the power of both sets of drives with d(T + V)/dt.
    velocity = (back - forward) / (2 * dt)
    power = (velocity[:, :2] * required).sum() * 0.001 + velocity[:, 2] @ spin
    error_w = power - 2 * (torques[0] * dq[0] + motor_power.sum())
    if abs(error_w) > 0.001:
        raise ValueError(f"Power balance residual {error_w} W")
    push = {
        n: 1000 * d / z[n]["arm_in"]
        for n, d in zip(["k_out", "k_in", "u_out", "u_in"], drives)
    }
    for side in ["out", "in"]:
        if "l_" + side in z:
            push["l_" + side] = (
                push["u_" + side] * z["u_" + side]["arm_out"] / z["l_" + side]["arm_in"]
            )
    return {
        "q_deg": np.rad2deg(q),
        "whole_com_yz_mm": np.average(x[:, :2], axis=0, weights=m),
        "cop_y_mm": cop,
        "per_foot_force_yz_n": force / 2,
        "min_friction": abs(force[0] / force[1]),
        "per_leg_pitch_nm": dict(zip(PITCH, torques)),
        "motor_nm": drives,
        "motor_speed_rad_s": motor_speed,
        "motor_power_w": motor_power,
        "power_balance_residual_w": error_w,
        "rod_signed_n": push,
        "motor_degrees": {
            n: np.rad2deg(d["angle"]) for n, d in z.items() if n[0] != "l"
        },
        "distal_jacobian": J,
        "distal_condition": np.linalg.cond(J),
        "min_abs_arm_mm": min(
            min(abs(d["arm_in"]), abs(d["arm_out"])) for d in z.values()
        ),
        "max_closure_error_mm": max(d["error_mm"] for d in z.values()),
    }


def support(report, soles, parts):
    """Planar load split is symmetric. Tiny X offset is reported separately."""
    m = report["whole"]["mass_kg"]
    c = report["whole"]["com_mm"]
    out = {}
    for side in ["R", "L", "both"]:
        xy = np.array(soles["R"] + soles["L"] if side == "both" else soles[side])
        hull = ConvexHull(xy)
        A, b = hull.equations[:, :2], hull.equations[:, 2]

        def extent(axis, A=A, b=b):
            other = 1 - axis
            a = A[:, axis]
            rhs = -b - A[:, other] * c[other]
            return [
                (rhs[a < -1e-8] / a[a < -1e-8]).max(),
                (rhs[a > 1e-8] / a[a > 1e-8]).min(),
            ]

        out[side] = {
            "vertices_mm": xy[hull.vertices],
            "area_mm2": hull.volume,
            "min_inward_halfplane_margin_mm": -(A @ c[:2] + b).max(),
            "x_slice_at_com_y_mm": extent(0),
        }
    out["both"]["y_slice_at_com_x_mm"] = extent(1)
    # Quasistatic right roll torque, +Y. Place CoP on ankle roll axis by default.
    ankle, hip = AXES["ankle_roll"][0], AXES["hip_roll"][0]
    foot_moment = sum(
        (p["com_mm"][0] - ankle) * p["mass_kg"]
        for p in parts.values()
        if p["link"] == "foot_R"
    )
    hip_moment = sum(
        (p["com_mm"][0] - hip) * p["mass_kg"]
        for p in parts.values()
        if p["subassembly"].startswith("leg")
        and p["link"].endswith("_R")
        and group(p) != "root"
    )
    out["right_roll"] = {
        "nominal_cop_x_mm": ankle,
        "hip_roll_nm": ((ankle - hip) * m / 2 - hip_moment) * G * 0.001,
        "ankle_roll_nm": -foot_moment * G * 0.001,
        "ankle_roll_nm_at_30mm_lateral_cop": (30 * m / 2 - foot_moment) * G * 0.001,
        "required_right_fraction_at_symmetric_ankle_cops": (c[0] + ankle) / (2 * ankle),
        "gravity_only_hip_yaw_nm": 0,
    }
    return out


def path(rods, groups, duration, amplitude):
    # Smooth down/up, zero speed and acceleration at both endpoints and midway.
    rows = []
    for f in np.linspace(0, 1, 81):
        s = min(f, 1 - f) * 2
        w = 2 / duration * (1 if f < 0.5 else -1)
        p = 10 * s**3 - 15 * s**4 + 6 * s**5
        v = 30 * s * s * (1 - s) ** 2 * w
        a = 60 * s * (1 - s) * (1 - 2 * s) * w * w
        rows.append(
            dict(
                t_s=f * duration,
                **evaluate(rods, groups, amplitude * p, amplitude * v, amplitude * a),
            )
        )
    return rows


def envelope(rows, yrange):
    force = np.array([v["per_foot_force_yz_n"] for v in rows])
    y = np.array([v["cop_y_mm"] for v in rows])
    torque = np.array([v["motor_nm"] for v in rows])
    return {
        "sample_count": len(rows),
        "min_foot_normal_n": force[:, 1].min(),
        "cop_y_range_mm": [y.min(), y.max()],
        "minimum_y_margin_mm": min(y.min() - yrange[0], yrange[1] - y.max()),
        "max_min_friction": max(v["min_friction"] for v in rows),
        "abs_peak_motor_nm": np.max(abs(torque), axis=0),
        "abs_peak_speed_rad_s": np.max(
            np.abs([v["motor_speed_rad_s"] for v in rows]), axis=0
        ),
        "abs_peak_power_w": np.max(np.abs([v["motor_power_w"] for v in rows]), axis=0),
        "max_power_residual_w": max(abs(v["power_balance_residual_w"]) for v in rows),
        "rms_motor_nm": np.sqrt(np.trapezoid(torque**2, axis=0) / (len(rows) - 1)),
        "abs_peak_rod_n": {
            n: max(abs(r["rod_signed_n"][n]) for r in rows)
            for n in rows[0]["rod_signed_n"]
        },
        "abs_peak_pitch_nm": {
            n: max(abs(r["per_leg_pitch_nm"][n]) for r in rows) for n in PITCH
        },
        "max_closure_error_mm": max(r["max_closure_error_mm"] for r in rows),
        "min_abs_arm_mm": min(r["min_abs_arm_mm"] for r in rows),
        "max_distal_condition": max(r["distal_condition"] for r in rows),
    }


def journal_gaps(folder, parts):
    """Vertex radii on straight circular bearing lands. No manufacturing tolerance allowance."""
    records = []
    for shaft, liner, axis in [
        ("knee_pitch_axle_{}", "knee_clevis_bronze_liner_{}_{}", KNEE),
        ("hock_pitch_axle_{}", "hock_clevis_bronze_liner_{}_{}", HOCK),
        ("ankle_slim_shaft_{}", "ankle_bearing_bronze_{}_{}", ANKLE),
    ]:
        for side in ["L", "R"]:
            for end in ["in", "out"]:
                shell = (
                    liner.format(side, end)
                    if shaft.startswith("ankle")
                    else liner.format(end, side)
                )
                axle = shaft.format(side)

                def radii(n, axis=axis):
                    points = trimesh.load(
                        folder / parts[n]["mesh_stl"], process=False
                    ).vertices
                    return np.linalg.norm(points[:, 1:] - axis, axis=1)

                r, R = radii(axle).max(), radii(shell).min()
                records.append(
                    {
                        "shaft": axle,
                        "liner": shell,
                        "max_shaft_radius_mm": r,
                        "min_liner_radius_mm": R,
                        "approximate_radial_gap_mm": R - r,
                    }
                )
    return records


def mobility(rods):
    # Sweep independent pitch coordinates. This is linkage closure only, ignoring collisions.
    poses = []
    for h in range(-30, 31, 5):
        for a in range(-30, 31, 5):
            q = np.deg2rad([0.0, 0.0, h, a])
            z, J = solve(rods, q)

            def motors(q):
                r, _ = solve(rods, q)
                return np.array([r["u_out"]["angle"], r["u_in"]["angle"]])

            fd = np.array(
                [(motors(q + d) - motors(q - d)) / 2e-6 for d in np.eye(4)[2:] * 1e-6]
            ).T
            assert np.max(abs(J - fd)) < 1e-6
            poses.append(
                {
                    "hock_deg": h,
                    "ankle_deg": a,
                    "condition": np.linalg.cond(J),
                    "min_abs_arm_mm": min(
                        min(abs(d["arm_in"]), abs(d["arm_out"])) for d in z.values()
                    ),
                    "max_input_deg": np.rad2deg(max(abs(motors(q)))),
                }
            )
    return {
        "grid": "[-30,30] degrees each, 5 degree spacing, knee fixed",
        "samples": len(poses),
        "worst_condition": max(poses, key=lambda p: p["condition"]),
        "worst_arm": min(poses, key=lambda p: p["min_abs_arm_mm"]),
        "worst_input": max(poses, key=lambda p: p["max_input_deg"]),
    }


def collisions(folder, parts, rods):
    """FCL narrow phase on original tessellations, all cross-frame pairs."""
    import fcl

    meshes = [
        trimesh.load(folder / p["mesh_stl"], process=False) for p in parts.values()
    ]
    models = [trimesh.collision.mesh_to_BVH(m) for m in meshes]
    objects = [fcl.CollisionObject(m) for m in models]
    tags = np.array([group(p) for p in parts.values()])
    if "l_out" not in rods:
        tags[tags == "i_out"] = "meta"
    names = list(parts)
    bounds = np.array([m.bounds for m in meshes])
    mid = bounds.mean(axis=1)
    extents = (bounds[:, 1] - bounds[:, 0]) / 2
    request = fcl.CollisionRequest(num_max_contacts=1, enable_contact=True)
    records = []
    for deg in np.arange(0, 8.01, 0.25):
        q = np.array([deg, -2 * deg, 2 * deg, -deg])
        frames, _, _ = transforms(rods, np.deg2rad(q))
        lo, hi = np.empty_like(mid), np.empty_like(mid)
        for tag in np.unique(tags):
            u, v, t = frames[tag]
            R = np.eye(3)
            R[1:, 1:] = rot(t)
            T = np.r_[0, v - rot(t) @ u]
            idx = np.where(tags == tag)[0]
            for i in idx:
                objects[i].setTransform(fcl.Transform(R, T))
            c = mid[idx] @ R.T + T
            e = extents[idx] @ abs(R.T)
            lo[idx] = c - e
            hi[idx] = c + e
        overlap = (hi[:, None, :] >= lo[None, :, :]).all(axis=2)
        candidates = np.argwhere(
            np.triu(overlap & overlap.T & (tags[:, None] != tags[None, :]), k=1)
        )
        hits = []
        for i, j in candidates:
            result = fcl.CollisionResult()
            if fcl.collide(objects[i], objects[j], request, result):
                hits.append(
                    {
                        "pair": [names[i], names[j]],
                        "first_surface_hit_mm": result.contacts[0].pos,
                    }
                )
        records.append(
            {"q_deg": q, "narrow_phase_pairs": len(candidates), "intersections": hits}
        )
    return {
        "method": "python-fcl "
        + fcl.__version__
        + " cross-frame triangle contact, symmetric prescribed path. Surface intersections only, no continuous sweep or containment test. Check against BREP for small contacts.",
        "motion_frame_by_part": dict(zip(names, tags.tolist())),
        "samples": records,
    }


def knee_intersection(folder, parts, route):
    """Independently confirm boundary pairs on the native solids from each build."""
    import build123d as bd

    from sai_agent.cad_craft.occt_audit import _native_common_volume

    thigh = "thigh_bionic_cortical_bone_R"
    moving = (
        "shin_ankle_pitch_motor_housing_R"
        if route == "v9"
        else "shin_bionic_tibiotarsus_bone_R"
    )
    shapes, digests = {}, {}
    for n in (thigh, moving):
        f = folder / (n + ".brep")
        digests[n] = hashlib.sha256(f.read_bytes()).hexdigest()
        shape = shapes[n] = bd.import_brep(f)
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps
        props=GProp_GProps()
        if route == "v10":
            BRepGProp.VolumeProperties_s(shape.wrapped,props,1.e-8)
        else:
            BRepGProp.VolumeProperties_s(shape.wrapped,props)
        np.testing.assert_allclose(props.Mass(), parts[n]["volume_mm3"], rtol=1e-5)
        np.testing.assert_allclose(props.CentreOfMass().Coord(), parts[n]["com_mm"], atol=0.02)
    rows = []
    for angle in [-1.5, -2] if route == "v9" else [-12, -13.5, -14]:
        posed = shapes[moving].rotate(bd.Axis((0, *KNEE), (1, 0, 0)), angle)
        volume, center, error = _native_common_volume(shapes[thigh], posed)
        if error is not None:
            raise ValueError(error)
        rows.append(
            {
                "knee_deg": angle,
                "intersection_mm3": volume,
                "center_in_thigh_frame_mm": center,
            }
        )
    return {"brep_sha256": digests, "samples": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cad-dir", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--collision",
        action="store_true",
        help="include sampled contact check (requires python-fcl)",
    )
    parser.add_argument(
        "--knee-brep-dir", type=Path, help="OCCT check on the source BREP solids"
    )
    args = parser.parse_args()
    report, parts, soles, groups = read_cad(args.cad_dir)
    rods = linkage(parts)
    route = "v9" if "l_out" in rods else "v10"
    report["script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    native = args.cad_dir / "inertias.json"
    if native.exists():
        data = native.read_bytes()
        ledger = json.loads(data)["links"]
        assert set(ledger) == set(report["link_ledger"])
        reference = aggregate(
            [
                (v["mass_kg"], np.array(v["com_mm"]), np.array(v["inertia_com_kg_m2"]))
                for v in ledger.values()
            ]
        )
        np.testing.assert_allclose(
            reference["com_mm"], report["whole"]["com_mm"], atol=0.05
        )
        np.testing.assert_allclose(
            reference["mass_kg"], report["whole"]["mass_kg"], atol=0.01
        )
        if route == "v10":
            # Use native inertia on V10, whose actuated and passive links are separate.
            motion_by_link = {}
            rows = defaultdict(list)
            for part in parts.values():
                tag = group(part)
                if tag == "i_out":
                    tag = "meta"
                assert motion_by_link.setdefault(part["link"], tag) == tag
            for link, g in ledger.items():
                assert np.linalg.eigvalsh(g["inertia_com_kg_m2"]).min() > 0
                item = report["link_ledger"][link]
                np.testing.assert_allclose(item["mass_kg"], g["mass_kg"], atol=0.002)
                rows[motion_by_link[link]].append(
                    (item["mass_kg"], item["com_mm"], np.array(g["inertia_com_kg_m2"]))
                )
            groups = {tag: aggregate(block) for tag, block in rows.items()}
        report["native_check"] = {
            "inertias_sha256": hashlib.sha256(data).hexdigest(),
            "assembled_native": reference,
            "relative_Ixx_error": report["whole"]["inertia_com_kg_m2"][0, 0]
            / reference["inertia_com_kg_m2"][0, 0]
            - 1,
        }
    report["source"] = str(
        args.cad_dir.resolve().relative_to(ROOT)
        if args.cad_dir.resolve().is_relative_to(ROOT)
        else args.cad_dir
    )
    if args.knee_brep_dir:
        report["native_knee"] = knee_intersection(args.knee_brep_dir, parts, route)
    if args.collision:
        report["collision"] = collisions(args.cad_dir, parts, rods)
    report["main_journals"] = journal_gaps(args.cad_dir, parts)
    report["support"] = support(report, soles, parts)
    report["model"] = {
        "sensitivity_keys": "load, round trip seconds, hip amplitude degrees. q = amplitude * [1,-2,2,-1].",
        "journal_measurement": "min liner and max shaft STL vertex radius at nominal hardpoint, circular lands assumed; no tolerance stack",
        "topology": "two free hock idlers (optimistic reconstruction)"
        if route == "v9"
        else "direct outer hock drive, free inner idler",
        "evidence": "prescribed sagittal inverse dynamics only; no motion clearance, thermal or hardware qualification",
        "inertia": "Ledger uses STL volume integrals in local frames rescaled to CAD masses about CAD COM, tensor in world axes. Non-volume meshes flagged. Dynamics use OCCT link inertia if V10 inertias.json present, provisional mesh estimates otherwise.",
        "stance": "flat rigid soles, equal load, identical sagittal motion; transverse COM offset ignored in sagittal analysis; nominal X COP on roll axes; passive ankle roll",
        "assumptions": "4-bar X-axis ideal pivots, perfect output shaft locking, rigid members, zero friction, zero spring preload and no spring work; no gearbox rotor inertia or clearance; damper bodies lumped with links",
        "actuators": "ideal output torques before transmission loss. Motor array order knee outer, knee inner, tibia outer, tibia inner. Equal knee joint torque split assumed. Positive rod load is compression; axial transmission component excludes local rod weight and bending",
        "dynamics": "quintic symmetric down/up with flat feet. Each pitch relative to parent about +X, torques by virtual work at fixed pelvis. COP balances whole-body angular momentum; gravity 9.80665 m/s²",
        "payload": "20 kg equivalent point at CAD [0,600,1100] mm fixed to trunk, no grasp or arm movement",
        "contact": "STL vertex z within 0.01 mm of nominal floor, convex hull only. Positive margins do not establish achievable pressure or suspension travel",
    }
    report["rods"] = {
        n: {
            "base_yz_mm": r.base,
            "distal_yz_mm": r.distal,
            "input_offset_mm": r.a,
            "output_offset_mm": r.b,
            "length_mm": r.length,
            "neutral_input_arm_mm": r.at(0)["arm_in"],
            "neutral_output_arm_mm": r.at(0)["arm_out"],
        }
        for n, r in rods.items()
    }
    report["linkage_only"] = mobility(rods)
    zero = np.zeros(4)
    stand = report["stand"] = evaluate(rods, groups, zero, zero, zero)
    np.testing.assert_allclose(
        stand["whole_com_yz_mm"], report["whole"]["com_mm"][1:], atol=1e-7
    )
    np.testing.assert_allclose(
        stand["cop_y_mm"], stand["whole_com_yz_mm"][0], atol=1e-6
    )
    if route == "v9":
        # Isolate transmission geometry on the exact same joint load vector.
        J = stand["distal_jacobian"].copy()
        J[0, 1] = 0
        report["outer_lower_rod_removed_counterfactual"] = {
            "condition": np.linalg.cond(J),
            "tibia_motor_nm": np.linalg.solve(
                J.T, [stand["per_leg_pitch_nm"][n] for n in PITCH[2:]]
            ),
        }
    loaded = dict(groups)
    root = groups["root"]
    loaded["root"] = aggregate(
        [
            (root["mass_kg"], root["com_mm"], root["inertia_com_kg_m2"]),
            (20, np.array([0, 600, 1100]), np.zeros((3, 3))),
        ]
    )
    report["loaded_stand"] = evaluate(rods, loaded, zero, zero, zero)
    yrange = report["support"]["both"]["y_slice_at_com_x_mm"]
    report["sensitivity"] = {}
    for name, g in [("empty", groups), ("loaded", loaded)]:
        for duration in [1.0, 2.0, 4.0]:
            for deg in [3, 6]:
                key = f"{name}_{int(duration)}s_{deg}deg"
                rows = path(
                    rods, g, duration, np.deg2rad([deg, -2 * deg, 2 * deg, -deg])
                )
                report["sensitivity"][key] = envelope(rows, yrange)
                if key == "empty_2s_6deg":
                    report["reference_path"] = rows
    if args.collision:
        samples = report["collision"]["samples"]
        report["collision"]["first_intersecting_q_deg"] = next(
            (r["q_deg"] for r in samples if r["intersections"]), None
        )
        for key, row in report["sensitivity"].items():
            limit = int(key.split("_")[-1][:-3])
            row["mesh_intersection_on_sampled_path"] = any(
                s["intersections"] for s in samples if s["q_deg"][0] <= limit
            )
    out = args.output or ROBOT / f"evidence/v10/physics/{route}_mechanics.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(report, indent=2, allow_nan=False, default=lambda x: x.tolist())
        + "\n"
    )
    print(out, stand["motor_nm"], report["sensitivity"]["empty_2s_6deg"])


if __name__ == "__main__":
    main()

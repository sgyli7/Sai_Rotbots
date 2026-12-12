"""Probe the V10 flush assembly's six bounded air paths in both static poses.

Run with .venv/bin/python scripts/diagnostics/gorilla_v10_flush_cooling.py
    <neutral CAD folder> <posed CAD folder> <results.json>
or pass <assembly> <results.json> for one pose. Geometry checks only, in mm.
"""

import argparse
import hashlib
import json
from pathlib import Path

import build123d as bd
import gorilla_v10_cooling as common
import manifold3d as m
import numpy as np
import trimesh
from gorilla_v10_cooling import box, inlets, solid, tess

UPPER = (-378, 2057.5, -21)
LOWER = (-310, 1887, 17)
MIDDLE = (-410, 1980, 15)
NECK = (
    (-240, 113, 222, 2100, 2160),
    (-256, 114, 221, 2098, 2158),
    (-284, 131, 222, 2072, 2134),
    (-322, 139, 230, 2042, 2102),
    (-378, 143, 230, 2029, 2086),
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rotate_x(shape, pivot, inverse=False):
    y, z, angle = pivot
    return (
        shape.translate((0, -y, -z))
        .rotate((-angle if inverse else angle, 0, 0))
        .translate((0, y, z))
    )


def passages():
    # The inlet, rising trunk and boosters stay fixed. Only the last neck
    # ring tips with the upper grille. Overlap the two probes by 0.1 mm to
    # avoid a roundoff gap at the inclined plane, then subtract actual meshes.
    front = inlets._inlet_frame(
        bd.Solid.extrude(bd.Face(inlets._profile()), (0, 144, 0)).translate((0, -76, 0))
    )
    walls = []
    for y, x, u, z, h in NECK:
        ring = bd.Wire.make_polygon(
            [(x + 3, y, z + 3), (u - 3, y, z + 3), (u - 3, y, h - 3), (x + 3, y, h - 3)]
        )
        if y == -378:
            ring = ring.rotate(bd.Axis((0, *UPPER[:2]), (1, 0, 0)), UPPER[2])
        walls.append(ring)
    upper = (
        tess(front)
        + tess(inlets._passage(True))
        + tess(bd.Solid.make_loft(walls, ruled=True))
        + rotate_x(box(146, -448, 2032, 81, 70.1, 51), UPPER)
    )

    # From the shared inlet, rise inside the centre housing, pass through
    # its transverse port, then enter the fan bay upstream of the stator.
    # Limit the common outlet to the fan aperture and rear louvre envelope.
    # Adjacent probe boxes must overlap before the rigid rotation.
    # A zero-thickness face shared only at Y=-328 is numerically fragile.
    output = box(238, -432, 1840, 96, 104.5, 98)
    branch = (
        box(96, -327, 1848, 205, 41, 78) + box(236, -328, 1837, 88, 45, 104) + output
    )
    centre = (
        rotate_x(box(-28, -460, 1669, 56, 94, 56), MIDDLE)
        + box(-24, -310, 1700, 48, 42, 224)
        + box(0, -310, 1848, 155, 40, 78)
        + rotate_x(branch, LOWER)
    )
    bottom = rotate_x(
        box(230, -310, 1500, 99, 107, 299)
        + box(281.5, -306, 1795, 38, 63, 35)
        + box(281.5, -311, 1810, 44, 68, 99)
        + box(244, -328, 1840, 84, 18, 98)
        + output,
        LOWER,
    )
    probes = {"upper": upper, "centre": centre, "bottom": bottom}
    for name, probe in probes.items():
        if probe.status() != m.Error.NoError or len(probe.decompose()) != 1:
            raise RuntimeError(f"Disconnected uncut witness {name}")
    return probes


def measure(air, route, sign):
    if route == "upper":
        local = (
            air.translate((-310 * sign, -208, -1889))
            .rotate((0, 0, 20 * sign))
            .rotate((-90, 0, 0))
        )
        yaw = air.rotate((-90, 0, 0))
        exit_local = rotate_x(air, UPPER, True).rotate((-90, 0, 0))
        return {
            "entry": local.slice(-45).area(),
            "core": local.slice(61).area(),
            "rotor": yaw.slice(197.25).area(),
            "interface": yaw.slice(239.99).area(),
            "neck": yaw.slice(314).area(),
            "grille": exit_local.slice(386).area(),
            "exit": exit_local.slice(435).area(),
        }
    low = rotate_x(air, LOWER, True)
    outflow = (low ^ box(sign * 286 - 60, -440, 1820, 120, 112, 135)).rotate(
        (-90, 0, 0)
    )
    result = {
        "fan": outflow.slice(335).area(),
        "outlet_sample": outflow.slice(362).area(),
        "exit": outflow.slice(424).area(),
    }
    if route == "centre":
        mid = rotate_x(air, MIDDLE, True)
        intake = (mid ^ box(-30, -464, 1665, 60, 78, 64)).rotate((-90, 0, 0))
        result.update(
            entry=intake.slice(445).area(),
            throat=intake.slice(406).area(),
            crossfeed=air.rotate((0, -90, 0)).slice(sign * 97).area(),
        )
    else:
        # The trimmed elbow is open on its front side. Exclude that
        # peripheral space from the original 37 x 61, R5 port footprint.
        throat = (
            m.CrossSection.square((27, 51), center=True)
            .offset(5, circular_segments=360)
            .translate((sign * 300.5, -274.5))
        )
        result.update(
            entry=low.slice(1505).area(), throat=(low.slice(1804) ^ throat).area()
        )
    return result


def compute_check(names, load, probes):
    # Test the original PDB, its cooler, shroud and all new retainers. Gap
    # is measured to the uncut witness, so a part intruding into the test
    # volume cannot be hidden by subtracting it first.
    group = [
        n
        for n in names
        if n.startswith("torso_compute_") or n == "torso_rear_compute_shroud"
    ]
    required = {
        "torso_compute_pdb_bay",
        "torso_compute_heatsink",
        "torso_rear_compute_shroud",
        "torso_compute_spreader",
    }
    if not required.issubset(group) or len(group) < 14:
        raise ValueError(f"Incomplete compute installation: {group}")
    assembled = m.Manifold.batch_boolean([load(n) for n in group], m.OpType.Add)
    if assembled.status() != m.Error.NoError:
        raise RuntimeError("Compute union failed")
    result = {}
    for kind, right in probes.items():
        for tag, path in (("R", right), ("L", right.mirror((1, 0, 0)))):
            overlap = (path ^ assembled).volume()
            gap = path.min_gap(assembled, 500)
            result[f"{kind}_{tag}"] = {"overlap_mm3": overlap, "gap_mm": gap}
    # Also test physical cooling hardware, not just the bounded flow probes.
    # AABB lower bounds prune exact triangle searches once a nearer part is known.
    lo, hi = np.array(assembled.bounding_box()).reshape(2, 3)
    candidates = []
    for name in names:
        if name.startswith(
            (
                "torso_dorsal_",
                "torso_inlet_",
                "torso_front_rad_",
                "torso_booster_",
                "torso_intake_",
            )
        ):
            a, b = np.array(names[name]["bbox_mm"])
            bound = np.linalg.norm(np.maximum(0, np.maximum(a - hi, lo - b)))
            candidates.append((float(bound), name))
    minimum = 1000.0
    nearest = None
    checked = []
    for bound, name in sorted(candidates):
        if bound > minimum + 0.05:
            break
        item = load(name)
        gap = assembled.min_gap(item, minimum + 1)
        if gap < minimum:
            minimum, nearest = gap, name
        checked.append(name)
    return {
        "hardware_count": len(candidates),
        "exact_distance_parts": checked,
        "nearest_hardware": nearest,
        "hardware_clearance_mm": minimum,
        "parts": sorted(group),
        "uncut_probes": result,
        "clear": nearest is not None
        and minimum > 0
        and all(q["overlap_mm3"] < 1e-4 and q["gap_mm"] > 0 for q in result.values()),
    }


def audit(folder, probes):
    source = folder / "manifest.json"
    manifest = source.read_bytes()
    doc = json.loads(manifest)
    if doc["units"] != "mm":
        raise ValueError(f"{folder} is not in millimetres")
    rows = doc["parts"]
    pose = doc.get("metadata", {}).get("stance", {})
    root = pose.get("world_transforms_mm", {}).get("root", np.eye(4))
    inverse = np.linalg.inv(np.asarray(root, dtype=float))
    for part in rows:
        corners = trimesh.bounds.corners(np.array(part["bbox_mm"]))
        local = trimesh.transform_points(corners, inverse)
        part["bbox_mm"] = [local.min(axis=0), local.max(axis=0)]
    hashes, cache, boxes = {}, {}, []
    names = {p["name"]: p for p in rows}
    if len(names) != len(rows):
        raise ValueError("Duplicate part identifiers")

    def load(name):
        if name not in cache:
            path = folder / names[name]["mesh_stl"]
            hashes[name] = digest(path)
            mesh = trimesh.load_mesh(path, process=False)
            mesh.apply_transform(inverse)
            try:
                cache[name] = solid(mesh)
            except ValueError:
                # A non-manifold mesh can only reduce the tested corridor.
                # This makes the check inconclusive; never accept it silently.
                boxes.append(name)
                a, b = mesh.bounds
                cache[name] = box(*(a - 0.01), *(b - a + 0.02))
        return cache[name]

    # Validate use of the flush assembly and the pose transform before computing
    # areas. A mismatched transform can otherwise produce a spurious open route.
    anchors = {}
    for stem, (pivot, y0, y1) in {
        "torso_dorsal_upper_neck_R": (None, -388.213, -240),
        "torso_dorsal_upper_louvers_R": (UPPER, -396, -378),
        "torso_dorsal_side_elbow_R": (LOWER, -310, -239),
        "torso_dorsal_fan_shroud_R": (LOWER, -346, -328),
        "torso_dorsal_exhaust_trim": (MIDDLE, -418, -394),
        "torso_dorsal_collector": (None, -327, -269),
        "torso_dorsal_coolant_return_R": (None, -332.26, -287),
        "torso_booster_cassette_R": (None, -209, -186),
    }.items():
        body = load(stem)
        bounds = (rotate_x(body, pivot, True) if pivot else body).bounding_box()
        actual = np.array([bounds[1], bounds[4]])
        if np.max(np.abs(actual - [y0, y1])) > 0.3:
            raise ValueError(f"Wrong pose or revision: {stem} Y={actual}")
        anchors[stem] = actual.tolist()
    for tag in "RL":
        for stem in (
            "front_rad_core",
            "inlet_riser",
            "dorsal_upper_neck",
            "dorsal_exhaust_impeller",
            "dorsal_inlet_louvers",
            "dorsal_side_elbow",
            "dorsal_upper_louvers",
            "booster_impeller_0",
            "booster_impeller_1",
        ):
            load(f"torso_{stem}_{tag}")
    load("torso_dorsal_exhaust_trim")
    compute = compute_check(names, load, probes)
    routes = {}
    for kind, right in probes.items():
        for tag, sign in (("R", 1), ("L", -1)):
            path = right if sign == 1 else right.mirror((1, 0, 0))
            lo, hi = np.array(path.bounding_box()).reshape(2, 3)
            tools = []
            for part in rows:
                a, b = np.array(part["bbox_mm"])
                if np.any(b < lo - 0.1) or np.any(a > hi + 0.1):
                    continue
                tools.append(load(part["name"]))
            air = m.Manifold.batch_boolean([path, *tools], m.OpType.Subtract)
            if air.status() != m.Error.NoError or air.is_empty():
                raise RuntimeError(
                    f"No usable air volume in {kind} {tag}: {air.status()}"
                )
            # Include interior negative surfaces (floating rotors) in the area
            # readings. Endpoints must lie on the same connected outer shell.
            sections = measure(air, kind, sign)
            main = max(air.decompose(), key=lambda s: s.volume())
            connected = measure(main, kind, sign)
            # A 1 mm cross-blocker outside the sampled slices must break
            # connectivity even when all original endpoint areas remain open.
            if kind == "upper":
                blocker = box(100, -305, 2000, 165, 1, 190)
            elif kind == "centre":
                blocker = rotate_x(box(235, -332, 1800, 120, 1, 185), LOWER)
            else:
                blocker = rotate_x(box(273, -317, 1802, 60, 95, 1), LOWER)
            if sign < 0:
                blocker = blocker.mirror((1, 0, 0))
            blocked = air - blocker
            if blocked.status() != m.Error.NoError:
                raise RuntimeError("Blocked-path control failed")
            divided = max(blocked.decompose(), key=lambda g: g.volume())
            control = measure(divided, kind, sign)
            result = {
                "control_end_areas_mm2": [control["entry"], control["exit"]],
                "blocker_detected": min(control["entry"], control["exit"]) < 1e-4,
                "candidate_count": len(tools),
                "sections_mm2": sections,
                "same_component_sections_mm2": connected,
                "contiguous": min(*connected.values(), *sections.values()) > 1,
            }
            routes[f"{kind}_{tag}"] = result
            print(folder, kind, tag, result["contiguous"], sections, flush=True)
    throat = routes["centre_R"]["sections_mm2"]["throat"] + sum(
        routes["bottom_" + tag]["sections_mm2"]["throat"] for tag in "RL"
    )
    grille = min(routes["upper_" + tag]["sections_mm2"]["grille"] for tag in "RL")
    if manifest != source.read_bytes():
        raise ValueError("Manifest changed during the audit")
    return {
        "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "source_manifest_sha256": doc.get("metadata", {}).get("source_manifest_sha256"),
        "parts": len(rows),
        "world_to_probe": inverse.tolist(),
        "stance": {k: v for k, v in pose.items() if k.endswith("_deg")},
        "anchor_y_mm": anchors,
        "mesh_sha256": hashes,
        "conservative_boxes": boxes,
        "routes": routes,
        "compute": compute,
        "lower_total_mm2": throat,
        "upper_grille_min_mm2": grille,
        "all_blockers_detected": all(r["blocker_detected"] for r in routes.values()),
        "all_routes_contiguous": all(r["contiguous"] for r in routes.values()),
        "area_targets_met": throat >= 5500 and grille >= 3400,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("neutral", type=Path)
    parser.add_argument("idle", nargs="?", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    probes = passages()
    paths = (
        {"neutral": args.neutral, "idle": args.idle}
        if args.idle
        else {"single": args.neutral}
    )
    results = {name: audit(folder, probes) for name, folder in paths.items()}
    if args.idle and results["idle"]["source_manifest_sha256"] not in (
        None,
        results["neutral"]["manifest_sha256"],
    ):
        raise ValueError(
            "Posed assembly was exported from a different neutral assembly"
        )
    passed = all(
        q["all_routes_contiguous"]
        and q["all_blockers_detected"]
        and q["compute"]["clear"]
        and q["area_targets_met"]
        and not q["conservative_boxes"]
        for q in results.values()
    )
    report = {
        "geometric_check_passed": passed,
        "source_sha256": {
            Path(p).name: digest(p)
            for p in (__file__, common.__file__, inlets.__file__)
        },
        "upper_neck_stations_mm": NECK,
        "pivot_y_z_deg": {"upper": UPPER, "lower": LOWER, "centre": MIDDLE},
        "assemblies": results,
        "limits": [
            "Static connected air corridors only. No pressure, heat transfer or recirculation prediction.",
            "Only the common centre inlet and both bottom ports count toward the lower opening target.",
            "The discharge sample is a bounded subarea; entry/exit planes test connectivity only.",
        ],
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if not passed:
        raise SystemExit("Check failed or inconclusive. Inspect the JSON record.")


if __name__ == "__main__":
    main()

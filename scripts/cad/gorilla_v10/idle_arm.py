"""Neutral V10 idle arm replacements, in mm in compact assembly coordinates."""

import sys
import json
import build123d as bd
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from modules import WORK
import numpy as np
from sai_agent.gorilla_v02_cad.hard_surface import box_in_beam_frame, beam_frame_between

sys.path.insert(0, str(WORK.parents[2] / "scripts/diagnostics"))
from gorilla_v10_chord import triang
from sai_agent.gorilla_v02_cad.organic_topo import cylinder_between

BASE = WORK / "compact/neutral"
DEST = WORK / "idle_dev/arm"
STAGE = next((WORK / "stages/arms").glob("170cd7*"))
DROP = ("forearm_brutalist_vambrace", "forearm_volt_lime_bar")
U = "humerus_outer_cortical_bone"
F = "forearm_outer_cortical_bone"


def one(s):
    solids = s.solids()
    if len(solids) != 1 or not solids[0].is_valid:
        raise ValueError(f"Invalid part: {[(v.volume, v.bounding_box()) for v in solids]}")
    return solids[0]


def loft(profiles):
    tool = BRepOffsetAPI_ThruSections(True, False)
    tool.CheckCompatibility(False)
    tool.SetMaxDegree(3)
    for row in profiles:
        tool.AddWire(bd.Wire.make_polygon(row).wrapped)
    tool.Build()
    return one(bd.Solid(tool.Shape()))


def arch(rows):
    # Cross section runs from a broad attachment to a rear bevel and back.
    def section(z, x, y, w, h, lean):
        pts = [
            (-1, 0.27),
            (-0.78, -0.34),
            (-0.42, -0.50),
            (0.43, -0.50),
            (0.87, -0.25),
            (1, 0.19),
            (0.76, 0.43),
            (0.36, 0.5),
            (-0.69, 0.49),
        ]
        return [(x + u * w + v * lean, y + v * h, z) for u, v in pts]

    return loft([section(*r) for r in rows])


def housing(models):
    cy, cz = list(models["humerus_roll_motor_housing"].bounding_box().center())[1:]
    cx = models["humerus_roll_motor_housing"].bounding_box().center().X

    def ring(u, v, r, bore=0, bevel=0):
        return cylinder_between((cx + u, cy, cz), (cx + v, cy, cz), r, bore_r=bore, chamfer=bevel)

    # Raised roll saddle wraps the two cut ends of the posterior spine.
    wrap = arch(
        [
            (1575, 633, -255, 16, 19, 3),
            (1606, 625, -273, 37, 29, 5),
            (1641, 609, -287, 60, 38, 0),
            (1688, 599, -287, 56, 39, 0),
            (1725, 593, -273, 42, 24, 4),
            (1761, 585, -261, 17, 16, 8),
        ]
    )
    arm = models[U]
    for u, v in [(-49, -43), (30, 56)]:
        lip = ring(u, v, 58, 44, 1)
        if u > 0:
            lip = lip.cut(ring(28, 32, 70))
        wrap = one(wrap.fuse(lip))
    wrap = one(wrap.cut(ring(-44, 31, 65.6)))
    arm = one(arm.fuse(wrap).cut(ring(-51, 59, 48.8)))
    return arm, cx, cy, cz


def changes(models):
    out = {}

    def edit(key, shape, role, material=None, link=None):
        out[key] = (one(shape), role, material, link)

    upper, cx, cy, cz = housing(models)
    edit(U, upper, "Continuous posterior roll saddle and integrated humeral end-bearing lands")
    for s, tag in [(1, "out"), (-1, "in")]:

        def disk(u, v, r, ri=0, c=0.8):
            return cylinder_between(
                (cx + s * u, cy, cz), (cx + s * v, cy, cz), r, bore_r=ri, chamfer=c
            )

        reach = 56 if s == 1 else 49
        cap = disk(30.65, reach, 48.8, 14).cut(disk(34, reach + 1, 41, 21, 0.5))
        cap = cap.fuse(disk(reach - 6, reach, 44, 16, 0.6))
        cap = cap.cut(disk(reach - 1.6, reach + 1, 36, 22, 0.35))
        edit(
            "humerus_roll_motor_cap_" + tag,
            cap,
            "Stepped roll journal end and motor-flange locator",
            "graphic_slate_grey",
        )
    spindle = cylinder_between((cx - 49, cy, cz), (cx + 56, cy, cz), 14, chamfer=0.7)
    for s in (-1, 1):
        plane = bd.Plane(
            origin=(cx + (57 if s > 0 else -50), cy, cz), x_dir=(0, 1, 0), z_dir=(-s, 0, 0)
        )
        spindle = spindle.cut(bd.extrude(plane * bd.RegularPolygon(7, 6), amount=5))
    edit(
        "humerus_roll_journal",
        spindle,
        "Opposed roll cap journal in existing 28 mm through bore",
        "graphic_dark_graphite",
        "upper_arm",
    )
    # Fill the shoulder of the upper wrist extensor path, leaving both cranks clear.
    lower = models[F]
    keel = arch(
        [
            (1251, 670, -131, 13, 16, 2),
            (1280, 662, -177, 22, 25, 4),
            (1344, 650, -228, 29, 25, 1),
            (1390, 655, -254, 39, 27, 6),
            (1440, 651, -262, 38, 28, 8),
            (1485, 641, -256, 26, 23, 10),
            (1510, 638, -239, 13, 18, 2),
        ]
    )
    edit(
        F,
        lower.fuse(keel),
        "Continuous ulnar return from the wrist land to the elbow boss with cooling core recess",
    )
    # Closed bearing seats replace the unused through holes in the three
    # inboard motor caps. The legacy output shafts all leave from +X.
    for stem, radius in [
        ("humerus_elbow", 17.2),
        ("forearm_wrist_pitch", 14.4),
        ("forearm_wrist_grasp", 13.4),
    ]:
        key = stem + "_motor_cap_in"
        old = bd.import_brep(STAGE / (key + "_R.brep"))
        bb = old.bounding_box()
        x, y, z = bb.center()
        # Symmetric stock bounds recover the axis of the end cap.
        sleeve = cylinder_between((bb.min.X, y, z), (bb.max.X + 6, y, z), radius, chamfer=0.5)
        face = cylinder_between((bb.min.X - 1.8, y, z), (bb.max.X, y, z), radius + 5.0, chamfer=0.8)
        cap = one(old.fuse(sleeve, face))
        if stem == "humerus_elbow":
            # The inboard humeral cheek has the original through seat at R18.5.
            # Return a bored pilot to that seat, with its closed end recessed at
            # the cheek. The weight relief is machined from the motor side.
            pilot = cylinder_between((490, y, z), (bb.min.X + 1, y, z), 18.5, chamfer=0.7)
            bore = cylinder_between((495, y, z), (bb.max.X + 7, y, z), 11.8, chamfer=0.0)
            cap = one(cap.fuse(pilot).cut(bore))
        edit(key, cap, "Blind rotor pilot and stepped radial thrust cap")
    # Extend the original fin base to the mounting shelf in the beam frame.
    wr = np.array([675.0, -15.0, 1175.0])
    el = np.array([640.0, -195.0, 1555.0])
    u, v, w, _ = beam_frame_between(wr, el, fwd_hint=(0, 1, 0))
    key = "forearm_cooling_fin_core"
    core = bd.import_brep(STAGE / (key + "_R.brep"))
    flange = box_in_beam_frame(wr, u, v, w, 16.2, 20, -96, -85, 227, 269, chamfer=0.45)
    core = one(core.fuse(flange))
    for zi in range(230, 279, 9):
        core = one(
            core.cut(box_in_beam_frame(wr, u, v, w, 30, 54, -109, -71, zi, zi + 3.8, chamfer=0.5))
        )
    edit(key, core, "Brazed cooling return with axial heat spreader and open lateral fins")
    return out


def export():
    import trimesh

    mani = json.loads((BASE / "manifest.json").read_text())
    rows = {p["name"]: p for p in mani["parts"]}
    dest = DEST
    dest.mkdir(exist_ok=True, parents=True)
    models = {
        n: bd.import_brep(STAGE / (n + "_R.brep")) for n in (U, F, "humerus_roll_motor_housing")
    }
    repl = {}
    adds = {}
    for stem, (shape, role, material, link) in changes(models).items():
        for side in ("R", "L"):
            key = stem + "_" + side
            p = shape if side == "R" else shape.mirror(bd.Plane.YZ)
            row = rows.get(
                key,
                dict(
                    name=key,
                    link=f"{link}_{side}",
                    subassembly="arm_" + side,
                    mesh_stl="meshes/" + key + ".stl",
                ),
            ).copy()
            material = material or row["material"]
            props = GProp_GProps()
            BRepGProp.VolumeProperties_s(p.wrapped, props, 1.0e-8)
            vol = props.Mass()
            mat = mani["materials"][material]
            b = p.bounding_box()
            row.update(
                role=role,
                material=material,
                rgba=mat["rgba"],
                valid_brep=p.is_valid,
                volume_mm3=vol,
                mass_kg=vol * mat["density_kg_m3"] * 1.0e-9,
                com_mm=list(props.CentreOfMass().Coord()),
                bbox_mm=[list(b.min), list(b.max)],
            )
            bd.export_brep(p, dest / (key + ".brep"))
            path = dest / (key + ".stl")
            if stem in [F, U]:
                tol, angle = (0.10, 0.14) if stem == F else (0.05, 0.15)
                triang(p.wrapped, tol, angle).export(path)
            else:
                bd.export_stl(p, path, tolerance=0.10, angular_tolerance=0.14)
            m = trimesh.load(path)
            print(
                key,
                "kg",
                round(row["mass_kg"], 5),
                "valid",
                row["valid_brep"],
                "closed",
                m.is_volume,
                flush=True,
            )
            if not m.is_volume or not p.is_valid:
                raise ValueError(key)
            (repl if key in rows else adds)[key] = row
    for name, data in [
        ("replacements", repl),
        ("additions", adds),
        ("deletions", [n + "_" + side for n in DROP for side in "RL"]),
    ]:
        (dest / (name + ".json")).write_text(json.dumps(data, indent=2))


if __name__ == "__main__":
    export()

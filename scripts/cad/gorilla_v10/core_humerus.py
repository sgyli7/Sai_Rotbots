"""One-piece open-back humerus. Neutral mm; shoulder and elbow retain the R2 datums."""

from integral_shoulder import patch
from pathlib import Path
import json
import build123d as bd
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
from OCP.GProp import GProp_GProps
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
import trimesh
from sai_agent.gorilla_v02_cad.leg_upper import _ccyl_x as tube

ROOT = Path(__file__).resolve().parents[3]
W = ROOT / "artifacts/gorilla_v0_2/v10"
BASE = W / "forward_r2_neutral"
OUT = W / "forward_dev/core_upper"
NAME = "humerus_outer_cortical_bone"
E = (-195.0, 1555.0)
M = (-107.0766692758, 1716.477276792)
B = (-226.3302733363, 1662.605917243)


def single(shape):
    solids = shape.solids()
    if len(solids) != 1 or not solids[0].is_valid:
        raise ValueError(f"Bad casting {[(s.volume, s.bounding_box()) for s in solids]}")
    return solids[0]


def loft(profiles, ruled=False):
    b = BRepOffsetAPI_ThruSections(True, ruled, 1.0e-6)
    b.CheckCompatibility(False)
    b.SetMaxDegree(3)
    for row in profiles:
        b.AddWire(bd.Wire.make_polygon(row).wrapped)
    b.Build()
    return single(bd.Solid(b.Shape()))


def box(x0, x1, y0, y1, z0, z1):
    return bd.Solid.make_box(x1 - x0, y1 - y0, z1 - z0, bd.Plane(origin=(x0, y0, z0)))


def port(pts, origin, delta, r):
    f = bd.Face(bd.Wire.make_polygon([origin(*p) for p in pts]))
    return bd.Solid.extrude(f.fillet_2d(r, f.vertices()), delta)


def casting():
    # Cross-sections run from the elbow bearings to the shoulder. The entire
    # forward web and the two very different cheeks share one set of stations.
    def profile(z, medial, r, f, b, t):
        w = r - medial
        dep = f - b
        outer = [
            (medial + 9, b + 10),
            (medial, b + 18),
            (medial - 3, b + 0.45 * dep),
            (medial + 6, b + 0.75 * dep),
            (medial + 0.14 * w, f - 17),
            (medial + 0.37 * w, f + 2),
            (medial + 0.65 * w, f - 2),
            (medial + 0.875 * w, f - 11),
            (r - 9, b + 0.83 * dep),
            (r, b + 0.56 * dep),
            (r - 4, b + 15),
            (r - 10, b),
        ]
        inner = [
            (medial + 12, b + 14),
            (medial + t, b + 22),
            (medial + t - 3, b + 0.45 * dep),
            (medial + t + 5, b + 0.72 * dep),
            (medial + 0.15 * w, f - 17 - t),
            (medial + 0.37 * w, f + 2 - t),
            (medial + 0.65 * w, f - 2 - t),
            (medial + 0.847 * w, f - 11 - t),
            (r - 9 - t, b + 0.81 * dep),
            (r - t, b + 0.56 * dep),
            (r - 4 - t, b + 22),
            (r - 12 - t * 0.2, b + 6),
        ]
        return [[(x, y, z) for x, y in line] for line in (outer, inner)]

    rows = [
        (1551, 582, 786, -97, -236, 13),
        (1589, 555, 792, -37, -236, 12),
        (1634, 494, 792, 18, -232, 11),
        (1700, 479, 790, 26, -228, 10),
        (1752, 477, 772, 25, -216, 11),
        (1792, 474, 741, 3, -205, 13),
        (1818, 472, 709, -21, -178, 14),
    ]
    # A bicubic skin on each side and a complete set of ruled edge
    # returns. Shared knot vectors retain continuity along both axes.
    a, b = zip(*(profile(*row) for row in rows))
    faces = [patch(a), patch(b)]
    for i in [0, -1]:
        faces.append(patch([a[i], b[i]]))
        faces.append(patch([[p[i], q[i]] for p, q in zip(a, b)]))
    bone = single(bd.Solid(bd.Shell(faces)))
    # Transverse shoulder flange and deep clevis landing on both bearings.
    flange = loft(
        [
            [(x, y, z) for x, y in poly]
            for z, poly in [
                (
                    1801,
                    [
                        (489, -185),
                        (648, -185),
                        (675, -136),
                        (658, -51),
                        (598, -22),
                        (519, -21),
                        (491, -47),
                    ],
                ),
                (
                    1818,
                    [
                        (482, -183),
                        (653, -183),
                        (693, -145),
                        (681, -60),
                        (592, -34),
                        (521, -41),
                        (484, -66),
                    ],
                ),
            ]
        ],
        True,
    )
    web = loft(
        [
            [(x, y, z) for x, y in poly]
            for z, poly in [
                (1555, [(675, -215), (701, -215), (701, -128), (691, -118), (680, -130)]),
                (1590, [(675, -230), (702, -224), (702, -60), (687, -48), (675, -58)]),
                (1640, [(660, -253), (702, -237), (702, -13), (684, -1), (664, -10)]),
                (1690, [(659, -249), (697, -219), (697, 9), (680, 14), (660, 10)]),
            ]
        ]
    )
    # The outer elbow branch forks above the drive shaft, bracing its
    # bearing through to the underside of the shoulder seat. A diagonal
    # medial return connects the pilot and carries the web into the neck.
    lateral = loft(
        [
            [(x, y, z) for x, y in pts]
            for z, pts in [
                (1653, [(661, -197), (686, -188), (682, -66), (670, -42), (661, -78)]),
                (1696, [(654, -199), (676, -192), (681, -50), (668, -19), (655, -34)]),
                (1749, [(639, -191), (661, -181), (671, -36), (653, -19), (641, -43)]),
                (1795, [(606, -173), (629, -173), (639, -44), (616, -27), (608, -65)]),
                (1809, [(594, -174), (614, -173), (623, -59), (609, -46), (599, -76)]),
            ]
        ]
    )
    medial = loft(
        [
            [(x, y, z) for x, y in pts]
            for z, pts in [
                (1601, [(551, -168), (571, -166), (564, -105), (548, -120)]),
                (1652, [(503, -180), (545, -170), (543, -145), (504, -124)]),
                (1710, [(486, -174), (541, -166), (539, -145), (489, -125)]),
                (1768, [(482, -165), (542, -163), (537, -143), (484, -128)]),
                (1808, [(486, -170), (545, -162), (545, -142), (491, -127)]),
            ]
        ]
    )
    # Perpendicular rear bridge: the posterior cheek returns to the
    # actuator separator rather than cantilevering above the elbow.
    posterior = loft(
        [
            [(x, y, z) for x, y in pts]
            for z, pts in [
                (1618, [(674, -211), (777, -211), (777, -191), (693, -190)]),
                (1664, [(674, -208), (779, -209), (779, -186), (692, -185)]),
                (1710, [(663, -197), (769, -195), (769, -180), (676, -172)]),
                (1754, [(647, -185), (743, -181), (743, -166), (652, -162)]),
            ]
        ]
    )
    lateral = single(lateral.cut(box(585, 633, -216, -6, 1742, 1800.3)))
    bone = single(
        bone.fuse(
            flange,
            lateral,
            medial,
            web,
            tube(581.7, 605.9, *E, 48, chamfer=1.5),
            tube(674.1, 702, *E, 48, chamfer=1.5),
        )
    )
    # Machine the actuator bay and the continuous yaw and elbow lands.
    cuts = [
        bd.Solid.make_cylinder(34.4, 70, bd.Plane(origin=(545, -125, 1770))),
        box(510, 611, -285, -190, 1723, 1828),
        tube(448, 541, *M, 18.5),
        tube(539, 651, *M, 66.5),
        tube(538, 661, *B, 50),
        tube(547, 638, *B, 66.7),
        tube(644, 708, *M, 18.5),
        tube(550, 581.7, *E, 53),
        tube(605.9, 674.1, *E, 65),
        tube(570, 710, *E, 23.00),
        box(605.9, 674.1, -300, -5, 1450, 1582),
        port(
            [
                (-280, 1450),
                (-105, 1450),
                (-98, 1580),
                (-66, 1618),
                (-34, 1651),
                (-23, 1684),
                (-24, 1703),
                (-78, 1722),
                (-163, 1720),
                (-281, 1640),
            ],
            lambda y, z: (703, y, z),
            (56, 0, 0),
            12,
        ),
        tube(703, 725, *M, 28),
        box(703, 740, -116, -25, 1688, 1716),
        box(450, 734, -163, 87, 1450, 1565),
        port(
            [(-168, 1420), (-168, 1532), (-140, 1550), (-81, 1570), (68, 1593), (86, 1420)],
            lambda y, z: (734, y, z),
            (99, 0, 0),
            8,
        ),
    ]
    for tool in cuts:
        # Machine away loose offcuts from the open cheek stock. The connected
        # load path must retain both bearing lands and the shoulder flange.
        pieces = sorted(bone.cut(tool).solids(), key=lambda s: s.volume, reverse=True)
        if not pieces or sum(x.volume for x in pieces[1:]) > 0.01 * pieces[0].volume:
            raise ValueError("Unexpected break in the bearing cheek")
        bone = single(pieces[0])
    # The 12 mm four-load SIMP field guides the two descending ribs.
    # Two diverging load paths descend on either side of the tapering
    # front window; keep the outer linkage spine uninterrupted.
    front = port(
        [(561, 1769), (581, 1779), (628, 1769), (650, 1701), (647, 1641), (617, 1618), (593, 1650)],
        lambda x, z: (x, -105, z),
        (0, 202, 0),
        12,
    )
    side = port(
        [
            (-188, 1658),
            (-189, 1590),
            (-154, 1597),
            (-113, 1681),
            (-103, 1744),
            (-138, 1746),
            (-161, 1716),
        ],
        lambda y, z: (734, y, z),
        (100, 0, 0),
        10,
    )
    # Outboard return: the bearing shoulder is continuous with the
    # leading wall and terminates concentrically over the moving knuckle.
    profile = [
        (736, 16),
        (736, 41),
        (742, 50),
        (754, 54),
        (764, 52),
        (776, 42),
        (784, 28),
        (785, 16),
    ]
    rim = bd.Face(bd.Wire.make_polygon([(x, E[0] + r, E[1]) for x, r in profile]))
    land = bd.Solid.revolve(rim, 360, bd.Axis((0, *E), (1, 0, 0)))
    bone = single(bone.fuse(land, posterior).cut(tube(726, 795, *E, 16.58)))
    bone = single(bone.cut(front, side))
    return bone


def shaft():
    axle = tube(582.1, 720.5, *E, 23, bore_r=13, chamfer=1.2)
    stem = tube(715, 783, *E, 16.5, bore_r=11.5, chamfer=0.5)
    neck = tube(781, 785, *E, 16.5, chamfer=0.4)
    blank = single(axle.fuse(stem, neck))
    key = bd.Plane(origin=(787, *E), x_dir=(0, 1, 0), z_dir=(-1, 0, 0))
    return single(blank.cut(bd.extrude(key * bd.RegularPolygon(7, 6), amount=5)))


def export():
    OUT.mkdir(exist_ok=True, parents=True)
    mani = json.loads((BASE / "manifest.json").read_text())
    right = casting()
    rows = {}
    for stem, positive in [(NAME, right), ("elbow_cross_axle", shaft())]:
        for tag, part in [("R", positive), ("L", positive.mirror(bd.Plane.YZ))]:
            part = single(part)
            name = stem + "_" + tag
            row = next(p.copy() for p in mani["parts"] if p["name"] == name)
            g = GProp_GProps()
            BRepGProp.VolumeProperties_s(part.wrapped, g, 1.0e-8)
            bb = part.bounding_box()
            row.update(
                role="Open-back monocoque from shoulder flange to two elbow bearings with integral crank protection",
                volume_mm3=g.Mass(),
                mass_kg=g.Mass() * mani["materials"][row["material"]]["density_kg_m3"] * 1.0e-9,
                com_mm=list(g.CentreOfMass().Coord()),
                bbox_mm=[list(bb.min), list(bb.max)],
                valid_brep=part.is_valid,
            )
            if stem != NAME:
                row["role"] = "Stepped elbow spindle with outboard 33 mm journal"
            bd.export_brep(part, OUT / (name + ".brep"))
            mesh = BRepMesh_IncrementalMesh(part.wrapped, 0.028, False, 0.065, False)
            if not mesh.IsDone():
                raise RuntimeError(name)
            writer = StlAPI_Writer()
            writer.ASCIIMode = False
            writer.Write(part.wrapped, str(OUT / (name + ".stl")))
            m = trimesh.load(OUT / (name + ".stl"))
            print(name, row["mass_kg"], bb, m.is_volume, flush=True)
            if not m.is_volume:
                raise ValueError(f"{name} lost mesh closure")
            rows[name] = row
    (OUT / "replacements.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    export()

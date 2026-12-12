"""Mirrored Gorilla V10 inlet cartridges. Millimetres in assembly coordinates."""

import build123d as bd
from modules import replace


def _profile():
    # Throat corners in the inclined inlet plane. The short flat at its
    # lower edge and the asymmetric outboard break follow the front view.
    wire = bd.Wire.make_polygon(
        [(x, 0, z) for x, z in
         [(-45, 90), (38, 90), (59, 15), (19, -90), (-15, -90), (-49, -61)]]
    )
    return wire.fillet_2d(11, wire.vertices())


def _cartridge():
    throat = _profile()

    def stock(offset, start, end):
        w = throat.offset_2d(offset) if offset else throat
        return bd.Solid.extrude(bd.Face(w), (0, end - start, 0)).translate((0, start, 0))

    def band(outside, inside, start, end, bevel):
        blank = stock(outside, start, end)
        edge = blank.faces().sort_by(bd.Axis.Y)[-1]
        blank = blank.chamfer(bevel, None, edge.edges())
        return blank.cut(stock(inside, start - 1, end + 1)).solids()[0]

    fairing = band(29, 11, -34, 0, 7)
    lip = band(11, 0, -6, 13, 3)
    lip = lip.fillet(1.6, lip.faces().sort_by(bd.Axis.Y)[-1].edges())
    duct = band(4, 0, -72, -6, 0.6)
    # Continuous header rails join the two cheeks; slots run through all
    # twenty millimetres of the core. Fluid passages are not resolved.
    core = stock(0, -72, -52)
    window = stock(-4, -73, -51)
    tools = []
    for z in range(-84, 84, 8):
        slot = bd.Solid.make_box(130, 24, 5.8, bd.Plane(origin=(-60, -74, z)))
        tools.extend(window.intersect(slot).solids())
    core = core.cut(*tools)
    yield "front_intake_chevron", fairing, "Chamfered inlet fairing"
    yield "front_rad_bezel", lip, "Raised amber throat ring"
    yield "intake_chevron_rib", duct, "Continuous recessed air duct"
    yield "front_rad_core", core, "Through-slotted heat exchanger with continuous side rails"
    guide = stock(0, -66, -1)
    for i in range(9):
        z = -78 + i * 19
        section = bd.Wire.make_polygon(
            [(-80, y, z + dz) for y, dz in
             [(-9, 0), (-11, -2.2), (-48, 9), (-48, 12.5), (-11, 2.2)]]
        )
        blade = bd.Solid.extrude(bd.Face(section), (160, 0, 0))
        blade = blade.fillet(1.5, blade.edges().sort_by(bd.Axis.Y)[-1:])
        yield f"inlet_vane_{i:02}", blade.intersect(guide), "Angled inlet louvre"


def redesign(a):
    _risers(a)
    _booster_pair(a)
    for stem, part, role in _cartridge():
        solids = part.solids()
        if len(solids) != 1 or not solids[0].is_valid:
            raise ValueError(f"Invalid cartridge part {stem}")
        right = solids[0].rotate(bd.Axis.Z, -20).translate((310, 208, 1889))
        for side, shape in (("R", right), ("L", right.mirror(bd.Plane.YZ))):
            name = f"torso_{stem}_{side}"
            if stem.startswith("inlet_vane"):
                a.add(name, shape, "graphic_dark_graphite", "torso", "torso_cooling", role)
            else:
                replace(a, name, shape, role=role)


def _inlet_frame(shape):
    return shape.rotate(bd.Axis.Z, -20).translate((310, 208, 1889))


def _transition():
    # Rectangular bonding land at the rear of the cartridge. The pentagonal
    # cut goes through the entire land, exactly matching the core perimeter.
    plate = bd.Solid.make_box(118, 4, 190, bd.Plane(origin=(-54, -76, -95)))
    mouth = bd.Solid.extrude(bd.Face(_profile()), (0, 6, 0)).translate((0, -77, 0))
    return _inlet_frame(plate.cut(mouth))


# y, inboard and outboard X, bottom and top Z, section inset. The larger
# insets along the two ramps compensate for their obliquity.
_STATIONS = [
    (90, 216, 311, 1831, 2022, 9),
    (54, 194, 290, 1927, 2058, 9),
    (12, 141, 252, 1994, 2108, 7),
    (-38, 113, 222, 2052, 2146, 5),
    (-96, 113, 222, 2092, 2160, 4),
    (-132, 113, 222, 2100, 2160, 3.1),
    (-140, 113, 222, 2100, 2160, 3),
    (-240, 113, 222, 2100, 2160, 3),
]


def _passage(inner=False):
    def section(y, x0, x1, z0, z1, t):
        k = t if inner else 0
        return bd.Wire.make_polygon([
            (x0+k, y, z0+k), (x1-k, y, z0+k),
            (x1-k, y, z1-k), (x0+k, y, z1-k),
        ])

    start = _inlet_frame(section(-76, -54, 64, -95, 95, 5))
    return bd.Solid.make_loft([start, *(section(*r) for r in _STATIONS)], ruled=True)


def _turning_vane():
    # A two-millimetre horizontal splitter follows the rising centre streamline.
    # It terminates before the constant-section outlet.
    wires = []
    for y, x0, x1, z0, z1, t in _STATIONS[:-3]:
        mid = (z0 + z1) * 0.5
        wires.append(bd.Wire.make_polygon([
            (x0+t, y, mid-1), (x1-t, y, mid-1),
            (x1-t, y, mid+1), (x0+t, y, mid+1),
        ]))
    return bd.Solid.make_loft(wires, ruled=True)


def _risers(a):
    outer = _passage()
    right = outer.cut(_passage(True))
    name = "torso_flank_bulkhead_frame"
    original = next(p.shape for p in a.parts if p.name == name)
    # Nominal bonded joint along the entire bulkhead penetration. Bore using
    # the complete swept envelope to remove material inside the airway too.
    # Bore through a reinforced sleeve so both original tributary webs
    # remain tied to the central arch on either side of the opening.
    def collar(y, x0, x1, z0, z1, _):
        return bd.Wire.make_polygon([
            (x0-3, y, z0-3), (x1+3, y, z0-3),
            (x1+3, y, z1+3), (x0-3, y, z1+3),
        ])

    band = bd.Solid.make_loft([collar(*s) for s in _STATIONS[:4]], ruled=True)
    reinforced = original.fuse(band, band.mirror(bd.Plane.YZ))
    relieved = reinforced.cut(outer, outer.mirror(bd.Plane.YZ))
    if len(relieved.solids()) != 1 or not relieved.is_valid:
        raise ValueError(f"Disconnected inlet mounting frame {[(p.volume, p.bounding_box()) for p in relieved.solids()]}")
    replace(a, name, relieved.solids()[0], role="Continuous side frame with bonded riser seats")
    for stem, solid, role in (
        ("inlet_land", _transition(), "Cartridge perimeter to rectangular riser bonding land"),
        ("inlet_riser", right, "Closed-wall return air riser bonded into bulkhead seat"),
        ("inlet_splitter", _turning_vane(), "Turning vane across rising diffuser"),
    ):
        if len(solid.solids()) != 1 or not solid.is_valid:
            raise ValueError(f"Invalid {stem}")
        part = solid.solids()[0]
        for tag, shape in (("R", part), ("L", part.mirror(bd.Plane.YZ))):
            a.add(f"torso_{stem}_{tag}", shape, "graphic_obsidian", "torso", "torso_cooling", role)


def _booster_pair(a):
    """Two axial fan bays on each return. Impellers shown at zero phase."""
    def pair(stem, shape, role, material="graphic_obsidian"):
        if len(shape.solids()) != 1 or not shape.is_valid:
            raise ValueError(f"Bad fan component {stem}")
        right = shape.solids()[0]
        for tag, s in (("R", right), ("L", right.mirror(bd.Plane.YZ))):
            a.add(f"torso_booster_{stem}_{tag}", s, material, "torso", "torso_cooling", role)

    # Common seat for two nominal 50 mm bays. It seals against all four
    # interior walls of the straight 103 x 54 duct.
    seat = bd.Solid.make_box(103, 23, 54, bd.Plane(origin=(116, -209, 2103)))
    for index, x in enumerate((141.75, 193.25)):
        def disc(start, end, radius):
            plane = bd.Plane(origin=(x, start, 2130), z_dir=(0, -1, 0))
            return bd.Solid.make_cylinder(radius, start-end, plane)

        bore = disc(-185, -210, 24.2)
        seat = seat.cut(bore)
        bar = bd.Solid.make_box(50, 3, 2.4, bd.Plane(origin=(x-25, -191, 2128.8)))
        journal = disc(-187, -192, 6.8).fuse(disc(-191, -207, 2), disc(-205.5, -207, 3.4))
        support = journal.fuse(bar.intersect(bore).solids()[0])
        pair(f"stator_{index}", support, "Drive spindle, hub and transverse bridge", "titanium_satin")

        # Three radial blade sections; the twisted tips remain within a
        # 23.2 mm swept radius. The rotor has a running bore and axial play.
        axis = bd.Axis((x, -200, 2130), (0, -1, 0))
        blade = bd.Solid.make_loft([
            bd.Wire.make_polygon([(x+r, y, 2130+z) for y, z in yz])
            for r, yz in [
                (5, [(-194, -2), (-202, 2), (-202.6, 1), (-194.6, -3)]),
                (15, [(-194, -3), (-201, 5), (-202, 4), (-195, -4)]),
                (22.4, [(-196, -4.5), (-201, 5.5), (-202, 5), (-197, -5)]),
            ]
        ], ruled=True)
        hub = disc(-193, -205, 7).cut(disc(-192, -206, 2.1))
        rotor = hub.fuse(*[blade.rotate(axis, k * 360 / 7) for k in range(7)])
        pair(f"impeller_{index}", rotor, "Seven-blade booster rotor with running bore", "graphic_dark_graphite")
    pair("cassette", seat, "Twin axial booster cassette in the straight return")

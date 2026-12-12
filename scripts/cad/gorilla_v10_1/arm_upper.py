"""Frame 10.1 humerus. Shared guide concept expressed on the parent bearing centres.
This replaces the integral load-carrying casting, never a cover on top of it.
The two clevis lands and internal diagonal separator follow core_humerus.casting.
"""
import build123d as bd
from core_humerus import single, loft, box, port, tube, M, B, E
from integral_shoulder import patch
from core_radius import source

def skin():
    def section(z, medial, r, f, b, t, chine):
        # The principal line grows out of the outboard yaw landing. The two
        # broad planes meet in a controlled four-pole soft break, then sweep
        # out onto the truss returning to the elbow's lateral bearing.
        w=r-medial
        d=f-b
        return [
            (medial+9,b+10),(medial,b+18),
            (medial-3,b+.45*d),(medial+6,b+.75*d),
            (medial+.14*w,f-17),(medial+.25*w,f-9),
            (chine-31,f-8),(chine-6,f+4),(chine,f+8),
            (chine+5,f+8),(chine+15,f+2),(r-26,f-30),
            (r-11,f-44),(r-7,f-58),(r-4,b+.50*d),
            (r-6,b+25),(r-9,b+3),
        ]
    def profile(*row):
        z,medial,r,f,b,t,chine=row
        outside=section(*row)
        # Keep the new return width under control at the rear edge.
        inset=[(4,4),(t,4),(t,1),(t-1,-3),(.45*t,-.8*t),(.25*t,-.96*t),
               (0,-t),(0,-t),(0,-t),(0,-t),(-.25*t,-.97*t),(-.67*t,-.8*t),
               (-.92*t,-.5*t),(-t,-.36*t),(-t,0),(-t,5),(-t,4)]
        # Raise only the peripheral shoulder flange to follow the shoulder
        # underside; the bore, pilot and angular clearances stay independent.
        crown=[0,0,0,3,7,10,12,14,15,16,16,17,17,17,17,16,14]
        roll=.4 if z==1792 else 1. if z==1818 else 0.
        return [[(x,y,z+roll*u) for (x,y),u in zip(outside,crown)],
                [(x+dx,y+dy,z+roll*u) for (x,y),(dx,dy),u in zip(outside,inset,crown)]]
    rows=[
        (1551,582,791,-96,-236,11,694),
        (1589,555,794,-34,-236,10,684),
        (1634,494,795,6,-232,9.5,667),
        (1700,479,788,25,-228,9,636),
        (1752,477,779,39,-216,10,604),
        (1792,474,752,51,-205,11,580),
        (1818,472,721,53,-178,12,564),
    ]
    a,b=zip(*(profile(*row) for row in rows))
    faces=[patch(a),patch(b)]
    for i in [0,-1]:
        faces.append(patch([a[i],b[i]]))
        faces.append(patch([[p[i],q[i]]for p,q in zip(a,b)]))
    return single(bd.Solid(bd.Shell(faces)))

def build():
    bone=skin()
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
    # Front service access stops medial of the load spine. The motion
    # channel on the outer face now retains an unbroken leading cheek.
    front=port([(539,1797),(571,1794),(589,1778),(612,1730),
                (628,1670),(624,1631),(597,1664),(554,1750)],
                lambda x,z:(x,-99,z),(0,195,0),9)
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
    bone=single(bone.cut(front))
    for k in ('humerus_copper_conduit','humerus_inner_trabecular_web'):
        bone=single(bone.cut(source(k)))
    # Underside service datum for the two M3 auxiliary-drive mounting posts.
    for x in (529.,574.):
        pilot=bd.Solid.make_cylinder(1.5,10,bd.Plane(origin=(x,-176,1800)))
        v=bone.volume
        bone=single(bone.cut(pilot))
    return bone

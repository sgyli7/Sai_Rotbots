"""Rear-extracted four-station drive tray, right thigh mirrored left, mm.
Module capture datum uses the documented ODrive Pro PCB envelope. Locations of
plugs, components and harness paths are design reservations, not pinouts.
"""
from h1_cad import *
DRV='https://docs.odriverobotics.com/v/latest/hardware/pro-datasheet.html'
FAN='https://www.noctua.at/en/products/nf-a6x25-pwm/specifications'
CENTER=(390,1063)
BOLTS=[(x,z)for x in (338,442)for z in (929,1136)]
CARDS=[(x,z) for z in (983,1080) for x in (358,422)]

def elbow(x,z0,z1,r):
    # Both cable ends leave towards the rear, with two quarter-circle bends.
    sign=1 if z1>z0 else -1
    a,b=12.,15.
    back=-6.
    R=12.
    def p(y,z):return (x,y,z)
    q=R/math.sqrt(2)
    A=p(a,z0);B=p(back+R,z0);C=p(back,z0+sign*R)
    D=p(back,z1-sign*R);E=p(back+R,z1);F=p(b,z1)
    route=bd.Wire([bd.Edge.make_line(A,B),
       bd.Edge.make_three_point_arc(B,p(back+R-q,z0+sign*(R-q)),C),
       bd.Edge.make_line(C,D),bd.Edge.make_three_point_arc(D,p(back+R-q,z1-sign*(R-q)),E),
       bd.Edge.make_line(E,F)])
    section=bd.Face(bd.Wire.make_circle(r,bd.Plane(origin=A,z_dir=(0,-1,0))))
    return one(bd.Solid.sweep(section,route,is_frenet=False))

def fan_rotor():
    # Nominal rotor representation only, no claim of matching blade aerodynamics.
    x,z=CENTER
    hub=cy(91,111,x,z,12);parts=[]
    for i in range(7):
        a=prism([(399,1059),(413,1053),(417,1058),(416,1063),(401,1068)],95,99,1.3)
        a=bd.Pos(x,100,z)*bd.Rot(23,0,0)*bd.Pos(-x,-100,-z)*a
        parts.append(a.rotate(bd.Axis((x,0,z),(0,1,0)),360*i/7))
    return one(hub.fuse(*parts).cut(cy(90,112,x,z,2.4)))

def build():
    k=Kit('legbus')
    fork=bd.import_brep(BASE/'native/thigh_femoral_fork_R.brep')
    # Grow four rear-facing mounting lands inward, strictly inside the old silhouette.
    # Projection depth chosen for the narrow aperture behind the hip.
    for x,z in BOLTS:
        left=x<390;hi=z>1000
        a,b=((254 if hi else 289),347)if left else (433,(512 if hi else 509))
        foot=box(a,b,72,97,z-8,z+8,3,0)
        boss=box(x-8,x+8,55,80,z-8,z+8,3,1)
        fork=one(fork.fuse(one(foot.fuse(boss))).cut(cy(54,69,x,z,2)))
    k.leg('thigh_femoral_fork',fork,'graphic_chalk_white','chalk','Original outside contour retained. Four mounting lands grown inward from both cortical walls.')
    plate=box(330,450,48,55,917,1148,9,1)
    for x,z in BOLTS:plate=one(plate.cut(cy(47,56,x,z,2.25)))
    for i,(x,z)in enumerate(BOLTS):
        k.leg(f'legbus_screw_{i}',screw_y(x,z,48,4,18),'steel','silver','M4x18 nominal screw, rear tool axis, 11 mm nominal engagement')
    # Lateral channels behind the eight inlet slots.
    for z in np.arange(944,1123,11):
        fin=box(334,446,54,83,float(z),float(z)+2.2,1.8,2)
        plate=one(plate.fuse(fin))
    x0,z0=CENTER
    fan=one(box(x0-30,x0+30,88,113,z0-30,z0+30,4,1).cut(cy(87,114,x0,z0,28)))
    shafts=cy(89.8,90.8,x0,z0,5)
    for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
        lo,hi=sorted([x0,x0+dx*29]);a,b=sorted([z0,z0+dz*29])
        shafts=one(shafts.fuse(box(lo-1,hi+1,89.8,90.8,a-1,b+1)))
    fan=one(fan.fuse(shafts).fuse(cy(90,111,x0,z0,2.3)))
    for i,(x,z)in enumerate(( (x0-25,z0-25),(x0+25,z0-25),(x0-25,z0+25),(x0+25,z0+25) )):
        plate=one(plate.fuse(cy(54.5,88,x,z,4.7)).cut(cy(77,89,x,z,1.5)))
        fan=one(fan.cut(cy(87,114,x,z,1.8)))
        k.leg(f'legbus_blower_screw_{i}',screw_y(x,z,113,3,34,-1),'steel','basalt','M3 nominal front-entry screw on integrated heat spreader pillar')
    k.leg('legbus_fan_frame',fan,'60 mm fan','flint','NF-A6x25 PWM size study. 60 x 60 x 25 mm, 50 mm square pattern. Split mass with simplified impeller.',kg=.032,basis='size_proxy',ref=FAN)
    k.leg('legbus_impeller',fan_rotor(),'60 mm fan','ink','Approximate blades for impeller space. Internal degrees of freedom locked.',kg=.018,basis='size_proxy',ref=FAN)
    # Metal bridge face is the heat sink for the four board envelopes.
    for i,(x,z) in enumerate(CARDS):
        card=box(x-25.5,x+25.5,30.5,48,z-32,z+32,2,1)
        # Recess around the board corners. Keep the 51 x 64 x 17.5 mm envelope.
        for j,(u,v)in enumerate([(-21,-22.5),(21,-22.5),(21,22.5),(-21,22.5)]):
            a,b=x+u,z+v
            plate=one(plate.cut(cy(47,53.8,a,b,1.5)))
            card=one(card.cut(cy(29,49,a,b,1.72),cy(29,44,a,b,3.55)))
            k.leg(f'legbus_card_{i}_stud_{j}',screw_y(a,b,44,3,9),'steel','nickel','Recessed M3 retention envelope, 42 x 45 pattern. Standoff stack pending STEP verification.')
        k.leg(f'legbus_card_{i}',card,'controller assembly','basalt' if i in (0,1)else 'iron',
              ('Knee medial','Knee lateral','Hip pitch','Ankle pitch')[i]+' PCB and component clearance. Housing is a simplified envelope.',
              kg=.032,basis='size_proxy',ref=DRV,comment='Vendor bare-board mass, connector axis/datum and thermal interface require verification')
        for side in (-1,1):
            a=x+side*8
            f='p'if side<0 else 's'
            tag=f'legbus_{i}_{f}_'
            k.leg(tag+'land',box(a-6.1,a+6.1,15,30.5,z-6.5,z+6.5,2,1),'nylon','cast','Reserved connector volume on service side of the drive card')
            b=1031.5+(6 if z>1030 else -6)
            k.leg(tag+'boot',cy(10,12,a,b,4.5,3.6),'elastomer','iron','Support sleeve on recessed harness manifold')
            k.leg(tag+'loom',elbow(a,b,z,3.25 if side<0 else 2.45),'loom','pad' if side<0 else 'cast','Controller-to-collector bundle volume with 12 mm bend radii, not live wiring',basis='route')
    cross=box(338,442,12,48,1020,1043,2,1)
    for i,x in enumerate((344,436)):
        cross=one(cross.cut(cy(11,49,x,1031.5,1.7)))
        plate=one(plate.cut(cy(47,53.8,x,1031.5,1.5)))
        k.leg(f'legbus_block_screw_{i}',screw_y(x,1031.5,12,3,41),'steel','nickel','M3 clamp-through length allowance')
    k.leg('legbus_collector',cross,'coupler','flint','Local connector manifold, upstream and external phase leads omitted',kg=.085,basis='budget')
    k.leg('legbus_interlock',box(378,402,7,12,1024,1039,2,1),'nylon','ochre','Secondary retention slider for service disconnect, unpowered')
    k.leg('legbus_sink',plate,'alu','silver','Integral finned carrier, lateral outlets, mounting bosses and parallel controller seats')
    k.details=dict(card_origins=CARDS,support_centers=BOLTS,spreader=[120,231,7],fan=FAN,board=DRV,
       fit_limit='Mechanical study only. No flight/thermal rating. No power or feedback circuits, phase wiring through movable axes unresolved.')
    k.done()
if __name__=='__main__':build()

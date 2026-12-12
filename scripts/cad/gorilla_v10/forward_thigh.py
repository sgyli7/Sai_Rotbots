"""Forward knee option. All sizes in mm. Neutral +Y forward, right half +X.

Twin actuator envelopes share a keyed, hollow through shaft. The stators
register on the fork counterbores. The ratings are design inputs only.
"""
import json
import math
from pathlib import Path

import build123d as bd
import trimesh
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from sai_agent.gorilla_v02_cad.leg_upper import _ccyl_x as tube

ROOT=Path(__file__).resolve().parents[3]
W=ROOT/'artifacts/gorilla_v0_2/v10'
OUT=W/'forward_dev/thigh'
K=(40,745)
H=(0,1295)
WHITE='graphic_chalk_white'
DARK='graphic_dark_graphite'
SATIN='titanium_satin'
BLACK='matte_black_drum'


def loft(sections):
    b=BRepOffsetAPI_ThruSections(True,False,1e-6)
    b.CheckCompatibility(False)
    b.SetMaxDegree(3)
    for points in sections:
        b.AddWire(bd.Wire.make_polygon(points).wrapped)
    b.Build()
    return bd.Solid(b.Shape())


def ring(profile):
    face=bd.Face(bd.Wire.make_polygon([(x,K[0]+r,K[1]) for x,r in profile]))
    return bd.Solid.revolve(face,360,bd.Axis((0,*K),(1,0,0)))


def vent(poly,y0,y1,radius):
    f=bd.Face(bd.Wire.make_polygon([(x,y0,z) for x,z in poly]))
    return bd.Solid.extrude(f.fillet_2d(radius,f.vertices()),(0,y1-y0,0))


def lateral(poly,x0,x1,radius):
    f=bd.Face(bd.Wire.make_polygon([(x0,y,z) for y,z in poly]))
    return bd.Solid.extrude(f.fillet_2d(radius,f.vertices()),(x1-x0,0,0))


def single(obj):
    s=obj.solids()
    if len(s)!=1 or not s[0].is_valid:
        raise ValueError([(v.volume,v.bounding_box(),v.is_valid) for v in s])
    return s[0]


def fork():
    # z, center, half width, anterior crown, tail, trailing half width,
    # crown center shift, return wall thickness
    sections=[]
    for z,x,w,front,tail,back,rake,t in [
        (738,400,123,128,-12,106,0,17),
        (812,400,121,177,-37,98,1,16),
        (915,398,117,185,-47,88,5,14),
        (1040,389,130,193,-71,91,13,14),
        (1160,378,141,174,-86,88,14,15),
        (1250,368,124,145,-70,77,8,15),
        (1320,364,91,111,-32,68,0,14),
    ]:
        def cheek(sign):
            depth=front-tail
            def point(u,y,offset=0):
                return x+sign*u+offset,y,z
            return [
                point(22,front-t-8,rake),
                point(.48*w,front-t-2,rake),
                point(.75*w,front-t-13,.7*rake),
                point(w-t-3,front-54,.25*rake),
                point(w-t,tail+.48*depth),
                point(back-t,tail+16),
                point(back-t+4,tail+3),
                point(back-4,tail),
                point(back+3,tail+10),
                point(w-4,tail+.39*depth),
                point(w+3,tail+.67*depth,.1*rake),
                point(w-4,front-41,.35*rake),
                point(.73*w,front-8,.7*rake),
                point(.53*w,front+4,rake),
                point(.41*w,front+3,rake),
                point(24,front-8,rake)
            ]
        sections.append(cheek(-1)+cheek(1)[::-1])
    spar=loft(sections)
    blank=single(spar.fuse(
        tube(411,448,*H,79,chamfer=2),
        tube(268,344,*K,95,chamfer=3),
        tube(456,532,*K,90,chamfer=3)))
    # Seat the pitch barrel on its full-diameter fin lands. Open the back
    # quadrant to clear the pitch yoke and pass the harness.
    cradle=tube(325,399,*H,100,bore_r=89)
    sector=bd.Solid.make_box(83,159,124,bd.Plane(origin=(321,-27,1182)))
    cradle=single(cradle.intersect(sector))
    # A swept web ties the outer intake wall to the working hip diameter.
    web=loft([
        [(331,76,1210),(395,76,1210),(401,139,1210),(331,139,1210)],
        [(329,70,1268),(398,70,1268),(400,120,1268),(327,120,1268)],
        [(328,78,1305),(397,78,1305),(396,99,1305),(332,99,1305)]
    ]).cut(tube(316,406,*H,89))
    cuts=[
        tube(115,313,*H,124),
        tube(312,411,*H,92),
        tube(295,460,*H,34),
        tube(448,548,*H,83),
        tube(344,456,*K,140),
        tube(324,476,*K,38),
        tube(210,331,*K,77),
        tube(469,575,*K,70),
        tube(200,268,*K,98),
        tube(532,580,*K,98),
        # Narrow leading intake tapers to a point below the fan shoulder.
        vent([(355,1189),(409,1198),(434,1178),(445,1101),
              (425,975),(399,924),(377,980),(347,1124)],106,240,12),
        lateral([(-45,1129),(-6,1162),(44,1141),(69,1109),
                 (57,1069),(7,992),(-8,986),(-17,1022)],205,574,7)
    ]
    spar=single(blank.cut(*cuts))
    return single(spar.fuse(web,cradle))


def intake(spar):
    # The sloping edges meet the inside of the fork. The air slots incline
    # downwards to shadow the aperture when looking from above.
    plate=vent([(334,1218),(425,1218),(457,1156),(455,1065),
                (410,901),(381,925),(335,1078)],137,147,9)
    plate=plate.cut(spar)
    apertures=[]
    for z,left,right in [(989,390,409),(1016,383,416),(1043,376,422),
                         (1070,369,427),(1097,365,429),(1124,363,426),
                         (1151,362,423),(1174,363,416)]:
        slot=vent([(left,z-9),(right,z+2),(right-1,z+17),(left+1,z+6)],124,161,4)
        apertures.append(slot)
    return single(plate.cut(*apertures))


def spindle():
    axle=ring([(251,18),(251,22),(253,24),(309,24),(309,30),
               (491,30),(491,24),
               (547,24),(549,22),(549,18)])
    for a,b in [(251,305),(495,549)]:
        keys=[bd.Pos((a+b)/2,40,745+sign*24)*bd.Box(b-a+1,12,8) for sign in (-1,1)]
        axle=axle.cut(*keys)
    return single(axle)


def kneepack(medial):
    # Work locally at the inboard motor end; reflect the second drive
    # about the bearing span so the rotor indexing is identical.
    tag='medial' if medial else 'lateral'
    radius=77 if medial else 70
    rating=490 if medial else 350
    def emit(feature,part,material,role,moves=False):
        if not medial:
            part=part.mirror(bd.Plane(origin=(400,0,0),z_dir=(1,0,0)))
        return 'thigh_knee_'+tag+'_'+feature,single(part),material,'shin' if moves else 'thigh',role
    R=radius
    path=[(244,38),(244,R-4),(248,R)]
    for x in (251,256,261):
        path.extend([(x,R),(x,R-4),(x+2.5,R-4),(x+2.5,R)])
    path.extend([(330,R),(331,R-1),(331,38)])
    yield emit('stator',ring(path),'actuator_core',
               f'Coaxial {tag} OD{2*R} drive envelope, nominal {rating} Nm allocation')
    rotor=tube(252,304,*K,37.7)
    key_slots=[bd.Pos(278,40,745+i*24)*bd.Box(58,12,8) for i in (-1,1)]
    bore=tube(250,306,*K,24).cut(*key_slots)
    yield emit('rotor',rotor.cut(bore),'gunmetal_al_li',
               'Twin keyed output land on common spindle',True)
    yield emit('bearing',tube(309,344,*K,38,bore_r=30.08,chamfer=.6),
               'bronze_bushing','Split-load journal on fork and drive shoulder, radial clearance 0.08 mm')
    lid=ring([(244,0),(244,R-6),(240,R-6),(236,R-10),(236,R-15),
              (239,R-18),(239,R-21),(234,31),(234,26),(238,26),(238,0)])
    cutters=[]
    for i in range(8):
        a=(i+.5)*math.pi/4
        cutters.append(tube(233,240.8,40+(R-12)*math.cos(a),745+(R-12)*math.sin(a),2.7))
    yield emit('endbell',lid.cut(*cutters),DARK,'Stepped outboard seal carrier and service access')
    cap=tube(231,238,*K,26,chamfer=1)
    key=bd.Face(bd.Wire.make_polygon([(229,40+9*math.cos(i*math.pi/3),745+9*math.sin(i*math.pi/3)) for i in range(6)]))
    yield emit('plug',cap.cut(bd.Solid.extrude(key,(6,0,0))),SATIN,'Recessed hex inspection plug')


def components():
    frame=fork()
    yield 'thigh_femoral_fork',frame,WHITE,'thigh','Open-back swept fork from hip register to opposed knee stator shoulders'
    yield 'thigh_cooling_inlet',intake(frame),DARK,'thigh','Recessed tapered grille across front intake to hip barrel and knee channels'
    yield 'knee_pitch_axle',spindle(),'chrome_shaft','shin','Hollow through-spindle with dual drive keys'
    for end, x in [('medial',345),('lateral',454)]:
        yield 'knee_thrust_washer_'+end,tube(x,x+1,*K,42,bore_r=30),SATIN,'shin','Thrust washer on 60 mm shaft against tibial shoulder'
    yield from kneepack(True)
    yield from kneepack(False)


def export():
    OUT.mkdir(exist_ok=True,parents=True)
    data=json.loads((W/'flush_neutral/manifest.json').read_text())
    rows={}
    for stem,right,material,link,role in components():
        for side in ('R','L'):
            part=right if side=='R' else right.mirror(bd.Plane.YZ)
            name=stem+'_'+side
            bb=part.bounding_box()
            props=GProp_GProps()
            BRepGProp.VolumeProperties_s(part.wrapped,props,1e-8)
            m=data['materials'][material]
            bd.export_brep(part,OUT/(name+'.brep'))
            bd.export_stl(part,OUT/(name+'.stl'),tolerance=.1,angular_tolerance=.14)
            t=trimesh.load(OUT/(name+'.stl'))
            rows[name]=dict(name=name,material=material,link=link+'_'+side,
                subassembly='leg_upper_'+side,role=role,mesh_stl='meshes/'+name+'.stl',
                volume_mm3=props.Mass(),mass_kg=props.Mass()*m['density_kg_m3']*1e-9,
                com_mm=list(props.CentreOfMass().Coord()),bbox_mm=[list(bb.min),list(bb.max)],
                rgba=m['rgba'],valid_brep=part.is_valid)
            if side=='R':print(name,round(rows[name]['mass_kg'],3),t.is_volume,rows[name]['bbox_mm'],flush=True)
            assert t.is_volume and part.is_valid
    (OUT/'additions.json').write_text(json.dumps(rows,indent=2))


if __name__=='__main__':
    export()

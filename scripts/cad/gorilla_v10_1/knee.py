"""V10.1 dual kneepacks. Custom 32:1 opposed cycloidal stages inside original shells.
The parent envelope is unchanged. See knee_work for design-level hardware limitations.
Run with .venv/bin/python scripts/cad/gorilla_v10_1/knee.py.
"""
from v101_kit import *
from knee_design import *
import argparse
import time

# The R medial cartridge frames the other three by rigid rotation, preserving
# tooth phase and the handedness of the vendor rotor and winding assembly.
def mount(s, outer, left):
    if outer:s=bd.Pos(400,40,745)*bd.Rot(0,180,0)*bd.Pos(-400,-40,-745)*s
    if left:s=bd.Pos(0,40,745)*bd.Rot(0,180,0)*bd.Pos(0,-40,-745)*s
    return s

def hub(a,b,r,ri=0):
    return cx(a,b,40,745,r,ri)
def src(name):
    return bd.import_brep(BASE/'native'/(name+'.brep'))
def rotate(s,deg):
    return s.rotate(bd.Axis((0,40,745),(1,0,0)),deg)
def ring(a,b,pitch,r,n,off=0):
    return [cx(a,b,40+pitch*math.cos(alpha),745+pitch*math.sin(alpha),r)for alpha in off+np.arange(n)*math.tau/n]
def frustum(points):
    face=bd.Face(bd.Wire.make_polygon([(x,40+r,745)for x,r in points]))
    return one(bd.Solid.revolve(face,360,bd.Axis((0,40,745),(1,0,0))))

def disk(x,phase):
    # Three-point circular interpolation. The original periodic spline
    # showed divergent OCCT volume integration compared to analytic area.
    # We verify the jaw clearance and material volume independently.
    n=RATIO
    ph=math.pi/n if phase<0 else 0
    q=disc_points(np.linspace(0,math.tau,n*20+1))*np.exp(1j*ph)+phase*E
    xyz=[(x,40+z.real,745+z.imag)for z in q]
    arcs=[bd.Edge.make_three_point_arc(*xyz[i:i+3])for i in range(0,n*20,2)]
    body=bd.Solid.extrude(bd.Face(bd.Wire(arcs)),(11,0,0))
    bore=cx(x-1,x+12,40+phase*E,745,40.525)
    slots=[h.translate((0,phase*E,0))for h in ring(x-1,x+12,SLOT,PEG+E+.07,NP)]
    return one(body.cut(bore,*slots))

def stator_cage(R):
    # Integral race proxy with full pin lengths and two supporting lands.
    # A separate retainer closes the opposite face once discs have entered.
    shell=frustum([(288,40.5),(288,R),(316.8,R),(316.8,64.1),
                  (293,64.1),(293,40.5)])
    studs=ring(292.9,316.8,PC,PIN,RATIO+1)
    return one(shell.fuse(*studs,*dog_slots(288,316.75,R+1.30,R-.12,5.,12,0)))

def output_cup():
    # Bridge the original keys onto a continuous low-speed steel hub.
    part=frustum([(252,24.01),(252,31.38),(306.5,31.38),
        (306.5,32.85),(316.8,32.85),(316.8,54.6),(323.8,54.6),
        (323.8,30.05),(308.9,30.05),(308.9,24.01)])
    keys=[bd.Pos(279,40,745+sign*24)*bd.Box(51,11.98,7.98)for sign in(-1,1)]
    # The physical cup is one part. Split the exact axisymmetric neck only to
    # keep the two orbital disks and output pins in inspection phase within
    # a training proxy. No manufacturing seam, no duplicate mass.
    cup=one(part.fuse(*keys,*ring(293.2,316.9,SLOT,PEG,NP)))
    return one(cup.cut(hub(316.65,325,57),hub(293.1,316.7,57,38))),one(cup.cut(hub(250,316.65,38)))

def ecc_sleeve():
    # Machined lightweight carrier. Matched thin steel race bands cover the cams.
    # This and the output cup turn independently on the two caged needle sets.
    base=hub(250,293.15,37.,34.4)
    journals=[cx(293,304.8,40+E,745,36.4),cx(304.8,316.48,40-E,745,36.4)]
    sh=one(base.fuse(*journals))
    return one(sh.cut(hub(292.99,317,34.4)))

def dog_slots(x0,x1,rr_outer,rr_inner,width,n,angle=0):
    v=box(x0,x1,40+rr_inner,40+rr_outer,745-width/2,745+width/2)
    return [rotate(v,angle+j*360./n) for j in range(n)]

def axle_and_anchor():
    # Shallow straight splines on the common spindle for the spring reaction.
    # Material on the existing external double key at ±Z is kept intact.
    axle=one(src('knee_pitch_axle_R').cut(*dog_slots(250.7,262.2,19.4,17.4,2.50,16,11.25)))
    rows=tube_plan()
    end=one(hub(252,262,17.96,rows[-1][0]).fuse(*dog_slots(253,261.95,19.36,17.75,2.44,16,11.25)))
    fix=one(hub(239,249.85,14.4,4).fuse(*dog_slots(239.1,245,16.9,14.2,3.98,12,15),hub(249.8,262,rows[0][1],4)))
    return axle,end,fix

def input_brake():
    # An indexed parking lock only; a brake stop or emergency holding rating is
    # not inferred. The ring is shown disengaged. An independent mechanical
    # support remains mandatory while testing or servicing this candidate.
    disc=one(hub(248,250,37,28.5).cut(*ring(247,251,32.8,1.96,24)))
    catch=one(hub(243.5,247.0,37.8,28.5).fuse(*ring(246.9,247.7,32.8,1.91,6)))
    return disc,catch

def endbell(outer):
    key='thigh_knee_'+('lateral'if outer else'medial')+'_endbell_R'
    lid=src(key)
    if outer:lid=mount(lid,True,False)
    lid=one(lid.cut(hub(240,245,38.2,28.1)))
    if outer:
        lid=one(lid.cut(hub(242.1,245,27.35)))
    else:
        lid=one(lid.cut(hub(238.97,245,14.43),*dog_slots(238.96,245,17.0,14.2,4.04,12,15)))
    # A twelve-tooth positive seat closes the cap reaction into the shell
    # without changing the outside plating or motor/pin geometry.
    R=70 if outer else 77
    return one(lid.fuse(*dog_slots(243.6,249.8,R-7.7,R-11.,6.0,12,0)))

def jacket(outer):
    R=70 if outer else 77
    n='thigh_knee_'+('lateral'if outer else 'medial')+'_stator_R'
    sh=src(n)
    if outer:sh=mount(sh,True,False)
    sh=one(sh.cut(*dog_slots(243.5,249.9,R-7.62,R-11.08,6.08,12,0)))
    return one(sh.cut(*dog_slots(287.92,317.25,R-3.63,R-5.2,5.08,12,0)))

def emit(publish=False):
    k=Kit('knee')
    part_info={}
    moments={}
    def write(n,sh,link,mat,finish,description,kg=None,kind='CAD',ref='',comment='',frac=.04,rotates=False,sku='',tol=.05,density=None):
        if density is not None:
            kg=props(sh)[0]*density*1e-9
        k.add(n,sh,'leg_upper_'+n[-1],link+'_'+n[-1],mat,finish,description,kg=kg,basis=kind,ref=ref,comment=comment,tol=tol)
        part_info[n]=dict(sku=sku or n.rsplit('_',1)[0],uncertainty=frac,source=ref,grade=kind)
        if rotates:
            q=GProp_GProps()
            BRepGProp.VolumeProperties_s(sh.wrapped,q,1.e-8)
            I=q.MatrixOfInertia().Value(1,1)/q.Mass()
            y,z=q.CentreOfMass().Coord()[1:]
            moments[n]=(I+(y-40.)**2+(z-745.)**2)*1e-6*k.rows[n]['mass_kg']
    def each(stem,obj,*args,**kwargs):
        for s in ('R','L'):write(stem+'_'+s,mount(obj,False,s=='L'),*args,**kwargs)
    axle,end,fix=axle_and_anchor()
    each('knee_pitch_axle',axle,'shin','chrome_shaft','nickel','Recessed splined output reaction for six-pass coaxial torsion cartridge')
    def springpart(stem,obj,mob=False):
        each('thigh_knee_spring_'+stem,obj,'shin'if mob else'thigh','Beta C candidate','ash',
          'Series coaxial return spring. Aged beta titanium, assumed end joins and torsion. No yield or buckling release.',
          density=4820,kind='material_geometry',ref=TITANIUM,frac=.08,sku='S6-310 '+stem)
    springpart('socket',fix)
    springpart('spline',end,True)
    rows=tube_plan()
    for i,(a,b) in enumerate(rows):
        springpart('tube_'+str(i+1),hub(262,537,b,a),i>=3)
        if i!=TC-1:
            xa,xb=(537.,546.)if i%2==0 else(253.,262.)
            springpart('return_'+str(i+1),hub(xa,xb,rows[i+1][1],a),i>=2)
    print('Spring and shaft ready',time.monotonic(),flush=True)
    wheels=[disk(293.35,1),disk(305.25,-1)]
    cup,front=output_cup()
    sleeve=ecc_sleeve()
    index,lock=input_brake()
    print('Disks ready',time.monotonic(),flush=True)
    for outer,R in [(False,72.),(True,65.)]:
        mode='lateral'if outer else'medial'
        key='thigh_knee_'+mode+'_'
        def component(stem,obj,*args,**kwargs):
            for side in ['R','L']:
                write(key+stem+'_'+side,mount(obj,outer,side=='L'),*args,**kwargs)
        component('stator',jacket(outer),'thigh','alu','iron','Machined stator carrier with race and endbell torque seats')
        component('endbell',endbell(outer),'thigh','graphic_dark_graphite','flint','Internally recessed endbell retaining the original exterior')
        component('input_sleeve',sleeve,'thigh','alu','ash','Opposed eccentric rotor carrier in 7075 class alloy, press-fit interface qualification pending',rotates=True)
        component('rotor',cup,'shin','steel','iron','Low speed common-shaft cup, two driven keys and ten integral output pins',sku='CX32-122 output')
        component('cup_face',front,'thigh','steel','iron','Physical output cup face and ten pins, shown at fixed inspection phase. Low-speed reflected rotation accounted separately.',sku='CX32-122 output')
        component('fixed_pins',stator_cage(R),'thigh','steel','iron','Fixed 33-pin internal gear and integral back race envelope',sku='CX32-122 fixed gear')
        component('front_gland',hub(316.8,320.8,R,56.9),'thigh','steel','nickel','Opposed pin support. Pin retention and seat tolerance need detail design')
        component('seal',hub(320.8,324.0,R,54.84),'thigh','elastomer','basalt','Dust seal clearance volume. No lip contact in CAD',kind='size_proxy',kg=.018,frac=.30)
        for i,(x,sgn)in enumerate([(293.35,1),(305.25,-1)]):
            stem='cam_'+str(i)
            component(stem+'_race',cx(x,x+11,40+sgn*E,745,37.50,36.4),'thigh','steel','nickel',
                      'Matched 1.10 mm hardened steel eccentric race',rotates=True)
            component(stem+'_needle',cx(x+.6,x+10.4,40+sgn*E,745,40.5,37.5),'thigh','roller set','iron',
                      '72 x RN 3 x 9.8 + 4 g cage estimate. Axisymmetric lump of rolling material.',
                      kg=72*math.pi*1.5**2*9.8*7850e-9+.004,kind='size_proxy',ref=ROLL,frac=.12,sku='RN-3x9.8 BF/G2 x 72')
            component(stem+'_cycloid',wheels[i],'thigh','steel','silver','32-lobe envelope, opposite input eccentrics and free output holes',
                      sku='CX32-122 output disk',tol=.025)
            xx=[256.0,294.5][i]
            component(stem+'_pilot',hub(xx,xx+9.8,34.4,31.4),'thigh','roller set','flint',
                      '60 x RN 3 x 9.8 + 4 g cage estimate. Direct race fit and support load unresolved.',
                      kg=60*math.pi*1.5**2*9.8*7850e-9+.004,kind='size_proxy',ref=ROLL,frac=.12,sku='RN-3x9.8 BF/G2 x 60')
        component('bearing',hub(331.5,343.5,34,30),'thigh','SKF HK 6012','silver','Drawn cup radial needle bearing envelope',
                  kg=.049,kind='size_proxy',ref=SKF,frac=.035,sku='SKF HK 6012')
        component('bearing_adaptor',hub(331,344,38,34),'thigh','steel','nickel','Machined drawn cup landing sleeve for existing fork')
        component('bearing_web',hub(324,331,R,30.12),'thigh','alu','ash','Rear cartridge closure supporting the radial bearing adaptor')
        component('park_rotor',index,'thigh','steel','bronze','Indexed holding face on motor input, stationary engagement only',rotates=True)
        component('park_dogs',lock,'thigh','steel','iron','Lock plate with 6 engagement dogs coupling to recessed endbell spring actuator, released pose')
        component('park_drive',hub(240,243.5,37.8,28.5),'thigh','spring stack','flint',
                  'Parking actuator allocation only, spring positions, release force and positive stop test open',kg=.045,kind='budget',frac=.35,sku='Park-24 pin follower actuator reserve')
        if outer:
            component('encoder_hub',frustum([(248,4),(248,10),(250,10),(250,22),(251,22),(251,18),(253,18),(253,4)]),
                      'shin','alu','silver','Output encoder land fitted to through-axle bore')
            component('encoder_magnet',hub(248,250,19.5,10),'shin','MRA039','iron','AksIM-2 magnetic scale on low-speed axle',
                      kg=.0092,kind='size_proxy',ref=RLS,frac=.05,sku='RLS MRA039BC020DSE00')
            component('encoder_head',hub(242.2,247.8,27,11.5),'thigh','MB039-E','pcb','Full annulus conservatively encloses the 196 degree readhead, including assembly height allowance. Connector path open.',
                      kg=.0048,kind='size_proxy',ref=RLS,frac=.12,sku='RLS MB039-E')
        print('Cartridge',mode,len(k.rows),flush=True)
    k.details=dict(spring=spring(),reducer='CX32-122 engineering concept only',ratio=RATIO,
        motor=MOTOR,efficiency_assumption=.8,roller_pins=RATIO+1,output_holes=NP,roller_radius_mm=PIN,
        pitch_radius_mm=PC,eccentric_mm=E,profile_offset_mm=DISK_GAP,rotating_moments_kg_m2=moments,
        assignment='Mass rows rigidly co-move with proximal/distal links for low-speed dynamics. Gear motions and spring twist not in posed geometry. Additional rotor inertia and spring terms in simulation.',
        held_open='Friction, heat, loaded backlash, cyclic life, shaft treatment, retention, race grinding, bearing endurance, return joints, parking release actuator, routes, fail states, lubrication, sealing and assembly tools need hardware verification.')
    P.mkdir(exist_ok=True,parents=True)
    dump(P/'cad_parameters.json',k.details)
    dump(P/'part_info.json',part_info)
    dump(P/'draft_index.json',dict(key='knee',source=hashfile(BASE/'manifest.json'),modules=k.rows,materials=k.materials,removed=[],extra=k.details))
    if publish:k.done()
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish',action='store_true')
    args=parser.parse_args()
    emit(args.publish)

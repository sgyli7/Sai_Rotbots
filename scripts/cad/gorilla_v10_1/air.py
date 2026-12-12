"""Frame 10.1 air-side as-built dimensional study. No exterior trim changes.
The Delta parts are drawing-based fit envelopes with approximate internal
rotor, hub and stator split. Not supplier blade geometry or a powered test.
"""
from v101_kit import *
from math import sqrt,hypot
SRC=H/'revision_c/neutral'
OUT=H/'air_work'
OUT.mkdir(exist_ok=True,parents=True)
DIR=H/'parts/air'
REF='https://www.delta-fan.com/Download/Spec/'
C={p['name']:p for p in json.loads((SRC/'manifest.json').read_text())['parts']}
LOWER=bd.Axis((0,-310,1887),(1,0,0))
FANS={
 'upper':dict(sku='AUB0512HHB-F00',side_mm=50.,bore=23.55,motor_r=11.4,
   drilling=40.,drill_d=4.3,mass_kg=.032,rpm=6400,rated_w=1.56,max_w=2.40,
   q_min_m3_min=.410,p_min_mmh2o=6.44,
   points=[[0,8.0],[.05,6.85],[.10,5.80],[.15,4.35],[.20,2.77],[.23,2.28],[.30,2.05],
           [.35,1.81],[.40,1.22],[.46,0]],pages=[2,4,6,7]),
 'rear':dict(sku='AFB0912HHB-F00',side_mm=92.,bore=44.6,motor_r=17.7,
   drilling=82.5,drill_d=4.5,mass_kg=.068,rpm=3300,rated_w=3.72,max_w=5.40,
   q_min_m3_min=1.307,p_min_mmh2o=3.21,
   points=[[0,3.96],[.2,3.51],[.4,3.16],[.60,2.89],[.8,2.61],[1.,2.23],[1.2,1.58],[1.35,.76],[1.453,0]],pages=[1,3,5,6])}
for d in FANS.values():d.update(source=REF+d['sku']+'.pdf',rated_vdc=12,depth_mm=15.)
SITES=[('upper','torso_booster_stator_0','torso_booster_impeller_0',141.75,-208.,2130.),
       ('upper','torso_booster_stator_1','torso_booster_impeller_1',193.25,-208.,2130.),
       ('rear','torso_dorsal_fan_stator','torso_dorsal_exhaust_impeller',286.,-345.,1889.)]

def unit(size):
    f=FANS[size]
    h=f['side_mm']/2; b=f['bore'];r=f['motor_r']
    # Coordinates are +Y upstream. Frame closes at Y=15. Hub and bridge
    # occupy the outlet side with an independent rotating cup and blades.
    bearing=2. if size=='upper'else 3.
    d=f['drilling']/2
    frame=one(box(-h,h,0,15,-h,h,1.5,1).cut(cy(-1,16,0,0,b),
          *(cy(-1,16,x,z,f['drill_d']/2)for x in (-d,d)for z in (-d,d))))
    axis=bd.Axis((0,0,0),(0,1,0))
    web=box(0,b+.65,.2,2.45,-1.23,1.23)
    motor=cy(.05,4.7,0,0,r-.45)
    frame=one(frame.fuse(motor,cy(4,14.4,0,0,bearing),*[web.rotate(axis,a)for a in [45,135,225,315]]))
    hub=cy(5.95,14.7,0,0,r,bearing+.18)
    # Approximate swept rotor for clearance. Tip envelope is validated over
    # a full revolution via the coaxial bore and constant upstream pitch.
    yz=[(5.1,-3.3),(11.7,2.1),(12.65,1.25),(6.05,-4.15)]
    yt=[(radius,[(y,z+dz) for y,z in yz])for radius,dz in ((r-1.6,0),((b+r)/2,2.8),(b-1.35,-1.))]
    section=[bd.Wire.make_polygon([(x,y,z)for y,z in yz])for x,yz in yt]
    blade=bd.Solid.make_loft(section,ruled=True)
    rotor=one(hub.fuse(*[blade.rotate(axis,k*360/7)for k in range(7)]))
    return frame,rotor

def build():
    k=Kit('air')
    def put(n,sh,kg=None,model=None,notes=''):
        for side in ['R','L']:
            key=n+'_'+side
            data=C[key]
            if model:
                f=FANS[model]
                kw=dict(kg=kg,basis='size_proxy',ref=f['source'],
                        comment='Motor/frame and rotor pair sum to supplier fan mass. Rotor split by nominal plastic volume. No double-count of leads. Support and blade detail provisional.')
                mat=f['sku']
            else:kw={};mat=data['material']
            k.add(key,sh if side=='R'else mirror_x(sh),data['subassembly'],data['link'],mat,data['finish'],notes,tol=.03,**kw)
    seat=one(bd.import_brep(SRC/'native/torso_booster_cassette_R.brep'))
    for x in (141.75,193.25):
        seat=one(seat.cut(box(x-25.4,x+25.4,-210,-193,2104.6,2155.4)))
    put('torso_booster_cassette',seat,notes='Paired 50 mm front-core return fan seats inside the existing duct')
    masses={};cache={}
    for family,stator,impeller,x,y,z in SITES:
        if family not in cache:cache[family]=unit(family)
        frame,rotor=cache[family]
        kg_rot=rotor.volume*1.25e-6
        kg_fixed=FANS[family]['mass_kg']-kg_rot
        assert kg_fixed>0
        for n,sh,kg,role in [(stator,frame,kg_fixed,'Motor housing, frame and spindle support'),(impeller,rotor,kg_rot,'Rotating hub and seven-blade swept clearance model')]:
            obj=sh.translate((x,y,z))
            if family=='rear':obj=obj.rotate(LOWER,17)
            put(n,obj,kg,family,role+' / '+FANS[family]['sku'])
            masses[n]=kg
    k.details=dict(source_c=hashfile(SRC/'manifest.json'),script=hashfile(Path(__file__)),fans=FANS,sites=SITES,kg_each=masses,
        assembly='Rear housing square pockets required in coolant kit. Original grilles and fairings retained. All mounts require tolerance, retention, sealing, harness and service qualification.')
    k.done()
    dump(OUT/'selection.json',k.details)
if __name__=='__main__':build()

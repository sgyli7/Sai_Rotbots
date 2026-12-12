"""Upper-arm service closure. One rear-drawn skin with four inner screw lands.
All models in neutral mm. All study outputs isolated from revision C.
"""
from pathlib import Path
import math,sys,json
import numpy as np
import trimesh
from v101_kit import Kit,H,one,mirror_x,hashfile,bd,props,BASE_MAT
from integral_shoulder import patch
from arm_rear_shadow import STUDY,C,UPPER

# Sampled at the rear returns of the neutral humeral casting.
# Height, left/right land X, return Y, central chine and back depth.
STATIONS=[
    (1594,545,781,-230,-237,617,-283),
    (1604,535,785,-232,-239,614,-289),
    (1623,516,786,-231,-238,610,-302),
    (1642,501,786,-230,-237,607,-309),
    (1664,490,784,-228,-235,603,-311),
    (1687,485,782,-226,-233,598,-307),
    (1710,482,779,-222,-230,592,-297),
    (1732,479,773,-218,-225,586,-289),
    (1752,478,767,-213,-221,581,-282),
    (1775,477,757,-207,-215,576,-273),
    (1795,476,744,-198,-208,572,-265),
    (1818,478,714,-188,-182,569,-258),
]
MOUNTS=[(532,1650,-161),(507,1744,-157),(724,1644,-202),(707,1732,-178)]
def cylinder(x,z,a,b,r):
    return bd.Solid.make_cylinder(r,b-a,bd.Plane(origin=(x,a,z),z_dir=(0,1,0)))

def skin():
    def section(z,l,r,left,right,c,back):
        # Wide uninterrupted bearing arch with a narrow ridge following the
        # two offset motor bodies. The shoulder end turns toward the flange.
        width=r-l
        scale=1 if z==1594 else .43 if z==1604 else .14 if z==1623 else 0
        top=1 if z==1818 else .38 if z==1795 else 0
        outer=[(l,left),(l+6,left-16),(l+17,left-32),
               (l+31,back+12),(c-26,back+4),(c-9,back+1),
               (c,back-5),(c+10,back-2),(c+42,back+4),
               (r-67,right+.73*(back-right)),(r-28,right+.50*(back-right)),
               (r-9,right-18),(r,right)]
        inward=[(4,1.1),(3.8,1.8),(3.2,3.2),(1.6,4.2),(1,4.3),(0,4.4),
                (0,4.5),(0,4.4),(-.6,4.3),(-1,4.2),(-2.2,3.7),(-3.2,2.7),(-4.,1.4)]
        low=[7,5,3,-4,-15,-24,-26,-25,-22,-21,-21,-23,-17]
        high=[-1,0,0,1,1,1,1,1,3,6,9,12,13]
        dz=[scale*u+top*v for u,v in zip(low,high)]
        return [[(x,y,z+d)for (x,y),d in zip(outer,dz)],
                [(x+t,y+s,z+d) for (x,y),(t,s),d in zip(outer,inward,dz)]]
    a,b=zip(*(section(*row) for row in STATIONS))
    faces=[patch(a),patch(b)]
    for i in [0,-1]:
        faces.append(patch([a[i],b[i]]))
        faces.append(patch([[p[i],q[i]]for p,q in zip(a,b)]))
    return one(bd.Solid(bd.Shell(faces))),bd.Solid.extrude(patch(a),(0,-160,0)).translate((0,1,0))

def screw(x,z,y):
    # Nominal seated M4 socket head, 12 mm from underside to end.
    b=one(cylinder(x,z,y-3.8,y,3.5).fuse(cylinder(x,z,y,y+12,2)))
    socket=bd.Wire.make_polygon([(x+math.sin(t)*1.74,y-4,z+math.cos(t)*1.74)for t in np.arange(6)*math.pi/3])
    return one(b.cut(bd.Solid.extrude(bd.Face(socket),(0,2.5,0))))

def fixture():
    body,trim=skin()
    print('skin',body.is_valid,props(body),flush=True)
    rib=bd.import_brep(C/'neutral/native'/(UPPER+'.brep'))
    added=[]
    for i,(x,z,limit) in enumerate(MOUNTS):
        y=min(p.Y for p in body.intersect(bd.Axis((x,-400,z),(0,1,0))).vertices())
        y=round(y,1)
        seat=y+13.5 if i<2 else y+10.0
        joint=seat+5
        print('mount',i,x,y,z,seat,joint,limit,flush=True)
        boss=one(cylinder(x,z,y-18,joint,7.5).cut(trim))
        body=one(body.fuse(boss))
        body=one(body.cut(cylinder(x,z,y-40,seat,4.2)))
        body=one(body.cut(cylinder(x,z,seat-1,joint+2,2.3)))
        stand=one(cylinder(x,z,joint,limit,6.6).fuse(cylinder(x,z,limit-20,limit,9)))
        stand=one(stand.cut(rib))
        stand=one(stand.cut(cylinder(x,z,joint-1,joint+10,2)))
        stand=one(stand.cut(cylinder(x,z,joint+13,limit-25,4)))
        print('seat',i,stand.is_valid,stand.distance(rib),flush=True)
        added.extend([(f'post_{i+1}',stand,'alu','iron','Contoured bonded M4 pedestal, thread envelope only.'),
                     (f'screw_{i+1}',screw(x,z,seat),'steel','basalt','M4x12 cap screw, 3 mm hex. Nominal thread envelope only.')])
    return [('closure',body,'gf','chalk','Removable load-bridge access panel. Rear draw; integrated screw lands.'),*added]

def build(tag):
    parts=fixture()
    k=Kit('hatch_upper')
    if tag!='publish':
        k.dir=STUDY/tag;k.dir.mkdir(parents=True,exist_ok=True)
    for name,p,mat,color,role in parts:
        for side in ['R','L']:
            n='humerus_rear_'+name+'_'+side
            k.add(n,p if side=='R'else mirror_x(p),'arm_'+side,'upper_arm_'+side,mat,color,role,tol=.018)
            print(n,k.rows[n]['mass_kg'],flush=True)
    k.details=dict(parent=hashfile(C/'neutral/manifest.json'),frame_tag='arm',units='mm',extract=[0,-1,0],
                   procedure='Withdraw four M4x12 fasteners rearward, then translate the one-piece closure straight aft. Pedestals stay on the main bone.',
                   mounts=MOUNTS,qualifier='Nominal conformal bond and thread envelopes. Adhesive thickness, strength, driver engagement, sealing and thermal validation outstanding.')
    k.done()

if __name__=='__main__':build(sys.argv[1])

"""Rear motor service aperture, neutral right + directly mirrored left.
All three conformal mounting shoes are fixed to existing ribs. The bridge
and its three cap screws withdraw along negative Y. No edits to Frame C.
"""
from v101_kit import *
from integral_shoulder import patch
from gorilla_v10_forward_pose import frame_tag

SRC=H/'revision_c/neutral'
OUT=H/'forearm_hatch_work'
BONE='forearm_outer_cortical_bone_R'
ROWS=[
 # z, left x, right x, left Y, crown Y, right Y, end corner retreat
 (1240,653,718,112,113,115,8),
 (1247,640,742,125,133,145,3),
 (1283,623,768,151,192,168,0),
 (1328,610,778,195,217,198,0),
 (1376,602,779,222,241,213,0),
 (1408,606,779,238,245,217,0),
 (1433,613,777,242,243,216,-4),
 (1454,635,764,249,241,219,-12),
 (1459,657,742,249,237,221,-10),
]

def casting():
    def skin(offset):
        strips=[]
        for z,lo,hi,a,b,c,d in ROWS:
            row=[]
            for t,y in ((0,a),(.035,a+3),(.22,.4*a+.6*b),(.45,b),
                        (.62,b-1),(.88,.52*b+.48*c),(.965,c+4),(1,c)):
                row.append((lo+t*(hi-lo),-y+offset,z+d*(2*t-1)**2+(14*t if z>=1433 else 0)))
            strips.append(row)
        return strips
    a,b=skin(0),skin(4.4)
    sides=[patch(a),patch(b)]
    for i in [0,-1]:
        sides.append(patch([a[i],b[i]]))
        sides.append(patch([[p[i],q[i]]for p,q in zip(a,b)]))
    raw=one(bd.Solid(bd.Shell(sides)))
    # Axially open cooling fin outlet, widening toward the knuckle.
    cut=prism([(667,1408),(707,1413),(714,1396),(708,1340),(697,1328),
               (681,1329),(674,1343),(665,1392)],-300,-150,6)
    return one(raw.cut(cut))

MOUNTS=[(635,1374,-192),(742,1394,-185),(727,1320,-165)]

def build():
    k=Kit('hatch_forearm')
    if __import__('os').getenv('FORE_TEST'):
        k.dir=OUT/'variant';k.dir.mkdir(exist_ok=True)
    native=one(bd.import_brep(SRC/'native'/(BONE+'.brep')))
    def add(key,shape,mat,tone,purpose):
        for side in ('R','L'):
            name='forearm_service_'+key+'_'+side
            ob=shape if side=='R'else mirror_x(shape)
            k.add(name,ob,'arm_'+side,'forearm_'+side,mat,tone,purpose,tol=.035)
            assert frame_tag(k.rows[name])=='arm'
    cover=casting()
    bd.export_stl(cover,OUT/'study.stl',tolerance=.045,angular_tolerance=.08)
    print('skin',cover.volume,flush=True)
    data=[]
    for i,(x,z,limit) in enumerate(MOUNTS):
        hit=one(cy(-290,-110,x,z,.15).intersect(cover)).bounding_box()
        face=round(hit.min.Y+2.,2)
        contact=face+10.0
        print('at',x,z,face,contact,flush=True)
        ring=cy(face+.65,contact,x,z,7.2)
        cover=one(cover.fuse(ring))
        cover=one(cover.cut(cy(-301,face,x,z,4.35),cy(face-1,contact+4,x,z,2.2)))
        body=cy(contact,limit,x,z,7.)
        if i==0:body=cy(contact,-195,x,z,7.)
        else:body=one(body.cut(native))
        seat=one(body.cut(cy(contact-1,contact+8.5,x,z,2)))
        screw=one(screw_y(x,z,face,4,16,sign=1))
        add(f'foot_{i}',seat,'alu','flint','Conformal bond shoe with blind M4 nominal seat on existing internal rib')
        add(f'cap_{i}',screw,'steel','graphite','M4x16 socket cap envelope, withdrawal along rear service direction')
        data.append(dict(xz=[x,z],face_y=face,thread_start_y=contact,blind_depth_mm=8.5))
    add('bridge',cover,'nylon','chalk','Removable wrist motor service bridge with integral cooler port')
    k.details=dict(source_c=hashfile(SRC/'manifest.json'),frame='arm',mounts_R=data,rear=[0,-1,0],
        scope='Three rib lands bonded to forearm. No bondline thickness, production thread, seal, structural impact, electrical or thermal qualification.')
    k.done()

if __name__=='__main__':build()

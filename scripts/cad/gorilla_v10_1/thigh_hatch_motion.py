"""Frame 10.1 thigh access plate clearance in the C joint coordinate system.

Use the nominal runtime contract sign convention, degrees. Hold other
links neutral in each comparison; upstream rigid transforms cancel. Check
the uncut solid and declare any difference to the perforated production
geometry. Mesh screens are separated from native distances and sweep bounds.
"""
from functools import lru_cache
from itertools import product
from pathlib import Path
import math
import sys
import time
from thigh_hatch import KEY, CURVE, WORK, H, SOURCE, ROOT, bd, np, trimesh, hashfile, dump, json
sys.path.insert(0,str(ROOT/'scripts/models'))
sys.path.insert(0,str(ROOT/'.scratch/gorilla_v10_physics'))
from gorilla_v10_1.frames import body_for
sys.path.insert(0,str(Path(__file__).parent))
from pelvis_service import common,gap,bound,apply
from scipy.spatial.transform import Rotation
import fcl
TARGET=H/'parts'/KEY
PLAIN=WORK/'plain'
POSED=SOURCE.parent/'posed/manifest.json'
CONTRACT=SOURCE.parent/'runtime_work/integrated/nominal/contract.json'
meta=json.loads(POSED.read_bytes())['metadata']
doc=json.loads(CONTRACT.read_bytes())
assert doc['cad_manifest_sha256']==hashfile(POSED)
matrices={k:np.array(v) for k,v in meta['stance']['world_transforms_mm'].items()}
pins={name:hashfile(path) for name,path in [('neutral',SOURCE/'manifest.json'),('posed',POSED),('contract',CONTRACT),
      ('vented',TARGET/'index.json'),('unvented',PLAIN/'index.json')]}
base={r['name']:r for r in json.loads((SOURCE/'manifest.json').read_bytes())['parts']}
flat=json.loads((PLAIN/'index.json').read_bytes())['modules']
new=json.loads((TARGET/'index.json').read_bytes())['modules']
assert set(flat)==set(new)
for n in flat:
    if n not in ['thigh_hatch_R','thigh_hatch_L']:
        assert flat[n]['h1']['stl_sha256']==new[n]['h1']['stl_sha256'],n
rows={**base,**flat}
def file(n,ext):
    if n in flat:return PLAIN/(n+'.'+ext)
    return SOURCE/('native'if ext=='brep'else 'meshes')/(n+'.'+ext)

@lru_cache(None)
def solid(n):return bd.import_brep(file(n,'brep'))
@lru_cache(None)
def shape(n):return trimesh.collision.mesh_to_BVH(trimesh.load(file(n,'stl'),process=False))
@lru_cache(None)
def fix(n):return fcl.CollisionObject(shape(n))
def place(n,T):return fcl.CollisionObject(shape(n),fcl.Transform(T[:3,:3],T[:3,3]))
@lru_cache(None)
def joint(k):
    basis=np.linalg.inv(matrices['thigh' if k.startswith('knee')else'root'])
    v=doc['joints'][k]
    pivot=(basis@np.array([*v['anchor_cad_mm'],1.]))[:3]
    axis=basis[:3,:3]@v['axis_cad']
    return pivot,axis,np.rad2deg(v['limits'])

@lru_cache(None)
def rotate(name,degrees):
    p,axis,_=joint(name)
    Q=Rotation.from_rotvec(math.radians(degrees)*axis).as_matrix()
    T=np.eye(4);T[:3,:3]=Q;T[:3,3]=p-Q@p
    return T

GROUPS={'shin':('knee_pitch',),'hip_roll':('hip_pitch',),'hip_yaw':('hip_roll','hip_pitch'),
        'pelvis':('hip_yaw','hip_roll','hip_pitch')}
def relative(side,name,q):
    T=np.eye(4)
    for k,t in zip(GROUPS[name],q,strict=True):
        T=T@rotate(k+'_'+side,-t if name=='shin' else t)
    return T

def subjects(side,name):
    objs=[n for n in flat if n.endswith('_'+side)]
    group=name+('_'+side if name!='pelvis'else'')
    fixed=[n for n,row in base.items()if body_for(row)==group]
    return objs,fixed


def grid(side,name):
    axes=[]
    for k in GROUPS[name]:
        lo,hi=np.rint(joint(k+'_'+side)[-1]).astype(int)
        step=1 if len(GROUPS[name])==1 else 4 if k=='hip_roll' else 6 if k=='hip_yaw' else 3
        axes.append(sorted(set([lo,hi,0,*range(lo,hi+1,step)])))
    return axes


def probe(side,name):
    active,fixed=subjects(side,name)
    a=np.array([rows[n]['bbox_mm']for n in active])
    b=np.array([rows[n]['bbox_mm']for n in fixed])
    ctr=a.mean(axis=1);w=.5*(a[:,1]-a[:,0])
    axes=grid(side,name)
    nearest=(1.e9,);count=0;narrow=0;bad=[];worst=0.
    for q in product(*axes):
        T=relative(side,name,q)
        d=w@abs(T[:3,:3]).T
        m=ctr@T[:3,:3].T+T[:3,3]
        lo=(m-d)[:,None,:];hi=(m+d)[:,None,:]
        delta=np.maximum(0,np.maximum(lo-b[:,1],b[:,0]-hi))
        sq=(delta**2).sum(axis=-1)
        count+=1
        for i,j in zip(*np.where(sq <= max(nearest[0],.001)**2)):
            if sq[i,j]>max(nearest[0],.001)**2:continue
            u,v=active[i],fixed[j]
            mover=place(u,T)
            dist=fcl.distance(mover,fix(v),fcl.DistanceRequest(),fcl.DistanceResult())
            narrow+=1
            if dist<nearest[0]:nearest=(dist,u,v,list(q))
            if dist<.001 and fcl.collide(mover,fix(v),fcl.CollisionRequest(),fcl.CollisionResult()):
                bad.append((u,v,list(q)))
    print(side,name,count,narrow,len(bad),nearest,flush=True)
    return dict(order=GROUPS[name],angles_deg=axes,poses=count,active=active,compared=fixed,nearest_mesh=nearest,
                narrow=narrow,colliding=bad)

def run():
    output=dict(pins=pins,scope='Neutral C parent and unvented mother geometry, controller joint signs. Surface samples. No angular interpolation implied.',cases={})
    for side in 'RL':
        for name in GROUPS:
            output['cases'][name+'_'+side]=probe(side,name)
            dump(WORK/'motion_mesh.json',output)
def witness():
    proof=json.loads((WORK/'motion_mesh.json').read_text())
    assert proof['pins']==pins
    for name,r in proof['cases'].items():
        m,u,v,q=r['nearest_mesh']
        T=relative(name[-1],name[:-2],q)
        for kit in [PLAIN,TARGET]:
            a=apply(bd.import_brep(kit/(u+'.brep')),T)
            d=gap(a,solid(v));overlap=common(a,solid(v))
            print(name,u,v,q,kit.name,d,overlap,flush=True)
            r[kit.name]=dict(distance_mm=d,volume_mm3=overlap)
    dump(WORK/'motion_witness.json',proof)


if __name__=='__main__':
    run()
    witness()

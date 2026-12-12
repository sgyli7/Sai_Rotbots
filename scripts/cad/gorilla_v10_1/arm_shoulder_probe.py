"""Finite CAD right/left shoulder motion screen in neutral coordinates, mm."""
from gorilla_v101_motion import H, read, save, sha, body_for, fcl, np, relative, TRI
from gorilla_v101_motion_native import exact, ck, bd
from scipy.spatial.transform import Rotation
import sys, itertools
from multiprocessing import get_context
from pathlib import Path
OUT=H/'arm_work/shoulder'
SOURCE=H/'neutral'
def motion(axis, a, centre):
    r=Rotation.from_euler(axis,a,degrees=True).as_matrix()
    return np.column_stack((r,centre-r@centre))
def model(path):
    v=np.frombuffer(path.read_bytes(),TRI,offset=84)['v'].reshape(-1,3).astype(float)
    t=np.arange(len(v),dtype=np.int32).reshape(-1,3)
    b=fcl.BVHModel(); b.beginModel(len(t),len(v));b.addSubModel(v,t);b.endModel()
    return fcl.CollisionObject(b)
def probe(side,angles,kit=None,tag=None):
    sign=1. if side=='R' else -1.
    doc=read(SOURCE/'manifest.json')
    paths={p['name']:SOURCE/'meshes'/p['name'] for p in doc['parts']}
    rows={p['name']:p for p in doc['parts']}
    if kit:
        for n,r in read(kit/'index.json')['modules'].items():
            paths[n]=kit/n;rows[n]=r
    body={n:body_for(p)for n,p in rows.items()}
    moving={n for n,b in body.items()if b in ('shoulder_roll_'+side,'upper_arm_'+side)and rows[n]['bbox_mm'][1][2]>1710}
    fixed={n for n,b in body.items()if b in ('shoulder_pitch_'+side,'torso')and rows[n]['bbox_mm'][1][2]>1720}
    pairs=list(itertools.product(sorted(fixed),sorted(moving)))
    names=sorted(fixed|moving)
    idx={n:i for i,n in enumerate(names)}
    models={}
    bounds=np.array([rows[n]['bbox_mm']for n in names])
    centres=bounds.mean(1);radii=(bounds[:,1]-bounds[:,0])/2
    ij=np.array([[idx[a],idx[b]]for a,b in pairs]).T
    def ob(n):
        if n not in models: models[n]=model(paths[n].with_suffix('.stl'))
        return models[n]
    jobs=[]; details=[]
    for a in angles:
        tf=motion('y',a*sign,np.array([475.*sign,-105.,1945.]))
        j,k=ij
        mid=centres[k]@tf[:,:3].T+tf[:,3]
        rad=radii[k]@abs(tf[:,:3]).T
        near=np.all(abs(centres[j]-mid)<=(radii[j]+rad+.02),axis=1)
        for q in np.flatnonzero(near):
            x,y=pairs[q];u,v=ob(x),ob(y)
            v.setTransform(fcl.Transform(tf[:,:3],tf[:,3]))
            if fcl.collide(u,v,fcl.CollisionRequest(num_max_contacts=1),fcl.CollisionResult()):
                jobs.append((x,y,tf))
                details.append(dict(roll_deg=float(a),side=side,fixed=x,moving=y))
    hits=sorted(set(n for x,y,_ in jobs for n in (x,y)))
    def native(n):
        p=paths[n].with_suffix('.brep')
        if not p.is_file():p=SOURCE/'native'/p.name
        return bd.import_brep(p).wrapped
    print(side,'mesh',len(jobs),set((x,y)for x,y,t in jobs),flush=True)
    ck.SHAPES[:]=[native(n)for n in hits]
    narrow=[(hits.index(x),hits.index(y),t,False)for x,y,t in jobs]
    with get_context('fork').Pool(4)as pool:
        for d,r in zip(details,pool.imap(exact,narrow)):
            d.update(r)
            if r:print(d,flush=True)
    save(OUT/(tag+'_'+side+'.json'),dict(rows=details,inputs={n:sha(paths[n].with_suffix('.stl'))for n in models}))
if __name__=='__main__':
    tag=sys.argv[1]
    kit=Path(sys.argv[2]) if len(sys.argv)>2 else None
    for side in sys.argv[3:]or['R']:
        probe(side,[-28,-25,-22,-18,-15,-12,-9,-6,-3,0,2,3,5],kit,tag)

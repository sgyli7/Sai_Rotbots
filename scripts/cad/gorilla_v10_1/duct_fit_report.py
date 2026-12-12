"""Rebind hidden seats to the frozen field assembly and recheck all six air corridors."""
from duct_fit import *
from air_sections import check as airway
from scipy.spatial.transform import Rotation
import shutil
import fcl
import os

def run():
    data=json.loads((DIR/'index.json').read_text())
    assert hashfile(MASTER)==data['extra']['input']
    folder=OUT/'installed'
    T=np.array(FIELD['metadata']['stance']['world_transforms_mm']['root'])
    (folder/'meshes').mkdir(exist_ok=True,parents=True)
    for n,r in INDEX.items():
        dest=folder/r['mesh_stl']
        if not dest.exists():os.link(MASTER.parent/r['mesh_stl'],dest)
    model={};hits=[]
    for n,r in data['modules'].items():
        mesh=trimesh.load(DIR/(n+'.stl'))
        mesh.apply_transform(T)
        mesh.export(folder/r['mesh_stl'])
        lo,hi=mesh.bounds
        a=fcl.CollisionObject(trimesh.collision.mesh_to_BVH(mesh))
        for key,p in INDEX.items():
            l,h=np.array(p['bbox_mm'])
            if np.min(np.minimum(hi,h)-np.maximum(lo,l))<-.1:continue
            if key not in model:
                m=trimesh.load(MASTER.parent/p['mesh_stl'],process=False)
                model[key]=fcl.CollisionObject(trimesh.collision.mesh_to_BVH(m))
            d=fcl.distance(a,model[key],fcl.DistanceRequest(),fcl.DistanceResult())
            if d<.005:hits.append([n,key,d])
        FIELD['parts'].append(dict(r,bbox_mm=mesh.bounds,com_mm=(T@np.r_[r['com_mm'],1.])[:3]))
    contacts={(e['member'],t)for e in data['extra']['records']for t in e['targets']}
    observed={(a,b)for a,b,d in hits}
    result=dict(source=hashfile(MASTER),kit=hashfile(DIR/'index.json'),hits=hits,unexplained=sorted(observed-contacts),nominal_only=sorted(contacts-observed))
    print(len(observed),result['unexplained'],result['nominal_only'],flush=True)
    dump(OUT/'contacts.json',result)
    dump(folder/'manifest.json',FIELD)
    airway(folder,OUT)
if __name__=='__main__':run()

"""Install full-size visual hands on identical inspection frames. No CAD rescaling."""
import argparse, shutil, json
from pathlib import Path
import numpy as np
import mujoco as mj
import trimesh
from scipy.spatial.transform import Rotation
from hand_trial import H, BASE, arms, copy, dump, hashfile, tr

def start(target):
    host=BASE/'fit'
    doc=json.loads((host/'manifest.json').read_bytes())
    doc['parts']=[r for r in doc['parts'] if not r['name'].startswith('dg_') or r['name'].startswith('dg_adapter_')]
    doc['metadata']['details']={k:v for k,v in doc['metadata']['details'].items() if k.startswith('hatch_') or k in ('retired','adapter_kg_each','mount_in_arm_frame')}
    (target/'meshes').mkdir(parents=True)
    for r in doc['parts']:copy(host/r['mesh_stl'],target/r['mesh_stl'])
    shutil.copytree(host/'ink',target/'ink',copy_function=copy)
    return doc
def add(doc,path,n,part,rgba,role):
    f='meshes/'+n+'.stl'
    part.export(path/f)
    doc['parts'].append(dict(name=n,mesh_stl=f,link='hand_'+n[-1],subassembly='arm_'+n[-1],role=role,
                material='hand_reference',rgba=list(rgba[:3])+[1.],finish='reference',com_mm=part.centroid.tolist(),bbox_mm=part.bounds.tolist()))
def finish(doc,path,variant):
    b=np.array([p['bbox_mm']for p in doc['parts']])
    doc['summary']=dict(part_count=len(b),assembly_name=variant,bbox_min_mm=b[:,0].min(0),bbox_max_mm=b[:,1].max(0))
    dump(path/'manifest.json',doc)
def shadow():
    path=H/'dexee/fit'
    source=path.parent/'vendor/shadow_dexee/shadow_dexee.xml'
    model=mj.MjModel.from_xml_path(str(source));d=mj.MjData(model)
    mj.mj_forward(model,d)
    doc=start(path)
    doc['metadata']['details']['vendor']=dict(repo='https://github.com/google-deepmind/mujoco_menagerie/tree/526cc497b73413ecd990200b926be9357c6e6b26/shadow_dexee',
        xml_sha256=hashfile(source),pose=d.qpos,radial_study=True,license='Apache-2.0',mount='puck bottom -2 mm aligned to trial mating face, adapter and cabling not qualified')
    shutil.copyfile(source.parent/'LICENSE',path/'LICENSE.Shadow')
    for s in ('R','L'):
        T=np.asarray(doc['metadata']['stance']['world_transforms_mm']['arm'])@arms(s)
        T=T@tr(Rotation.from_euler('z',90 if s=='R' else -90,degrees=True).as_matrix(),[0,0,2])
        for i in range(model.ngeom):
            if model.geom_type[i]!=mj.mjtGeom.mjGEOM_MESH or model.geom_group[i]!=0:continue
            k=model.geom_dataid[i]
            v=model.mesh_vert[model.mesh_vertadr[k]:model.mesh_vertadr[k]+model.mesh_vertnum[k]]
            f=model.mesh_face[model.mesh_faceadr[k]:model.mesh_faceadr[k]+model.mesh_facenum[k]]
            geom=trimesh.Trimesh(1000*(v@d.geom_xmat[i].reshape(3,3).T+d.geom_xpos[i]),f)
            geom.apply_transform(T)
            a=model.geom_matid[i]
            col=model.mat_rgba[a] if a>=0 else model.geom_rgba[i]
            add(doc,path,'dg_shadow_'+model.geom(i).name.replace('/','_')+'_'+s,geom,col,'Shadow DEX-EE visual geometry, MJCF qpos0')
    finish(doc,path,'Shadow DEX-EE | three finger')
def stock():
    path=H/'dg5f/fit';doc=start(path)
    src=path.parent/'stock'
    source=json.loads((src/'manifest.json').read_text())
    for p in source['parts']:
        n=p['name']
        if n.startswith('dg_') and not n.startswith('dg_adapter_'):
            copy(src/p['mesh_stl'],path/p['mesh_stl'])
            doc['parts'].append(p)
    doc['metadata']['details']['dg5f']=hashfile(src/'manifest.json')
    shutil.copyfile(src/'LICENSE.Tesollo',path/'LICENSE.Tesollo')
    finish(doc,path,'Tesollo DG-5F-M | standard')
if __name__=='__main__':
    shadow()
    stock()

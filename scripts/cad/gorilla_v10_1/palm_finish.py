"""Palette-only variation of the installed hand, with optional finger pose.
Dark elastomer palm and fingertips, warm metal articulation, ivory carrier.
"""
from pathlib import Path
import numpy as np
import argparse, shutil,json
from hand_trial import H, tr, copy, hashfile, dump, arms
from hand_commercial import hand,POSE
from palm_bridge import color

HOME=H/'hand5'
OPEN=((11,-6,9,10),(-13,2,2,0),(-2,1,1,1),(8,1,1,2),(4,21,3,2))
def finish(source,folder,unfurl,stock):
    folder.mkdir(exist_ok=False,parents=True)
    (folder/'meshes').mkdir()
    shutil.copytree(source/'ink',folder/'ink',copy_function=copy)
    for f in (source/'native',source/'wrist.step',source/'LICENSE.Tesollo',source/'hands.json'):
        if f.is_file():copy(f,folder/f.name)
        if f.is_dir():shutil.copytree(f,folder/f.name,copy_function=copy)
    doc=json.loads((source/'manifest.json').read_bytes())
    tf=np.asarray(doc['metadata']['stance']['world_transforms_mm']['arm'])
    maps={}
    info={}
    if unfurl:
        for side in 'RL':
            meshes,meta=hand(side,tf,OPEN,short=not stock)
            info[side]=meta['q_rad']
            t=tf@arms(side)
            s=doc['metadata']['details']['wrist_trial']['distal_scale'] if not stock else 1.
            T=np.eye(4) if stock else t@tr(s*np.eye(3),[0,0,26-4.5*s])@np.linalg.inv(t)
            for name,m in meshes.items():maps['dg_'+name+'_'+side]=m.apply_transform(T)
    for p in doc['parts']:
        n=p['name'];dst=folder/p['mesh_stl']
        if n in maps:
            mesh=maps[n]
            mesh.export(dst)
            p.update(bbox_mm=mesh.bounds,com_mm=mesh.centroid,role='Tesollo-derived hand posture study, absolute angles in metadata')
        else:copy(source/p['mesh_stl'],dst)
        if n.startswith('dg_link_'):
            tone='928F84'
            if 'palm' in n:tone='232525'
            if 'base' in n or 'mount' in n:tone='303334'
            if 'tip' in n:tone='262826'
            if n[-5:-2]=='1_1' or '_5_1_' in n:tone='50514E'
            p.update(rgba=color(tone),finish='graphite_black' if tone=='232525' else 'warm_hardware',material='hand_'+tone)
        elif n.startswith(('dg_dlr_carpus','dg_dlr_palm')):p.update(rgba=color('252726'),material='palm_graphite')
    doc['metadata']['palette_source']=hashfile(source/'manifest.json')
    doc['metadata']['custom_colors']='Black palm, graphite elastomer and warm metal. No supplier color availability implied.'
    doc['metadata']['open_angles']=info
    b=np.array([p['bbox_mm'] for p in doc['parts']])
    doc['summary'].update(bbox_min_mm=b[:,0].min(axis=0),bbox_max_mm=b[:,1].max(axis=0))
    dump(folder/'manifest.json',doc)
    print(folder,len(doc['parts']))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('folder',type=Path)
    p.add_argument('--open',action='store_true')
    p.add_argument('--stock',action='store_true')
    a=p.parse_args()
    finish(a.source,a.folder,a.open,a.stock)

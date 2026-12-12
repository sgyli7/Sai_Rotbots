"""Install rear thermal, diagnostics and fairing edits on a pose with verified motion datums.
Keep the accepted C package and the earlier counterexamples independent.
"""
from pathlib import Path
import argparse
import json
import shutil
import numpy as np
import trimesh
from hand_trial import H, SRC, copy, dump, hashfile, frame_tag
DEFAULT=['hatch_thigh_final','femoral_final','pelvis_fair','touch','touch_fix','air','coolant']
PARENT=H/'hand5/curve'
def apply(dest,kits):
    d=json.loads((PARENT/'manifest.json').read_bytes())
    rows={r['name']:r for r in d['parts']}
    stage=dest.with_name(dest.name+'_assembly')
    assert not dest.exists() and not stage.exists()
    stage.mkdir(parents=True)
    (stage/'meshes').mkdir()
    for f in ('native','ink'):shutil.copytree(PARENT/f,stage/f,copy_function=copy)
    for f in ('wrist.step','LICENSE.Tesollo'):copy(PARENT/f,stage/f)
    meta=d['metadata']
    info=meta['details']
    if 'field_parent'in meta:
        meta['verified_parent']=hashfile(PARENT/'manifest.json')
        meta['verified_kits']=kits
    else:
        meta['field_parent']=hashfile(PARENT/'manifest.json')
        meta['field_kits']=kits
    meta['scope']='Inspection assembly only, use the field ledger for mass and inertia. No powered commissioning or training release.'
    updates={};inactive=set()
    for kit in kits:
        sub=H/'parts'/kit
        data=json.loads((sub/'index.json').read_bytes())
        assert data['key']==kit,kit
        info[kit]=dict(sha256=hashfile(sub/'index.json'),summary=data['summary'],removed=data['removed'])
        for n in data['removed']:
            assert n in rows and n not in updates
            del rows[n];inactive.add(n)
        for n,r in data['modules'].items():
            f=sub/(n+'.stl')
            assert r['name']==n and r['h1']['kit']==kit and (n not in updates or (n=='torso_dorsal_service_hatch' and kit=='touch_fix' and rows[n]['h1']['kit']=='touch')) and n not in inactive,n
            assert hashfile(f)==r['h1']['stl_sha256'] and hashfile(f.with_suffix('.brep'))==r['h1']['brep_sha256']
            if n in rows:assert rows[n]['link']==r['link'],n
            t=np.array(meta['stance']['world_transforms_mm'][frame_tag(r)])
            m=trimesh.load_mesh(f).apply_transform(t)
            assert m.is_volume,n
            rows[n]=dict(r,com_mm=(t@np.r_[r['com_mm'],1])[:3],bbox_mm=m.bounds)
            updates[n]=m
        d['materials'].update(data['materials'])
    for n,r in rows.items():
        destfile=stage/r['mesh_stl']
        if n in updates:updates[n].export(destfile)
        else:copy(PARENT/r['mesh_stl'],destfile)
    b=np.array([p['bbox_mm']for p in rows.values()])
    d['parts']=list(rows.values())
    d['summary'].update(assembly_name='Gorilla / Service / Black palm',part_count=len(rows),bbox_min_mm=b[:,0].min(axis=0),bbox_max_mm=b[:,1].max(axis=0))
    dump(stage/'manifest.json',d)
    stage.rename(dest)
    print(dest,len(rows),hashfile(dest/'manifest.json'),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=H/'field/posed')
    p.add_argument('--kits',nargs='+',default=DEFAULT)
    a=p.parse_args()
    apply(a.out,a.kits)

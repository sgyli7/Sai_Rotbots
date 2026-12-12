"""Rebuild the V10.1 mass trial from the eight frozen neutral kits (millimetres)."""
import argparse
from collections import Counter
import json
from pathlib import Path
from shutil import copyfile
from parent_cache import CACHE, REF
from v101_kit import H, BASE, OLDPART, FINISH, hashfile, dump
from gorilla_v10_idle_scene import summarize
from gorilla_v10_flush_graphics import build as graphics
import gorilla_v10_forward_pose as pose

KITS = ('pelvis','power','rotary','knee','arms_final','upper','boards','sense')
ANGLES = [-44.,21.8,8.,-2.]

def mass_inputs():
    motors = json.loads((H/'owner/drives.json').read_bytes())['motors']
    rows = json.loads((H/'parts/upper/index.json').read_bytes())['modules']
    inputs=[]
    keys = ('pitch','roll','yaw','elbow','turn','wrist','ulna','grip')
    axes = ('shoulder_pitch','shoulder_roll','shoulder_yaw','elbow_pitch','forearm_roll','wrist_pitch','wrist_yaw','grip')
    for s in 'LR':
        for key,axis in zip(keys,axes,strict=True):
            n='arm_'+key+'_motor_'+s
            spec=motors[axis+'_'+s]
            m=spec['motor_kg']
            assert abs(rows[n]['mass_kg']-m)<1e-8
            inputs.append(dict(id=n,sku=spec['sku'],source=spec['source'],members=[n],kg=[.95*m,m,1.05*m],grade='catalog',
              basis='Complete motor mass incl. rotor, separated transmission and wiring. ±5% scenario, not a measured tolerance.'))
        for x in ('torso_flank_hyd_barrel','torso_lumbar_cyl_barrel','waist_rear_spine_strut'):
            n=x+'_'+s
            m=OLDPART[n]['mass_kg']
            inputs.append(dict(id=n,sku='passive stay '+x,source='Frame parent manifest / '+n,members=[n],kg=[.7*m,m,1.3*m],grade='budget',
                basis='Retained mass envelope only, no powered axis, no spring or assist credited. Mechanical details open.'))
        for x in ('torso_flank_hyd_rod','torso_lumbar_cyl_piston','torso_lumbar_cyl_cap','hand_thumb_cmc_drum','wrist_gimbal_drum'):
            n=x+'_'+s
            r=OLDPART[n]
            rho=4430 if x.startswith('torso') else 2810
            m=r['volume_mm3']*rho*1e-9
            assert abs(m-r['mass_kg'])<.00001
            inputs.append(dict(id=n,sku=r['material']+' passive fitting',source='Frame parent manifest / '+n,members=[n],kg=[.95*m,m,1.05*m],grade='geometry',
                basis=f"Passive carrier or stay, no separate actuator. Nominal {rho} kg/m3, ±5% for finish and geometric estimates."))
    dump(H/'owner/mass_inputs.json',dict(groups=inputs))

def install(out,kits):
    data=json.loads((BASE/'manifest.json').read_bytes())
    original={r['name']:r for r in json.loads((REF/'manifest.json').read_bytes())['parts']}
    rows={r['name']:r for r in data['parts']}
    src=hashfile(BASE/'manifest.json')
    assert set(original)==set(rows)
    owners={}; log={};removed=set()
    for key in kits:
        d=H/'parts'/key
        path=d/'index.json'
        k=json.loads(path.read_bytes())
        assert k['source']==src and k['key']==key
        log[key]={'source':hashfile(path),'summary':k['summary'],'removed':k['removed'],'extra':k['extra']}
        data['materials'].update(k['materials'])
        for n in k['removed']:
            assert n not in owners
            del rows[n]
            removed.add(n)
        for n,r in k['modules'].items():
            assert n not in owners and n not in removed and n==r['name'],n
            for ext in ['stl','brep']:
                assert hashfile(d/(n+'.'+ext))==r['h1'][ext+'_sha256'],n
            owners[n]=d
            rows[n]=r
    (out/'native').mkdir(parents=True)
    (out/'meshes').mkdir()
    for n,r in rows.items():
        pose.frame_tag(r)
        if n in owners:
            b=owners[n]/(n+'.brep')
            s=owners[n]/(n+'.stl')
        else:
            for field in ('finish','rgba'):
                r[field]=original[n][field]
            b=BASE/'native'/(n+'.brep')
            if not b.exists(): b=CACHE/b.name
            s=BASE/r['mesh_stl']
        copyfile(b,out/'native'/b.name)
        copyfile(s,out/r['mesh_stl'])
    data['parts']=list(rows.values())
    summarize(data)
    data['metadata']=dict(origin_sha256=src,hardware=log)
    data['summary']['assembly_name']='gorilla_v10_1_neutral'
    dump(out/'manifest.json',data)
    print(out,len(rows),data['summary']['total_mass_kg'],flush=True)

def place(src,out,samples):
    a=pose.Assembly(src)
    report=a.sweep(ANGLES,samples)
    a.export(out,ANGLES,report)
    doc=json.loads((out/'manifest.json').read_bytes())
    summarize(doc)
    doc['summary']['assembly_name']='gorilla_v10_1'
    doc['metadata']['finish']=dict(source=hashfile(REF/'manifest.json'),colors_srgb=FINISH,count=Counter(p['finish']for p in doc['parts']))
    doc['metadata']['hardware']=a.source['metadata']['hardware']
    doc['step_file']='gorilla_v10.step'
    doc['metadata'].pop('diagnostic_mesh_only',None)
    dump(out/'manifest.json',doc)
    graphics(out,out/'ink')
    print('Placed',doc['summary']['size_mm'],doc['summary']['com_mm'],flush=True)
    if report['intersecting_samples']:
        i=report['first_hit_index']
        print('Verify contact pairs:',report['intersecting_samples'],report['samples'][i]['intersections'][:10])
        return 1
    return 0

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=H)
    p.add_argument('--samples',type=int,default=25)
    p.add_argument('--inputs-only',action='store_true')
    p.add_argument('--revision-c',action='store_true',help="Install shoulder clearances verified by solid point tests.")
    a=p.parse_args()
    mass_inputs()
    if not a.inputs_only:
        kits=KITS
        if a.revision_c:
            kits=tuple('arms_yaw' if k=='arms_final' else k for k in kits)+('shoulder',)
        install(a.out/'neutral',kits)
        raise SystemExit(place(a.out/'neutral',a.out/'posed',a.samples))

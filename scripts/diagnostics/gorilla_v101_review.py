"""Cross-check drive maps and swing inertia on one immutable, mounted body layout."""
from pathlib import Path
import csv
import json
import hashlib
import argparse

import numpy as np
import mujoco as mj

ROOT=Path(__file__).resolve().parents[2]
X=ROOT/'artifacts/gorilla_v0_2/v10_1'
def read(p):
    return json.loads(p.read_bytes())
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,v):
    p.write_text(json.dumps(v,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
def rows(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def table(p,items):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=items[0].keys())
        writer.writeheader()
        writer.writerows(items)

def swing(ledger,contract,compiled,ref):
    # All mass centres, central tensors, axes and pin positions in posed CAD world.
    # Treat a limb as locked in this pose. Mjj includes motor inertia, not constraint reactions.
    joints=contract['joints']
    rows=[]
    for stem in ('shoulder_pitch','hip_pitch','elbow_pitch','knee_pitch'):
        for suffix in ('_L','_R'):
            name=stem+suffix
            j=joints[name]
            origin=np.array(j['anchor_cad_mm'])
            axis=np.array(j['axis_cad'])
            group={j['body']}
            for _ in range(len(joints)):
                new={v['body'] for v in joints.values() if v['parent'] in group}-group
                if not new:break
                group.update(new)
            data={'joint':name,'body_count':len(group),'frame_units':'kg m²'}
            for key,source in {'frame':ref,**ledger['scenarios']}.items():
                inertia=0.
                for body in sorted(group):
                    r=source['bodies'][body]
                    offset=(np.array(r['com_mm'])-origin)*.001
                    inertia+=axis@r['inertia_com_kg_m2']@axis+r['mass_kg']*np.linalg.norm(np.cross(axis,offset))**2
                data[key]=float(inertia)
                if key=='frame':continue
                model=compiled[key]
                state=mj.MjData(model)
                mj.mj_forward(model,state)
                mat=np.zeros((model.nv,model.nv))
                try:mj.mj_fullM(model,state,mat)
                except TypeError:mj.mj_fullM(model,mat,state.qM)
                idx=model.joint(name).dofadr[0]
                delta=float(mat[idx,idx]-model.dof_armature[idx]-inertia)
                if abs(delta)>1e-5:raise ValueError((key,name,delta))
                data[key+'_residual']=delta
            data['change_pct']=100*(data['nominal']/data['frame']-1)
            data['transmission_kg_m2']=j['armature']
            rows.append(data)
    return rows

def audit(path):
    mass=path/'mass_work/final'
    out=path/'owner'
    root=path/'runtime_work/integrated'
    source=path/'posed/manifest.json'
    parts=read(source)
    master=read(mass/'mci.json')
    assert master['source_manifest_sha256']==sha(source)
    assert not master['provisional'] and not master['training_release']
    assert read(mass/'verification.json')['mci_sha256']==sha(mass/'mci.json')
    for key,k in parts['metadata']['hardware'].items():
        assert k['source']==sha(X/'parts'/key/'index.json'),key
    models={}
    cfg=read(root/'drives.json')
    for key,layout in master['scenarios'].items():
        case=root/key
        contract=read(case/'contract.json')
        assert contract['ledger_sha256']==sha(mass/'mci.json')
        assert contract['cad_manifest_sha256']==sha(source)
        assert contract['mci_sha256']==sha(case/'mci.json')
        assert contract['drives_sha256']==sha(root/'drives.json')
        assert contract['model_sha256']==sha(case/'robot.xml')
        assert contract['motors']==cfg['motors']
        model=models[key]=mj.MjModel.from_xml_path(str(case/'robot.xml'))
        assert abs(model.body_mass.sum()-layout['mass_kg'])<1e-6
        assert model.nbody==52 and model.nu==30 and model.neq==10
        assert abs(model.opt.timestep*contract['substeps']-.02)<1e-11
    swings=swing(master,contract,models,read(mass/'frame_by_body.json'))
    table(out/'swing.csv',swings)
    motor_map={r['axis']:r for r in rows(X/'board_work/channel_map.csv')}
    mounts={r['channel']:r for r in rows(mass/'drives.csv')}
    assert set(motor_map)==set(mounts)==set(cfg['motors'])
    curves=[]; bindings=[]
    for axis in contract['actuator_order']:
        motor=cfg['motors'][axis]
        row=mounts[axis]
        controller=motor_map[axis]
        assert controller['part']==row['board_name'] and abs(float(row['motor_kg'])-motor['motor_kg'])<1e-7
        bindings.append({**row,'motor_source':motor['source'],'driver':controller['driver'],'drive_source':controller['drive_ref'],
                         'continuous_output_Nm_assumed':motor['continuous_nm'],'speed_breakpoint_rad_s':motor['rated_rad_s'],
                         'speed_cutoff_rad_s':motor['no_load_rad_s'],'eta_assumed':motor['eta']})
        for temp,factor in [('cold',1),('hot',cfg['hot_factor'])]:
            for frac in [0,.5,1.]:
                for omega in ([0,motor['rated_rad_s']] if frac==0 else [motor['rated_rad_s']*(1-frac)+motor['no_load_rad_s']*frac]):
                    tau=motor['continuous_nm']*(1-frac)*factor
                    curves.append(dict(channel=axis,scenario=temp,absolute_joint_rad_s=omega,joint_Nm=tau,mechanical_W=omega*tau,
                                       model='Output limit assumption. No allowed peak time or hardware approval.'))
    table(out/'drive_bindings.csv',bindings)
    table(out/'speed_torque.csv',curves)
    assert len({r['board_name'] for r in bindings})==len(bindings)==30
    manifest=read(path/'posed/idle_export.json')
    occt=read(out/'occt.json')
    assert occt['all_pair_pass'] and occt['source_sha256']['gorilla_v10.step']==sha(path/'posed/gorilla_v10.step')
    assert manifest['passed'] and manifest['glb']['part_count']==len(parts['parts'])+4
    write(out/'crosscheck.json',dict(schema='v10_1_independent_linkage_v1',manifest=sha(source),mci=sha(mass/'mci.json'),
        xml={k:sha(root/k/'robot.xml') for k in models},motors=len(mounts),drivers=len(motor_map),
        swing_scope='Locked kinematic descendants in the CAD pose, about each joint. Open-tree mass matrix diagonal minus reflected inertia. Closed loop constraints not projected.',
        max_swing_mass_matrix_err=max(abs(value)for row in swings for name,value in row.items()if name.endswith('_residual')),
        cad_geometry_only_kg=parts['summary']['total_mass_kg'],occt=sha(out/'occt.json'),
        training_authorized=False,production_release=False))
    for row in swings[::2]:print(row['joint'],row['frame'],row['nominal'],row['change_pct'])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=X/'revision_c')
    audit(p.parse_args().root)

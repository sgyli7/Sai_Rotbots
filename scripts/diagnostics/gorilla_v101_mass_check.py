"""Read back component accounts, replay kinetic energy and inject isolated counterexamples."""
from __future__ import annotations

import argparse
import copy
import csv
from collections import defaultdict
from pathlib import Path
import numpy as np

from gorilla_v101_mass import (
    WORK, FRAME, ROOT, SCENARIOS, sha, read, require, tensor, drives, frames, ledger, dump, is_work,
)


def custody(root,model):
    audit=read(root/'audit.json')
    require(sha(root/'mci.json')==audit['mci_sha256'],'Ledger receipt changed')
    require(model['inputs_sha256']==audit['inputs_sha256'],'Inconsistent input hash register')
    for base,key in [(root,'evidence_sha256'),(ROOT,'inputs_sha256'),(ROOT,'mesh_sha256')]:
        for name,digest in model[key].items():
            file=base/(model['mesh_stl'][name]if key=='mesh_sha256'else name)
            require(file.resolve().is_relative_to(base.resolve()),'Absolute path or symlink escape')
            require(sha(file)==digest,f'{file}: stale evidence')
    require(sha(frames.__file__)==model['mapper_sha256'],'Outdated body ownership function')
    require(sha(ROOT/model['source_manifest'])==model['source_manifest_sha256'],'Outdated geometry')
    require(sha(FRAME/'manifest.json')==model['reference_manifest_sha256'],'Outdated parent')
    for ref in (audit['reference_native'],audit['source_native']):
        if 'path' in ref:
            receipt=read(ROOT/ref['path'])
            require(sha(ROOT/receipt['source_step'])==receipt['source_step_sha256'],'Outdated STEP receipt')
            require(sha(ROOT/receipt['source_manifest'])==receipt['source_manifest_sha256'],'Mismatched STEP inventory')
    return audit


def csv_rows(file):
    with file.open('r',encoding='utf-8-sig',newline='')as f:
        return list(csv.DictReader(f))


def allocation(root,model,rows):
    previous=read(FRAME/'manifest.json')
    current=read(ROOT/model['source_manifest'])
    original={r['name']:r for r in previous['parts']}
    geometry={r['name']:r for r in current['parts']}
    transitions=csv_rows(root/'parent_1030.csv')
    require(len(transitions)==len(original)==1030 and {r['frame_name']for r in transitions}==original.keys(),
            'Missing or duplicate original')
    for t in transitions:
        name=t['frame_name']
        moved=t['target_names'].split(' | ') if t['target_names'] else []
        if name in geometry:
            require(t['disposition']in ('replaced','retained') and moved==[name],f'{name}: incorrect same-name disposition')
        elif t['disposition']=='retired':
            require(t['reason'] and not moved,f'{name}: incorrect retirement')
        else:
            require(t['disposition']=='absorbed' and moved and set(moved)<=geometry.keys(),f'{name}: missing successor')
    table=csv_rows(root/'components.csv')
    require(len(table)==len(rows)==len(model['part_body']),'Target row counts differ')
    require({v['name']for v in rows}=={v['name']for v in table}==model['part_body'].keys(),'Occurrence IDs differ')
    require(geometry.keys()==model['mesh_stl'].keys()==model['mesh_sha256'].keys(),'CAD occurrence count changed')
    reserves=set(model['reserve_ids'])
    require(len(reserves)==len(model['reserve_ids']) and not geometry.keys()&reserves
            and model['part_body'].keys()==geometry.keys()|reserves,'CAD / reserve partition error')
    allocations=defaultdict(list)
    by_name={r['name']:r for r in rows}
    for v in table:
        n=v['name']; r=by_name[n]
        require(model['part_body'][n]==v['mass_owner']==r['body'],f'{n}: body mismatch')
        ledger.ordered(r['kg'],n)
        tensor(r['unit_inertia_m2'],n)
        np.testing.assert_allclose(r['kg'],[float(v[k+'_kg'])for k in SCENARIOS],rtol=0,atol=1e-12)
        allocations[r['allocation_id']].append(r)
        if n in geometry:
            require(frames.body_for(geometry[n])==r['body'] and r['category']=='cad',f'{n}: wrong moving link')
            np.testing.assert_allclose(r['com_mm'],geometry[n]['com_mm'],atol=1e-7,rtol=0)
        else:
            require(r['category']!='cad' and r['status']=='reserve'and 'mesh'not in r,f'{n}: phantom CAD item')
            widths=np.asarray(r['size_mm'])*1e-3
            rotation=np.asarray(r['rotation'])
            covariance=rotation@np.diag(widths**2/12.)@rotation.T
            np.testing.assert_allclose(np.eye(3)*np.trace(covariance)-covariance,r['unit_inertia_m2'],atol=1e-13)
    for k,group in allocations.items():
        total=np.sum([r['kg']for r in group],axis=0)
        for r in group:
            np.testing.assert_allclose(total*r['allocation_factor'],r['kg'],atol=1e-10,rtol=1e-12,
                                       err_msg=f'{k}: inconsistent group split')
    return dict(original=len(original),cad=len(geometry),allowances=len(reserves),allocations=len(allocations))


def kinetic(rows,state,idx):
    """Energy identity in six independent directions, evaluated without reusing the tensor merge."""
    m=np.array([v['kg'][idx]for v in rows])
    pos=np.array([v['com_mm']for v in rows])/1000.
    m0=state['mass_kg']
    center=np.array(state['com_mm'])/1000.
    rotation=tensor(state['inertia_com_kg_m2'],'aggregate')
    np.testing.assert_allclose(m.sum(),m0,rtol=1e-12,atol=1e-10)
    np.testing.assert_allclose(m@pos,m0*center,rtol=1e-12,atol=1e-10)
    unit=np.array([v['unit_inertia_m2']for v in rows])
    w=np.array([[1.,0,0],[0,1.,0],[0,0,1.],[1,1,0],[1,0,1],[0,1,1],[-.61,.77,.24]])
    # Common translation tests the COM, combined axes test the off-diagonal signs.
    u=np.array([.274,-.311,.123])
    v=u+np.cross(w[:,None,:],pos[None,:,:]-center)
    direct=(np.einsum('kij,kij->ki',v,v)+np.einsum('ka,iab,kb->ki',w,unit,w))@m
    whole=m0*(u@u)+np.einsum('ka,ab,kb->k',w,rotation,w)
    np.testing.assert_allclose(direct,whole,atol=1e-11,rtol=1e-11)
    return float(np.max(np.abs(direct-whole)))/2


def corruption_tests(model,rows):
    rejected=[]
    def reject(key,fn):
        try:
            fn()
        except (ValueError,AssertionError)as exc:
            rejected.append(dict(case=key,rejected_by=str(exc).strip().splitlines()[0][:130]))
            return
        raise RuntimeError(f'Corruption accepted: {key}')
    spec=dict(id='one_motor',grade='catalog',sku='unit',source='unit',basis='unit',
              kg=[1.,2.,3.],members=['shaft'])
    toy={'shaft':dict(mass_kg=2.)}
    reject('repeated_member',lambda:ledger.select_groups([dict(spec,members=['shaft','shaft'])],toy))
    reject('shared_rotor',lambda:ledger.select_groups([spec,dict(spec,id='replacement')],toy))
    reject('repeated_group',lambda:ledger.select_groups([spec,spec],toy))
    reject('dead_member',lambda:ledger.select_groups([dict(spec,members=['deleted'])],toy))
    reject('excess_purchase',lambda:ledger.select_groups([dict(spec,fractions={'shaft':1.2})],toy))
    reject('reversed_limits',lambda:ledger.select_groups([dict(spec,kg=[1.,2.,1.])],toy))
    reserve=dict(spec,link='pelvis',com_mm=[0.,0.,0.],size_mm=[1.,2.,3.])
    def create(**kwargs):
        return ledger.make_reserve(dict(reserve,**kwargs),toy,{},frames.GROUPS)
    reject('deleted_body',lambda:create(link='unknown'))
    reject('negative_reserve',lambda:create(kg=[-.1,.5,.7]))
    reject('mirror_rotation',lambda:create(rotation=np.diag([1.,1.,-1.])))
    reject('duplicate_cad_mass',lambda:create(id='shaft'))
    reject('inertia_triangle',lambda:tensor(np.diag([.01,.01,.03]),'thin rod'))
    reject('nonsymmetric_tensor',lambda:tensor([[1.,.04,0.],[0,1.,0.],[0.,0.,1.]],'products'))
    parent=read(FRAME/'manifest.json')
    before=parent['parts']
    tiny=[dict(name=p['name'])for p in before[:-1]]
    reject('orphaned_parent',lambda:ledger.reconcile(parent,dict(parts=before[:-1]),
            ledger.canonical_inputs([]),tiny,frames.body_for,frames.GROUPS))
    bad=copy.deepcopy(model['scenarios']['nominal'])
    bad['inertia_com_kg_m2'][0][2]*=-1
    bad['inertia_com_kg_m2'][2][0]*=-1
    bad['inertia_com_kg_m2'][0][2]+=.01
    bad['inertia_com_kg_m2'][2][0]+=.01
    reject('wrong_mixed_inertia',lambda:kinetic(rows,bad,1))
    reject('wrong_centroid_units',lambda:kinetic(rows,dict(bad,com_mm=np.array(bad['com_mm'])/1000.),1))
    if 'motor_bindings'in model:
        def entry(base):
            [file]=[ROOT/name for name in model['inputs_sha256']if Path(name).name==base]
            return read(file)
        motors=entry('drives.json')['motors']
        knee=entry('inertia.json')
        spin=drives.owner_spin(motors,frames,knee)
        require(spin==model['spin_increment_by_command_kg_m2'],'Runtime spin changed')
        index=next(ROOT/name for name in model['inputs_sha256'] if name.endswith('parts/boards/index.json'))
        board=read(index)['extra']['channel_map']
        require(drives.bindings(rows,motors,frames,board)==model['motor_bindings'],'Motor ownership changed')
        missing=copy.deepcopy(motors)
        missing.pop('k_medial_R')
        reject('missing_motor',lambda:drives.owner_spin(missing,frames,knee))
        zero=copy.deepcopy(motors)
        zero['k_medial_R']['gear_reflected_kgm2']=0.
        reject('obsolete_gear',lambda:drives.owner_spin(zero,frames,knee))
        wrong=copy.deepcopy(motors)
        wrong['k_medial_L']['motor_kg']*=2
        reject('doubled_motor_kg',lambda:drives.bindings(rows,wrong,frames,board))
        remap=copy.deepcopy(board)
        remap['hip_yaw_L']['part']=remap['hip_yaw_R']['part']
        reject('duplicate_board',lambda:drives.bindings(rows,motors,frames,remap))
        changed=[dict(v,body='pelvis')if v['name']=='arm_pitch_motor_R'else v for v in rows]
        reject('motor_wrong_host',lambda:drives.bindings(changed,motors,frames,board))
    return rejected


def run(root):
    require(is_work(root),'Check confined to mass_work')
    model=read(root/'mci.json')
    audit=custody(root,model)
    rows=read(root/'parts.json')
    counts=allocation(root,model,rows)
    groups=defaultdict(list)
    for r in rows:groups[r['body']].append(r)
    require(set(groups)==set(frames.GROUPS),'Rigid group omitted')
    energies=[]
    for i,case in enumerate(SCENARIOS):
        state=model['scenarios'][case]
        require(state['bodies'].keys()==groups.keys(),'Body omitted from model')
        for b,subset in groups.items():
            energies.append(kinetic(subset,state['bodies'][b],i))
        energies.append(kinetic(rows,state,i))
    tests=corruption_tests(model,rows)
    receipt=dict(mci_sha256=audit['mci_sha256'],status=model['status'],inventory=counts,
                 checker_sha256=sha(__file__),counterexamples=tests,rejected=len(tests),
                 tested_energies=len(energies)*7,max_energy_residual_J=max(energies),
                 scope='Accounting and kinetic identities only. No powered, mechanical or policy qualification.')
    require(sha(root/'mci.json')==receipt['mci_sha256'],'Mass model changed while checking')
    dump(root/'verification.json',receipt)
    print(receipt['status'],counts,len(tests),'counterexamples rejected',len(energies)*7,
          'kinetic checks, max absolute error',max(energies),'J')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dir',type=Path,default=WORK)
    run(parser.parse_args().dir)

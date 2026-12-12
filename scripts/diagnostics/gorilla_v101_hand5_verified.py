"""Final dry and wet rigid-body correction from the frozen field accounting ledger."""
from __future__ import annotations

from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
import gorilla_v101_hand5_field as core
from gorilla_v101_hand5_field import (
    FIELD,PARTS,DEST as PRIOR,NEW_CAD as OLD_CAD,stamped,whole,evaluated,package,bridge,solve,
    audit_energy,legacy,frames,ledger,port_inventory,pose_record,kit_stamp,close,
)
from gorilla_v101_mass import ROOT,sha,read,dump,rel,require,tensor,reports
from gorilla_v101_hand5_verified_gk import SAVE,REPORT

VERIFIED=FIELD/'verified'
SOURCE=VERIFIED/'manifest.json'
BASE_KITS={'waist_fit','shoulder_fit','rib_fit','duct_fit'}


def frozen(pins):
    before=stamped(OLD_CAD,pins)
    master=stamped(PRIOR/'rigid.json',pins)
    audit=stamped(PRIOR/'verification.json',pins)
    require(audit['runtime_receipts']['rigid.json']==sha(PRIOR/'rigid.json'),'Parent model changed')
    require(audit['receipts']['parts.json']==sha(PRIOR/'parts.json'),'Parent accounting changed')
    require(master['source_manifest_sha256']==sha(OLD_CAD),'Parent assembly changed')
    old={}
    for x in stamped(PRIOR/'parts.json',pins):
        n=x['name']
        require(n not in old,'Repeated input '+n)
        x['com_mm']=np.asarray(x['com_mm'])
        x['unit_inertia_m2']=tensor(x['unit_inertia_m2'],n)
        old[n]=x
    require(len(old)==2087 and len(before['parts'])==1634,'Wrong source generation')
    require({n:r['body']for n,r in old.items()}==master['part_body'],'Parent assignments changed')
    close(whole(old.values()),master)
    return before,master,old


def integrate_kits(parent,target,prior,pins):
    previous={v['name']:v for v in parent['parts']}
    current={v['name']:v for v in target['parts']}
    require(len(current)==len(target['parts'])==target['summary']['part_count'],'Input IDs are not unique')
    require(target['metadata']['stance']['world_transforms_mm']==parent['metadata']['stance']['world_transforms_mm'],
            'Unexpected joint posture')
    tf=target['metadata']['stance']['world_transforms_mm']
    actual=set(current)-set(previous)
    for n,r in current.items():
        if n in actual:continue
        a=previous[n]
        if a.get('h1',{}).get('kit')!=r.get('h1',{}).get('kit')or a.get('h1',{}).get('brep_sha256')!=r.get('h1',{}).get('brep_sha256'):
            actual.add(n)
            continue
        pa=OLD_CAD.parent/a['mesh_stl'];pb=VERIFIED/r['mesh_stl']
        require(pa.samefile(pb)or sha(pa)==sha(pb),n+' geometry changed without native binding')
        for k in ('link','subassembly','com_mm','bbox_mm','mass_kg','material'):
            require(a.get(k)==r.get(k),n+' changed outside selected kits: '+k)
    active={current[n]['h1']['kit']for n in actual}
    require(BASE_KITS<=active,'Incomplete field set '+str(BASE_KITS-active))
    kits={k:kit_stamp(k,target['metadata'],pins)for k in sorted(active)}
    remove={};names={};specs=[]
    for k,kit in kits.items():
        for n in kit['removed']:
            require(n not in remove,'Retired twice '+n)
            remove[n]=k
        for n in kit['modules']:
            require(n not in names,'Repeated kit occurrence '+n)
            names[n]=k
        selection=PARTS/k/'selection.json'
        if selection.is_file():specs.extend(stamped(selection,pins).get('groups',[]))
    require(names.keys()==actual,'Unbound source modification '+str(names.keys()^actual))
    require(set(previous)-set(current)==remove.keys(),'Incomplete retirement register')
    require(not set(remove)&set(names),'Removed and replaced same occurrence')
    for n in (set(names)|set(remove))&prior.keys():
        require(prior[n]['category']=='cad' and prior[n]['allocation_fraction']==1.,n+' partial assembly credit')
    selected=ledger.select_groups(specs,current)
    require(set(selected)<=set(names),'Selection includes unrelated installed components')
    rows={n:v for n,v in prior.items()if n not in names and n not in remove}
    core.SRC=VERIFIED
    for n,k in names.items():
        r=current[n];local=kits[k]['modules'][n]
        # Assembly placement and dynamic ownership are independent. In
        # particular the pitch washer and rotating yaw seat use the arm pose.
        stem=r['link'].removesuffix('_R').removesuffix('_L')
        frame='arm' if r['subassembly'].startswith('arm_')and stem!='shoulder_pitch'else 'root'
        transforms={label:tf[frame] for label in ('arm','root','thigh')}
        rec=pose_record(r,local,transforms,k,pins)
        if n in selected:
            x=selected[n]
            require(abs(rec['mass_kg']-x['kg'][1])<1.e-5,n+' supplier group mass differs from nominal')
            rec.update(allocation_id=x['allocation_id'],allocation_fraction=x['allocation_factor'],
                       mass_range_kg=x['kg'],mass_kg=x['kg'][1],grade=x['grade'],
                       source=x['source'],basis=x['basis'])
        if n in prior:require(prior[n]['body']==rec['body'],n+' changed moving owner')
        rows[n]=rec
    require(not any(k.startswith(('waist_front_stabilizer_strut','waist_rear_spine_strut'))for k in rows),
            'Retired waist stay reappeared')
    require({'fix_waist_yaw','fix_waist_pitch'}<=rows.keys(),'Independent drive flange fasteners were removed')
    require({n for n,r in rows.items()if r['category']=='cad'}==current.keys(),'Target inventory not reconciled')
    require({n for n,r in rows.items()if r['category']!='cad'}==
            {n for n,r in prior.items()if r['category']!='cad'},'Supplementary allowances unexpectedly changed')
    return rows,names,remove


def integrate_forks(rows,prior,pins):
    audit=stamped(REPORT,pins)
    require(set(audit)=={'thigh_femoral_fork_L','thigh_femoral_fork_R'},'Both GK receipts are required')
    details={}
    for n,correction in audit.items():
        for f,d in correction['source_hashes'].items():
            require(sha(ROOT/f)==d,'Stale GK proof '+f)
            pins[f]=d
        require(rows[n]is prior[n] and prior[n]['allocation_fraction']==1.,'Fork replacement cannot be corrected twice')
        original=rows[n]
        mass=correction['mass_kg']
        factor=mass/original['mass_kg']
        require(abs(original['mass_kg']-correction['historical_kg'])<1.e-8 and 1.<factor<1.005,'Wrong fork baseline')
        new=dict(original,mass_kg=mass,mass_range_kg=factor*np.asarray(original['mass_range_kg']),
                 unit_inertia_m2=tensor(correction['unit_inertia_m2'],n),com_mm=np.asarray(correction['com_mm']),
                 native_volume_mm3=correction['volume_mm3'],basis=correction['method'],source=rel(REPORT),
                 kit='fork_integration',grade='corrected_volume',mesh_centroid_error_mm=correction['mesh_com_error_mm'],
                 mesh_relative_volume_error=correction['mesh_rel_volume_error'],mesh_reference='field/precision/neutral_display')
        new.pop('native_centroid_error_mm',None)
        new.pop('pose_error_mm',None)
        rows[n]=new
        details[n]=dict(weight_delta_kg=mass-original['mass_kg'],old_com_mm=original['com_mm'],new_com_mm=new['com_mm'],
                       corrected_inertia_com_kg_m2=new['unit_inertia_m2']*mass,old_inertia_com_kg_m2=original['unit_inertia_m2']*original['mass_kg'],
                       fine_mesh_tensor_error=correction['mesh_rel_tensor_error'])
    return details


def reconcile(old,new,names,removed):
    transactions=[]
    for n in sorted(old.keys()|new.keys()):
        orig=old.get(n);current=new.get(n)
        if not orig:action='new'
        elif not current:action='retired'
        elif orig is current:action='retained'
        elif n in names:action='replaced'
        else:action='reintegrated'
        kit=names.get(n,removed.get(n,'fork_integration' if action=='reintegrated' else 'field'))
        a=orig['mass_kg']if orig else 0.
        b=current['mass_kg']if current else 0.
        transactions.append(dict(name=n,category=(orig or current)['category'],action=action,change_source=kit,
            original_body=orig['body']if orig else '',new_body=current['body']if current else '',
            old_kg=a,new_kg=b,delta_kg=b-a))
    allocations=defaultdict(float)
    for n,r in new.items():
        ledger.ordered(r['mass_range_kg'],n)
        allocations[r['allocation_id']]+=r['allocation_fraction']
    require(all(abs(v-1)<1.e-9 for v in allocations.values()),'Group counted multiple times')
    require(len(old)+sum(int(x['action']=='new')-int(x['action']=='retired')for x in transactions)==len(new),
            'Unbalanced transactions')
    return transactions


def run():
    pins={rel(__file__):sha(__file__),rel(core.__file__):sha(core.__file__)}
    parent,master,old=frozen(pins)
    data=stamped(SOURCE,pins)
    require(data['metadata']['verified_parent']==sha(OLD_CAD),'Stale field parent')
    require(data['metadata']['stance']['world_transforms_mm']==parent['metadata']['stance']['world_transforms_mm'],
            'Changed posture requires a separate study')
    rows,names,removed=integrate_kits(parent,data,old,pins)
    fork_data=integrate_forks(rows,old,pins)
    transactions=reconcile(old,rows,names,removed)
    require(set(data['metadata']['verified_kits'])==set(names.values()),'Untracked kit')
    _,_,joints,_=legacy.old_records()
    for s in ('R','L'):joints['wrist_yaw_'+s]=master['new_yaw'][s]
    snapshot=dict(schema='gorilla_verified_static_v1',source_manifest=rel(SOURCE),
        source_manifest_sha256=sha(SOURCE),source_hashes=pins,parent_ledger_sha256=sha(PRIOR/'rigid.json'),
        new_yaw=master['new_yaw'],retired_commands=master['retired_commands'],
        axes=master['axes'],hardware_release=False,training_release=False,
        scope='Fixed five-digit pose. Wrist deviation locked. Cavity liquid retained only in wet cases. Hand auxiliary supply, final leads, bond control and strength still open.')
    results={};models={};errors=[]
    for name,key,index,mode,label in [
        ('rigid','111',1,'wet','111'),('rigid_dry','111',1,'dry','111'),
        ('rigid_light','000',0,'wet','light'),('rigid_heavy','222',2,'wet','heavy'),
        ('rigid_000','000',1,'wet','000'),('rigid_222','222',1,'wet','222')]:
        items=evaluated(rows,key,index)
        if mode=='dry':items=[r for r in items if r['category']!='field_fluid']
        solution=solve(items,joints,master)
        errors.append(audit_energy(solution,items))
        results[name]=solution
        models[name+'.json']=package(solution,snapshot,items,label,mode)
    models['rigid_111.json']=models['rigid.json']
    wet=results['rigid'];dry=results['rigid_dry']
    coolant=[r for r in rows.values()if r['category']=='field_fluid']
    require(len(coolant)==24,'Cavity count changed')
    np.testing.assert_allclose(wet['mass_kg']-dry['mass_kg'],whole(coolant)['mass_kg'],rtol=0.,atol=1.e-9)
    for k in wet['bodies']:
        if k!='torso':close(wet['bodies'][k],dry['bodies'][k])
    difference=bridge(old,rows,master,wet)
    np.testing.assert_allclose(sum(r['delta_kg']for r in transactions),wet['delta_parent_kg'],rtol=0,atol=1.e-9)
    for f,h in pins.items():require(sha(ROOT/f)==h,'Evidence drift '+f)
    for name,payload in models.items():
        tmp=SAVE/(name+'.tmp')
        dump(tmp,payload)
        tmp.replace(SAVE/name)
    print('ledger',sha(SAVE/'rigid.json'),sha(SOURCE),wet['mass_kg'],wet['com_mm'],flush=True)
    print('models',{k:round(s['mass_kg'],7)for k,s in results.items()},flush=True)
    changed=[x for x in transactions if x['category']=='cad']
    audit=dict(source_hashes=pins,output_hashes={k:sha(SAVE/k)for k in models},
               source_manifest_sha256=sha(SOURCE),parent_mass_kg=master['mass_kg'],
               actions=Counter(x['action']for x in changed),devices=port_inventory(rows),
               fork_gk=fork_data,installed_cad=len(data['parts']),previous_cad=len(parent['parts']),
               unmeshed_items=len(rows)-len(data['parts']),fluid_kg=whole(coolant)['mass_kg'],
               fluid_count=len(coolant),max_energy_error_J=max(errors),kinetic_checks=7*len(errors),
               max_native_centroid_mm=max(rows[n]['native_centroid_error_mm']for n in names),
               max_pose_error_mm=max(rows[n]['pose_error_mm']for n in names),
               max_mesh_centroid_mm=max(rows[n]['mesh_centroid_error_mm']for n in names),
               service_totals={k:sum(r['mass_kg']for r in rows.values()if r['category']==k)
                     for k in ['field_harness','field_plug','field_fan_retention']},
               retained_allowances='All prior installation strands retained. Four obsolete stays debited once. Existing waist motor flange screw budgets are separate from new keepers.')
    dump(SAVE/'audit.json',audit)
    dump(SAVE/'delta.json',difference)
    dump(SAVE/'parts.json',list(rows.values()))
    reports.write_csv(SAVE/'changes.csv',list(changed[0]),(list(r.values())for r in changed))
    reports.write_csv(SAVE/'components.csv',['name','body','category','mass_id','fraction','grade','light_kg','nominal_kg',
        'heavy_kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz','source','basis'],
        ([r['name'],r['body'],r['category'],r['allocation_id'],r['allocation_fraction'],r['grade'],
          *r['mass_range_kg'],*r['com_mm'],*reports.matrix6(r['unit_inertia_m2']*r['mass_kg']),r['source'],r['basis']]for r in rows.values()))
    reports.write_csv(SAVE/'by_body.csv',['case','body','kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz',
        'delta_kg','dx_mm','dy_mm','dz_mm','tensor_delta_frobenius_kgm2'],reports.cases_by_node(results,master))
    reports.write_csv(SAVE/'corners.csv',['scenario','kg','delta_parent_kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz'],
        ([k,v['mass_kg'],v['delta_parent_kg'],*v['com_mm'],*reports.matrix6(v['inertia_com_kg_m2'])]for k,v in results.items()))
    return results,audit,difference,transactions


if __name__=='__main__':run()

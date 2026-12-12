"""Offline readback of field accounting, including independent density and palm corners."""
from __future__ import annotations

import csv
from collections import defaultdict
from itertools import product
import numpy as np
from gorilla_v101_hand5_field import (
    DEST,ROOT,SRC,NEW_CAD,OLD_CAD,PREVIOUS,require,sha,read,dump,reports,legacy,rel,close,
    evaluated,whole,audit_energy,world_at_zero
)


def inspect():
    audit=read(DEST/'audit.json')
    for f,h in audit['source_hashes'].items():
        require(sha(ROOT/f)==h,'Source drift '+f)
    for f,h in audit['output_hashes'].items():
        require(sha(DEST/f)==h,'Output drift '+f)
    base=read(PREVIOUS/'rigid.json')
    nominal=read(DEST/'rigid.json')
    wet=read(DEST/'parts.json')
    rows={r['name']:r for r in wet}
    require(len(wet)==len(rows),'Repeated ledger row')
    with (DEST/'changes.csv').open(encoding='utf-8-sig',newline='')as f:
        transitions=list(csv.DictReader(f))
    require(len({x['name']for x in transitions})==len(transitions),'Duplicate disposition')
    names={x['name']for x in read(NEW_CAD)['parts']}
    previous_names={x['name']for x in read(OLD_CAD)['parts']}
    require(names=={r['name']for r in transitions if r['action']!='retired'},'Current CAD mismatch')
    require(previous_names=={r['name']for r in transitions if r['action']!='new'},'Parent CAD mismatch')
    require(names=={n for n,r in rows.items()if r['category']=='cad'},'A CAD item was counted twice')
    require(all((SRC/x['mesh_stl']).is_file()for x in read(NEW_CAD)['parts']),'Missing posed mesh')
    sums=defaultdict(float)
    for r in rows.values():
        r['com_mm']=np.asarray(r['com_mm'])
        r['unit_inertia_m2']=np.asarray(r['unit_inertia_m2'])
        sums[r['allocation_id']]+=r['allocation_fraction']
    require(all(abs(v-1)<1.e-9 for v in sums.values()),'Group count failure')
    require(sum(r['name']=='torso_dorsal_service_hatch'for r in wet)==1
            and rows['torso_dorsal_service_hatch']['allocation_id']=='touch_lock','Replaced panel double-counted')
    liquid=[r for r in wet if r['category']=='field_fluid']
    require(len({r['original_cavity']for r in liquid})==len(liquid)==24,'Cavity count failure')
    dry=read(DEST/'rigid_dry.json')
    require(set(dry['part_body'])==rows.keys()-{r['name']for r in liquid},'Dry/wet inventory mismatch')
    np.testing.assert_allclose(world_at_zero(nominal),world_at_zero(dry)+world_at_zero(whole(liquid)),
                               rtol=0.,atol=1.e-9)
    for k in nominal['bodies']:
        if k!='torso':require(dry['bodies'][k]==nominal['bodies'][k],k+' wrong coolant assignment')
    tested=[];err=[]
    for f in audit['output_hashes']:
        case=read(DEST/f)
        require(case['source_manifest_sha256']==sha(NEW_CAD),'Stale source in '+f)
        n=case['case']
        items=evaluated(rows,'000' if n=='light'else '222' if n=='heavy'else n,
                        0 if n=='light'else 2 if n=='heavy'else 1)
        if case['fluid_state']=='dry':items=[x for x in items if x['category']!='field_fluid']
        require({x['name']:x['body']for x in items}==case['part_body'],'Body ownership mismatch')
        require(len(case['bodies'])==49 and set(case['bodies'])==set(base['bodies']),'Body set drift')
        require(all(j.get('kind')=='fixed'and not j['motors']for j in case['new_yaw'].values()),
                'Powered wrist yaw cannot be inherited for this study')
        for k,r in case['bodies'].items():
            close(whole(x for x in items if x['body']==k),r)
        close(whole(items),case)
        err.append(audit_energy(case,items))
        tested.append(f)
    # This additional table varies only the exposed mechanical design of the
    # hand and its wrist. All other installed items stay in their central case.
    scenarios=[]; axes=read(PREVIOUS/'ledger.json')['replacement_yaw']
    joints=read(legacy.CONTRACT)['joints']
    for side in ('R','L'):joints['wrist_yaw_'+side]=axes[side]
    for combo in product('012',repeat=3):
        case=''.join(combo)
        items=evaluated(rows,case,1)
        info=whole(items)
        err.append(audit_energy(info,items))
        if case=='111':close(info,nominal)
        stats=legacy.joint_stats(items,joints,'R')
        scenarios.append([case,info['mass_kg'],*info['com_mm'],*reports.matrix6(info['inertia_com_kg_m2']),
                     *[stats[label+'_R']['rigid_axial_kgm2'] for label in ('wrist_pitch','wrist_yaw','elbow_pitch','shoulder_pitch')]])
    reports.write_csv(DEST/'palm_sensitivity.csv',['mechanical_case','wet_kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz',
        'Ixy','Ixz','Iyz','wrist_pitch_kgm2','wrist_yaw_locked_kgm2','elbow_pitch_kgm2','shoulder_pitch_kgm2'],scenarios)
    files=['audit.json','parts.json','components.csv','changes.csv','by_body.csv','delta.json','report_zh.md','corners.csv','palm_sensitivity.csv']
    result=dict(source_manifest=sha(NEW_CAD),verifier=sha(__file__),runtime_receipts=audit['output_hashes'],
                receipts={f:sha(DEST/f)for f in files},body_count=49,checked_models=len(tested),
                hand_cases=len(scenarios),kinetic_checks=len(err)*7,max_energy_error_J=max(err),
                cad=len(names),allowances=len(rows)-len(names),liquid_cavities=len(liquid),
                scope='Source and mass accounting only. No powered, mechanical or training acceptance.')
    dump(DEST/'verification.json',result)
    print('Verified',len(tested),'models,',len(scenarios),'hand cases, maximum energy difference',max(err),'J')


if __name__=='__main__':inspect()

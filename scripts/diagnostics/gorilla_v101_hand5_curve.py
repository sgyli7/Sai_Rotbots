"""Rebind the five-finger study to curved service covers, femora and pelvis.

The earlier ledger and its script fingerprints remain intact. Only the seven
changed bodies are re-integrated, using the new named BReps and their transforms.
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import numpy as np
import trimesh
from scipy.spatial import cKDTree
import build123d as bd
from gorilla_v101_mass import ROOT,sha,read,dump,rel,require,frames,reports,rollup
from gorilla_v101_mass_step import properties
from gorilla_v101_hand5_mass import X,legacy,FIT as BASE,OUT as PREVIOUS

CURVE=X/'hand5/curve'
OUT=X/'hand5/mass_curve'
KITS={'hatch_thigh':18,'hatch_forearm':14,'hatch_upper':18,'femoral':4,'pelvis':2}
CHANGED=('pelvis',)+tuple(stem+'_'+s for stem in ('thigh','forearm','upper_arm')for s in ('L','R'))


def parent_ledger():
    ref=read(PREVIOUS/'ledger.json')
    for r in ref['structural_updates']+ref['distal']+ref['wrist_parts']:
        for field in ('com_mm','unit_inertia_m2'):
            r[field]=np.asarray(r[field])
    return ref


def world_at_zero(state):
    c=np.asarray(state['com_mm'])*1.e-3
    return np.asarray(state['inertia_com_kg_m2'])+state['mass_kg']*((c@c)*np.eye(3)-np.outer(c,c))


def close(left,right):
    for k in ('mass_kg','com_mm','inertia_com_kg_m2'):
        np.testing.assert_allclose(left[k],right[k],atol=2.e-9,rtol=0.)


def validate_geometry(data,update,old_kits,kits,pins):
    before={r['name']:r for r in data['parts']}
    after={r['name']:r for r in update['parts']}
    require(len(before)==len(after)==len(data['parts'])==len(update['parts'])==1583,'Occurrence inventory changed')
    require(before.keys()==after.keys(),'Occurrence names differ')
    require(data['metadata']['stance']==update['metadata']['stance'],'Stance changed')
    require(update['metadata']['service_parent']==sha(BASE/'manifest.json'),'Wrong five-digit parent')
    names={n for kit in kits.values()for n in kit['modules']}
    require(set(old_kits)==names and len(names)==56,'Expected 56 in-place replacements')
    for key,count in KITS.items():
        kit=kits[key]
        require(len(kit['modules'])==count and not kit['removed'],key+' inventory mismatch')
        require(set(kit['modules'])=={n for n,rec in old_kits.items()if rec['basis']==key},key+' membership changed')
    unchanged=0; changed=[]
    for n,r in after.items():
        file=CURVE/r['mesh_stl']
        orig=BASE/before[n]['mesh_stl']
        if n not in old_kits:
            for field in ('name','link','subassembly','bbox_mm','com_mm','mass_kg','material'):
                require(r.get(field)==before[n].get(field),f'{n}: changed {field}')
            require(orig.samefile(file)or sha(orig)==sha(file),n+' geometry changed outside the hatch')
            unchanged+=1
        else:
            pins[rel(file)]=sha(file)
            if pins[rel(file)]!=sha(orig):changed.append(n)
            require(frames.body_for(r)==old_kits[n]['body']in CHANGED,n+' wrong owner')
    require(unchanged==1527 and changed,'No valid curve replacement')
    return after,changed


def new_records(key,kit,after,transform,pins):
    result=[]
    R=transform[:3,:3]
    for n,r in kit['modules'].items():
        file=X/'parts'/(key+'_curve')/(n+'.brep')
        pins[rel(file)]=sha(file)
        require(pins[rel(file)]==r['h1']['brep_sha256']==after[n]['h1']['brep_sha256'],'BRep identity mismatch '+n)
        native=properties(bd.import_brep(file).wrapped)
        np.testing.assert_allclose(native['volume_mm3'],r['volume_mm3'],rtol=1.e-5,atol=.006)
        center=R@native['com_mm']+transform[:3,3]
        unit=R@native['unit_inertia_m2']@R.T
        np.testing.assert_allclose(center,after[n]['com_mm'],atol=.03,rtol=0.)
        np.testing.assert_allclose(after[n]['mass_kg'],r['mass_kg'],atol=1.e-8,rtol=0.)
        mesh=trimesh.load_mesh(CURVE/after[n]['mesh_stl'])
        np.testing.assert_allclose(mesh.bounds,after[n]['bbox_mm'],atol=.002,rtol=0.)
        # A thin curved wall's faceted COM can drift markedly even when the
        # assembly transform is exact. Check the actual posed source vertices,
        # keeping the separate 0.03 mm CAD-to-native centroid test above.
        neutral=file.with_suffix('.stl')
        pins[rel(neutral)]=sha(neutral)
        require(pins[rel(neutral)]==r['h1']['stl_sha256'],n+' neutral tessellation drift')
        source=trimesh.load_mesh(neutral)
        points=source.vertices@R.T+transform[:3,3]
        pose_error=max(cKDTree(points).query(mesh.vertices)[0].max(),
                       cKDTree(mesh.vertices).query(points)[0].max())
        require(mesh.is_volume and len(mesh.faces)==len(source.faces) and pose_error<.001,
                n+' changed visual topology or misplaced mesh')
        dc=float(np.linalg.norm(mesh.center_mass-center))
        dv=float(abs(mesh.volume/native['volume_mm3']-1))
        require(dv<.025 and np.linalg.norm(mesh.center_mass-(R@source.center_mass+transform[:3,3]))<.005,
                n+' unexpected tessellation drift in pose')
        result.append(legacy.raw(n,frames.body_for(r),r['mass_kg'],center,unit,key+'_curve',
            mesh_pose_error_mm=pose_error,mesh_centroid_error_mm=dc,mesh_relative_volume_error=dv,
            native_centroid_error_mm=float(np.linalg.norm(center-after[n]['com_mm']))))
    return result


def compare_case(state,prior,actual,old_parts,new_parts,rows,joints):
    updated=copy.deepcopy(state)
    for k in CHANGED:
        close(state['bodies'][k],prior[k])
        updated['bodies'][k]=actual[k]
    total=rollup((r['mass_kg'],r['com_mm'],np.asarray(r['inertia_com_kg_m2']))for r in updated['bodies'].values())
    old=legacy.combined(old_parts)
    new=legacy.combined(new_parts)
    # Independent first moment and full tensor about a fixed origin.
    mass=state['mass_kg']-old['mass_kg']+new['mass_kg']
    moment=state['mass_kg']*np.array(state['com_mm'])-old['mass_kg']*old['com_mm']+new['mass_kg']*new['com_mm']
    np.testing.assert_allclose(mass,total['mass_kg'],rtol=0,atol=1.e-8)
    np.testing.assert_allclose(moment/mass,total['com_mm'],rtol=0,atol=1.e-8)
    err=np.max(abs(world_at_zero(state)-world_at_zero(old)+world_at_zero(new)-world_at_zero(total)))
    require(err<1.e-8,'Fixed-origin inertia check failed')
    updated.update(**total,delta_kg=state['delta_kg']+total['mass_kg']-state['mass_kg'],
                   delta_com_mm=np.array(state['delta_com_mm'])+total['com_mm']-state['com_mm'])
    require(all(v==state['bodies'][k] for k,v in updated['bodies'].items()if k not in CHANGED),'Unexpected body drift')
    updated['joints']={k:v for side in ('R','L')for k,v in legacy.joint_stats(rows,joints,side).items()}
    close(total,legacy.combined(rows))
    return updated,err


def run():
    data=read(BASE/'manifest.json')
    update=read(CURVE/'manifest.json')
    ref=parent_ledger()
    previous=read(PREVIOUS/'rigid.json')
    require(previous['source_manifest_sha256']==sha(BASE/'manifest.json'),'Baseline changed')
    pins=dict(ref['source_hashes'])
    for f,h in pins.items():require(sha(ROOT/f)==h,'Pinned input drift '+f)
    for f in [Path(__file__),CURVE/'manifest.json',PREVIOUS/'ledger.json',
              PREVIOUS/'rigid.json',PREVIOUS/'corners.json']:
        pins[rel(f)]=sha(f)
    meta=update['metadata']['details']
    kits={}
    signatures={}
    for key in KITS:
        path=X/'parts'/(key+'_curve')/'index.json'
        pins[rel(path)]=sha(path)
        signatures[key+'_curve']=pins[rel(path)]
        require(meta[key+'_curve']['sha256']==pins[rel(path)],key+' source revision changed')
        kits[key]=read(path)
    original,_,joints,_=legacy.old_records()
    old_parts=[r for r in ref['structural_updates']if r['basis']in KITS]
    special=set()
    for key in ('femoral','pelvis'):
        for n in kits[key]['modules']:
            require(n not in ref['retired']and n not in ref['superseded']and original[n]['allocation_fraction']==1.,
                    n+' would double-debit a predecessor')
            old_parts.append(dict(original[n],basis=key))
            special.add(n)
    require(set(kits['femoral']['modules'])=={n+'_'+s for n in ('thigh_femoral_fork','thigh_cooling_inlet')
                                                 for s in ('L','R')},'Unexpected femoral part')
    by_name={r['name']:r for r in old_parts}
    after,changed=validate_geometry(data,update,by_name,kits,pins)
    tf=update['metadata']['stance']['world_transforms_mm']
    new_parts=[];deltas={}
    for key,kit in kits.items():
        transform=np.asarray(tf['thigh'if key in ('hatch_thigh','femoral')else 'root' if key=='pelvis'else 'arm'])
        records=new_records(key,kit,after,transform,pins)
        deltas[key]=sum(x['mass_kg']-by_name[x['name']]['mass_kg']for x in records)
        ref['fixed_delta_kg'][key]=ref['fixed_delta_kg'].get(key,0.)+deltas[key]
        new_parts.extend(records)
    ref['superseded']=sorted(set(ref['superseded'])|special)
    for side in ('R','L'):
        joints['wrist_yaw_'+side]=ref['replacement_yaw'][side]
    retained=[r for n,r in original.items()if n not in ref['retired']and n not in ref['superseded']]
    retained.extend(r for r in ref['structural_updates']if r['basis']=='U2')
    before={}; actual={}
    for k in CHANGED:
        carried=[x for x in retained if x['body']==k]
        before[k]=legacy.combined(carried+[x for x in old_parts if x['body']==k])
        actual[k]=legacy.combined(carried+[x for x in new_parts if x['body']==k])
    delta=sum(r['mass_kg']for r in new_parts)-sum(r['mass_kg']for r in old_parts)
    ref['structural_updates']=[r for r in ref['structural_updates']if r['basis']not in KITS]+new_parts
    fixed={s:dict(**{k:d[k] for k in ('axis_cad','anchor_cad_mm','parent','body')},
                  kind='fixed',motors=[],armature=0.)for s,d in ref['replacement_yaw'].items()}
    ref['replacement_yaw']=fixed
    ref.update(source_hashes=pins,source_manifest_sha256=sha(CURVE/'manifest.json'),
               curve_replacements=list(by_name),changed_meshes=changed,curve_delta_kg=delta,delta_by_kit=deltas)
    prior=read(PREVIOUS/'corners.json')
    cases={};errors=[]
    for name,state in prior.items():
        i,j,k=map(int,name)
        rows=retained+new_parts+[dict(r,mass_kg=r['range_kg'][k])for r in ref['wrist_parts']]
        rows.extend(dict(r,mass_kg=r['scenarios_kg'][i][j])for r in ref['distal'])
        require({r['name']:r['body']for r in rows}==previous['part_body'] and len(rows)==len(previous['part_body']),
                'Changed mass ownership')
        cases[name],err=compare_case(state,before,actual,old_parts,new_parts,rows,joints)
        errors.append(err)
    require(len(cases)==27 and len(previous['bodies'])==49,'Scenario or body inventory drift')
    # Split the total COM displacement into exact, additive first-moment
    # contributions at the previous centroid. A changed shell can move the
    # centroid even if the new mass happens to equal the old mass.
    initial=np.asarray(previous['com_mm'])
    contributions={}
    for key in KITS:
        moments=[r['mass_kg']*(r['com_mm']-initial)-by_name[r['name']]['mass_kg']*
                 (by_name[r['name']]['com_mm']-initial)
                 for r in new_parts if r['basis']==key+'_curve']
        contributions[key]=sum(moments)/cases['111']['mass_kg']
    np.testing.assert_allclose(sum(contributions.values()),cases['111']['com_mm']-initial,atol=1.e-9,rtol=0.)
    for f,h in pins.items():require(sha(ROOT/f)==h,'Source changed during rebind '+f)
    OUT.mkdir(exist_ok=True,parents=True)
    dump(OUT/'ledger.json',ref)
    dump(OUT/'corners.json',cases)
    reports.write_csv(OUT/'curve_parts.csv',
        ['name','body','group','previous_kg','replacement_kg','delta_kg','x_mm','y_mm','z_mm','mesh_bytes_changed'],
        ([r['name'],r['body'],r['basis'],by_name[r['name']]['mass_kg'],r['mass_kg'],
          r['mass_kg']-by_name[r['name']]['mass_kg'],*r['com_mm'],r['name']in changed]for r in new_parts))
    for key in ('000','111','222'):
        package=copy.deepcopy(previous)
        package.update(cases[key])
        package.update(source_manifest_sha256=ref['source_manifest_sha256'],source_hashes=pins,new_yaw=fixed,
                       curve_delta_kg=delta)
        dump(OUT/('rigid_'+key+'.json'),package)
    reports.write_csv(OUT/'corners.csv',['scenario','kg','delta_kg','x_mm','y_mm','z_mm','both_wrist_kg','both_distal_kg',
        'right_wrist_pitch_kgm2','right_wrist_yaw_kgm2','right_elbow_kgm2','right_shoulder_kgm2'],
        ([key,v['mass_kg'],v['delta_kg'],*v['com_mm'],v['wrist_kg'],v['fingers_kg'],
          *[v['joints'][j+'_R']['rigid_axial_kgm2'] for j in ('wrist_pitch','wrist_yaw','elbow_pitch','shoulder_pitch')]]
         for key,v in cases.items()))
    proof=dict(changed_bodies=CHANGED,unchanged_bodies=42,changed_meshes=changed,
               replacement_kit_sha256=signatures,old_kit_matches=56,delta_by_kit=deltas,
               unchanged_outside_kit=1527,max_origin_residual_kgm2=max(errors),
               before=before,after=actual,delta_kg=delta,delta_com_mm=cases['111']['com_mm']-initial,
               contribution_to_middle_com_shift_mm=contributions,replacement_source=sha(CURVE/'manifest.json'))
    proof['mesh_com_over_half_mm']={r['name']:r['mesh_centroid_error_mm']for r in new_parts
                                   if r['mesh_centroid_error_mm']>.5}
    for metric in ('mesh_pose_error_mm','mesh_centroid_error_mm','mesh_relative_volume_error','native_centroid_error_mm'):
        proof['max_'+metric]=max(r[metric]for r in new_parts)
    dump(OUT/'curve_delta.json',proof)
    tmp=OUT/'rigid.json.tmp'
    tmp.write_bytes((OUT/'rigid_111.json').read_bytes())
    tmp.replace(OUT/'rigid.json')
    print('curve',delta,sha(OUT/'rigid.json'),proof['replacement_source'],flush=True)
    for n in ('000','111','222'):print(n,cases[n]['mass_kg'],cases[n]['com_mm'])
    # Same energy, ownership and count review, with the target directory
    # rebound only in this process. No changes to the earlier files.
    import gorilla_v101_hand5_report as reviewer
    reviewer.OUT=OUT
    reviewer.FIT=CURVE
    reviewer.run()
    note=OUT/'report_zh.md'
    text=note.read_text().replace('new_yaw 只采用更新后的轴线与中心，其余字段保留 C 的来源信息，不表示已获得驱动能力。',
        'new_yaw 按新腕座的轴线与中心记录固定关节。').replace('## 同姿态比较',
        f'本次复核 56 个同名件，其中 {len(changed)} 件的网格文件发生变化。相对前一版黑色五指手，净质量变化 {delta*1000:+.2f} g。'
        f'大腿盖 {deltas["hatch_thigh"]*1000:+.2f} g，前臂盖 {deltas["hatch_forearm"]*1000:+.2f} g，上臂盖 {deltas["hatch_upper"]*1000:+.2f} g。'
        f'大腿骨与风口 {deltas["femoral"]*1000:+.2f} g，骨盆 {deltas["pelvis"]*1000:+.2f} g。'
        '其他 42 个刚体的质量、质心和全张量保持不变。逐件处置见 curve_parts.csv，质心变化分解见 curve_delta.json。\n\n'
        f"曲面件网格积分与原生实体质心最大差 {proof['max_mesh_centroid_error_mm']:.4f} mm，超过 0.5 mm 的有 {len(proof['mesh_com_over_half_mm'])} 件。"
        f"逐顶点检查装配变换最大误差为 {proof['max_mesh_pose_error_mm']:.5f} mm，"
        f"原生实体积分与装配质量基准质心最大差 {proof['max_native_centroid_error_mm']:.5f} mm。质量与惯量采用原生体积分。\n\n## 同姿态比较")
    note.write_text(text.replace('依次运行 `.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_mass.py` 和 `.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_report.py`',
        '保留原始质量账后运行 `.venv/bin/python -B scripts/diagnostics/gorilla_v101_hand5_curve.py --curve`'),encoding='utf-8')
    check=read(OUT/'verification.json')
    check.update(assumption='Rigid hands with fixed deviation. Pivot only, no motor credit.',
                 curve_delta_sha256=sha(OUT/'curve_delta.json'),integrator_sha256=sha(__file__))
    dump(OUT/'verification.json',check)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--curve',action='store_true',required=True)
    parser.parse_args()
    run()

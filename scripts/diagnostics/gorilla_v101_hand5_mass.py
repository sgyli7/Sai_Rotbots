"""Large five-digit design, static mass sensitivity only. Frozen revision C inputs.
No scaled supplier mass, actuator rating, verified fit, or training contract.
"""
from pathlib import Path
import copy
import math
from itertools import product
import numpy as np
import trimesh
import build123d as bd
from gorilla_v101_mass import ROOT,sha,read,dump,rel,require,tensor,frames,reports,rollup
from gorilla_v101_mass_step import properties
import gorilla_v101_hand_mass as legacy

X=legacy.V
FIT=X/'hand5/fit'
OUT=X/'hand5/mass'
NAMES=('light','middle','heavy')
KITS=['hatch_upper','hatch_forearm','hatch_thigh']
SIDES=('R','L')
LEVELS={
    'palm_wall_mm':[1.8,2.4,3.0],
    'digit_wall_mm':[1.2,1.8,2.4],
    'digit_drive_diameter_ratio':[.55,.70,.85],
    'digit_drive_length_ratio':[.55,.80,1.0],
    'palm_service_fraction':[.08,.14,.22],
    'tip_fraction':[.50,.70,.90],
}
MATERIAL={
    'pitch_lug':['alu','alu','titanium_satin'],
    'pitch_bush':['gf','bronze_bushing','bronze_bushing'],
    'trunnion':['titanium_satin','steel','steel'],
    'clevis':['alu','alu','titanium_satin'],
    'pitch_return':['gf','alu','alu'],
    'cuff':['gf','gf','alu'],
    'dorsal_carrier':['gf','gf','alu'],
    'dorsal_support':['alu','alu','alu'],
    'dorsal_pcb':['fr4']*3,
    'dorsal_io':['nylon','fr4','alu'],
    'dorsal_hatch':['nylon','gf','alu'],
    'service_key':['alu','bronze_bushing','bronze_bushing'],
}


def geom_world(shape,T):
    R=T[:3,:3]
    np.testing.assert_allclose(R.T@R,np.eye(3),atol=1.e-10,rtol=0.)
    return (R@shape['com_mm']+T[:3,3],R@shape['unit_inertia_m2']@R.T)


def make_wrist(info,mat,dens,table,joints,pins):
    rows=[]; specs={}
    require(set(info['components'])==set(MATERIAL),'Wrist inventory changed')
    for key in MATERIAL:
        f=FIT/'native'/(key+'.brep')
        pins[rel(f)]=sha(f)
        native=properties(bd.import_brep(f).wrapped)
        req=info['components'][key]
        np.testing.assert_allclose(native['volume_mm3'],req['volume_mm3'],atol=.006,rtol=1.e-5)
        np.testing.assert_allclose(native['com_mm'],req['com_mm'],atol=.03,rtol=0.)
        specs[key]=native
    for s in SIDES:
        T=mat[s]@np.diag([-1. if s=='L'else 1.,1.,1.,1.])
        origin=T[:3,:3]@info['pivot']+T[:3,3]
        direction=T[:3,:3]@info['new_axis']
        parent=joints['wrist_yaw_'+s]
        # Keep the direction consistent with the C positive joint convention.
        if direction@np.array(parent['axis_cad'])<0:direction=-direction
        parent.update(axis_cad=direction,anchor_cad_mm=origin)
        for key,source in MATERIAL.items():
            n='dg_'+key+'_'+s
            shape=specs[key]
            body=('wrist_pitch_' if key.startswith('pitch_')else 'hand_')+s
            center,unit=geom_world(shape,T)
            limits=np.array([dens[m]*shape['volume_mm3']*1.e-9 for m in source])
            r=legacy.raw(n,body,limits[1],center,unit,'native_wrist',range_kg=limits,
                         assumed_materials=source,volume_mm3=shape['volume_mm3'])
            stl=FIT/table[n]['mesh_stl']
            pins[rel(stl)]=sha(stl)
            mesh=trimesh.load_mesh(stl)
            np.testing.assert_allclose(mesh.bounds,table[n]['bbox_mm'],atol=.002,rtol=0.)
            require(abs(mesh.volume/shape['volume_mm3']-1)<.025,n+' native and visual volume disagree')
            require(np.linalg.norm(mesh.center_mass-center)<.5,n+' wrist pose mismatch')
            rows.append(r)
    return rows


def fingers(table,dens,pins):
    result=[]
    for n,r in table.items():
        if not n.startswith('dg_link_'):continue
        require('mount'not in n,n+' obsolete flange')
        file=FIT/r['mesh_stl']
        pins[rel(file)]=sha(file)
        mesh=trimesh.load_mesh(file)
        np.testing.assert_allclose(mesh.bounds,r['bbox_mm'],atol=.002,rtol=0.)
        state='closed_visual'if mesh.is_volume else 'hull_of_open_visual'
        # One palm has a non-manifold visual seam. Use the same enclosed
        # reference on both palms so tessellation cannot move the whole COM.
        if n.startswith('dg_link_palm_'):state='paired_palm_hull'
        if state!='closed_visual':mesh=mesh.convex_hull
        require(mesh.is_volume,n+' invalid section')
        extent=np.sort(mesh.bounding_box_oriented.primitive.extents)
        volume=mesh.volume
        unit=mesh.moment_inertia/volume*1.e-6
        sector='palm'if n.startswith(('dg_link_base_','dg_link_palm_'))else 'tip' if '_tip_'in n else 'digit'
        mass=np.zeros((3,3));terms=[]
        for i,j in product(range(3),repeat=2):
            # A homothetic box fraction represents an assumed hollow casing.
            # The equivalent stroke is independent of the mechanical gearing.
            skin=0.;fill=0.
            if sector=='tip':
                fill=volume*LEVELS['tip_fraction'][i]
                skin_material='elastomer';inside_material='elastomer'
            else:
                thickness=LEVELS[sector+'_wall_mm'][i]
                require(extent.min()>2*thickness,'Wall budget exceeds local section')
                skin=volume*(1-np.prod(1.-2*thickness/extent))
                skin_material=('gf','alu','alu')[i]
                if sector=='palm':
                    # Aggregate board, cabling, coupling and structural web allowance.
                    # Excludes external wrist, rear PCB and 20 joint-drive proxies.
                    fill=(volume-skin)*LEVELS['palm_service_fraction'][j]
                    inside_material=('fr4','alu','titanium_satin')[j]
                else:
                    # One virtual cylindrical drive envelope per bending link.
                    bore=extent.min()-2*thickness
                    diameter=bore*LEVELS['digit_drive_diameter_ratio'][j]
                    length=bore*LEVELS['digit_drive_length_ratio'][j]
                    fill=math.pi*diameter**2/4*length
                    inside_material='actuator_core'
            require(skin+fill<=volume and fill>0,n+' screen overfill')
            mass[i,j]=(skin*dens[skin_material]+fill*dens[inside_material])*1e-9
            terms.append(dict(structure=i,mechanism=j,wall_mm3=skin,fill_mm3=fill,
                              skin_material=skin_material,content_material=inside_material,
                              equivalent_fill_kg=fill*dens[inside_material]*1.e-9))
        result.append(legacy.raw(n,'hand_'+n[-1],mass[1,1],mesh.center_mass,unit,sector,
                       scenarios_kg=mass,volume_mm3=volume,oriented_edges_mm=extent,
                       geometry=state,terms=terms))
    for s in SIDES:
        require(CounterLocal(result,s)=={'palm':2,'digit':20,'tip':5},'Hand inventory changed')
    return result


def CounterLocal(rows,s):
    from collections import Counter
    return dict(Counter(r['basis']for r in rows if r['name'].endswith('_'+s)))


def run():
    OUT.mkdir(exist_ok=True,parents=True)
    master=read(FIT/'manifest.json')
    parts={r['name']:r for r in master['parts']}
    meta=master['metadata']
    info=meta['details']
    wrist=info['wrist_trial']
    require(wrist['distal_scale']==1.37 and wrist['mode']=='large','Expected large five-digit study')
    require(sha(legacy.CAD)==meta['source_sha256'],'Parent mismatch')
    pins={rel(f):sha(f)for f in [FIT/'manifest.json',FIT/'wrist.step',legacy.CAD,legacy.CONTRACT,
          legacy.B/'mci.json',legacy.B/'parts.json',Path(__file__),Path(legacy.__file__)]}
    dens={n:m['density_kg_m3']for n,m in read(legacy.CAD)['materials'].items()}
    old,debits,original,baseline=legacy.old_records()
    joints=copy.deepcopy(original)
    for s in SIDES:
        debits['wrist_ivory_spline_collar_'+s]=dict(side=s,reason='spline collar deleted in five-digit wrist')
    old_cad={k for k,r in old.items()if r['category']=='cad'}
    require(old_cad-parts.keys()=={k for k in debits if old[k]['category']=='cad'},'Retirement mismatch')
    require(len(debits)==112 and len(old_cad-parts.keys())==92,'Unexpected C removal count')
    tf=meta['stance']['world_transforms_mm']
    arm=np.asarray(tf['arm'])
    matrices={s:arm@np.array(info['mount_in_arm_frame'][s]) for s in SIDES}
    covers,cover_records,receipts=legacy.covers(KITS,parts)
    pins.update(receipts)
    for k in KITS:
        require(sha(X/'parts'/k/'index.json')==info[k]['sha256'],'Hatch digest mismatch')
    u2=X/'parts/wrist_forearm'
    pins[rel(u2/'index.json')]=sha(u2/'index.json')
    require(pins[rel(u2/'index.json')]==info['wrist_forearm']['sha256'],'Changed U2')
    revised=[]
    for n,r in read(u2/'index.json')['modules'].items():
        f=u2/(n+'.brep')
        require(sha(f)==r['h1']['brep_sha256']==parts[n]['h1']['brep_sha256'],'Changed wrist bone')
        pins[rel(f)]=sha(f)
        prop=properties(bd.import_brep(f).wrapped)
        center,unit=geom_world(prop,arm)
        np.testing.assert_allclose(center,parts[n]['com_mm'],atol=.03,rtol=0.)
        np.testing.assert_allclose(prop['volume_mm3'],r['volume_mm3'],rtol=1.e-5,atol=.01)
        revised.append(legacy.raw(n,frames.body_for(r),r['mass_kg'],center,unit,'U2'))
    require(len(revised)==2,'U2 pair missing')
    updates=covers+revised
    replaced=old.keys()&{r['name']for r in updates}
    require(len(replaced)==10 and not replaced&debits.keys(),'Old hatch and bone duplicate')
    require(all(old[n]['allocation_fraction']==1 for n in replaced),'Ambiguous group split')
    carried=[r for k,r in old.items() if k not in debits and k not in replaced]+updates
    wrist_parts=make_wrist(wrist,matrices,dens,parts,joints,pins)
    digits=fingers(parts,dens,pins)
    def total(rows):return sum(r['mass_kg']for r in rows)
    costs=dict(retired_cad=-total(old[n]for n in debits if n in old_cad),
               retired_installation=-total(old[n]for n in debits if n not in old_cad))
    for group in [*KITS,'U2']:
        chosen=[v for v in updates if v['basis']==group]
        costs[group]=total(chosen)-total(old[v['name']]for v in chosen if v['name']in replaced)
    assignments={r['name']:r['body']for r in carried+wrist_parts+digits}
    reserves=[r['name']for r in carried if r.get('category','cad')!='cad']
    require(len(assignments)==len(carried+wrist_parts+digits) and assignments.keys()-set(reserves)==parts.keys(),
            'Unexpected duplicates, hidden parts, or missing CAD')
    require(len(parts)==len(master['parts'])==1583 and len(reserves)==397,'Geometry inventory mismatch')
    cases={}
    c_angles={k:v for s in SIDES for k,v in legacy.joint_stats(list(old.values()),original,s).items()}
    def compute(i,j,k):
        hand=[dict(x,mass_kg=x['scenarios_kg'][i,j])for x in digits]
        base=[dict(x,mass_kg=x['range_kg'][k])for x in wrist_parts]
        all_items=carried+hand+base
        by={b:[]for b in baseline['bodies']if not b.startswith('grip_')}
        for r in all_items:by[r['body']].append(r)
        bodies={b:legacy.combined(rows)for b,rows in by.items()}
        whole=rollup((r['mass_kg'],r['com_mm'],r['inertia_com_kg_m2'])for r in bodies.values())
        direct=legacy.combined(all_items)
        for field in whole:np.testing.assert_allclose(whole[field],direct[field],atol=1e-9,rtol=0.)
        delta=whole['mass_kg']-baseline['mass_kg']
        np.testing.assert_allclose(delta,sum(costs.values())+total(base)+total(hand),atol=1e-9,rtol=0.)
        projected={name:v for s in SIDES for name,v in legacy.joint_stats(all_items,joints,s).items()}
        return dict(**whole,bodies=bodies,delta_kg=delta,delta_com_mm=whole['com_mm']-baseline['com_mm'],
                    joints=projected,structure=i,mechanism=j,wrist=k,
                    fingers_kg=total(hand),wrist_kg=total(base),
                    per_side={s:{tag:total(r for r in hand+base if r['name'].endswith('_'+s)and r['basis']==tag)
                            for tag in ('palm','digit','tip','native_wrist')}for s in SIDES})
    for i,j,k in product(range(3),repeat=3):
        cases[str(i)+str(j)+str(k)]=compute(i,j,k)
    for f,d in pins.items():require(sha(ROOT/f)==d,'Source changed '+f)
    proof=dict(source_hashes=pins,source_manifest_sha256=sha(FIT/'manifest.json'),
        parent_ledger_sha256=sha(legacy.B/'mci.json'),retired=debits,superseded=sorted(replaced),
        fixed_delta_kg=costs,design_levels=LEVELS,material_kg_m3={k:dens[k]for k in
            ['alu','steel','gf','nylon','fr4','bronze_bushing','titanium_satin','actuator_core','elastomer']},
        structural_updates=updates,wrist_parts=wrist_parts,distal=digits,
        old_axes=c_angles,replacement_yaw={s:joints['wrist_yaw_'+s]for s in SIDES},
        scope='Static geometry sensitivity only. All larger distal-link masses are independent scenario assumptions.',
        excluded=['Old DG4 adapter','Source mount','Replacement drive cables and power hardware',
                  'New sensor transport, cooling and attachment overhead beyond represented solids'])
    dump(OUT/'ledger.json',proof)
    dump(OUT/'corners.json',cases)
    for key in ('000','111','222'):
        result=cases[key]
        dump(OUT/('rigid_'+key+'.json'),dict(**result,schema='hand5_fixed_pose_review',part_body=assignments,
             reserve_ids=reserves,source_hashes=pins,source_manifest_sha256=proof['source_manifest_sha256'],
             new_yaw=proof['replacement_yaw'],retired_commands=['grip_L','grip_R'],
             axes='XYZ posed CAD world mm, inertia at each COM kg m². No reflected inertia.',
             hardware_release=False,training_release=False,scope=proof['scope']))
        print(key,result['mass_kg'],result['com_mm'],result['wrist_kg'],result['fingers_kg'],result['joints']['wrist_pitch_R']['rigid_axial_kgm2'])
    print(costs)
    reports.write_csv(OUT/'corners.csv',['scenario','kg','delta_kg','x_mm','y_mm','z_mm','both_wrist_kg','both_distal_kg',
        'right_wrist_pitch_kgm2','right_wrist_yaw_kgm2','right_elbow_kgm2','right_shoulder_kgm2'],
        ([key,v['mass_kg'],v['delta_kg'],*v['com_mm'],v['wrist_kg'],v['fingers_kg'],
          *[v['joints'][j+'_R']['rigid_axial_kgm2'] for j in ('wrist_pitch','wrist_yaw','elbow_pitch','shoulder_pitch')]]
         for key,v in cases.items()))
    (OUT/'rigid.json').write_bytes((OUT/'rigid_111.json').read_bytes())
    return proof,cases,baseline


if __name__=='__main__':run()

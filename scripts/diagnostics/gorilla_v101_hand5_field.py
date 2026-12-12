"""Reconcile each hardware change against the solved curved five-finger parent.

Build a dry model first. Add only the current liquid team's cavity data to
the wet model. All moments are central, world-oriented and in kg m².
"""
from __future__ import annotations

import argparse
from collections import Counter,defaultdict
from pathlib import Path
import copy
import math
import re
import numpy as np
from scipy.spatial import cKDTree
import build123d as bd
import trimesh

from gorilla_v101_mass import ROOT,require,rel,read,dump,sha,tensor,rollup,frames,ledger,reports,default_mass
from gorilla_v101_mass_step import properties
from gorilla_v101_mass_services import axes
from gorilla_v101_hand5_mass import legacy, X
from gorilla_v101_hand5_curve import CURVE as PARENT,OUT as PREVIOUS,close,world_at_zero

FIELD=X/'field'
SRC=FIELD/'posed'
DEST=FIELD/'mass'
FLUID=X/'coolant_work/fluid.json'
PARTS=X/'parts'
OLD_CAD=PARENT/'manifest.json'
NEW_CAD=SRC/'manifest.json'
LABELS=('light','nominal','heavy')
SIDES=('L','R')


def stamped(f,pins):
    digest=sha(f)
    require(pins.get(rel(f),digest)==digest,'Source changed '+rel(f))
    pins[rel(f)]=digest
    return read(f)


def whole(rows):
    return rollup((x['mass_kg'],x['com_mm'],x['unit_inertia_m2']*x['mass_kg'])for x in rows)


def source_rows(pins):
    master=stamped(PREVIOUS/'rigid.json',pins)
    parent=stamped(OLD_CAD,pins)
    proof=stamped(PREVIOUS/'ledger.json',pins)
    require(master['source_manifest_sha256']==sha(OLD_CAD)==proof['source_manifest_sha256'],'Parent identity changed')
    c,_,joints,_=legacy.old_records()
    items=stamped(legacy.B/'parts.json',pins)
    roles={r['name']:r for r in items}
    prior={n:r for n,r in c.items()if n not in proof['retired']and n not in proof['superseded']}
    for n,r in prior.items():
        r['grade']=roles[n]['grade']
        r['source']=roles[n]['source']
    for group in ('structural_updates','distal','wrist_parts'):
        for original in proof[group]:
            r=original.copy()
            n=r['name']
            require(n not in prior,n+' duplicated in parent')
            r['unit_inertia_m2']=tensor(r['unit_inertia_m2'],n)
            r['com_mm']=np.asarray(r['com_mm'])
            if group=='distal':
                limits=np.diag(np.asarray(r['scenarios_kg']))
            elif group=='wrist_parts':
                limits=r['range_kg']
            else:
                limits=[.95*r['mass_kg'],r['mass_kg'],1.05*r['mass_kg']]
            r.update(mass_range_kg=limits,category='cad',allocation_id=n,allocation_fraction=1.,
                     grade=group,source=rel(PREVIOUS/'ledger.json'))
            prior[n]=r
    for s in SIDES:joints['wrist_yaw_'+s]=master['new_yaw'][s]
    require({n:r['body']for n,r in prior.items()}==master['part_body'],'Parent rigid owners drifted')
    require(len(prior)==1980 and len(master['reserve_ids'])==397,'Parent bookkeeping is incomplete')
    require({r['name']for r in parent['parts']}=={n for n,r in prior.items()if r['category']=='cad'},'Parent inventory drift')
    close(whole(prior.values()),master)
    for k,rec in master['bodies'].items():
        close(whole(r for r in prior.values()if r['body']==k),rec)
    return prior,parent,master,joints


def kit_stamp(key,meta,pins):
    require(re.fullmatch('[a-z][a-z0-9_]*',key),'Invalid kit name')
    path=PARTS/key/'index.json'
    data=stamped(path,pins)
    def hashes(x):
        if isinstance(x,str):yield x
        elif isinstance(x,dict):
            for v in x.values():yield from hashes(v)
        elif isinstance(x,list):
            for v in x:yield from hashes(v)
    require(pins[rel(path)]in set(hashes(meta)),key+' not bound to assembled source')
    require(data['key']==key,key+' identity mismatch')
    return data


def pose_record(r,local,transforms,key,pins):
    n=r['name']
    f=PARTS/key/(n+'.brep')
    g=f.with_suffix('.stl')
    dst=SRC/r['mesh_stl']
    for p in (f,g,dst):pins[rel(p)]=sha(p)
    require(local['h1']['brep_sha256']==pins[rel(f)]==r['h1']['brep_sha256'],n+' BRep stamp')
    require(local['h1']['stl_sha256']==pins[rel(g)]==r['h1']['stl_sha256'],n+' local STL stamp')
    native=properties(bd.import_brep(f).wrapped)
    require(abs(native['volume_mm3']-local['volume_mm3'])<.006+native['volume_mm3']*1.e-5,n+' source volume mismatch')
    np.testing.assert_allclose(local['mass_kg'],r['mass_kg'],atol=1.e-8,rtol=0.)
    owner=frames.body_for(r)
    tf=('thigh'if owner.startswith('thigh_')else 'arm'if owner.startswith(('upper_arm_','forearm_'))else 'root')
    H=np.asarray(transforms[tf])
    R=H[:3,:3]
    c=R@native['com_mm']+H[:3,3]
    unit=tensor(R@native['unit_inertia_m2']@R.T,n)
    require(np.linalg.norm(c-np.array(r['com_mm']))<.03,n+' nominal centre mismatch')
    src=trimesh.load_mesh(g)
    mesh=trimesh.load_mesh(dst)
    expect=src.vertices@R.T+H[:3,3]
    if expect.shape==mesh.vertices.shape and np.allclose(expect,mesh.vertices,rtol=0,atol=.001):
        pose_error=float(np.linalg.norm(expect-mesh.vertices,axis=1).max())
    else:
        pose_error=max(cKDTree(expect).query(mesh.vertices)[0].max(),cKDTree(mesh.vertices).query(expect)[0].max())
    require(len(src.faces)==len(mesh.faces)and mesh.is_volume and pose_error<.001,n+' assembly/tessellation mismatch')
    dc=float(np.linalg.norm(mesh.center_mass-c))
    dv=float(abs(mesh.volume/native['volume_mm3']-1))
    require(dv<.025,n+' mesh volume error')
    grade,limits=default_mass(r)
    h=r['h1']
    rec=legacy.raw(n,owner,r['mass_kg'],c,unit,h.get('comment')or r['role'],category='cad',
                   allocation_id=n,allocation_fraction=1.,source=h.get('source')or rel(f),
                   mass_range_kg=limits,grade=grade,kit=key,physical_material=h.get('physical_material',r['material']),
                   native_volume_mm3=native['volume_mm3'],mesh_centroid_error_mm=dc,mesh_relative_volume_error=dv,
                   native_centroid_error_mm=np.linalg.norm(c-r['com_mm']),pose_error_mm=pose_error)
    return rec


def install(prior,parent,target,pins):
    orig={r['name']:r for r in parent['parts']}
    current={r['name']:r for r in target['parts']}
    require(len(current)==len(target['parts'])==target['summary']['part_count'],'Field duplicate or missing name')
    require(parent['metadata']['stance']['world_transforms_mm']==target['metadata']['stance']['world_transforms_mm'],
            'Unexpected stance change')
    require(target['metadata']['field_parent']==sha(OLD_CAD),'Wrong parent manifest')
    updates=set(current)-set(orig)
    retired=set(orig)-set(current)
    for n,p in current.items():
        if n in updates:continue
        old=orig[n]
        if (p.get('h1',{}).get('kit')!=old.get('h1',{}).get('kit')or
            p.get('h1',{}).get('brep_sha256')!=old.get('h1',{}).get('brep_sha256')):
            updates.add(n)
            continue
        a=PARENT/old['mesh_stl'];b=SRC/p['mesh_stl']
        require(a.samefile(b)or sha(a)==sha(b),n+' geometry changed without kit')
        for field in ('link','com_mm','bbox_mm','mass_kg','material'):
            require(p.get(field)==old.get(field),n+' unbound '+field)
    require(not updates&retired,'Occurrence both installed and retired')
    requested={current[n]['h1']['kit'] for n in updates}
    require(requested==set(target['metadata']['field_kits']),'Changed kit roster does not match assembly declaration')
    kits={k:kit_stamp(k,target['metadata'],pins)for k in target['metadata']['field_kits']}
    by_kit={};removed={};groups=[]
    for k,kit in kits.items():
        for n in kit['modules']:
            require(n not in by_kit or (by_kit[n],k,n)==('touch','touch_fix','torso_dorsal_service_hatch'),
                    n+' repeated between kits')
            by_kit[n]=k
        for n in kit['removed']:
            require(n not in removed,n+' retired twice')
            removed[n]=k
        selection=PARTS/k/'selection.json'
        if selection.is_file():
            spec=stamped(selection,pins)
            for entry in spec.get('groups',[]):
                group=copy.deepcopy(entry)
                if 'touch_fix'in kits and k=='touch'and group['id']=='touch_custom':
                    # Preserve the uncertainty fractions of the original
                    # group while crediting the superseded hatch in full.
                    n='torso_dorsal_service_hatch'
                    require(n in group['members'] and n in kits['touch_fix']['modules'],'Unmatched screen hatch')
                    group['members'].remove(n)
                    remaining=sum(kit['modules'][q]['mass_kg']for q in group['members'])
                    group['kg']=(np.array(group['kg'])*remaining/group['kg'][1]).tolist()
                    group['basis']+=' Early hatch excluded. Only the final machined hatch is counted in touch_lock.'
                groups.append(group)
    if 'coolant'in kits:
        pump=['coolant_pump_motor','coolant_pump_rotor']
        require(abs(sum(current[n]['mass_kg']for n in pump)-.170)<1.e-7,'Expected one 170 g pump')
        groups.append(dict(id='pump_wet_end_drive',members=pump,kg=[.1615,.170,.1785],
                       sku='DDC310 motor and rotor allowance',grade='catalog_reference',
                       source=current[pump[0]]['h1']['source'],
                       basis='One drive. Separate custom pump head, holder, cable and liquid.'))
    if 'air'in kits:
        for label,key,stator,rotor in fan_names():
            spec=kits['air']['extra']['fans'][key]
            weight=spec['mass_kg']
            groups.append(dict(id=label,members=[stator,rotor],kg=[.95*weight,weight,1.05*weight],
                    sku=spec['sku'],grade='catalog_reference',source=current[stator]['h1']['source'],
                    basis='One motor and impeller group. Case mass split across the two CAD solids.'))
    require(set(by_kit)==updates,'Kit update mismatch '+str(set(by_kit)^updates))
    require(set(removed)==retired,'Retirement mismatch '+str(set(removed)^retired))
    require(not set(prior.keys()-orig.keys())&updates,'New geometry overlaps a booked allowance identity')
    for n in (updates|retired)&prior.keys():
        require(prior[n]['allocation_fraction']==1.,n+' partial group removal not allowed')
    selected=ledger.select_groups(groups,current)
    require(selected.keys()<=updates,'Selection not exclusively new')
    rows={n:v for n,v in prior.items()if n not in updates|retired}
    orders=[]; tf=target['metadata']['stance']['world_transforms_mm']
    for n in sorted(updates):
        k=by_kit[n]
        rec=pose_record(current[n],kits[k]['modules'][n],tf,k,pins)
        if n in selected:
            s=selected[n]
            require(abs(rec['mass_kg']-s['kg'][1])<1.e-5,n+' supplier group correction differs from CAD')
            rec.update(allocation_id=s['allocation_id'],allocation_fraction=s['allocation_factor'],
                       mass_range_kg=s['kg'],mass_kg=s['kg'][1],grade=s['grade'],
                       source=s['source'],basis=s['basis'])
        rows[n]=rec
    for n in list(orig)+sorted(updates-orig.keys()):
        old_kg=prior[n]['mass_kg']if n in prior else 0.
        new_kg=rows[n]['mass_kg']if n in rows else 0.
        action='retired' if n in retired else 'new' if n not in orig else 'replaced' if n in updates else 'retained'
        orders.append(dict(name=n,action=action,source_kit=by_kit.get(n,removed.get(n,'parent')),
                  previous_body=prior[n]['body']if n in prior else '',new_body=rows[n]['body']if n in rows else '',
                  previous_kg=old_kg,new_kg=new_kg,delta_kg=new_kg-old_kg))
    require({n for n,r in rows.items()if r['category']=='cad'}==set(current),'Installed CAD incomplete')
    allocations=defaultdict(float)
    for r in rows.values():allocations[r['allocation_id']]+=r['allocation_fraction']
    require(all(abs(v-1)<1.e-8 for v in allocations.values()),'A purchase group was lost or counted twice')
    return rows,orders,kits


def allowance(name,kind,kg,c,unit,basis,source,**extra):
    limits=ledger.ordered(kg,name)
    return legacy.raw(name,'torso',limits[1],c,unit,basis,grade='mechanical_allowance',
                      mass_range_kg=limits,allocation_id=name,allocation_fraction=1.,
                      category=kind,source=source,kit=kind,**extra)


def add_entry(rows,r):
    n=r['name']
    require(n not in rows,n+' would be counted twice')
    rows[n]=r


def fan_names():
    for s in SIDES:
        for i in [0,1]:
            yield (f'fan_booster_{i}_{s}','upper',f'torso_booster_stator_{i}_{s}',f'torso_booster_impeller_{i}_{s}')
        yield ('fan_rear_'+s,'rear','torso_dorsal_fan_stator_'+s,'torso_dorsal_exhaust_impeller_'+s)


def fasteners(rows,pins):
    source=X/'air_work/selection.json'
    specs=stamped(source,pins)['fans']
    # Four M4 x 20 equivalents with a socket head. The four offsets and
    # direction form an inertial envelope only, not a released hole pattern.
    for name,key,stator,rotor in fan_names():
        p,q=rows[stator],rows[rotor]
        spec=specs[key]
        require(abs(p['mass_kg']+q['mass_kg']-spec['mass_kg'])<1.e-9,'Duplicate fan mass')
        spacing=spec['drilling']
        direction=q['com_mm']-p['com_mm']
        R=axes(direction)
        center=(q['com_mm']+p['com_mm'])/2
        bolt=math.pi*(2.**2*20+3.5**2*4)-2.5*3**2*math.sqrt(3)/2
        seat=(math.pi*(4**2-2.15**2)*.8 if key=='upper'else
              (7**2*math.sqrt(3)/2-math.pi*2.**2)*3.2)
        mass=(bolt+seat)*7850.e-9
        I=R@np.diag([7**2+7**2,26**2+7**2,26**2+7**2])@R.T/12.e6
        for i,(u,v)in enumerate([(-1,1),(1,1),(-1,-1),(1,-1)]):
            c=center+R[:,1]*(u*spacing/2)+R[:,2]*(v*spacing/2)
            add_entry(rows,allowance(name+'_mount_'+str(i),'field_fan_retention',
                np.array([.8,1.,1.25])*mass,c,I,
                'M4x20 and small washer or backing nut. No prior credits. Approximate material volume only.',
                rel(source),mount_spacing_mm=spacing,bolt_mm3=bolt,seat_mm3=seat))


def services(rows,target,pins,with_pump=True):
    """External masses only, excluding every bridge assigned to the parent."""
    H=np.asarray(target['metadata']['stance']['world_transforms_mm']['root'])
    rates=stamped(legacy.B/'services.json',pins)
    kg_per_m=rates['assumed_kg_per_m']['s']
    terminal=rates['external_connector_unit_kg']
    clip=rows['legbus_card_0_stud_0_R']['mass_kg']+25*14*4*1150*1.e-9
    reference=rel(legacy.B/'services.json')
    def branch(tag,source,dest,near,far,why):
        length=float(np.linalg.norm(dest-source))
        require(length>1,tag+' degenerate link')
        R=axes(dest-source)
        count=math.ceil(length/200.)
        sizes=np.array([length,4.9,4.9])
        I=R@np.diag(np.sum(sizes*sizes)-sizes*sizes)@R.T/12e6
        installed_mm=length*np.array([1.08,1.22,1.50])
        wire_kg=installed_mm*kg_per_m*.001
        clip_kg=count*clip*np.array([.75,1,1.35])
        add_entry(rows,allowance(tag+'_external','field_harness',wire_kg+clip_kg,(source+dest)/2,I,why,reference,
           straight_mm=length,installed_mm=installed_mm,wire_kg=wire_kg,retention_kg=clip_kg,
           from_mm=source,to_mm=dest,clip_count=count,kg_per_m=kg_per_m))
        for suffix,count,loc in (('start',near,source),('end',far,dest)):
            if not count:continue
            add_entry(rows,allowance(tag+'_'+suffix,'field_plug',terminal*count*np.array([.65,1,1.60]),
                loc,np.eye(3)*15.**2/6.e6,'External connector-equivalent mass only.',reference,
                equivalent_units=count))
    if 'touch_harness_boot'in rows:
        # The near plug and the screen-side header are physical CAD parts.
        branch('display',rows['touch_harness_boot']['com_mm'],rows['power_rt_mcu']['com_mm'],0,1,
               'Remote data and low-voltage cable. Display boot and header already present, only the far end is new.')
    if with_pump:
        exit_point=(H@np.array([0.,-182.,1578.5,1.]))[:3]
        branch('pump_supply',exit_point,rows['rack_dc_access_0']['com_mm'],2,1,
               'Low-voltage supply branch. Excludes existing terminal boot, includes external plug allowance.')
        branch('pump_feedback',exit_point,rows['power_rt_mcu']['com_mm'],1,1,
               'Separate pump feedback allowance, no control or pinout claims.')


def fluids(rows,source,target,pins):
    record=stamped(source,pins)
    require(len(record.get('groups',[]))==24 and record['kit']==sha(PARTS/'coolant/index.json'),
            'Fluid inventory missing or stale')
    H=np.asarray(target['metadata']['stance']['world_transforms_mm']['root'])
    R=H[:3,:3]
    result=[]
    for group in record['groups']:
        key=group['id']
        kg=group['kg']
        if np.isscalar(kg):kg=np.array([.96,1.,1.10])*kg
        kg=ledger.ordered(kg,key)
        center=R@np.asarray(group['com_mm'])+H[:3,3]
        I=tensor(group['inertia_kgm2'],key)
        name=key.removeprefix('liquid_')
        f=source.parent/'wet'/(name+'.brep')
        pins[rel(f)]=sha(f)
        require(name in rows and pins[rel(f)]==group['cavity_sha256'],key+' cavity mismatch')
        native=properties(bd.import_brep(f).wrapped)
        np.testing.assert_allclose(native['volume_mm3']/1.e6,kg[1],rtol=1.e-7,atol=1.e-10)
        np.testing.assert_allclose(native['com_mm'],group['com_mm'],rtol=0.,atol=.001)
        np.testing.assert_allclose(native['unit_inertia_m2']*kg[1],I,rtol=1.e-7,atol=1.e-12)
        unit=R@I@R.T/kg[1]
        item=allowance('fluid_'+key,'field_fluid',kg,center,unit,
            group.get('basis','Cavity estimate, fluid rigidly carried by torso.'),rel(source),
            original_cavity=key)
        add_entry(rows,item)
        result.append(item)
    np.testing.assert_allclose(sum(r['mass_range_kg']for r in result),record['total_kg'],rtol=0,atol=1.e-10)
    return result


def evaluated(rows,hand,grade):
    i,j,k=map(int,hand)
    installed=[]
    for x in rows.values():
        if 'scenarios_kg'in x:m=x['scenarios_kg'][i][j]
        elif 'range_kg'in x:m=x['range_kg'][k]
        else:m=x['mass_range_kg'][grade]
        require(m>0 and np.isfinite(m),x['name']+' invalid mass')
        installed.append(dict(x,mass_kg=m))
    return installed


def solve(components,joints,reference):
    members=defaultdict(list)
    for r in components:members[r['body']].append(r)
    require(set(members)==set(reference['bodies'])and len(members)==49,'Wrong rigid body count')
    bodies={n:whole(vs)for n,vs in members.items()}
    compound=rollup((r['mass_kg'],r['com_mm'],r['inertia_com_kg_m2'])for r in bodies.values())
    close(compound,whole(components))
    axes_data={name:v for side in SIDES for name,v in legacy.joint_stats(components,joints,side).items()}
    return dict(**compound,bodies=bodies,joints=axes_data,
                delta_parent_kg=compound['mass_kg']-reference['mass_kg'],
                delta_parent_com_mm=compound['com_mm']-reference['com_mm'])


def package(solution,meta,items,status,mode):
    mapping={r['name']:r['body'] for r in items}
    require(len(mapping)==len(items),'Duplicate runtime occurrence')
    return dict(**solution,**meta,case=status,fluid_state=mode,part_body=mapping,
                reserve_ids=[r['name']for r in items if r['category']!='cad'])


def bridge(before,after,props,new_summary):
    total_before=whole(before.values())
    close(total_before,props)
    names=before.keys()|after.keys()
    groups=defaultdict(list)
    for name in sorted(names):
        a,b=before.get(name),after.get(name)
        if a is b:continue
        family=b.get('kit','unassigned')if b else 'retirements'
        groups[family].append(name)
    first=np.asarray(total_before['com_mm'])
    result={}
    for family,values in groups.items():
        moments=np.zeros(3); delta=np.zeros((3,3));mass=0.;debited=0.;added=0.
        for n in values:
            for book,sign in ((before,-1),(after,1)):
                if n not in book:continue
                r=book[n]
                m=r['mass_kg']
                if sign==1:added+=m
                else:debited+=m
                mass+=sign*m
                moments+=sign*m*(r['com_mm']-first)
                delta+=sign*world_at_zero(dict(mass_kg=m,com_mm=r['com_mm'],inertia_com_kg_m2=m*r['unit_inertia_m2']))
        result[family]=dict(before_kg=debited,after_kg=added,delta_kg=mass,
                contribution_mm=moments/new_summary['mass_kg'],delta_tensor_origin=delta,items=values)
    np.testing.assert_allclose(sum(r['delta_kg']for r in result.values()),new_summary['mass_kg']-props['mass_kg'],rtol=0,atol=1.e-8)
    np.testing.assert_allclose(sum(r['contribution_mm']for r in result.values()),new_summary['com_mm']-first,rtol=0,atol=1.e-8)
    err=np.max(abs(sum(r['delta_tensor_origin']for r in result.values())+world_at_zero(props)-world_at_zero(new_summary)))
    require(err<1.e-8,'Fixed-origin delta check failed')
    return dict(by_group=result,max_tensor_residual_kgm2=err)


def audit_energy(solution,items):
    mass=np.array([i['mass_kg']for i in items])
    c=np.array([r['com_mm']for r in items])
    unit=np.array([r['unit_inertia_m2']for r in items])
    omega=np.array([[1.,0,0],[0,1.,0],[0,0,1.],[1,1,0],[0,1,1],[1,0,1],[-.61,.77,.24]])
    velocity=np.cross(omega[:,None,:],(c-solution['com_mm'])*1e-3)+[.11,-.112,.304]
    E=(np.einsum('kij,kij->ki',velocity,velocity)+np.einsum('ka,iab,kb->ki',omega,unit,omega))@mass
    Ek=np.einsum('ka,ab,kb->k',omega,solution['inertia_com_kg_m2'],omega)
    Ek+=solution['mass_kg']*(.11**2+.112**2+.304**2)
    np.testing.assert_allclose(E,Ek,atol=1.e-10,rtol=1.e-11)
    return float(np.max(np.abs(E-Ek))/2)


def port_inventory(rows):
    # Existing fan and HMI anchors, pump nominal and any recognized catalogue group.
    names={n for n in rows if n.startswith('wire_booster_pair_')or n.startswith('wire_torso_fan_')}
    require(len(names)==6,'Existing six fan wiring chords need explicit remapping')
    screen=[r for r in rows.values()if r['allocation_id']=='touch_hmi']
    require(abs(sum(r['mass_kg']for r in screen)-.038)<1.e-5,'Touch panel group counted incorrectly')
    require('touch_harness_boot'in rows and rows['touch_harness_boot']['allocation_id']!='touch_hmi','Double-counted HMI boot')
    require(not any(n.startswith('torso_dorsal_latch_hinge_')or n=='torso_dorsal_hatch_latch'for n in rows),
            'Stale rear latch')
    fans=0.
    for group,_,n,m in fan_names():
        require({r['name']for r in rows.values()if r['allocation_id']==group}=={n,m},'Unexpected fan member')
        fans+=rows[n]['mass_kg']+rows[m]['mass_kg']
    require(abs(fans-.264)<1.e-6,'Six fan groups not conserved')
    return dict(screen_members=len(screen),screen_kg=sum(r['mass_kg']for r in screen),
                screen_side_plug_kg=rows['touch_harness_boot']['mass_kg'],fan_groups=6,fan_total_kg=fans,
                existing_fan_spans=sorted(names),fan_external_fasteners=sum(
                    r['category']=='field_fan_retention' for r in rows.values()))


def render_report(p,summary,selected,change,balance):
    def xyz(a):return ' / '.join(f'{v:.3f}'for v in a)
    prime=selected['wet'];d=selected['dry'];fee=summary['service_totals']
    lines=['# Gorilla 五指曲面版 · 总装更新质量与惯量','',
        f"在指定待机位姿下，名义干态 **{d['mass_kg']:.3f} kg**，计入当前流道工质后 **{prime['mass_kg']:.3f} kg**。"
        f"名义湿态质心为 {xyz(prime['com_mm'])} mm，相比上一版曲面机械账移动 {xyz(prime['delta_parent_com_mm'])} mm。",
        '这是固定手型、固定腕偏航下的机械与装机预算。未验证关节驱动、工质流动、温升、密封、线束间隙、载荷或实机表现。','',
        '## 相同条件下的变化','',
        '| 部分 | 原有扣减 kg | 新计 kg | 净额 kg | 对质心的 X / Y / Z 贡献 mm |',
        '|---|---:|---:|---:|---|']
    labels={'touch':'后部触控','air':'风扇及托架','coolant':'液冷结构及泵','pelvis_fair':'骨盆和髋臂',
            'field_plug':'新支路接头','field_fan_retention':'风扇固定件','field_harness':'新线束和线夹',
            'field_fluid':'工质','femoral_final':'股骨开口和导风件','hatch_thigh_final':'大腿检修盖',
            'retirements':'另行退役件'}
    for family,r in sorted(change['by_group'].items()):
        lines.append(f"| {labels.get(family,family)} | {r['before_kg']:.5f} | {r['after_kg']:.5f} | {r['delta_kg']:+.5f} | {xyz(r['contribution_mm'])} |")
    lines.extend(['',f"共核销 {summary['previous_cad']} 个原有 CAD 发生件，保留 {summary['actions']['retained']} 件、同名替换 {summary['actions']['replaced']} 件、"
        f"退役 {summary['actions']['retired']} 件，新增 {summary['actions']['new']} 件。现有 {summary['installed_cad']} 个 CAD 发生件，"
        f"另有 {summary['unmeshed_items']} 项无碰撞几何的安装预留和工质分布。"
        '分组净额采用上一版实有件逐项抵扣，不累加套件各自基于早期母版的净增重。','',
        '## 三种估算口径','',
        '| 工况 | 质量 kg | 质心 X / Y / Z mm | 右腕俯仰惯量 kg·m² |',
        '|---|---:|---|---:|'])
    for k,label in [('dry','干态中档'),('wet','湿态中档'),('000','仅手腕轻档'),('222','仅手腕重档'),
                    ('light','全项轻档'),('heavy','全项重档')]:
        v=selected[k]
        lines.append(f"| {label} | {v['mass_kg']:.3f} | {xyz(v['com_mm'])} | {v['joints']['wrist_pitch_R']['rigid_axial_kgm2']:.6f} |")
    lines.extend(['',
        '干态包括泵本体、泵头及安装预留，工质单列。手腕敏感性只变更指掌结构、局部机构和腕座材料，其余按名义湿态。'
        '全项轻重档同时改变登记的全部计重区间。三档不是统计置信区间，不能给出最坏寿命、温度和稳定性。'
        '新手的 1.37 倍仅用于造型，其质量仍按自研结构和内部占用估计。新手电源、外接总线、额外固定和热管理没有定案，仍在此账之外。','',
        '## 能源与仪表边界','',
        f"六组风扇电机和叶轮合计 {summary['devices']['fan_total_kg']:.3f} kg，每组按名称拆分，不另加整机重量。"
        f"沿用六段风扇布线。新增 24 个外部紧固参考共 {fee.get('field_fan_retention',0):.4f} kg，包含垫片或短背母。孔位强度和可装配性尚待验证。",
        f"后部屏预算 {summary['devices']['screen_kg']*1.e3:.1f} g 已含屏上座体，独立近端插头 {summary['devices']['screen_side_plug_kg']*1.e3:.1f} g。"
        '只在远端另计插头。屏支路、泵供电和转速反馈按装配站点距离、沿用的线型等效密度及末端固定材料估算，未认证额定能力和绕行路径。',
        f"当前泵件 {summary['pump_name']} 名义 {summary['pump_kg']:.3f} kg，已经包含在液冷硬件中。"
        f"工质共 {summary['fluid_count']} 个分区，名义 {summary['fluid_kg']:.5f} kg，仅来自当前冷媒空间数据。"
        '没有叠加历史储液器、旧泵假设或旧回路的工质量。工质按随躯干刚性运动估计，未包含晃动。','',
        '## 可追溯性','',
        f"原生实体质心与装配基准最大差 {summary['max_native_centroid_mm']:.6f} mm，"
        f"网格体积分与原生实体最大质心差 {summary['max_mesh_centroid_mm']:.5f} mm。"
        f"独立核算全机原点惯量差上限 {change['max_tensor_residual_kgm2']:.3g} kg·m²。"
        f"动能复算最大差 {summary['max_energy_error_J']:.3g} J。数值一致仅说明计算与分配自洽。",'',
        'rigid.json 为中档湿态，rigid_dry.json 是同一套硬件的干态。坐标沿 CAD 世界 X 右、Y 前、Z 上，位置为 mm，惯量为各体质心处的完整 kg·m² 张量，不含转子相对反射项。'
        'parts.json 记录完整物性，changes.csv 追踪本轮新增、取代和退役，audit.json 记录检查及来源，corners.csv 提供同口径比较。'])
    p.write_text('\n'.join(lines)+'\n',encoding='utf-8')


def run():
    pins={rel(__file__):sha(__file__)}
    prior,parent,master,joints=source_rows(pins)
    target=stamped(NEW_CAD,pins)
    rows,orders,kits=install(prior,parent,target,pins)
    require(set(kits)=={'hatch_thigh_final','femoral_final','pelvis_fair','touch','touch_fix','air','coolant'},
            'Complete source required')
    services(rows,target,pins)
    fasteners(rows,pins)
    devices=port_inventory(rows)
    dry=evaluated(rows,'111',1)
    liquid=fluids(rows,FLUID,target,pins)
    wet=evaluated(rows,'111',1)
    main=solve(wet,joints,master)
    dry_main=solve(dry,joints,master)
    require(abs(main['mass_kg']-dry_main['mass_kg']-sum(r['mass_kg']for r in liquid))<1.e-9,
            'Water added twice or omitted')
    difference=bridge(prior,rows,master,main)
    selected={'dry':dry_main,'wet':main}
    errors=[audit_energy(main,wet),audit_energy(dry_main,dry)]
    meta=dict(schema='gorilla_field_fixed_v1',source_manifest=rel(NEW_CAD),
        source_manifest_sha256=sha(NEW_CAD),source_hashes=pins,parent_ledger_sha256=sha(PREVIOUS/'rigid.json'),
        new_yaw=master['new_yaw'],retired_commands=['grip_L','grip_R'],
        axes=master['axes'],hardware_release=False,training_release=False,
        scope='Dry installed hardware plus explicitly marked liquid. Fixed five-finger pose, locked wrist deviation. No hand supply or performance qualification.')
    outputs={'rigid.json':package(main,meta,wet,'111','wet'),'rigid_dry.json':package(dry_main,meta,dry,'111','dry')}
    for key,hand,index in [('000','000',1),('222','222',1),('light','000',0),('heavy','222',2)]:
        assembly=evaluated(rows,hand,index)
        result=solve(assembly,joints,master)
        selected[key]=result
        errors.append(audit_energy(result,assembly))
        outputs['rigid_'+key+'.json']=package(result,meta,assembly,key,'wet')
    outputs['rigid_111.json']=outputs['rigid.json']
    for f,h in pins.items():require(sha(ROOT/f)==h,'Source changed during field rollup '+f)
    DEST.mkdir(exist_ok=True,parents=True)
    for name,payload in outputs.items():
        tmp=DEST/(name+'.tmp')
        dump(tmp,payload)
        tmp.replace(DEST/name)
    print('wet',sha(DEST/'rigid.json'),main['mass_kg'],main['com_mm'],'dry',dry_main['mass_kg'],flush=True)
    print('cases',{k:r['mass_kg']for k,r in selected.items()},flush=True)
    added=[r for r in wet if r.get('kit')in kits]
    summary=dict(actions=Counter(q['action']for q in orders),previous_cad=len(parent['parts']),installed_cad=len(target['parts']),
                 unmeshed_items=len(wet)-len(target['parts']),fluid_kg=sum(r['mass_kg']for r in liquid),fluid_count=len(liquid),
                 pump_name='DDC310',pump_kg=sum(r['mass_kg']for r in wet if r['allocation_id']=='pump_wet_end_drive'),
                 max_mesh_centroid_mm=max(r['mesh_centroid_error_mm']for r in added),
                 max_native_centroid_mm=max(r['native_centroid_error_mm']for r in added),
                 max_pose_error_mm=max(r['pose_error_mm']for r in added),
                 max_energy_error_J=max(errors),kinetic_checks=7*len(errors),devices=devices,
                 service_totals={k:v['after_kg']for k,v in difference['by_group'].items()if k.startswith('field_')},
                 activated_kits=list(kits),source_hashes=pins,output_hashes={k:sha(DEST/k)for k in outputs})
    dump(DEST/'parts.json',wet)
    dump(DEST/'delta.json',difference)
    dump(DEST/'audit.json',summary)
    reports.write_csv(DEST/'changes.csv',list(orders[0]),(list(r.values())for r in orders))
    reports.write_csv(DEST/'components.csv',['name','body','category','mass_id','fraction','grade','light_kg','nominal_kg',
        'heavy_kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz','source','basis'],
        ([r['name'],r['body'],r['category'],r['allocation_id'],r['allocation_fraction'],r['grade'],
          *r['mass_range_kg'],*r['com_mm'],*reports.matrix6(r['unit_inertia_m2']*r['mass_kg']),r['source'],r['basis']]for r in wet))
    reports.write_csv(DEST/'corners.csv',['scenario','kg','delta_parent_kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz'],
        ([k,v['mass_kg'],v['delta_parent_kg'],*v['com_mm'],*reports.matrix6(v['inertia_com_kg_m2'])]for k,v in selected.items()))
    reports.write_csv(DEST/'by_body.csv',['case','body','kg','x_mm','y_mm','z_mm','Ixx','Iyy','Izz','Ixy','Ixz','Iyz',
        'delta_kg','dx_mm','dy_mm','dz_mm','tensor_delta_frobenius_kgm2'],reports.cases_by_node(selected,master))
    render_report(DEST/'report_zh.md',summary,selected,difference,master)


if __name__=='__main__':run()

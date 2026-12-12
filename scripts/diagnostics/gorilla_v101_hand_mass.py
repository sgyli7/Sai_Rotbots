"""Static mass and inertia substitution screen for two DG-4F-M hands on frozen revision C.

No CAD changes, no controller changes, no new training input. Uses the rigid
tree's actual posed joint axes. Each source occurrence is debited once.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
import math
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import trimesh
from scipy.spatial.transform import Rotation
from gorilla_v101_mass import ART, rel, read, require, tensor, rollup, sha, dump, reports, frames
from gorilla_v101_mass_services import axes
from gorilla_v101_mass_step import properties
import build123d as bd

V=ART/'v10_1'
C=V/'revision_c'
B=C/'mass_work/final'
DG=V/'dg4f'
OUT=DG/'mass'
URDF=DG/'tesollo_model/dg4f/dg4f.urdf'
DOC=DG/'doc.pdf'
CONTRACT=C/'runtime_work/integrated/nominal/contract.json'
CAD=C/'posed/manifest.json'
TESOLLO='https://en.tesollo.com/wp-content/uploads/2026/01/TESOLLO-Delto_catalogue_2026_EN.pdf#page=4'
MEANWELL='https://www.meanwell.com/Upload/PDF/RSD-300/RSD-300-SPEC.PDF#page=1'
TOOL_KG=1.494
SIDES=('R','L')


def raw(name,owner,kg,c,unit,origin,**extra):
    require(kg>0 and np.isfinite(kg),name+' mass')
    return dict(name=name,body=owner,mass_kg=float(kg),com_mm=np.asarray(c),
                unit_inertia_m2=tensor(unit,name),basis=origin,**extra)


def cube(name,owner,kg,c,size,rot,basis,**extra):
    s=np.asarray(size)**2
    unit=rot@np.diag(s.sum()-s)@rot.T/12e6
    return raw(name,owner,kg,c,unit,basis,size_mm=size,**extra)


def old_records():
    main=read(B/'mci.json')
    joints=read(CONTRACT)
    require(sha(B/'mci.json')==joints['ledger_sha256']==
            'ec547a6c1016557bb18bf67a97d14c49f084a6ddbb7ca78e168c7407f89628b2','Not frozen C')
    require(sha(CAD)==main['source_manifest_sha256']==joints['cad_manifest_sha256'],'Wrong pose')
    for f in ('parts.json','services.json'):
        require(main['evidence_sha256'][f]==sha(B/f),f+' changed')
    parts=read(B/'parts.json')
    original={x['name']:raw(x['name'],x['body'],x['kg'][1],x['com_mm'],x['unit_inertia_m2'],x['basis'],
        mass_range_kg=x['kg'],category=x['category'],allocation_id=x['allocation_id'],
        allocation_fraction=x['allocation_factor'])for x in parts}
    require(len(original)==len(parts),'Duplicate C instance')
    removals={}
    for s in SIDES:
        ids=[n for n in original if n.endswith('_'+s)or '_'+s+'_'in n]
        for n in ids:
            if n.startswith('hand_'):reason='old_hand'
            elif n.startswith('arm_grip_'):reason='old_grip'
            elif n.startswith('arm_palmar_'):reason='old_touch'
            elif n in ('board_grip_'+s,'humerus_ecat_pad_1_'+s,'humerus_ecat_port_1_'+s):reason='old_channel'
            elif n.startswith(('wire_grip_','clip_grip_','plug_grip_','wire_palm_sense_','clip_palm_sense_')):reason='old_looms'
            else:continue
            require(n not in removals,'Debit twice '+n)
            removals[n]=dict(reason=reason,side=s)
        count=Counter(x['reason']for x in removals.values() if x['side']==s)
        require(count==dict(old_hand=30,old_grip=9,old_touch=3,old_channel=3,old_looms=10),'Hand ownership drift')
        left=[n for n in ids if original[n]['body']in ('hand_'+s,'grip_'+s)and n not in removals]
        require(left==['wrist_ivory_spline_collar_'+s],f'Unexpected retained hand geometry {left}')
        for stem in ('wrist_pitch_spindle','wrist_gimbal_drum','wrist_pitch_output_rocker','arm_ulna_motor',
                     'wrist_ivory_spline_collar','humerus_ecat_card','board_wrist_yaw','humerus_ecat_pad_0',
                     'humerus_ecat_port_0','forearm_wrist_grasp_shaft','forearm_wrist_grasp_pushrod'):
            key=stem+'_'+s
            require(key in original and key not in removals,key+' must remain')
    # A frozen purchase split across kept/removed parts needs re-costing.
    shared=defaultdict(set)
    for x in parts:shared[x['allocation_id']].add(x['name']in removals)
    require(all(len(s)==1 for s in shared.values()),'Partial assembly debit')
    return original,removals,joints['joints'],main['scenarios']['nominal']


def vec(text):
    v=np.fromstring(text,sep=' ')
    require(v.size==3 and np.isfinite(v).all(),'Invalid xyz vector')
    return v


def transform(node):
    H=np.eye(4)
    if node is not None:
        H[:3,:3]=Rotation.from_euler('xyz',vec(node.get('rpy','0 0 0'))).as_matrix()
        H[:3,3]=vec(node.get('xyz','0 0 0'))*1e3
    return H


def supplier(pose):
    doc=ET.parse(URDF).getroot()
    joints={j.get('name'):j for j in doc.findall('joint')}
    q={}
    for name,j in joints.items():
        if j.get('type')=='fixed' or j.find('mimic')is not None:continue
        number=name.split('_')[-1]
        q[name]=math.radians(pose[int(number)-2]if number in ('2','3','4')else 0)
    require(len(q)==18,'Unexpected independent degrees of freedom')
    for name,j in joints.items():
        mimic=j.find('mimic')
        if mimic is not None:
            q[name]=q[mimic.get('joint')]*float(mimic.get('multiplier','1'))+float(mimic.get('offset','0'))
    H={'l_dg_mount':np.eye(4)}
    for name,j in joints.items():
        parent,child=[j.find(k).get('link')for k in ('parent','child')]
        require(parent in H and child not in H,name+' topology')
        child_H=H[parent]@transform(j.find('origin'))
        if j.get('type')=='revolute':
            bounds=j.find('limit')
            require(float(bounds.get('lower'))<=q[name]<=float(bounds.get('upper')),name+' outside supplier limits')
            axis=vec(j.find('axis').get('xyz'))
            child_H[:3,:3]=child_H[:3,:3]@Rotation.from_rotvec(axis*q[name]).as_matrix()
        else:require(j.get('type')=='fixed',name+' unsupported joint type')
        H[child]=child_H
    records=[]
    for link in doc.findall('link'):
        n=link.get('name')
        inertia=link.find('inertial')
        mass=float(inertia.find('mass').get('value'))
        J=inertia.find('inertia')
        matrix=np.array([[float(J.get('i'+''.join(sorted(a+b)))) for b in 'xyz']for a in 'xyz'])
        frame=H[n]@transform(inertia.find('origin'))
        R=frame[:3,:3]
        records.append(raw(n,'supplier',mass,frame[:3,3],R@matrix@R.T/mass,'URDF',link_pose=H[n]))
    require(len(records)==29 and len(H)==29,'Incomplete kinematics')
    np.testing.assert_allclose(sum(r['mass_kg']for r in records),1.410,rtol=0,atol=1e-10)
    return records,q


def mounted(records,side,pose,plate_outside,allocation='proportional'):
    mount=next(r['mass_kg']for r in records if r['name']=='l_dg_mount')
    total=sum(x['mass_kg']for x in records)
    target=TOOL_KG+mount*plate_outside
    require(np.linalg.det(pose[:3,:3])>.999999,'Reflected wrist basis')
    def include(r):
        if allocation=='proportional':return r['name']!='l_dg_mount'
        if allocation=='base':return r['name']=='l_dg_base'
        if allocation=='fingers':return r['name'][5].isdigit()
        raise ValueError(allocation)
    denominator=sum(r['mass_kg']for r in records if include(r))
    out=[]
    R=pose[:3,:3]
    for r in records:
        correction=r['mass_kg']*(target-total)/denominator if include(r)else 0.
        c=R@r['com_mm']+pose[:3,3]
        unit=R@r['unit_inertia_m2']@R.T
        out.append(raw(r['name']+'_'+side,'hand_'+side,r['mass_kg']+correction,c,unit,
                'Fixed-pose supplier shape tensor and corrected mass',urdf_kg=r['mass_kg'],
                correction_kg=correction,world_link=pose@r['link_pose']))
    np.testing.assert_allclose(sum(x['mass_kg']for x in out),target,rtol=0,atol=1.e-10)
    return out


def mounting(side,joints,offset,spin):
    pivot=np.array(joints['wrist_pitch_'+side]['anchor_cad_mm'])
    angle=math.atan2(180.,380.)
    A=np.asarray(read(CAD)['metadata']['stance']['world_transforms_mm']['arm'])
    palm=A[:3,:3]@Rotation.from_euler('x',angle).as_matrix()
    np.testing.assert_allclose(palm[:,1],joints['wrist_yaw_'+side]['axis_cad'],atol=1e-8)
    pose=np.eye(4)
    pose[:3,3]=pivot+palm@np.array([0.,0.,-offset])
    pose[:3,:3]=palm@Rotation.from_euler('x',math.pi).as_matrix()@Rotation.from_euler('z',spin,degrees=True).as_matrix()
    return pose


def adapter(s,pose,kg,spec):
    np.testing.assert_allclose(spec['volume_mm3']*2.7e-6,kg,rtol=1.e-7,atol=1.e-9)
    R=pose[:3,:3]
    return raw('dg_adapter_'+s,'hand_'+s,kg,pose[:3,3]+R@spec['com_mm'],
               R@spec['unit_inertia_m2']@R.T,'Native STEP volume integral, 2700 kg/m³')


def combined(rows):
    return rollup((r['mass_kg'],r['com_mm'],r['unit_inertia_m2']*r['mass_kg'])for r in rows)


def spatial_screen(records,table,trial,pins):
    """A positive rigid density inside [a,b] has variance <= (b-c)(c-a)."""
    geometry={}
    for r in records:
        n=r['name']
        row=table['dg_'+n]
        f=trial/row['mesh_stl']
        pins[rel(f)]=sha(f)
        mesh=trimesh.load_mesh(f)
        np.testing.assert_allclose(mesh.bounds,row['bbox_mm'],atol=.001,rtol=0.)
        lo,hi=mesh.bounds
        mu=r['com_mm']
        I=r['unit_inertia_m2']*1e6
        variance=np.trace(I)/2-np.diag(I)
        possible=(mu-lo)*(hi-mu)
        outside=float(np.linalg.norm(mu-np.clip(mu,lo,hi)))
        basis='posed mesh integral'
        if not mesh.is_volume:
            require(n.startswith('l_dg_logo_'),'Unexpected non-solid supplier mesh '+n)
            mesh=mesh.convex_hull
            basis='convex envelope of the non-solid logo'
        mesh.apply_translation(-(hi+lo)/2)
        cm=mesh.center_mass+(hi+lo)/2
        unit=tensor(mesh.moment_inertia/mesh.volume*1e-6,n)
        check=(np.trace(unit)/2-np.diag(unit))*1e6-(cm-lo)*(hi-cm)
        require(check.max()<1.e-3 and np.all(lo<=cm)and np.all(cm<=hi),n+' inconsistent volume moments')
        geometry[n]=dict(com_mm=cm,unit_inertia_m2=unit,volume_mm3=mesh.volume,
                         spatial_basis=basis,original_outside_mm=outside,
                         max_urdf_variance_excess_mm2=float(np.max(variance-possible)))
    return geometry


def export_rigid(target,items,proof,reference,visual_names,mode):
    groups=defaultdict(list)
    assignment={}
    unmeshed=[]
    sources={x['name']for x in read(B/'parts.json')if x['category']!='cad'}
    for r in items:
        groups[r['body']].append(r)
        name=r['name']
        if name.startswith('l_dg_'):
            name='dg_'+name
        require(name not in assignment,'Repeated occurrence '+name)
        assignment[name]=r['body']
        if name in sources or name.startswith(('dg_wire_','dg_plug_','adapter_attachment_','aux_power_')):
            unmeshed.append(name)
    expected=[k for k in reference['bodies']if k not in ('grip_L','grip_R')]
    require(len(groups)==49 and set(expected)==set(groups),'Unexpected body contraction')
    bodies={k:combined(groups[k])for k in expected}
    complete=combined(items)
    reformed=rollup((g['mass_kg'],g['com_mm'],g['inertia_com_kg_m2'])for g in bodies.values())
    for k in complete:
        np.testing.assert_allclose(complete[k],reformed[k],atol=1.e-10,rtol=0.)
    # All principal moments and stationary parent contributions were already
    # checked by rollup. Compare unchanged links to the frozen parent as well.
    for k,g in bodies.items():
        if k.startswith(('hand_','forearm_','upper_arm_','thigh_','shoulder_'))or k in ('pelvis','torso','waist_yaw'):
            continue
        for field in g:
            np.testing.assert_allclose(g[field],reference['bodies'][k][field],rtol=0.,atol=1e-10)
    require(assignment.keys()-set(unmeshed)==visual_names,'CAD occurrence count does not match the assembled study')
    package=dict(**complete,bodies=bodies,part_body=assignment,reserve_ids=unmeshed,
        schema='gorilla_dg_fixed_screen_v1',case=mode,
        source_manifest_sha256=proof['trial_sha256'],source_hashes=proof['sources'],
        parent_ledger_sha256=proof['ledger_sha256'],vendor_commit=proof['vendor_commit'],
        source_binding_sha256=sha(target.parent/'binding.json'),cover_groups=list(proof['covers']),
        axes='World CAD posed XYZ in mm; each tensor at own COM in kg m^2. No armature in body inertia.',
        scope='Dry static fixed DG pose, C minus grip L/R, wrist yaw and pitch remain. No training or hardware release.',
        retired_commands=['grip_L','grip_R'],factory_flange_additional_kg_each=.05,
        fixed_pose_rad=proof['angles_rad'],training_release=False,hardware_release=False)
    temp=target.with_suffix('.tmp')
    dump(temp,package)
    temp.replace(target)
    print(target.name,sha(target),len(bodies),'bodies',len(visual_names),'CAD',len(unmeshed),'nongeometric')


def joint_stats(records,joints,s):
    # A rigid snapshot, not an inverse-dynamics calculation on the closed chains.
    groups=('shoulder_pitch','shoulder_roll','shoulder_yaw','elbow_pitch','forearm_roll','wrist_pitch','wrist_yaw')
    owners={'shoulder_pitch':('shoulder_pitch',),'shoulder_roll':('shoulder_roll',),
        'shoulder_yaw':('upper_arm','elbow_crank','elbow_rod'),'elbow_pitch':('elbow',),
        'forearm_roll':('forearm','wrist_crank','wrist_rod'),'wrist_pitch':('wrist_pitch',),'wrist_yaw':('hand','grip')}
    results={}
    for i,axis in enumerate(groups):
        k=axis+'_'+s
        joint=joints[k]
        anchor=np.array(joint['anchor_cad_mm'])
        d=np.asarray(joint['axis_cad'])
        d=d/np.linalg.norm(d)
        subtree={name+'_'+s for key in groups[i:]for name in owners[key]}
        children=[r for r in records if r['body']in subtree]
        state=combined(children)
        v=(state['com_mm']-anchor)*1e-3
        I=float(d@state['inertia_com_kg_m2']@d)+state['mass_kg']*np.linalg.norm(np.cross(d,v))**2
        test=sum(r['mass_kg']*(d@r['unit_inertia_m2']@d+np.linalg.norm(
                np.cross(d,(r['com_mm']-anchor)*1e-3))**2)for r in children)
        np.testing.assert_allclose(I,test,atol=1.e-11,rtol=0)
        results[k]=dict(**state,rigid_axial_kgm2=I,gravity_moment_nm=float(
            d@np.cross(v,[0,0,-9.81*state['mass_kg']])),pivot_mm=anchor,axis=d)
    return results


def accessories(s,pose,old,joints,position='torso',service=1):
    """External mounting and lead budgets. Controller boxes are COM proxy references only."""
    dc_loc=old['rack_dc_converter' if position=='torso'else 'power_housing']['com_mm'].copy()
    dc_loc[0]+=(-1 if s=='L'else 1)*65
    anchors=['shoulder_pitch','shoulder_roll','shoulder_yaw','elbow_pitch','wrist_pitch']
    supports=['torso','shoulder_pitch_'+s,'shoulder_roll_'+s,'upper_arm_'+s,'forearm_'+s,'hand_'+s]
    def loc(j):return np.array(joints[j]['anchor_cad_mm'])
    points=[dc_loc,*[loc(k+'_'+s)for k in anchors],pose[:3,3]]
    if position=='pelvis':
        points[1:1]=[loc('waist_yaw'),loc('waist_pitch')]
        supports[:0]=['pelvis','waist_yaw']
    screw=old['pelvis_front_iliac_screw_'+s]['mass_kg']
    fasteners=[cube('adapter_attachment_'+s,'hand_'+s,screw*4,pose[:3,3]-pose[:3,2]*10,
                    [40,40,20],pose[:3,:3],'Four C M6 screw equivalents. Excluded from the bare interface mass.')]
    wires=[]
    services=read(B/'services.json')
    density=services['assumed_kg_per_m']
    clip_mass=next(x['details']['unit_kg']for x in read(B/'parts.json')if x['name']=='clip_grip_feed_'+s+'_0')
    for idx,(p,q,b) in enumerate(zip(points,points[1:],supports)):
        length=np.linalg.norm(q-p)
        installed=length*[1.08,1.22,1.5][service]
        # The existing copper conduit remains an installed part in all cases.
        # The low case credits the shared forearm supply, other cases add a
        # dedicated pair. No continuity of the old cable is asserted.
        power=not(service==0 and b=='forearm_'+s)
        m=installed*(density['s']+density['p']*int(power))/1e3
        clips=math.ceil(length/200.)*clip_mass*[.75,1,1.35][service]
        wires.append(cube('dg_wire_'+str(idx)+'_'+s,b,m+clips,(p+q)/2,[length,8,8],axes(q-p),
                          'New field branch with C equivalent loom sections and retention.',
                          wire_mass_kg=m,retention_kg=clips,installed_mm=installed,power_section=power))
    for label,point,link in [('in',points[0],position),('out',points[-1],'hand_'+s)]:
        end=services['external_connector_unit_kg']*3*[.65,1,1.60][service]
        wires.append(cube('dg_plug_'+label+'_'+s,link,end,point,[27,18,14],np.eye(3),
                          'External power and data termination equivalent.'))
    dc=[cube('aux_power_'+s,position,1.19,dc_loc,[96.5,216.,40.],np.eye(3),
             'RSD-300 series packing-table unit mass. Location sensitivity only.')]
    return fasteners,wires,dc


def covers(kits,trial):
    additions=[]; proof={}; signature={}
    tf=read(CAD)['metadata']['stance']['world_transforms_mm']
    for kit in kits:
        require(kit in ('hatch_forearm','hatch_upper','hatch_thigh'),'Unknown cover kit')
        src=V/'parts'/kit
        raw_data=read(src/'index.json')
        signature[rel(src/'index.json')]=sha(src/'index.json')
        paired=[]
        for n,r in raw_data['modules'].items():
            f=src/(n+'.brep')
            require(sha(f)==r['h1']['brep_sha256'],f'{n}: changed BREP')
            shape=properties(bd.import_brep(f).wrapped)
            np.testing.assert_allclose(shape['volume_mm3'],r['volume_mm3'],atol=.006,rtol=1.e-5)
            np.testing.assert_allclose(shape['com_mm'],r['com_mm'],atol=.03,rtol=0.)
            A=np.array(tf['thigh'if kit=='hatch_thigh'else 'arm'])
            Q=A[:3,:3]
            c=Q@shape['com_mm']+A[:3,3]
            if n in trial and trial[n].get('h1',{}).get('kit')==kit:
                np.testing.assert_allclose(c,trial[n]['com_mm'],atol=.03,rtol=0.)
                require(r['h1']['brep_sha256']==trial[n]['h1']['brep_sha256'],'Hatch revision mismatch')
            additions.append(raw(n,frames.body_for(r),r['mass_kg'],c,Q@shape['unit_inertia_m2']@Q.T,kit))
            paired.append(n)
        proof[kit]=dict(installed=paired,explicit_removals=raw_data['removed'])
    return additions,proof,signature


def report(out,states,proof,mci):
    def triple(v):return ' / '.join(f'{x:.3f}'for x in v)
    total=mci['mass_kg']
    lines=['# Gorilla C 双手替换质量与静态惯量','',
        f"源账 `{proof['ledger_sha256'][:12]}`，替手外形清单 `{proof['trial_sha256'][:12]}`。限指定姿态、空载、干态。"
        '本结果未替换 C 版仿真接口。','',
        '## 扣除范围','',
        '每侧按采购组完整核销旧手、掌感、抓握电机及其支架、独立驱动板与其接头和导热垫。仅移除专用的旧外接抓握和掌感布线。'
        '保留关节花键套、腕万向座、俯仰与偏航机构、腕偏航板、两板共用冷却座和上臂载板、原有前臂铜导管。','',
        '| 每侧旧件 | 数量 | 名义质量 kg |','|---|---:|---:|']
    for label,title in [('old_hand','手掌与手指'),('old_grip','抓握传动'),('old_touch','掌感'),
                        ('old_channel','专用板、接头与垫'),('old_looms','旧线束安装预留')]:
        v=proof['removals']['R'][label]
        lines.append(f"| {title} | {v['count']} | {v['kg'][1]:.6f} |")
    all_old=sum(o['kg'][1] for o in proof['removals']['R'].values())
    lines.append(f"| 每侧合计 | 55 | {all_old:.6f} |")
    service=proof['optional_mass']['dedicated']
    screws=sum(r['mass_kg']for r in service['screws'])
    wires=sum(r['mass_kg']for r in service['branch'])
    units=sum(r['mass_kg']for r in service['converter'])
    lines.extend(['','## 成品重量与安装假设','',
        f"依据本地 DG-4F-M 手册第 12 页及 [Tesollo 产品目录]({TESOLLO})，成品为 1.494 kg。"
        '手册第 15 页列出随附法兰，未单独确认其重量是否已计入产品重量。'
        '原始 29 个 URDF 链合计 1.410 kg，含 0.050 kg 安装盘。'
        '盘保持 0.050 kg，将 0.084 或 0.134 kg 差额按其余 28 个链的原始质量分摊。'
        '另算差额全部落于基体和全部落于手指两个敏感性情景，不能替代厂商逐体测量。','',
        '供方 URDF 每侧四根联杆的原质心在相应几何包围盒之外。以质量非负、分布限于可视包围盒为假设，逐轴检查方差上界 '
        'Var(x) ≤ (x̄ − xmin)(xmax − x̄)，每侧 28 个链至少有一轴不符。'
        '固定姿态按实际放置网格积分局部质心和单位惯量，未封闭的 1 g 标识以凸包近似。另保留 URDF 直接分布和等密度分配两种对照。'
        '供方比例仅用作粗估，各连杆的隐含质量可能包含相邻传动，不得视为单件实测密度。','',
        f"每侧自制转接板按原生 STEP 体积及 2700 kg/m³ 单独记 {proof['adapter_kg']:.6f} kg。"
        '外接螺钉按每侧四个 C 原有 M6 参考件估算。未确认套件是否已有紧固件，故与确定的盘体净额分开。','',
        f"双手仅替换 CAD 实体时，外计安装盘的整机变化为 {states['additional']['delta_kg']+2*proof['removals']['R']['old_looms']['kg'][1]:+.4f} kg。"
        f"再扣除旧抓握和掌感布线预留，整机变化为 {states['additional']['delta_kg']:+.4f} kg。"
        f"可选的双手增量为紧固件 {screws:.4f} kg、独立线束与固定端 {wires:.4f} kg、柜内两台电源参照 {units:.3f} kg。",'',
        '## 整机和右侧关节','',
        '| 情景 | kg | 对 C 变化 kg | 质心 X / Y / Z mm | 腕俯仰 kg·m² | 肘俯仰 kg·m² | 肩俯仰 kg·m² |',
        '|---|---:|---:|---|---:|---:|---:|'])
    for key,v in states.items():
        w=v['whole'];j=v['axes']
        vals=[j[k+'_pitch_R']['rigid_axial_kgm2'] for k in ('wrist','elbow','shoulder')]
        lines.append(f"| {v['label']} | {w['mass_kg']:.4f} | {w['mass_kg']-total:+.4f} | {triple(w['com_mm'])} | "+
                     ' | '.join(f'{x:.5f}'for x in vals)+' |')
    if proof['covers']:
        lines.extend(['','## 盖板替换','',
            '叠加时以不含电源和新增线束的外置盘机械账为参照。同名安装件先扣后加。','',
            '| 组 | 新装件 | 取代旧件 | 净额 kg |','|---|---:|---:|---:|'])
        for k,r in proof['covers'].items():
            lines.append(f"| {k} | {len(r['installed'])} | {len(r['credited'])} | {r['net_kg']:+.5f} |")
        lines.extend(['',f"这些盖板及固定件共净增 {sum(r['net_kg']for r in proof['covers'].values()):.5f} kg。"
                      '安装材料仅计已明确建模和列账的项目。'])
    lines.extend(['','## 边界','',
        '全部轴向惯量是指定姿态、相关远端部件锁定时的质量分布投影。以原轴线为基准，张量单位 kg·m²，重力矩单位 N·m。'
        '未计传动反射项、滑移、闭链速度耦合、手指驱动及负载，不能推出动态扭矩或搬运能力。'
        '替换后旧 grip 控制、驱动反射、指部接触形体和掌感映射全部失效。供应方模型每手 18 个独立输入、4 个从动关节，需另建新接口。','',
        f"按手册 24 V、每只最高 10 A 的标称输入做体量对比。[RSD-300 资料]({MEANWELL}) 的 1.19 kg 取自单位包装栏，作为独立两台转换器的量级参照。"
        '现有 12 V 参考件没有抵扣。电源质量位置采用柜内或骨盆现有设备旁的对称参考点，未验证其实际空间、功率、散热或安装条件。'
        '线束以 C 的机械截面及长度系数计算。低档只沿前臂试计共享铜导管，其他档增加单独电源线和数据线。'
        '实际布线、动态弯曲、原配线缆是否含重、供电输入支路、支持座、接口转换和防护仍未确定。','',
        'retired.csv、retired_cad.json 保存退役明细。binding.json 保存候选安装坐标、每链质量、惯量、传动边界和源文件指纹。'
        'states.json 与 axes.csv 给出全部场景及双侧结果。'])
    (out/'report_zh.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def run(args):
    trial=args.trial.resolve()
    out=args.out.resolve()
    require(out.is_relative_to(OUT.resolve()),'Restricted output path')
    out.mkdir(exist_ok=True,parents=True)
    inputs=[B/'parts.json',B/'mci.json',B/'services.json',CONTRACT,CAD,URDF,DOC,
            DG/'interface.step',trial/'manifest.json',Path(__file__)]
    pins={rel(f):sha(f)for f in inputs}
    old,debits,joints,base=old_records()
    retired=[n for s in SIDES for n,x in debits.items()if x['side']==s and old[n]['category']=='cad']
    require(len(retired)==len(set(retired))==90,'Expected 90 CAD retirements')
    if (out/'retired_cad.json').is_file():
        require(read(out/'retired_cad.json')==retired,'CAD retirement list changed')
    else:dump(out/'retired_cad.json',retired)
    proof=dict(ledger_sha256=sha(B/'mci.json'),trial_sha256=sha(trial/'manifest.json'),removals={},sources=pins)
    for s in SIDES:
        breakdown={}
        for n,x in debits.items():
            if x['side']!=s:continue
            rec=breakdown.setdefault(x['reason'],dict(count=0,kg=np.zeros(3)))
            rec['count']+=1
            rec['kg']+=old[n]['mass_range_kg']
        proof['removals'][s]=breakdown
    visual=read(trial/'manifest.json')
    source=visual['metadata']
    info=source['details']
    require(source['source_sha256']==sha(CAD)and info['urdf_sha256']==sha(URDF),'Stale vendor or C source')
    require(set(info['retired'])==set(retired),'Visual and accounting debit sets differ')
    table={r['name']:r for r in visual['parts']}
    require(len(table)==len(visual['parts']) and not set(retired)&table.keys(),'Duplicate or retained removed parts')
    proof['vendor_commit']=info['vendor_commit']
    records,q=supplier(args.pose)
    require(q.keys()==info['q_rad'].keys(),'Joint identity mismatch')
    for n,v in q.items():np.testing.assert_allclose(v,info['q_rad'][n],atol=1.e-10,rtol=0.)
    native=properties(bd.import_step(DG/'interface.step').wrapped)
    frames_src=source['stance']['world_transforms_mm']
    fixed=[r for n,r in old.items()if n not in debits]
    bridges=[]; mounts={}
    for s in SIDES:
        mounts[s]=mounting(s,joints,args.offset,args.spin)
        np.testing.assert_allclose(mounts[s],np.array(frames_src['arm'])@info['mount_in_arm_frame'][s],
                                   atol=1e-8,rtol=0.)
        bridges.append(adapter(s,mounts[s],info['adapter_kg_each'],native))
    def raw_tools(outside,allocation='proportional'):
        return [r for s in SIDES for r in mounted(records,s,mounts[s],outside,allocation)]
    supplier_rows=raw_tools(True)
    geometry=spatial_screen(supplier_rows,table,trial,pins)
    def tools(outside,allocation='proportional'):
        selected=raw_tools(outside,allocation)
        return [dict(r,**geometry[r['name']],basis='Supplier proportion and actual placed solid moments')for r in selected]
    body=tools(True); included=tools(False)
    expected={'dg_'+r['name']for r in body}|{r['name']for r in bridges}
    require(expected=={n for n in table if n.startswith('dg_')},'Vendor render and rigid bodies differ')
    proof.update(independent_channels=18,follower_channels=4,mount_world_mm=mounts,angles_rad=q,
        supplier_kg=TOOL_KG,source_urdf_kg=sum(r['mass_kg']for r in records),
        supplier_mass_reference=TESOLLO,converter_mass_reference=MEANWELL,adapter_kg=info['adapter_kg_each'],
        adapter_geometry=native,adapters=bridges,urdf_kit_plate_included=included,urdf_kit_plate_extra=body,
        urdf_spatial_counterexample=supplier_rows,
        new_part_key='Prefix dg_ for supplier link names. Adapters keep their literal keys.',
        retain='wrist gimbal and pitch/yaw mechanics, spline collar, common mounts, original conduits',
        remove_control=['grip_L','grip_R'],control_scope='No runtime hand contract or independent-joint energy qualification.')
    states={}
    def evaluate(key,label,items):
        require(len(items)==len(set(x['name']for x in items)),key+' duplicate accounting')
        w=combined(items)
        axes_data={k:v for s in SIDES for k,v in joint_stats(items,joints,s).items()}
        by_body=defaultdict(list)
        for r in items:by_body[r['body']].append(r)
        bodies={k:combined(v)for k,v in by_body.items()}
        # Aggregate rigid-body check at the common mass datum.
        back=rollup((r['mass_kg'],r['com_mm'],r['inertia_com_kg_m2'])for r in bodies.values())
        for field in w:np.testing.assert_allclose(w[field],back[field],atol=1.e-9,rtol=0.)
        states[key]=dict(label=label,whole=w,axes=axes_data,delta_kg=w['mass_kg']-base['mass_kg'],
                         delta_com_mm=w['com_mm']-base['com_mm'],hand_lumped={s:bodies['hand_'+s]for s in SIDES})
    evaluate('dry_c','C 原版',list(old.values()))
    for k,v in states['dry_c']['whole'].items():np.testing.assert_allclose(v,base[k],atol=1.e-9,rtol=0.)
    evaluate('included','成品含盘＋转接板',fixed+included+bridges)
    replacement=fixed+body+bridges
    evaluate('additional','成品另计盘＋转接板',replacement)
    evaluate('vendor_spatial','另计盘，原始质心惯量对照',fixed+supplier_rows+bridges)
    uniform=[]
    for s in SIDES:
        volume=sum(r['volume_mm3']for r in body if r['body']=='hand_'+s and not r['name'].startswith('l_dg_mount'))
        for r in body:
            if r['body']=='hand_'+s:
                uniform.append(r if r['name'].startswith('l_dg_mount')else dict(r,mass_kg=TOOL_KG*r['volume_mm3']/volume))
    evaluate('uniform','另计盘，等密度分配对照',fixed+uniform+bridges)
    np.testing.assert_allclose(states['additional']['whole']['mass_kg']-states['included']['whole']['mass_kg'],.1,atol=1.e-9)
    for split,label in [('base','差额归基座'),('fingers','差额归手指')]:
        evaluate(split,'另计盘，'+label,fixed+tools(True,split)+bridges)
    service_sets={}
    for mode,area,level,description in [('shared','torso',0,'短线、共用导管'),
            ('dedicated','torso',1,'独立线束'),('delayed','torso',2,'长线与附件重档'),
            ('lower','pelvis',1,'骨盆电源对照')]:
        sets=[accessories(s,mounts[s],old,joints,area,level)for s in SIDES]
        bolts,wires,dc=([r for group in sets for r in group[i]]for i in range(3))
        service_sets[mode]=dict(screws=bolts,branch=wires,converter=dc)
        if mode=='dedicated':
            evaluate('wired','另计盘＋螺钉与新线束',replacement+bolts+wires)
        evaluate(mode,'另计盘＋双电源，'+description,replacement+bolts+wires+dc)
    proof['optional_mass']=service_sets
    require(len(args.kits)==len(set(args.kits)),'Duplicate cover group')
    extras,groups,index_pins=covers(args.kits,table)
    pins.update(index_pins)
    proof['covers']=groups
    rigid=replacement
    visual_names=set(table)
    if groups:
        require(len({x['name']for x in extras})==len(extras),'Repeated hatch item')
        revised=list(replacement)
        consumed=set()
        for kit,record in groups.items():
            candidates=[v for v in extras if v['basis']==kit]
            if kit in info:
                require(info[kit]['sha256']==pins[rel(V/'parts'/kit/'index.json')],kit+' render signature changed')
                require(all(n in table for n in record['installed']),kit+' visual rows missing')
            credit={v['name']for v in candidates if v['name']in old}|set(record['explicit_removals'])
            require(not credit&debits.keys(),'Old hand hardware debited again')
            require(not credit&consumed,'Duplicate legacy credit')
            require(all(n in old and old[n]['allocation_fraction']==1 for n in credit),
                    'Partial assembly credit requires a new distribution')
            consumed.update(credit)
            record.update(credited=sorted(credit),
                          net_kg=sum(v['mass_kg']for v in candidates)-sum(old[n]['mass_kg']for n in credit))
            visual_names.difference_update(record['explicit_removals'])
            visual_names.update(record['installed'])
            revised=[v for v in revised if v['name']not in credit]+candidates
            evaluate(kit,'另计盘，累计至 '+kit,revised)
        extra=service_sets['dedicated']
        evaluate('with_hatches','所列盖板＋螺钉、线束与双电源',revised+extra['screws']+extra['branch']+extra['converter'])
        proof['hatch_components']=extras
        rigid=revised
    reports.write_csv(out/'retired.csv',['name','side','reason','old_body','category','light_kg','nominal_kg','heavy_kg'],
        ([n,r['side'],r['reason'],old[n]['body'],old[n]['category'],*old[n]['mass_range_kg']]for n,r in debits.items()))
    reports.write_csv(out/'axes.csv',['case','joint','subtree_kg','Irigid_kgm2','delta_Irigid_kgm2','gravity_nm','x_mm','y_mm','z_mm'],
        ([case,k,v['mass_kg'],v['rigid_axial_kgm2'],v['rigid_axial_kgm2']-states['dry_c']['axes'][k]['rigid_axial_kgm2'],
          v['gravity_moment_nm'],*v['com_mm']]for case,r in states.items()for k,v in r['axes'].items()))
    for path,digest in pins.items():
        require(sha(ART.parents[1]/path)==digest,'Input changed during study: '+path)
    dump(out/'binding.json',proof)
    dump(out/'states.json',states)
    report(out,states,proof,base)
    service=service_sets['dedicated']
    export_rigid(out/'rigid.json',rigid,proof,base,visual_names,'mechanical')
    export_rigid(out/'rigid_power_reference.json',rigid+service['screws']+service['branch']+service['converter'],
                 proof,base,visual_names,'power_sensitivity_only')
    for k,v in states.items():
        print(k,round(v['whole']['mass_kg'],5),v['whole']['com_mm'].round(4),round(v['axes']['wrist_pitch_R']['rigid_axial_kgm2'],5))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial',type=Path,default=DG/'gripper')
    parser.add_argument('--out',type=Path,default=OUT)
    parser.add_argument('--kits',nargs='*',default=[])
    parser.add_argument('--offset',type=float,default=52.5)
    parser.add_argument('--spin',type=float,default=0.)
    parser.add_argument('--pose',type=float,nargs=3,default=[79.,19.,15.])
    run(parser.parse_args())

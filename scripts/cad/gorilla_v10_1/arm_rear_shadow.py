"""Arm-only orthographic depth audit of the actual C meshes and optional integral test bones.
For each target class, count two different properties: interception by its own
load-bearing casting at least 3 mm closer to the observer, and actual direct
visibility after all right-arm meshes occlude one another. Hull area and summed
individual projected areas are not involved.
"""
from pathlib import Path
import numpy as np
import trimesh
import json
import sys
import hashlib
from gorilla_v10_arm_shadow import zbuf

BASE=Path(__file__).resolve().parents[3]
STUDY=BASE/'artifacts/gorilla_v0_2/v10_1/arm_work/rear_study'
C=STUDY.parents[1]/'revision_c'
UPPER='humerus_outer_cortical_bone_R'
LOWER='forearm_outer_cortical_bone_R'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def group(n):
    if n==UPPER:return 'U.bone'
    if n==LOWER:return 'F.bone'
    if n.startswith(('humerus_elbow_pushrod','humerus_elbow_motor_crank','elbow_amber_bellcrank',
                     'elbow_pushrod_pin','humerus_elbow_motor_shaft')):return 'U.linkage'
    if n.startswith(('forearm_tendon_pin','forearm_wrist_pitch_pushrod','forearm_wrist_grasp_pushrod',
                     'forearm_wrist_pitch_amber_crank','forearm_wrist_grasp_crank',
                     'forearm_wrist_pitch_shaft','forearm_wrist_grasp_shaft')):return 'F.linkage'
    if n.startswith(('arm_elbow_motor','arm_turn_motor')):return 'U.motor_insert'
    if n.startswith(('arm_wrist_motor','arm_ulna_motor')):return 'F.motor_insert'
    if n.startswith(('humerus_roll_motor','humerus_elbow_motor')):return 'U.motor_case'
    if n.startswith(('forearm_wrist_pitch_motor','forearm_wrist_grasp_motor')):return 'F.motor_case'
    if n.startswith('board_'):return 'U.boards'
    if n.startswith('humerus_ecat_port'):return 'U.ports'
    if n.startswith('humerus_ecat_'):return 'U.board_support'
    if n.startswith('forearm_cooling_fin_core'):return 'F.cooler'
    if n.startswith('forearm_copper_conduit'):return 'F.conduit'
    if n.startswith('humerus_copper_conduit'):return 'U.conduit'
    return 'other'

def evaluate(tag,step=1.):
    folder=STUDY/tag;folder.mkdir(exist_ok=True,parents=True)
    source=C/'posed'
    m=json.loads((source/'manifest.json').read_text())
    T=np.array(m['metadata']['stance']['world_transforms_mm']['arm'])
    groups={};proof={}
    for p in m['parts']:
        n=p['name']
        if p['subassembly']!='arm_R':continue
        f=source/p['mesh_stl']
        change=folder/(n+'.stl')
        if n in (UPPER,LOWER) and change.is_file():
            f=change
            mesh=trimesh.load(f,process=False).apply_transform(T)
        else:
            mesh=trimesh.load(f,process=False)
        groups.setdefault(group(n),{})[n]=mesh.triangles
        proof[n]=sha(f)
    # Include the removable close-out with the primary lateral frame. The
    # separate standoffs and screws are occluders but never count as a shield.
    kit=folder if tag!='publish' else C.parent/'parts/hatch_upper'
    if (kit/'index.json').exists():
        for n,r in json.loads((kit/'index.json').read_text())['modules'].items():
            if not n.endswith('_R'):continue
            f=kit/(n+'.stl')
            mesh=trimesh.load(f,process=False).apply_transform(T)
            groups['U.bone' if '_closure_' in n else 'other'][n]=mesh.triangles
            proof[n]=sha(f)
    views={}
    for label,theta in [('front',0.),('rear',180.),('rear_inboard',215.)]:
        q=np.deg2rad(theta);u,v=np.sin(q),np.cos(q)
        matrix=np.array([[-v,0,u],[u,0,v],[0,1,0]])
        layer={}
        for name,items in groups.items():
            tri=(np.concatenate(list(items.values()))-[610.,0.,0.])@matrix
            grid=zbuf(tri,step)
            layer[name]=grid
        surface=np.maximum.reduce(list(layer.values()))
        results={}
        targets={k:x for k,x in layer.items() if k!='other' and not k.endswith('.bone')}
        for prefix in ('U','F'):
            targets[prefix+'.all']=np.maximum.reduce([x for k,x in targets.items() if k.startswith(prefix+'.')])
        for k,depth in targets.items():
            valid=np.isfinite(depth)
            mesh=layer[k[0]+'.bone']
            coverage=mesh[valid]-depth[valid]>=3.
            exposed=surface[valid]-depth[valid]<=.001
            results[k]=dict(projected_mm2=round(int(valid.sum())*step**2,2),direct_mm2=round(int(exposed.sum())*step**2,2),
                 direct_pct=round(float(exposed.mean())*100,2),shield_3mm_pct=round(float(coverage.mean())*100,2))
        views[label]=results
        print(label,{k:(v['shield_3mm_pct'],v['direct_pct']) for k,v in sorted(results.items())},flush=True)
    report=dict(method=__doc__,source=sha(source/'manifest.json'),grid_mm=step,view_convention='Front +Y. Rear -Y. Rear inboard -Y tilted 35 degrees toward -X. Arm in its placed C pose.',
                mesh_hashes=proof,groups={k:list(g) for k,g in groups.items()},views=views)
    (folder/'visibility.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':evaluate(sys.argv[1])

"""Summarize body masses, pose checks and hard-stop counterexamples of this kit.
Run rotary_check.py --kits arms_final boards pelvis power upper sense knee rotary,
then rotary_sweep.py and this script in the same environment as the sweep.
"""
from collections import defaultdict
import rotary_sweep as sw
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from v101_kit import *
from gorilla_v10_1.frames import body_for

OUT=H/'rotary_work'
PART=H/'parts/rotary/index.json'


def inspect(label,trace,mat,mask):
    """Minimum across all exterior solids in a right-side pose, even for nested solids."""
    pairs=[]
    for i in sw.active:
        c=sw.bounds[i].mean(axis=0)
        h=.5*np.diff(sw.bounds[i],axis=0).ravel()
        half=abs(mat[:3,:3])@h
        mid=mat[:3,:3]@c+mat[:3,3]
        lo,hi=sw.bounds[:,0],sw.bounds[:,1]
        lower=np.linalg.norm(np.maximum(0,np.maximum(mid-half-hi,lo-mid-half)),axis=1)
        for j in np.flatnonzero(mask):
            pairs.append((float(lower[j]),i,int(j)))
    tr=sw.gp_Trsf()
    tr.SetValues(*mat[:3,:].ravel().tolist())
    best=np.inf
    calls=0
    bad=[]
    for bound,i,j in sorted(pairs):
        if bound>best+1.e-5: break
        dist=BRepExtrema_DistShapeShape(sw.solid(i).wrapped.Moved(sw.TopLoc_Location(tr)),sw.solid(j).wrapped)
        assert dist.IsDone() and dist.NbSolution()
        gap=dist.Value()
        calls+=1
        if gap<best:
            best=gap
            nearest=[sw.names[i],sw.names[j]]
        if gap<1.e-5:
            volume=sw.native(i,j,mat)
            if volume>1.e-4:
                bad.append(dict(pair=[sw.names[i],sw.names[j]],volume_mm3=volume))
    assert np.isfinite(best)
    r=dict(scope=label,angles_deg=trace,comparator_parts=int(mask.sum()),shape_distance_calls=calls,closest_pair=nearest,gap_mm=best,intersections=bad)
    print(label,trace,nearest,best,len(bad),flush=True)
    return r


def inventory(kit,selection):
    sites={}
    claimed=[]
    for j,d in kit['extra']['sites'].items():
        mass=defaultdict(float)
        links=defaultdict(float)
        old=sum(OLDPART[n]['mass_kg']for n in d['inputs'])
        names=d['inputs']+d['additions']
        for n in names:
            r=kit['modules'][n]
            mass[r['h1']['kind']]+=r['mass_kg']
            links[body_for(r)]+=r['mass_kg']
            for ext in ['brep','stl']:
                assert r['h1'][ext+'_sha256']==hashfile(PART.parent/(n+'.'+ext))
        claimed+=names
        count=1 if j.startswith('waist') else 2
        expected=selection['motors'][j]['catalog_motor_kg']*count
        assert abs(mass['size_proxy']-expected)<1.e-6
        sites[j]=dict(position_count=count,old_kg=old,new_kg=sum(mass.values()),delta_kg=sum(mass.values())-old,
            motor_only_kg=expected,kg_by_basis=dict(mass),kg_by_kinematic_group=dict(links),occurrences=len(names))
    assert sorted(claimed)==sorted(kit['modules'])
    assert kit['extra']['selection_sha256']==hashfile(OUT/'selection.json')
    return sites


def run():
    sw.setup()
    arm='arms_final' if 'arms_final' in sw.refs else 'arms'
    check_file=OUT/f'check_{arm}_boards_pelvis_power_upper_sense_knee_rotary.json'
    checks=json.loads(check_file.read_text())
    sweep=json.loads((OUT/'sweep.json').read_text())
    assert checks['source']==sweep['inputs']==sw.refs
    kit=json.loads(PART.read_text())
    sites=inventory(kit,json.loads((OUT/'selection.json').read_text()))
    probes=[]
    p=np.isin(sw.links,['pelvis','waist_yaw','torso'])
    for a in [-17,-16,-14,-11]:
        probes.append(inspect('yaw against fixed pelvis and torso',{'hip_yaw_R':a},sw.yaw(a),p))
    for a in [-36,-35,-31,-27]:
        probes.append(inspect('pitch against thigh',{'hip_pitch_R':a},np.linalg.inv(sw.flex(a)),sw.links=='thigh_R'))
    arm_parts=np.array([(r['subassembly']=='arm_R' and r['link']!='shoulder_pitch_R')for r in sw.rows.values()])
    for a,b,c in [(12,-16,24),(28,-4,19),(28,-4,3)]:
        probes.append(inspect('rear cartridge against arm',
            {'hip_yaw_R':a,'shoulder_pitch_R':b,'shoulder_roll_R':c},np.linalg.inv(sw.shoulder(b,c))@sw.yaw(a),arm_parts))
    service=min(sw.bounds[i,0,0] for i in sw.active)-146.
    assert service>0
    review=dict(
        status='Neutral and two specified grounded configurations screened. Reject unrestricted former joint ranges.',
        inputs=sw.refs,parent_sha256=kit['source'],selection_sha256=kit['extra']['selection_sha256'],
        checks_sha256=hashfile(check_file),sweep_sha256=hashfile(OUT/'sweep.json'),summary=kit['summary'],sites=sites,
        total_motor_only_kg=sum(r['motor_only_kg']for r in sites.values()),
        mass_scope='Per site family, left and right combined where fitted. Motor envelopes carry catalog mass. CAD seats use material density. Reducers, holding elements, bearings and sensors use equivalent density in assigned volumes. No wire or power board included. Reflected armature lives only in the drive model.',
        neutral_occt_check=checks,pose_order_deg=['knee_pitch','ankle_pitch','lean','shoulder_pitch'],
        probes=probes,extrema_scope='Right rear roll drive exterior only versus named families at exact probe poses. Positive clearance of one family does not cover the rest of the machine. Mirrored recommendations assume mirrored parts and the same global +Z hip yaw axis. No through-range guarantee.',
        service_right_mm=dict(assumed_max_extraction_x=146.,nominal_lateral_separation=service,scope='Straight posterior -Y withdrawal at neutral with 1 mm allowance. No tool or swept service approval.'),
        recommendation_deg=dict(hip_yaw_R_min=-14,hip_yaw_L_max=14,hip_pitch_min=-31,
                                command_hip_yaw_R_min=-11,command_hip_yaw_L_max=11,command_hip_pitch_min=-27),
        qualification='These are one-sided exclusions. Enforce tighter limits and coupled restrictions from whole-machine checks. Shoulder adduction requires a full arm and leg clearance assessment. No procurement, torque, fatigue, holding, thermal, dynamic or manufacturing release.')
    assert sw.refs=={s:hashfile(H/'parts'/s/'index.json') for s in sw.refs}
    dump(OUT/'review.json',review)


if __name__=='__main__':run()

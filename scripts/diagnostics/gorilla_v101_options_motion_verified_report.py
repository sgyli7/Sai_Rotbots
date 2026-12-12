"""Rebind pairing, current support witnesses and retained motion failures."""
from collections import Counter
from pathlib import Path
from gorilla_v101_options_motion_verified import H, read, save, sha, SOURCE, DEST, PREVIOUS
from gorilla_v101_options_motion_limits import bound

ISSUES=[
('腰部四支撑杆与偏航承座','同体接触已核实',['waist_front_stabilizer_strut','waist_rear_spine_strut','waist_gimbal_yoke','waist_yaw_titanium_collar','waist_yoke_keeper','waist_pitch_trunnion_cap']),
('两侧肩根桁架','同体接触已核实',['torso_shoulder_truss_brace']),
('肩俯仰承座、花键轴与压环','支座接触与活动间隙已分别核实',['torso_shoulder_lock_ring','shoulder_pitch_lock_ring','shoulder_pitch_stator','shoulder_pitch_spline_axle','shoulder_pitch_bronze_washer']),
('肩滚转桥、偏航压环及轴颈','支座接触与活动间隙已分别核实',['shoulder_roll_drum','shoulder_roll_drive_hub','shoulder_yaw_lock_ring','shoulder_yaw_drive_axle','shoulder_roll_arch']),
('背部进风腔与检修轨','同体接触已核实',['torso_dorsal_service_rail','torso_dorsal_intake_plenum']),
('背部进风环与排气饰条','同体接触已核实',['torso_dorsal_inlet_ring','torso_dorsal_exhaust_trim']),
('后下轭与舱门密封条','同体接触已核实',['torso_dorsal_lower_yoke','torso_dorsal_door_seal']),
('肋架、分配歧管及端帽','同体接触已核实',['torso_flank_bionic_ribs','torso_side_rib_manifold','torso_side_manifold_cap']),
('侧腹铜管与软管','歧管端已接触，另一端待核实',['torso_ribcage_copper_line','torso_ribcage_flex_hose']),
('髋外端盖、色环与骨盆标识','待补实物座面或保留方式',['hip_outer_endcap','hip_outer_amber_ring','pelvis_front_amber_accent']),
('踝滚转端帽与轴衬','待区分运转间隙与轴向保持',['ankle_roll_cap','ankle_roll_bronze']),
('足底传感导管与前后掌弹簧','待补管夹与预压边界',['foot_sensor_conduit','foot_forefoot_coil_spring','foot_heel_coil_spring','foot_forefoot_spring_perch','foot_heel_spring_perch']),
('上臂与前臂铜管','待核对远端接口及夹持',['humerus_copper_conduit','forearm_copper_conduit']),
('上臂滚转电机组与内部肋网','待补承座与锚固',['humerus_roll_motor','humerus_roll_journal','humerus_inner_trabecular_web']),
('腰部阻尼件与侧腹执行件','待补铰接或退役',['torso_front_waist_damper','torso_front_damper_collar','torso_flank_hyd','torso_lumbar_cyl'])]


def run():
    names=['screen','verification','angle_comparison','identity','contact/seat_measurements']
    files={k:DEST/(k+'.json')for k in names}
    s,v,angles,identity,seats=[read(p)for p in files.values()]
    before=s['pins']['verified_parent'];after=sha(SOURCE/'manifest.json')
    assert before==sha(PREVIOUS.parent/'posed/manifest.json')
    assert after==identity['pins']['field']==angles['pins']['field']==s['pins']['field']==v['source']==seats['source']
    assert v['screen_sha256']==sha(files['screen'])
    stats={}
    lookup={}
    for tag,path,target in [('before',PREVIOUS,before),('after',DEST,after)]:
        contact=path/'contact'
        nset=['connectivity','endpoints','visibility','native_distances']
        files.update({tag+'_'+n:contact/(n+'.json')for n in nset})
        g,ends,vis,dist=[read(contact/(n+'.json'))for n in nset]
        assert g['pins']['fit']==target==ends['pose']==vis['pose']==dist['pose']
        stats[tag]={k:dict(components=r['count'],largest=r['sizes'][0],isolated=len(r['isolated']))for k,r in g['all_components'].items()}
        end={p['name']:p['ends']for p in ends['rows']}
        lookup[tag]={r['name']:dict(degree=r['degree'],max_area_mm2=r['max_projected_mm2'],view=r['best_view'],
             in_one_mm_main=not any(r['name']in group for group in g['all_components']['1.0']['outside_main']),
             endpoint_tests=end.get(r['name']),nearest_checked_native=dist['nearest_checked'].get(r['name']))for r in vis['rows']}
    issues=[]
    for i,(title,status,prefixes)in enumerate(ISSUES,1):
        objects={}
        for n in sorted(set(lookup['before'])|set(lookup['after'])):
            if not n.startswith(tuple(prefixes)):continue
            objects[n]={tag:d.get(n)for tag,d in lookup.items()}
        assert objects
        issues.append(dict(id=i,title=title,assessment=status,parts=objects))
    seating=[q for q in seats['rows']if not q['running_clearance']]
    clear=[q['gap_mm']for q in seats['rows']if q['running_clearance']]
    profiles=angles['profiles']
    for name,p in profiles.items():
        assert p['stats']['sha256']==sha(DEST/(name+'.json'))
        assert p['stats']['cases']==s['linked_checks'][name]['samples']
    counts={n:dict(samples=p['stats']['cases'],prior_hits=p['old_hits'],new_hits=p['new_hits'],
         changed=p['changed_states'],observed_floor_mm=p['stats']['observed_floor_mm'])for n,p in profiles.items()}
    lower=bound(H/'hand5',DEST,[profiles['dense_all_'+str(k)]['stats']for k in (8,9,10)])
    nonempty=[r for r in v['results']if r['result']!='no_common']
    bad=bool(seats['misses'] or nonempty or any(p['changed_states']for p in profiles.values()))
    result=dict(scope=__doc__+' Discrete geometry only. Running clearances are not counted as attachments. The 1 mm graph screens spatial gaps, not bearing or fastening adequacy.',
        before=before,after=after,script=sha(Path(__file__)),files={n:sha(f)for n,f in files.items()},delta=s['delta'],
        contacts=stats,expected_seats=len(seating),seat_gaps=seats['misses'],max_seat_distance_mm=max(r['gap_mm']for r in seating),
        running_gaps=len(clear),running_gap_range_mm=[min(clear),max(clear)],review=issues,
        poses=len(s['refs']['poses']),leading_roll_trials=len(s['refs']['abduct']),individual_endpoints=len(s['refs']['restricted']),
        rigid_states=len(s['records']),native_counts=v['summary'],new_pairs_needing_review=nonempty,
        angular_samples=sum(q['samples']for q in s['linked_checks'].values()),angle_profiles=counts,
        hand_leg_only_interpolation=lower,unrestricted_clearance=False,hardware_release=False)
    save(DEST/'summary.json',result)
    print(stats,len(seating),len(clear),len(nonempty),bad)
    return int(bad)


if __name__=='__main__':raise SystemExit(run())

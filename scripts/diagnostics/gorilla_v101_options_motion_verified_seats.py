"""Measure intended contacts and separate bearing running gaps in the new assembly."""
from collections import Counter
import multiprocessing as mp
from pathlib import Path
import math
from gorilla_v101_options_motion_verified import H, read, save, sha, SOURCE, DEST
from gorilla_v101_options_motion_field_verify import shapes
import gorilla_v10_connectivity as native


def interfaces():
    out=[]
    def add(category,a,b,gap=False):
        out.append(dict(category=category,pair=[a,b],running_clearance=gap))
    for member in read(H/'parts/duct_fit/index.json')['extra']['records']:
        for target in member['targets']:
            add('dorsal',member['member'],target)
    for n,targets in read(H/'parts/rib_fit/index.json')['extra']['interfaces'].items():
        for target in targets:add('side',n,target)
    for target in ('waist_pitch_actuator_drum','rotary_waist_yaw_spindle','rotary_waist_yaw_boss','waist_yaw_titanium_collar'):
        add('waist','waist_gimbal_yoke',target)
    for side in ('R','L'):
        def key(n):return n+'_'+side
        for i in (0,1):
            for target in ('waist_gimbal_yoke','waist_yaw_titanium_collar'):
                add('waist',key('waist_yoke_keeper_'+str(i)),target)
        add('waist',key('waist_pitch_trunnion_cap'),'torso_flank_bulkhead_frame')
        for n in ('torso_shoulder_truss_brace','torso_shoulder_lock_ring'):
            add('shoulder',key(n),'torso_flank_bulkhead_frame')
        for n,target in [
            ('torso_shoulder_lock_ring','torso_shoulder_socket_housing'),
            ('shoulder_pitch_lock_ring','shoulder_pitch_stator'),
            ('shoulder_pitch_stator','torso_shoulder_socket_housing'),
            ('shoulder_pitch_bronze_washer','shoulder_roll_carrier'),
            ('shoulder_pitch_spline_axle','shoulder_roll_carrier'),
            ('shoulder_roll_drum','shoulder_roll_carrier'),
            ('shoulder_roll_drum','shoulder_roll_drive_hub'),
            ('shoulder_yaw_lock_ring','shoulder_roll_arch'),
            ('shoulder_yaw_lock_ring','shoulder_yaw_drum'),
            ('shoulder_yaw_drive_axle','humerus_outer_cortical_bone')]:
            add('shoulder',key(n),key(target))
        for n,target in [('shoulder_pitch_stator','shoulder_pitch_spline_axle'),
                         ('shoulder_pitch_spline_axle','arm_pitch_bearing'),
                         ('shoulder_roll_drive_hub','shoulder_roll_spindle'),
                         ('shoulder_yaw_drive_axle','shoulder_yaw_drum'),
                         ('shoulder_yaw_drive_axle','arm_yaw_bearing')]:
            add('running_gap',key(n),key(target),True)
    return out


def run():
    doc=read(SOURCE/'manifest.json')
    parent=sha(SOURCE/'manifest.json')
    parts={r['name']:r for r in doc['parts']}
    rows=interfaces()
    names=sorted({n for r in rows for n in r['pair']})
    native.FACES[:]=[]
    sources={}
    for n in names:
        obj,p=shapes(SOURCE,doc,parts[n],n)
        sources[n]=sha(p)
        native.FACES.append(list(native.faces(obj)))
    jobs=[(names.index(r['pair'][0]),names.index(r['pair'][1]),math.inf)for r in rows]
    print('pairs',len(rows),'objects',len(names),flush=True)
    with mp.get_context('fork').Pool(4)as pool:
        native.BOUNDS[:]=pool.map(native.bounds,range(len(names)))
    with mp.get_context('fork').Pool(4)as pool:
        for record,response in zip(rows,pool.imap(native.measure,jobs)):
            record.update(response)
    counts=Counter(r['category']for r in rows)
    misses=[r for r in rows if 'error'in r or not r['running_clearance'] and r['gap_mm']>.0001]
    print(counts,'seat gaps',misses,flush=True)
    print('running',[(r['pair'][0],r.get('gap_mm'))for r in rows if r['running_clearance']],flush=True)
    cells=read(DEST/'contact/endpoints.json')['rows']
    braces=[r for r in cells if 'shoulder_truss_brace'in r['name']]
    assert len(braces)==2
    save(DEST/'contact/seat_measurements.json',dict(scope=__doc__+' Nominal geometry only. Zero distance does not demonstrate strength, fastening, adhesive retention or effective bearing fit.',
         source=parent,script=sha(Path(__file__)),parts=sources,rows=rows,counts=counts,misses=misses,brace_ends=braces))


if __name__=='__main__':run()

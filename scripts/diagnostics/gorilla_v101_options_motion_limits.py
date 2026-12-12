"""Combine the half-closed and open hand screens; bound hand-to-leg interpolation only."""
import numpy as np
from pathlib import Path
from gorilla_v101_options_motion import H,C,sha,read,save,TRI


def summarize(path,expected):
    data=read(path)
    assert data['pins']['fit']==expected
    n=len(data['pitch_deg'])*len(data['yaw_mount_y_deg'])
    assert len(data['rows'])==60 and all(r['samples']==n for r in data['rows'])
    cases=[(r['case'],r['side'])for r in data['rows']]
    assert len(set(cases))==60
    gaps=[dict(case=r['case'],side=r['side'],**r['minimum_below_60mm'])for r in data['rows']if r['minimum_below_60mm']]
    return dict(sha256=sha(path),cases=data['side_configurations'],hits=data['hit_configurations'],
        nearest=min(gaps,key=lambda x:x['gap_mm']) if gaps else None,
        observed_floor_mm=min([60.]+[x['gap_mm']for x in gaps]),
        pitch_spacing_deg=float(max(np.diff(data['pitch_deg']))),yaw_spacing_deg=float(max(np.diff(data['yaw_mount_y_deg']))),
        max_roll_deg=data.get('maximum_other_roll_deg'),lead_roll_deg=data['leading_arm_roll_deg'],
        counterexample=next((dict(label=r['case'],side=r['side'],**r['impacts'][0])for r in data['rows']if r['impacts']),None))


def bound(root,folder,results):
    doc=read(root/'fit/manifest.json')
    states=read(C/'motion_work/contact4ms/screen.json')['records']
    c=read(C/'runtime_work/integrated/nominal/contract.json')
    T=doc['metadata']['stance']['world_transforms_mm']['arm']
    mounts=doc['metadata']['details']['mount_in_arm_frame']
    # Under a single rotation, the distance moved is at most 2R sin(delta/2).
    # Clipping roll to min(original,cap) never amplifies a change in cap.
    allocation=[]
    for side in ('R','L'):
        transform=np.asarray(T)@mounts[side]
        yaw=(transform@[0.,0.,2.,1.])[:3]
        pitch=np.array(c['joints']['wrist_pitch_'+side]['anchor_cad_mm'])
        shoulder=np.array(c['joints']['shoulder_roll_'+side]['anchor_cad_mm'])
        file_radii={}
        for p in doc['parts']:
            n=p['name']
            if not (n.startswith('dg_') and n.endswith('_'+side) and not n.startswith('dg_pitch_')):continue
            raw=np.fromfile(root/'fit'/p['mesh_stl'],dtype=TRI,offset=84)['v'].reshape(-1,3)
            file_radii[n]=float(np.max(np.linalg.norm(raw-yaw,axis=1)))
        ry=max(file_radii.values())
        rp=ry+np.linalg.norm(yaw-pitch)
        distances=[]
        for r in states:
            tf=r['body_transforms_mm']
            p=tf['forearm_'+side]@np.r_[pitch,1.]
            s=tf['shoulder_pitch_'+side]@np.r_[shoulder,1.]
            distances.append(np.linalg.norm(p-s))
        rs=rp+max(distances)
        radii=np.array([ry,rp,rs])
        spacing=np.array([max(v['yaw_spacing_deg']for v in results),max(v['pitch_spacing_deg']for v in results),
                          max(np.diff(sorted(v['max_roll_deg']for v in results)))])
        correction=2*radii*np.sin(np.deg2rad(spacing)/4.)
        allocation.append(dict(side=side,rd_yaw_pitch_roll_mm=radii,spacing_deg=spacing,
                               correction_mm=correction,total_mm=float(correction.sum())))
    observed=min(r['observed_floor_mm']for r in results)
    return dict(scope='For each of 30 otherwise frozen C postures, rigid half-grip moving links vs lower-body meshes only. Shoulder roll follows min(original, cap), cap between -10 and -8 degrees. Full wrist angles, pitch -15 to 20 and local-y yaw -13 to 13 degrees. No interpolation between body poses, no finger motion, loads, tolerance, or dynamics. Nominal triangle-distance estimate; excludes the pitch-fixed collar.',
        derivation='Nearest grid sample is at most half a step on each axis. A chain of rigid rotations gives total point displacement at most the sum of 2R sin(step/4). Upstream radii add the fixed anchor offsets. The leg is fixed under all three changes.',
        sampled=sum(v['cases']for v in results),hits=sum(v['hits']for v in results),
        observed_floor_mm=observed,errors=allocation,nominal_gap_lower_mm=observed-max(r['total_mm']for r in allocation))


def main():
    root=H/'hand5'
    folder=root/'clearance'
    app=read(folder/'posture_comparison.json')
    data={}
    for s in ('fit','open'):
        expected=sha(root/s/'manifest.json')
        assert app['manifest_sha256'][s]==expected
        data[s]={f.stem:summarize(f,expected)for f in sorted((folder/s).glob('corners*.json'))}
    dense=[summarize(folder/'fit'/f'dense_all_{deg}.json',app['manifest_sha256']['fit'])for deg in (8,9,10)]
    assert [r['max_roll_deg']for r in dense]==[-8.,-9.,-10.]
    assert all(r['lead_roll_deg']is None for r in dense)
    interval=bound(root,folder,dense)
    save(folder/'shoulder_limits.json',dict(scope=__doc__,poses_sha=sha(folder/'posture_comparison.json'),
        script=sha(Path(__file__)),corners=data,dense=dense,interpolation=interval))
    print(interval,flush=True)


if __name__=='__main__':main()

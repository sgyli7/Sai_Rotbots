"""Reopen the short-wrist display model for integration datums.
The four radial fixing seats and two exit slots are measured in the mount frame.
The ISO bolt pattern in the axial face belongs to the example robot-side adapter.
"""
from pathlib import Path
import numpy as np
from hand_commercial_datum import rings
from hand_commercial_check import ROOT,load,sha
import trimesh
import json
P=ROOT/'short'
M=load(P/'hands.json')
planes={'wrist_ivory_spline_collar':[-3.6,-4,-5,-9,-15,-19],
        'wrist_gimbal_drum':[-20.1,-21,-24,-27],
        'forearm_wrist_ti_collar':[],
        'dg_adapter':[-19,-10,-1],
        'dg_link_mount':[.25,.84,1.8,3.8,5.2],
        'dg_link_base':[4.6,6.,10.,16.,22.],
        'dg_link_palm':[]}
def solve(side):
    W=np.asarray(M[side]['mount_world'])
    inv=np.linalg.inv(W)
    layers={}
    for n,z in planes.items():
        p=P/'meshes'/(n+'_'+side+'.stl')
        m=trimesh.load_mesh(p).apply_transform(inv)
        layers[n]=dict(sha256=sha(p),bounds_mm=m.bounds.tolist(),sections=[dict(z_mm=h,profiles=rings(m,h))for h in z])
        if n=='dg_link_mount':v=m.vertices
    xyz=np.asarray(v)
    u=xyz[:,:2]
    r=np.linalg.norm(u,axis=1)
    z=xyz[:,2]
    radial=[]
    for a in (0.,78.,180.,-78.):
        d=np.array([np.cos(np.deg2rad(a)),np.sin(np.deg2rad(a)),0.])
        off=xyz@np.array([-d[1],d[0],0.])
        rr=np.hypot(off,z-8.5)
        front=xyz@d
        land=(front>34.) & (front<39.55)
        hole=land & (np.abs(rr-1.7)<.005)
        head_radius=3.25 if abs(a)==78. else 3.
        head=land & (np.abs(rr-head_radius)<.005)
        assert np.any(hole)and np.any(head)
        radial.append(dict(angle_deg=a,axis_world=(W[:3,:3]@d).tolist(),
            head_seat_mm=float(front[head].min()),n_clearance=len(rr[hole]),n_counterbore=len(rr[head]),
            centerplane_mm=8.5,opening_diameter_mm=3.4,head_diameter_mm=2*head_radius,
            nominal_world_landing_mm=(W@np.r_[36.2*d[:2],8.5,1.])[:3].tolist()))
    return dict(local_to_world_mm=W.tolist(),profiles=layers,radial_m3=radial,
                side_exit_angle_estimate_deg=-100. if side=='R' else 100.)
if __name__=='__main__':
    report=dict(scope=__doc__,manifest=sha(P/'manifest.json'),hands=sha(P/'hands.json'),
     evidence='https://cdn.tesollo.com/site/docs/2026/08/7643767b-4d2e-4905-b0b8-9b647f7197ee.pdf#page=18',
     example_mount_kg_in_urdf=M['R']['links']['link_mount']['kg'],
     local='Origin on the robot-side face, +Z distal, +X palmar, angles from +X toward +Y.',
     caution='The physical adapter frame in the manual is an example, not in the stock package. Its URDF mass is already included in the 1.57 kg sum. Confirm by weighing actual hand and cable before assigning mass to a replacement. No tolerance, torque, cable bend or tooling clearance certified.',
     by_side={s:solve(s)for s in ('R','L')})
    for s,k in report['by_side'].items():print(s,[x['head_seat_mm']for x in k['radial_m3']])
    (ROOT/'short_mount.json').write_text(json.dumps(report,indent=2)+'\n')

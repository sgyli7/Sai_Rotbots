"""Combine the new hand wrist geometry with the 30 existing whole-body postures.

The local articulated wrist-to-forearm sweep runs separately. This supplemental
grid targets the rest of the robot. Clearance lower bounds over 60 mm are
not refined further. Only relative poses with the opposing arm left unchanged.
"""
from pathlib import Path
import argparse
import multiprocessing as mp
import numpy as np
import mujoco as mj
from gorilla_v101_options_motion import C,H,Overlay,read,save,sha,stem
import gorilla_v101_options_motion_wrist as w

SETTINGS=None


def sample(task):
    index,side=task
    m=w.ASSEMBLY
    pitch,yaw,fixed,palm=SETTINGS[side]
    state=m.records[index]
    phi=state['body_transforms_mm']
    ref=np.eye(4)
    ref[:3]=phi['forearm_'+side]
    U=np.array([phi[m.bodies[i]]for i in fixed])
    c=np.einsum('ijk,ik->ij',U[:,:,:3],m.center[fixed])+U[:,:,3]
    h=np.einsum('ijk,ik->ij',np.abs(U[:,:,:3]),m.radius[fixed])
    nearest=[];impacts=[];count=0;refined=0
    cache={}
    for p,P in pitch.items():
        parent=ref@P
        for a,Y in yaw.items():
            T=parent@Y
            count+=1
            r=m.center[palm]@T[:3,:3].T+T[:3,3]
            v=m.radius[palm]@np.abs(T[:3,:3]).T
            lower=np.min(r-v,axis=0);upper=np.max(r+v,axis=0)
            bounds=np.linalg.norm(np.maximum(0.,np.maximum((c-h)-upper,lower-(c+h))),axis=1)
            possible=np.flatnonzero(bounds<60.)
            if not len(possible):continue
            g=w.group_pair(palm,fixed[possible],T,U[possible],cache)
            refined+=1
            if g['nearest']['gap_mm']<60.:
                nearest.append(dict(pitch_deg=p,yaw_deg=a,**g['nearest']))
            if g['hits']:
                impacts.append(dict(pitch_deg=p,yaw_deg=a,hits=g['hits']))
    closest=min(nearest,key=lambda row:row['gap_mm']) if nearest else None
    return dict(case=state['label'],side=side,samples=count,refined=refined,
                minimum_below_60mm=closest,hit_samples=len(impacts),impacts=impacts)


def run(opt):
    global SETTINGS
    m=Overlay(opt.fit)
    if opt.lead_roll is not None or opt.max_roll is not None:
        xml=C/'runtime_work/integrated/nominal/robot.xml'
        model=mj.MjModel.from_xml_path(str(xml))
        d=mj.MjData(model)
        mj.mj_forward(model,d)
        reference=d.xpos.copy()*1000
        for state in m.records:
            d.qpos[:]=state['qpos']
            if opt.max_roll is not None:
                for side in ('R','L'):
                    a=d.joint('shoulder_roll_'+side).qpos
                    a[0]=min(a[0],np.deg2rad(opt.max_roll))
            if state['label'].startswith(('swing_','reach_')) and opt.lead_roll is not None:
                side=state['label'].split('_')[1].upper()
                d.joint('shoulder_roll_'+side).qpos[0]=np.deg2rad(opt.lead_roll)
            mj.mj_forward(model,d)
            R=d.xmat.reshape(-1,3,3)
            t=d.xpos*1000-np.einsum('ijk,ik->ij',R,reference)
            transforms=np.dstack((R,t))
            state['body_transforms_mm']={n:transforms[model.body(n).id]for n in m.body_names}
    SETTINGS={}
    w.ASSEMBLY=m
    contracts=read(C/'runtime_work/integrated/nominal/contract.json')['joints']
    stance=np.array(read(opt.fit/'manifest.json')['metadata']['stance']['world_transforms_mm']['arm'])
    socket=read(H/'dg4f/fit/manifest.json')['metadata']['details']['mount_in_arm_frame']
    pitch=np.arange(-15.,20.001,opt.step)
    yaw=np.unique(np.r_[np.arange(-12.,12.001,opt.step),-13.,0.,13.])
    if opt.corners:
        pitch=np.array([-15.,-12.,0.,17.,20.])
        yaw=np.array([-13.,-9.,0.,9.,13.])
    for s in ('R','L'):
        T=stance@socket[s]
        u=contracts['wrist_pitch_'+s]
        a=np.array(u['anchor_cad_mm'])
        y=(T@[0.,0.,opt.local_z,1.])[:3]
        P={float(p):w.rotation(a,np.array(u['axis_cad']),p)for p in pitch}
        Y={float(q):w.rotation(y,T[:3,1],q)for q in yaw}
        fixed=np.array([i for i,b in enumerate(m.bodies) if not b.endswith('_'+s)or stem(b)not in
                        ('hand','grip','forearm','wrist_pitch','wrist_rod','wrist_crank','elbow','elbow_rod','upper_arm')])
        moving=np.array([i for i in m.hands if m.bodies[i]=='hand_'+s])
        assert len(moving)>0
        SETTINGS[s]=(P,Y,fixed,moving)
    with mp.get_context('fork').Pool(opt.workers) as pool:
        rows=[]
        for row in pool.imap(sample,[(i,s)for i in range(len(m.records))for s in ('L','R')]):
            rows.append(row)
            if row['minimum_below_60mm'] is not None:
                nearest=row['minimum_below_60mm']
                print(row['case'],row['side'],'hits',row['hit_samples'],'min',round(nearest['gap_mm'],3),nearest['pair'],flush=True)
    save(opt.out/(opt.name+'.json'),dict(scope=__doc__,pins=m.pins,script_sha=sha(Path(__file__)),
        leading_arm_roll_deg=opt.lead_roll,maximum_other_roll_deg=opt.max_roll,
        helper_sha=sha(Path(w.__file__)),pitch_deg=pitch,yaw_mount_y_deg=yaw,local_z_mm=opt.local_z,
        side_configurations=sum(r['samples']for r in rows),hit_configurations=sum(r['hit_samples']for r in rows),rows=rows))


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--fit',type=Path,default=H/'hand5/fit')
    cli.add_argument('--out',type=Path,default=H/'hand5/clearance')
    cli.add_argument('--step',type=float,default=1.)
    cli.add_argument('--local-z',type=float,default=2.)
    cli.add_argument('--name',default='wrist_reach')
    cli.add_argument('--lead-roll',type=float)
    cli.add_argument('--max-roll',type=float,help='Upper bound on roll of both shoulders before lead adjustment')
    cli.add_argument('--corners',action='store_true',help='Only limit and command endpoints and the neutral wrist')
    cli.add_argument('--workers',type=int,default=4)
    a=cli.parse_args()
    if a.step not in (.5,1.,2.5,5.):raise ValueError(a.step)
    run(a)

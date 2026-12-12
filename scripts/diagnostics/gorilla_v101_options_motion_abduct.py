"""Leading-arm shoulder-roll trial at the fixed installed grip, degrees from model zero."""
from pathlib import Path
import argparse
import mujoco as mj
import numpy as np
from gorilla_v101_options_motion import C,H,Overlay,sha,read,save


def run(fit,out):
    m=Overlay(fit)
    plant=C/'runtime_work/integrated/nominal/robot.xml'
    model=mj.MjModel.from_xml_path(str(plant))
    d=mj.MjData(model)
    mj.mj_forward(model,d)
    pre=d.xpos.copy()*1000
    cases=[]
    for state in m.records:
        name=state['label']
        if not name.startswith(('swing_','reach_')):continue
        side=name.split('_')[1].upper()
        for angle in (1.,0.,-.5,-1.,-1.5,-2.,-2.5,-3.,-4.,-5.,-6.,-8.,-10.):
            d.qpos[:]=state['qpos']
            d.joint('shoulder_roll_'+side).qpos[0]=np.deg2rad(angle)
            mj.mj_forward(model,d)
            assert max(abs(d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]))<1e-8
            R=d.xmat.reshape(-1,3,3)
            t=d.xpos*1000-np.einsum('ijk,ik->ij',R,pre)
            T=np.dstack((R,t))[[model.body(b).id for b in m.body_names]]
            Q=T[m.ids]
            mid=np.einsum('ijk,ik->ij',Q[:,:,:3],m.center)+Q[:,:,3]
            h=np.einsum('ijk,ik->ij',np.abs(Q[:,:,:3]),m.radius)
            gaps={k:m.closest(m.focus[k],T,mid,h)for k in ('hand_to_knee','hand_to_hip','hand_to_hatches')if k in m.focus}
            cases.append(dict(original=name,arm=side,angle_deg=angle,qpos=d.qpos.copy(),gaps=gaps))
    summary=[]
    for angle in sorted(set(r['angle_deg']for r in cases),reverse=True):
        active=[r for r in cases if r['angle_deg']==angle]
        gap=min(r['gaps']['hand_to_knee']['gap_mm']for r in active)
        summary.append(dict(angle_deg=angle,leg_gap_mm=gap))
        print(angle,round(gap,4),flush=True)
    save(out/'abduct.json',dict(scope=__doc__+' Only hand-to-leg, hip and hatch separations at a fixed wrist pose. No grasp, force or trajectory test.',
        pins=m.pins,xml=sha(plant),script_sha=sha(Path(__file__)),rows=cases,minimum_by_roll=summary))


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--fit',type=Path,default=H/'hand5/fit')
    cli.add_argument('--out',type=Path,default=H/'hand5/clearance')
    a=cli.parse_args()
    run(a.fit,a.out)

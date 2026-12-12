"""Independent cold-read checks and torque-limited tests, no controller training.

Direct PD at joint output, ground only. Power/thermal driver validation and
CPU/GPU parity belong to the separate SaiLab receiver. This file never exports
a learned policy or changes an acceptance flag in a model bundle.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import copy
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

from frames import MOTORS, POLICY, JOINTS, GROUPS, SIDES, motor_joint
from model import G, OUTPUT, sha, read, save


def need(ok,name):
    if not ok:
        raise ValueError(f"Fail: {name}")


def bound(folder, drives, with_scene=False):
    c=read(folder/'contract.json')
    mci=read(folder/'mci.json')
    xml=folder/'robot.xml'
    need(sha(xml)==c['model_sha256'] and sha(folder/'mci.json')==c['mci_sha256'],'asset hash')
    need(c['motors']==drives['motors'],'actuator data')
    need(c['knee_spring_nm_per_rad']==drives['knee_spring_nm_per_rad'],'spring data')
    if with_scene:
        tree=ET.parse(xml)
        # One unrelated free crate and one non-contact sensor site exercise
        # model composition without relying on fixed nq, nbody, ngeom or ids.
        w=tree.find("worldbody")
        b=ET.Element("body",name="extra_fixture",pos="4 2 .12")
        ET.SubElement(b,"freejoint",name="extra_free")
        ET.SubElement(b,"inertial",mass="3",pos="0 0 0",diaginertia=".0288 .0288 .0288")
        ET.SubElement(b,"geom",name="extra_box",type="box",mass="3",size=".12 .12 .12")
        ET.SubElement(b,"site",name="extra_site",size=".004")
        w.insert(1,b)
        m=mj.MjModel.from_xml_string(ET.tostring(tree.getroot(),encoding='unicode'))
    else:
        m=mj.MjModel.from_xml_path(str(xml))
    d=mj.MjData(m)
    mj.mj_forward(m,d)
    bid=[m.body(n).id for n in GROUPS]
    need(len(bid)==m.nbody-1-int(with_scene),'body inventory')
    need(m.nu==len(MOTORS) and m.nmocap==0 and m.ntendon==0,'actuation type')
    need(tuple(c['policy_joints'])==POLICY and tuple(c['joint_order'])==JOINTS,'ABI')
    need(tuple(m.actuator(i).name for i in range(m.nu))==MOTORS,'drive order')
    need(set(c['passive_joints'])=={m.joint(i).name for i in range(m.njnt)
         if m.jnt_type[i]!=mj.mjtJoint.mjJNT_FREE and m.joint(i).name not in JOINTS},'passive inventory')
    need(not m.body_gravcomp.any() and np.allclose(m.opt.gravity,[0,0,-G]),'gravity')
    need(m.nexclude==0,'unexpected collision-pair exclusion')
    root=m.joint('base').id
    start=m.jnt_dofadr[root]
    need(m.jnt_type[root]==mj.mjtJoint.mjJNT_FREE and m.jnt_bodyid[root]==m.body('pelvis').id,'base')
    need(not m.dof_damping[start:start+6].any() and not m.dof_armature[start:start+6].any(),'base DOF')
    pins=m.eq_type==mj.mjtEq.mjEQ_CONNECT
    need(m.neq==10 and pins.sum()==6 and set(m.eq_obj1id[pins])<=set(bid)
         and set(m.eq_obj2id[pins])<=set(bid) and np.all(m.eq_type[~pins]==mj.mjtEq.mjEQ_JOINT),'closed chain')
    need(np.allclose(d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY],0,atol=1.e-9),'loop closure at assembly datum')
    need(np.all(m.actuator_ctrllimited) and np.allclose(m.actuator_gear,[1,0,0,0,0,0]),'torque routing')
    for i,name in enumerate(MOTORS):
        binding=c['motors'][name]
        joint=m.joint(motor_joint(name))
        np.testing.assert_allclose(m.actuator_ctrlrange[i],[-binding['peak_nm'],binding['peak_nm']])
        need(m.actuator_trnid[i,0]==joint.id, name+' channel')
    for key,ref in c['joints'].items():
        j=m.joint(key)
        need(m.jnt_bodyid[j.id]==m.body(ref['body']).id,key+' body')
        np.testing.assert_allclose(d.xanchor[j.id]*1000,ref['anchor_cad_mm'],atol=1.e-6)
        np.testing.assert_allclose(d.xaxis[j.id],ref['axis_cad'],atol=1.e-9)
        np.testing.assert_allclose(m.jnt_stiffness[j.id],ref['stiffness'])
        np.testing.assert_allclose(m.qpos_spring[j.qposadr], ref['springref'], atol=1e-12)
        if key in JOINTS:
            v=sum(c['motors'][name]['armature_kgm2'] for name in MOTORS if motor_joint(name)==key)
            np.testing.assert_allclose(m.dof_armature[m.jnt_dofadr[j.id]],v,atol=1.e-12)
            need(bool(m.jnt_limited[j.id]),key+' hard limits')
            hard=m.jnt_range[j.id];cmd=np.asarray(c['command_ranges_rad'][JOINTS.index(key)])
            need(hard[0]-1e-10<=cmd[0]<=m.qpos0[m.jnt_qposadr[j.id]]+1e-10 and
                 m.qpos0[m.jnt_qposadr[j.id]]-1e-10<=cmd[1]<=hard[1]+1e-10,key+' command envelope')
    masses=m.body_mass[bid]
    com=np.average(d.xipos[bid],axis=0,weights=masses)
    total=np.zeros((3,3));worst=0.
    for i in bid:
        n=m.body(i).name;b=mci['bodies'][n]
        np.testing.assert_allclose(d.xipos[i]*1000,b['com_mm'],atol=1.e-6)
        need(abs(m.body_mass[i]-b['mass_kg'])<1e-8 and m.body_mass[i]>0,n+' mass')
        pv=np.sort(m.body_inertia[i])
        need(pv[0]>0 and pv[0]+pv[1]>=pv[2]-1e-10,n+' admissible inertia')
        R=d.ximat[i].reshape(3,3)
        I=(R*m.body_inertia[i])@R.T
        worst=max(worst,np.linalg.norm(I-b['inertia_com_kg_m2'])/np.linalg.norm(I))
        p=d.xipos[i]-com
        total+=I+m.body_mass[i]*(np.eye(3)*np.dot(p,p)-np.outer(p,p))
    np.testing.assert_allclose(masses.sum(),mci['mass_kg'],atol=1.e-7,rtol=0.)
    np.testing.assert_allclose(com*1000,mci['com_mm'],atol=1.e-6,rtol=0.)
    need(worst<2.e-5,'per-body tensor reconstruction')
    err=np.linalg.norm(total-mci['inertia_com_kg_m2'])/np.linalg.norm(total)
    need(err<2.e-5,'full tensor reconstruction')
    need(sum(1 for ct in d.contact if ct.geom1 and ct.geom2)==0,'CAD pose has self-contact')
    geom=[m.geom(i).name for i in range(m.ngeom)if m.geom_bodyid[i]in bid and
         m.geom_contype[i]|m.geom_conaffinity[i]]
    need(len(geom)==len(set(geom)), 'missing or duplicated shape names')
    return m,c,dict(scenario=c['scenario'],body_count=len(bid),actuators=m.nu,free_root='pelvis',
         bodies=[m.body(i).name for i in bid],total_mass_kg=masses.sum(),com_mm=com*1000,
         inertia_com_kg_m2=total,worst_body_inertia_relative_error=worst,
         assembly_inertia_relative_error=err,contact_geom_count=len(geom),contact_names=geom,
         equality_links=m.neq,foreign_body=with_scene,
         actuator_count=m.nu,policy_axes=len(POLICY),timestep_s=m.opt.timestep)


def trial(m,c,mode="hold",seconds=3.,dt=.001,hot=False,raised=False,trace=None):
    """Numerical stress test at fixed real time, no artificial balance force."""
    m=copy.copy(m);m.opt.timestep=dt
    d=mj.MjData(m)
    cfg=c["hot_start"]if raised else c
    start=np.array(cfg["start"])
    r=m.jnt_qposadr[m.joint('base').id]
    d.qpos[r:r+len(start)]=start
    # qadr maps are looked up even on a scene with additional top-level links.
    am=m.actuator_trnid[:,0]
    q=m.jnt_qposadr[am];v=m.jnt_dofadr[am]
    qref=np.array(cfg["qref"])
    np.testing.assert_allclose(qref,d.qpos[q],atol=1e-12)
    root=m.body('pelvis').id
    pads=[m.body(p+'_'+s).id for s in SIDES for p in ("forefoot","heel")]
    pad_id=np.full(m.nbody,-1,dtype=int)
    pad_id[pads]=np.arange(4)
    need(m.opt.cone == mj.mjtCone.mjCONE_ELLIPTIC,'force decomposition requires elliptic contacts')
    lim=np.array(c["limit"])*(c['hot_factor']if hot else 1.)
    kp,kd,ff=[np.asarray(z) for z in (c['kp'],c['kd'],cfg['ff'])]
    speed=np.array([c["motors"][n]["no_load_rad_s"]for n in MOTORS])
    rated=np.array([c["motors"][n]["rated_rad_s"]for n in MOTORS])
    if mode=='spring_loss':
        for s in SIDES:m.jnt_stiffness[m.joint('knee_pitch_'+s).id]=0.
    mj.mj_forward(m,d)
    initial_feet=d.xpos[pads].copy()
    total=c['mass_kg']*G
    records=[]
    max_speed=max_tilt=max_z=drift=max_pin=max_slide=max_pen=max_impulse=0.
    max_use=np.zeros(m.nu)
    hit=set()
    nclip=0
    warning=0
    peak_vz=0.
    initial_height=d.xpos[root,2]
    first=None
    follower_max=0.
    rocker_max=0.
    rocker_q=[m.joint(t+'_'+s).qposadr[0] for t in ('forefoot','heel') for s in SIDES]
    pin_rows=np.concatenate([np.full(3 if kind==mj.mjtEq.mjEQ_CONNECT else 1,kind==mj.mjtEq.mjEQ_CONNECT) for kind in m.eq_type])
    for it in range(round(seconds/dt)):
        t=it*dt
        goal=qref.copy()
        if mode=='swing':
            rmp=min(1.,t/.5,max(0.,(seconds-t)/.5))
            val=rmp*np.sin(t*np.pi*2)
            for s,sign in zip(SIDES,[1,-1]):
                for axis,deg in (("shoulder_pitch",7),("elbow_pitch",3),("wrist_pitch",1.3)):
                    goal[MOTORS.index(axis+"_"+s)]+=np.deg2rad(deg)*val*sign
        torques=ff+kp*(goal-d.qpos[q])-kd*d.qvel[v]
        available=lim*np.clip((speed-abs(d.qvel[v]))/(speed-rated),0.,1.)
        command=np.clip(torques,-available,available)
        max_use=np.maximum(max_use,abs(torques)/lim)
        if np.max(abs(torques-command))>1.e-8:nclip+=1
        d.ctrl[:]=0. if mode=='unpowered' else command
        mj.mj_step(m,d)
        if trace is not None and (it+1)%round(.002/dt)==0:
            trace.append(d.qpos.copy())
        if not np.all(np.isfinite(d.qpos)) or min(d.time,t+dt)<t+.90*dt:
            warning+=1;first='non-finite or implicit reset';break
        if it%max(1,round(.002/dt)):continue
        axis=d.xmat[root].reshape(3,3)[:,2]
        tilt=np.rad2deg(np.arccos(np.clip(axis[2],-1.,1.)))
        vz=abs(d.qvel[m.jnt_dofadr[m.joint('base').id]+2])
        dz=abs(d.xpos[root,2]-initial_height)
        eq=d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]
        loops=eq[pin_rows].reshape(-1,3)
        follower_max=max(follower_max,np.max(abs(eq[~pin_rows])))
        rocker_max=max(rocker_max,np.max(abs(d.qpos[rocker_q])))
        pin=1000*np.max(np.linalg.norm(loops,axis=1))
        stake=1000*np.max(np.linalg.norm((d.xpos[pads]-initial_feet)[:,:2],axis=1))
        # Sum measured contact frame forces (including tangential projections)
        # only from ground on this robot's pads, never another world object.
        ct=d.contact
        b0,b1=m.geom_bodyid[ct.geom].T
        good=(b0==0)&(pad_id[b1]>=0)&(ct.efc_address>=0)
        # Elliptic contact stores force components in the contact frame.
        # Read all three entries together for the flat pads. Independently
        # cross-check the vectorized path with the API at the initial frame.
        addr=ct.efc_address[good,None]+np.array([0,1,2])
        forces=d.efc_force[addr]
        if it==0:
            w=np.zeros(6)
            for ic,expected in zip(np.flatnonzero(good),forces):
                mj.mj_contactForce(m,d,int(ic),w)
                np.testing.assert_allclose(w[:3],expected,atol=1.e-10)
        normal=np.sum(forces*ct.frame[good,2::3],axis=1)
        loads=np.bincount(pad_id[b1[good]],weights=normal,minlength=4)
        max_pen=max(max_pen,-1000*ct.dist[good].min(initial=0.))
        for g0,g1 in ct.geom[(b0!=0)&(b1!=0)]:
            hit.add(f"{m.geom(g0).name}/{m.geom(g1).name}")
        qerr=np.max(abs(d.qpos[q]-goal))
        max_tilt=max(max_tilt,tilt);max_z=max(max_z,dz)
        max_pin=max(max_pin,pin);max_slide=max(max_slide,stake)
        peak_vz=max(peak_vz,vz)
        max_impulse=max(max_impulse,loads.sum()/total)
        max_speed=max(max_speed,np.max(abs(d.qvel[v])))
        records.append([t,d.xpos[root,2],tilt,stake,qerr,pin,vz,*loads,loads.sum()/total])
        if dz>.2 or tilt>22:
            first=f"fall at {t:.4f}s";break
    arr=np.array(records)
    avg=arr[-max(1,round(.25/.002)):,-1].mean() if len(arr)else 0.
    minload=np.min(arr[:,7:11],axis=0) if len(arr) else np.zeros(4)
    warning+=int(sum(int(d.warning[i].number)for i in range(len(d.warning))))
    passed=bool(not first and not warning and not hit and max_tilt<2. and max_z<.01 and
        max_slide<10. and max_pen<2. and max_pin<.5 and abs(avg-1.)<.02 and
        nclip==0 and np.all(minload>0.) and peak_vz<.05 and max_impulse<=1.10 and follower_max<.001)
    return dict(mode=mode,scenario=c['scenario'],dt=dt,hot=hot,shallow=raised,elapsed_s=float(d.time),
       metric_pass=passed,first_failure=first,warning_count=warning,non_ground_contacts=sorted(hit),
       initial_vertical_support_ratio=arr[0,-1] if len(arr)else None,
       max_vertical_support_ratio=max_impulse,
       end_mean_support_ratio=avg,min_pad_load_N=minload,
       max_base_tilt_deg=max_tilt,max_height_change_mm=max_z*1000,max_slip_mm=max_slide,
       max_loop_error_mm=max_pin,max_ground_penetration_mm=max_pen,
       max_follower_error_rad=follower_max, max_rocker_deg=np.rad2deg(rocker_max),
       max_base_vertical_speed_m_s=peak_vz,peak_joint_speed_rad_s=max_speed,
       max_requested_fraction=float(np.max(max_use)),critical_motor=MOTORS[int(np.argmax(max_use))],
       saturated_steps=nclip,actuation='zero' if mode=='unpowered' else 'output torque + static feedforward + PD clipped to continuous and speed rolloff')


def check(folder,drives,hold_s=60.):
    m,c,assembly=bound(folder,drives)
    scene,_,composed=bound(folder,drives,with_scene=True)
    records=[trial(m,c,seconds=hold_s,hot=h,raised=h) for h in (False,True)]
    traces=[[],[],[]]
    records.extend(trial(m,c,'swing',seconds=3.,dt=t,trace=z) for t,z in zip((.00025,.0005,.001),traces))
    convergence=[]
    for z,dt in zip(traces[1:],(.0005,.001)):
        if len(z)!=1500 or len(traces[0])!=1500:
            convergence.append(dict(dt_s=dt,pass_test=False,error="incomplete replay"))
            continue
        err=abs(np.asarray(z)-np.asarray(traces[0])).max(0)
        convergence.append(dict(dt_s=dt,reference_dt_s=.00025,comparison_period_s=.002,
            max_root_translation_mm=1000*err[:3].max(),max_root_quat_component=err[3:7].max(),
            max_hinge_error_rad=err[7:].max(),pass_test=bool(err[:3].max()<.001 and
            err[3:7].max()<.001 and err[7:].max()<.005)))
    records.extend([trial(m,c,'hold',seconds=3.,hot=True,raised=False),trial(scene,c,'composed',seconds=2.)])
    reject=[trial(m,c,mode,seconds=2.)for mode in ('unpowered','spring_loss')]
    positive=all(x['metric_pass']for x in records) and all(t['pass_test'] for t in convergence)
    negative=all(not x['metric_pass'] and x['first_failure'] and x['first_failure'].startswith('fall')
                 and not x['warning_count'] for x in reject)
    return dict(assembly=assembly,composed_assembly=composed,
        files={f.name:sha(f)for f in [folder/'robot.xml',folder/'contract.json',folder/'mci.json']},
        scope='Cold import, support and free-base arm excitation. Not a gait, hardware or battery qualification.',
        tests=records,negative_controls=reject,convergence=convergence,local_screen_pass=positive and negative)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("--drives",type=Path)
    ap.add_argument("--hold",type=float,default=60.)
    ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    dr=a.drives or a.root/'drives.json'
    stats=dict(runtime=mj.mj_versionString(),drives_sha256=sha(dr),hold_s=a.hold,cases={},
               verifier_sha256=sha(Path(__file__)))
    cases=('nominal','light','heavy')
    with ProcessPoolExecutor(max_workers=3) as pool:
        tests={case:pool.submit(check,a.root/case,read(dr),a.hold)for case in cases}
    for case in cases:
        need(read(a.root/case/'contract.json')['drives_sha256']==sha(dr),'drive provenance')
        record=tests[case].result()
        stats['cases'][case]=record
        print(case,record['local_screen_pass'],flush=True)
        for j in record['tests']+record['negative_controls']:
            print(j['mode'],j['dt'],j['hot'],j['shallow'],j['metric_pass'],j['first_failure'],
                'n_clip',j['saturated_steps'],'pin',round(j['max_loop_error_mm'],5),'z',round(j['max_height_change_mm'],5),'tilt',round(j['max_base_tilt_deg'],4),'use',round(j['max_requested_fraction'],4),j['critical_motor'],flush=True)
    stats['local_screen_pass']=all(x['local_screen_pass']for x in stats['cases'].values())
    save(a.out,stats)
    raise SystemExit(0 if stats['local_screen_pass'] else 2)

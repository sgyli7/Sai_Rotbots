"""Isolated DG-4F fixed-finger and maintenance-cover check. No policy export.

Loads a source-bound, per-body trial ledger; the stock C MJCF is read only.
Crank-side coupling and spin inertia are explicit at elbow and wrist pitch.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

from frames import SIDES, motor_joint
from model import G, RAD, ROOT, V10, fmt, read, save, sha, state
from screen import FourBar, PITCH
from verify import need

BASE = V10/"revision_c/runtime_work/integrated/nominal"
OPTION = V10/"dg4f"
RETIRED = {"grip_L", "grip_R"}


def prepare(ledger_file, option, out):
    doc = read(ledger_file)
    binding_file = ledger_file.with_name("binding.json")
    hand = read(binding_file)
    manifest = option/"manifest.json"
    contract = read(BASE/"contract.json")
    prototype = BASE/"robot.xml"
    need(sha(prototype) == contract["model_sha256"],"C model")
    need(sha(binding_file)==doc["source_binding_sha256"],"option source")
    need(sha(manifest)==doc["source_manifest_sha256"]==hand["trial_sha256"],"DG-4F CAD")
    need(doc["parent_ledger_sha256"]==contract["ledger_sha256"],"mass source")
    need(set(doc["retired_commands"])==RETIRED,"retired drives")
    need(doc["fixed_pose_rad"]==hand["angles_rad"] and hand["independent_channels"]==18
         and hand["follower_channels"]==4,"fixed finger identity")
    stale=[path for path,digest in doc["source_hashes"].items() if sha(ROOT/path)!=digest]
    need(not stale,"Assembly source changed: "+str(stale))
    need(set(doc["cover_groups"])=={"hatch_upper","hatch_forearm","hatch_thigh"},"three maintenance cover groups")
    names=[n for n in contract["actuator_order"] if n not in RETIRED]
    outputs=list(dict.fromkeys(map(motor_joint,names)))
    need(len(names)==28 and len(outputs)==26,"motor inventory")
    baseline=mj.MjModel.from_xml_path(str(prototype))
    datum=mj.MjData(baseline)
    mj.mj_forward(baseline,datum)
    xml=ET.parse(prototype).getroot()
    xml.set("model","dg4f_closure_test_only")
    trial=read(manifest)["parts"]
    need({p["name"] for p in trial} == set(doc["part_body"])-set(doc["reserve_ids"]),"option roster")
    act=xml.find("actuator")
    for s in SIDES:
        root=xml.find(f".//body[@name='hand_{s}']")
        root.remove(root.find(f"body[@name='grip_{s}']"))
        act.remove(act.find(f"motor[@name='grip_{s}']"))
        # Replace all old grip and palm proxies. One tight CAD-space box per
        # vendor visual link and one for the machined interface on each hand.
        sample=root.find(f"geom[@name='palm_{s}']").attrib.copy()
        for g in root.findall("geom"):
            root.remove(g)
        origin=datum.body("hand_"+s).xpos
        pieces=[p for p in trial if p["link"]=="hand_"+s and p["name"].startswith("dg_")]
        need(len(pieces)==30,"expected 29 vendor links plus one adapter")
        for p in pieces:
            lo,hi=np.asarray(p["bbox_mm"])*.001
            need(np.all(hi>lo),p["name"])
            sample.update(name=p["name"],pos=fmt(.5*(lo+hi)-origin),size=fmt(.5*(hi-lo)))
            ET.SubElement(root,"geom",**sample)
    bodies={b.get("name"):b for b in xml.iter("body")}
    need(len(bodies)==49 and set(bodies)==set(doc["bodies"]),"49 links")
    for n,b in bodies.items():
        rec=doc["bodies"][n]
        center=np.asarray(rec["com_mm"])*.001-datum.body(n).xpos
        I=np.asarray(rec["inertia_com_kg_m2"])
        b.find("inertial").attrib.update(mass=str(rec["mass_kg"]),pos=fmt(center),
            fullinertia=fmt(I[[0,1,2,0,0,1],[0,1,2,1,2,2]]))
    bars=[FourBar(contract,n) for n in PITCH]
    for bar in bars:
        bar.motor=names.index(bar.name)
        act.find(f"motor[@name='{bar.name}']").set("joint",bar.crank)
        rotor=xml.find(f".//body/joint[@name='{bar.crank}']")
        driven=xml.find(f".//body/joint[@name='{bar.name}']")
        rotor.attrib['armature'],driven.attrib['armature']=driven.get('armature'),rotor.get('armature')
    ET.indent(xml)
    out.mkdir(parents=True,exist_ok=True)
    file=out/"fixed_pose.xml"
    file.write_text(ET.tostring(xml,encoding="unicode")+"\n")
    model=mj.MjModel.from_xml_path(str(file))
    data=mj.MjData(model)
    mj.mj_forward(model,data)
    need(model.opt.iterations==64 and model.opt.timestep==.001,"solver")
    pad=[i for i in range(model.ngeom) if model.geom(i).name=="ground" or "_pad_" in model.geom(i).name]
    need(len(pad)==9 and np.all(model.geom_solref[pad,0]==.004),"4 ms tread")
    need(model.nbody==50 and model.nu==28 and model.neq==10 and model.nexclude==0
         and not model.body_gravcomp.any() and model.nmocap==0 and not model.dof_damping[:6].any()
         and model.joint("base").type[0]==mj.mjtJoint.mjJNT_FREE,"unassisted base")
    need(tuple(model.actuator(i).name for i in range(model.nu))==tuple(names),"actuator order")
    need(all(RETIRED.isdisjoint([model.joint(i).name]) for i in range(model.njnt)),"no old finger DOF")
    need(not any(a and b for a,b in data.contact.geom),"trial contacts")
    center=data.subtree_com[1]
    np.testing.assert_allclose(center*1000,doc["com_mm"],atol=1.e-6,rtol=0.)
    np.testing.assert_allclose(model.body_mass.sum(),doc["mass_kg"],atol=1.e-7,rtol=0.)
    total=np.zeros((3,3))
    worst=0.
    for n,rec in doc["bodies"].items():
        i=model.body(n).id
        np.testing.assert_allclose(data.xipos[i]*1000,rec["com_mm"],atol=1.e-6,rtol=0.)
        R=data.ximat[i].reshape(3,3)
        I=(R*model.body_inertia[i])@R.T
        worst=max(worst,np.linalg.norm(I-rec["inertia_com_kg_m2"])/np.linalg.norm(I))
        v=data.xipos[i]-center
        total+=I+model.body_mass[i]*(np.eye(3)*np.dot(v,v)-np.outer(v,v))
    rel=np.linalg.norm(total-doc["inertia_com_kg_m2"])/np.linalg.norm(total)
    need(worst<2e-5 and rel<2e-5,"fixed assembly tensors")
    info=dict(scope="Dry option only. CAD trial with wrist axes intact, four physical input cranks, both hands fixed at the vendor-model posture. No independent finger control, payload, harness or conversion supply qualification.",
              rigid_sha256=sha(ledger_file),binding_sha256=sha(binding_file),manifest_sha256=sha(manifest),
              program_sha256=sha(Path(__file__)),plant_sha256=sha(file),parent_sha256=sha(prototype),
              contract_sha256=sha(BASE/"contract.json"),vendor_commit=doc["vendor_commit"],
              cover_groups=doc["cover_groups"],per_hand_fixed_angles_rad=doc["fixed_pose_rad"],
              mass_kg=model.body_mass.sum(),com_mm=center*1000,inertia_com_kg_m2=total,
              mass_delta_kg=model.body_mass.sum()-baseline.body_mass.sum(),
              com_delta_mm=(center-datum.subtree_com[1])*1000,
              max_body_inertia_error=worst,total_inertia_error=rel,actuators=names,output_axes=outputs,
              body_count=model.nbody-1,collision_shapes=model.ngeom-1,hand_proxy_count=60,
              model_step_s=model.opt.timestep,control_interval_s=contract["control_dt_s"],
              end_effectors="29 AABBs and one adapter box per hand at CAD datum. Closed hatches retain host collision proxies.",
              installed_parts=len(trial),non_mesh_reserves=len(doc["reserve_ids"]),
              source_model_sha256=sha(Path(__file__).with_name("model.py")),
              crank_script_sha256=sha(Path(__file__).with_name("screen.py")),
              command_to_axis={n:motor_joint(n) for n in names},
              command_to_input={n:model.joint(model.actuator_trnid[i,0]).name for i,n in enumerate(names)},
              stale_inputs=stale,training_release=False,hardware_release=False)
    return model,contract,names,bars,info


def calibrate(model, bars, knee):
    start,effort,_,_,report=state(model,knee)
    for bar in bars:
        effort[bar.motor]*=bar.evaluate(0.)[2]
    return dict(start=start, ff_at_output_nm=effort,balance=report)


def trial(m, c, names, bars, calib, mode, hot, duration):
    d=mj.MjData(m)
    d.qpos[:]=calib["start"]
    mj.mj_forward(m,d)
    q=np.array([m.joint(motor_joint(n)).qposadr[0] for n in names])
    v=np.array([m.joint(motor_joint(n)).dofadr[0] for n in names])
    motor_v=m.jnt_dofadr[m.actuator_trnid[:,0]]
    orig=[c["actuator_order"].index(n) for n in names]
    kp,kd,lim=(np.array(c[key])[orig] for key in ("kp","kd","limit"))
    if hot:lim*=c["hot_factor"]
    rated,free,eta=(np.array([c["motors"][n][k]for n in names]) for k in ("rated_rad_s","no_load_rad_s","eta"))
    bus=c["bus_hot_low" if hot else "bus"]
    q0=d.qpos[q].copy()
    base=d.xpos[1].copy()
    hands=[m.body("hand_"+s).id for s in SIDES]
    h0=d.xipos[hands].copy()
    measured=np.zeros(m.nu)
    desired=np.zeros(m.nu)
    errors=np.zeros(m.nu)
    wrist_motion=np.zeros(2)
    pads=[m.body(t+"_"+s).id for s in SIDES for t in ("forefoot","heel")]
    f0=d.xpos[pads].copy()
    pindex=np.full(m.nbody,-1,dtype=int)
    pindex[pads]=range(4)
    rocker=[m.joint(m.body(i).name).qposadr[0] for i in pads]
    dt=m.opt.timestep
    maxs=np.zeros(10)
    min_force=np.full(4,np.inf)
    frac=np.zeros(m.nu)
    first=None
    refused=0
    tail=[]
    for i in range(round(duration/dt)):
        if not i%c["substeps"]:
            goal=q0.copy()
            t=i*dt
            wave=math.sin(2*math.pi*t/2.5)*math.sin(math.pi*t/duration)**2
            if mode=="arm":
                for side,sign in zip(SIDES,(1,-1)):
                    for key,deg in (("shoulder_pitch",2.),("elbow_pitch",.8),("wrist_pitch",.45)):
                        goal[names.index(key+"_"+side)]+=wave*RAD*sign*deg
            if mode=="sway":
                goal[names.index("waist_yaw")]+=wave*RAD*1.5
                for side in SIDES:
                    goal[names.index("hip_roll_"+side)]+=wave*RAD*.10
            desired=np.maximum(desired,abs(goal-q0)/RAD)
        request=calib["ff_at_output_nm"]+kp*(goal-d.qpos[q])-kd*d.qvel[v]
        for bar in bars:
            request[bar.motor]/=bar.evaluate(d.qpos[q[bar.motor]])[2]
        speed=d.qvel[motor_v]
        avail=lim*np.clip((free-abs(speed))/(free-rated),0.,1.)
        effort=np.clip(request,-avail,avail)
        frac=np.maximum(frac,abs(request)/lim)
        if np.max(abs(request-effort))>1.e-7:
            refused+=1
            first=first or [d.time,"drive cap",names[int(np.argmax(abs(request-effort)))]]
        d.ctrl[:]=0. if mode=="unpowered" else effort
        power=d.ctrl*speed
        discharge=(np.maximum(power,0.)/eta).sum()+bus["aux_w"]
        regen=(np.maximum(-power,0.)*eta).sum()
        mj.mj_step(m,d)
        if not np.all(np.isfinite(d.qpos)) or d.time<(i+.9)*dt: first=first or [i*dt,"reset"];break
        if not i%2:
            measured=np.maximum(measured,abs(d.qpos[q]-q0)/RAD)
            errors=np.maximum(errors,abs(goal-d.qpos[q])/RAD)
            wrist_motion=np.maximum(wrist_motion,np.linalg.norm(d.xipos[hands]-h0,axis=1)*1000)
            ct=d.contact
            ia,ib=m.geom_bodyid[ct.geom].T
            use=(ia==0)&(pindex[ib]>=0)&(ct.efc_address>=0)
            if np.any(~use): first=first or [d.time,"non-pad contact"]
            nforce=(ct.frame[use,2::3]*d.efc_force[ct.efc_address[use,None]+np.arange(3)]).sum(1)
            loads=np.bincount(pindex[ib[use]],weights=nforce,minlength=4)
            min_force=np.minimum(min_force,loads)
            if duration-d.time<.25:tail.append(loads.sum()/(m.body_mass.sum()*G))
            eq=d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY
            pins=m.eq_type[d.efc_id[eq]]==mj.mjtEq.mjEQ_CONNECT
            pin=np.linalg.norm(d.efc_pos[eq][pins].reshape(-1,3),axis=1).max()*1000
            follower=abs(d.efc_pos[eq][~pins]).max()
            tilt=math.acos(np.clip(d.xmat[1,8],-1.,1.))/RAD
            dz=abs(d.xpos[1,2]-base[2])*1000
            slip=np.linalg.norm((d.xpos[pads]-f0)[:,:2],axis=1).max()*1000
            maxs=np.maximum(maxs,[tilt,dz,slip,pin,follower,max(abs(d.qpos[rocker]))/RAD,
                                  max(abs(goal-d.qpos[q]))/RAD,discharge,regen,max(abs(speed)/free)])
            if tilt>20 or dz>200:
                first=first or [d.time,"loss of support"];break
    warn=sum(int(z.number)for z in d.warning)
    mean=float(np.mean(tail)) if tail else None
    good=bool(first is None and not warn and not refused and np.min(min_force)>0 and mean is not None
              and abs(mean-1.)<.02 and np.all(maxs<[2.,10.,10.,.5,.001,1.,2.,bus['discharge_w'],bus['regen_w'],1.]))
    return dict(test=mode,hot=hot,seconds=d.time,first=first,passed=good,warning_count=warn,
                saturated_steps=refused,peak_ratio=frac.max(),critical=names[int(np.argmax(frac))],
                commanded_peak_deg=dict(zip(names,desired)),actual_peak_deg=dict(zip(names,measured)),
                peak_axis_error_deg=dict(zip(names,errors)),largest_error_axis=names[int(np.argmax(errors))],
                max_hand_com_travel_mm=dict(zip(SIDES,wrist_motion)),
                per_motor_fraction=dict(zip(names,frac)),min_pad_load_n=min_force,mean_support_ratio=mean,
                **dict(zip(("tilt_deg","pelvis_height_change_mm","slip_mm","max_pin_mm","follower_rad",
                         "rocker_deg","tracking_error_deg","shaft_estimate_w","regen_estimate_w","speed_ratio"),maxs)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger",type=Path,default=OPTION/"mass/with_hatches/rigid.json")
    parser.add_argument("--trial",type=Path,default=OPTION/"fit")
    parser.add_argument("--out",type=Path,default=OPTION/"hold")
    parser.add_argument("--hold",type=float,default=30.)
    args=parser.parse_args()
    need(args.out.resolve().is_relative_to((OPTION/"hold").resolve()),"isolated output")
    model,c,names,bars,info=prepare(args.ledger,args.trial,args.out)
    info["runtime"]=mj.mj_versionString()
    calibs={n:calibrate(model,bars,k)for n,k in (("ambient",-44.),("hot",-39.))}
    save(args.out/"initial_conditions.json",calibs)
    info["initial_conditions_sha256"]=sha(args.out/"initial_conditions.json")
    print("assembled",info["mass_kg"],info["body_count"],len(names),info["plant_sha256"],flush=True)
    tests=[]
    for hot in (False,True):
        config=calibs["hot" if hot else "ambient"]
        for mode,seconds in (("hold",args.hold),("arm",5.),("sway",5.)):
            record=trial(model,c,names,bars,config,mode,hot,seconds)
            print(mode,hot,record['passed'],record['first'],record['critical'],record['peak_ratio'],flush=True)
            tests.append(record)
    negative=trial(model,c,names,bars,calibs["ambient"],"unpowered",False,1.)
    need(info["rigid_sha256"]==sha(args.ledger) and info["parent_sha256"]==sha(BASE/"robot.xml")
         and info["manifest_sha256"]==sha(args.trial/"manifest.json"),"input changed during replay")
    verdict=(all(t["passed"] for t in tests) and not negative["passed"] and not negative['warning_count']
             and negative["pelvis_height_change_mm"]>200.)
    info.update(tests=tests,negative=negative,screen_only_pass=verdict,
                profile="Free stance at -44 deg ambient and -39 deg hot. Shoulder +/-2, elbow +/-.8, wrist +/-.45 deg opposed swing. Separate waist +/-1.5, bilateral hip roll +/-0.1 deg. 0.4 Hz with smooth two-cycle envelope.",
                caution="No load in hand. No finger actuation or finger power included. Fixed efficiency and rigid-link approximations. The check is not clearance evidence, hardware release or SaiLab intake.")
    save(args.out/"result.json",info)
    print("screen",verdict,info["mass_kg"],info["com_mm"],info["max_body_inertia_error"],flush=True)
    if not verdict: raise SystemExit(2)


if __name__=="__main__":
    main()

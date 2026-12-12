"""Read-only revision C derivative, closed hatches and locked five-finger hands.

Isolated postural replay. Wrist pitch drives real crank inputs. The distal yaw
axis has a CAD datum but no hinge or motor in this installation hypothesis.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

from frames import SIDES, motor_joint
from model import ROOT, V10, fmt, read, save, sha
from option_check import BASE, calibrate, trial
from screen import FourBar, PITCH
from verify import need

OPTION = V10/"hand5"
RETIRED = {"grip_L", "grip_R", "wrist_yaw_L", "wrist_yaw_R"}


def datum_for(cad, side, contract):
    """Use the exact hand_trial.arms transform and independently check the mount."""
    metadata = cad["metadata"]
    spec = metadata["details"]["wrist_trial"]
    posed = np.asarray(metadata["stance"]["world_transforms_mm"]["arm"])
    rx = Rotation.from_euler("x",np.arctan2(180.,380.)).as_matrix()
    local = np.eye(4)
    local[:3,:3] = rx@Rotation.from_euler("x",np.pi).as_matrix()
    local[:3,3] = np.array([675. if side=="R" else -675.,-15.,1175.])+rx@[0.,0.,-52.5]
    stored = metadata["details"]["mount_in_arm_frame"][side]
    np.testing.assert_allclose(local,stored,atol=1.e-10)
    pivot = (posed@local@np.r_[spec["pivot"],1.])[:3]
    axis = (posed@local@np.r_[spec["new_axis"],0.])[:3]
    parent_joint = contract["joints"]["wrist_yaw_"+side]
    if np.dot(axis,parent_joint["axis_cad"])<0:
        axis=-axis
    np.testing.assert_allclose(axis,parent_joint["axis_cad"],atol=1.e-10)
    pin = next(p for p in cad["parts"] if p["name"]=="dg_trunnion_"+side)
    np.testing.assert_allclose(pivot,np.mean(pin["bbox_mm"],axis=0),atol=.02)
    return dict(anchor_mm=pivot,axis=axis,mechanism="fixed at local zero; no powered yaw")


def prepare(ledger_file,out):
    ledger=read(ledger_file)
    manifest=OPTION/"fit/manifest.json"
    cad=read(manifest)
    parent=read(BASE/"contract.json")
    prototype=BASE/"robot.xml"
    need(sha(prototype)==parent["model_sha256"],"parent XML")
    need(sha(manifest)==ledger["source_manifest_sha256"],"five-finger trial manifest")
    need(parent["ledger_sha256"] in ledger["source_hashes"].values(),"mass source")
    for path,digest in ledger.get("source_hashes",{}).items():
        need(sha(ROOT/path)==digest,path)
    names=[n for n in parent["actuator_order"] if n not in RETIRED]
    outputs=list(dict.fromkeys(map(motor_joint,names)))
    need(len(names)==26 and len(outputs)==24,"motor inventory")
    baseline=mj.MjModel.from_xml_path(str(prototype))
    datum=mj.MjData(baseline)
    mj.mj_forward(baseline,datum)
    xml=ET.parse(prototype).getroot()
    xml.set("model","hand5_posture_check_only")
    act=xml.find("actuator")
    anchors={}
    seen={}
    origins={baseline.body(i).name:datum.xpos[i].copy() for i in range(1,baseline.nbody)}
    for side in SIDES:
        key="hand_"+side
        pitch="wrist_pitch_"+side
        hand=xml.find(f".//body[@name='{key}']")
        hand.remove(hand.find(f"body[@name='grip_{side}']"))
        hand.remove(hand.find(f"joint[@name='wrist_yaw_{side}']"))
        for channel in ("grip_","wrist_yaw_"):
            act.remove(act.find(f"motor[@name='{channel}{side}']"))
        anchors[side]=datum_for(cad,side,parent)
        np.testing.assert_allclose(anchors[side]["anchor_mm"],ledger["new_yaw"][side]["anchor_cad_mm"],atol=1.e-7)
        np.testing.assert_allclose(anchors[side]["axis"],ledger["new_yaw"][side]["axis_cad"],atol=1.e-10)
        origins[key]=anchors[side]["anchor_mm"]*.001
        hand.set("pos",fmt(origins[key]-origins[pitch]))
        ET.SubElement(hand,"site",name="unpowered_axis_"+side,type="cylinder",size=".001 .012",
                      pos="0 0 0",zaxis=fmt(anchors[side]["axis"]),rgba="0 0 0 0",group="4")
        sample=hand.find(f"geom[@name='palm_{side}']").attrib.copy()
        for g in hand.findall("geom"):
            hand.remove(g)
        for part in cad["parts"]:
            n=part["name"]
            if part["link"]!=key or not n.startswith("dg_"):
                continue
            target=ledger["part_body"][n]
            need(target in (pitch,key),n)
            lo,hi=np.asarray(part["bbox_mm"])*.001
            need(np.all(hi>lo),n)
            attrs={**sample,"name":n,"pos":fmt((hi+lo)/2-origins[target]),"size":fmt((hi-lo)/2)}
            ET.SubElement(xml.find(f".//body[@name='{target}']"),"geom",**attrs)
            seen[n]=target
    need(len(seen)==78,"both complete wrists and hands")
    bodies={b.get("name"):b for b in xml.iter("body")}
    need(len(bodies)==49 and set(bodies)==set(ledger["bodies"]),"49 rigid links")
    for n,b in bodies.items():
        rec=ledger["bodies"][n]
        center=np.asarray(rec["com_mm"])*.001-origins[n]
        I=np.asarray(rec["inertia_com_kg_m2"])
        b.find("inertial").attrib.update(mass=str(rec["mass_kg"]),pos=fmt(center),
            fullinertia=fmt(I[[0,1,2,0,0,1],[0,1,2,1,2,2]]))
    bars=[FourBar(parent,n) for n in PITCH]
    for bar in bars:
        bar.motor=names.index(bar.name)
        act.find(f"motor[@name='{bar.name}']").set("joint",bar.crank)
        rotor=xml.find(f".//body/joint[@name='{bar.crank}']")
        driven=xml.find(f".//body/joint[@name='{bar.name}']")
        rotor.attrib["armature"],driven.attrib["armature"]=driven.get("armature"),rotor.get("armature")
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
    need(model.nbody==50 and model.nu==26 and model.neq==10 and model.nexclude==0
         and not model.body_gravcomp.any() and model.nmocap==0 and not model.dof_damping[:6].any()
         and model.joint("base").type[0]==mj.mjtJoint.mjJNT_FREE,"unassisted base")
    need(tuple(model.actuator(i).name for i in range(model.nu))==tuple(names),"actuator order")
    need(RETIRED.isdisjoint(model.joint(i).name for i in range(model.njnt)),"no old finger DOF or yaw drive")
    for side in SIDES:
        np.testing.assert_allclose(data.body("hand_"+side).xpos*1000,anchors[side]["anchor_mm"],atol=1.e-8)
        need(model.body("hand_"+side).jntnum[0]==0,"unpowered solid fixture")
    contacts=[(model.geom(a).name,model.geom(b).name) for a,b in data.contact.geom if a and b]
    need(not contacts,str(contacts[:10]))
    center=data.subtree_com[1]
    np.testing.assert_allclose(center*1000,ledger["com_mm"],atol=1.e-6,rtol=0.)
    np.testing.assert_allclose(model.body_mass.sum(),ledger["mass_kg"],atol=1.e-7,rtol=0.)
    total=np.zeros((3,3))
    worst=0.
    for n,rec in ledger["bodies"].items():
        i=model.body(n).id
        np.testing.assert_allclose(data.xipos[i]*1000,rec["com_mm"],atol=1.e-6,rtol=0.)
        R=data.ximat[i].reshape(3,3)
        I=(R*model.body_inertia[i])@R.T
        worst=max(worst,np.linalg.norm(I-rec["inertia_com_kg_m2"])/np.linalg.norm(I))
        v=data.xipos[i]-center
        total+=I+model.body_mass[i]*(np.eye(3)*np.dot(v,v)-np.outer(v,v))
    rel=np.linalg.norm(total-ledger["inertia_com_kg_m2"])/np.linalg.norm(total)
    need(worst<2e-5 and rel<2e-5,"fixed assembly tensors")
    info=dict(scope="Postural simulation of a mechanically immobilized wrist yaw and fixed five-finger CAD posture. Static fixture capacity and passive retention not established.",
              rigid_sha256=sha(ledger_file),manifest_sha256=sha(manifest),
              program_sha256=sha(Path(__file__)),plant_sha256=sha(file),parent_sha256=sha(prototype),
              contract_sha256=sha(BASE/"contract.json"),fixed_wrist_reference=anchors,
              installed_parts=len(cad["parts"]),wrist_config=cad["metadata"]["details"]["wrist_trial"]["mode"],
              mass_kg=model.body_mass.sum(),com_mm=center*1000,inertia_com_kg_m2=total,
              mass_delta_kg=model.body_mass.sum()-baseline.body_mass.sum(),
              com_delta_mm=(center-datum.subtree_com[1])*1000,
              max_body_inertia_error=worst,total_inertia_error=rel,actuators=names,output_axes=outputs,
              body_count=model.nbody-1,collision_shapes=model.ngeom-1,hand_proxy_count=len(seen),
              model_step_s=model.opt.timestep,control_interval_s=parent["control_dt_s"],
              end_effectors="One conservative CAD-datum box per installed hand / wrist component. Covers retain host proxies.",
              sources={p:sha(Path(__file__).with_name(p))for p in ("model.py","screen.py","option_check.py")},
              command_to_axis={n:motor_joint(n) for n in names},
              command_to_input={n:model.joint(model.actuator_trnid[i,0]).name for i,n in enumerate(names)},
              training_release=False,hardware_release=False)
    return model,parent,names,bars,info


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger",type=Path,default=OPTION/"mass/rigid.json")
    parser.add_argument("--out",type=Path,default=OPTION/"hold")
    parser.add_argument("--hold",type=float,default=30.)
    args=parser.parse_args()
    need(args.out.resolve().is_relative_to((OPTION/"hold").resolve()),"isolated output")
    model,c,names,bars,info=prepare(args.ledger,args.out)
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
         and info["manifest_sha256"]==sha(OPTION/"fit/manifest.json"),"input changed during replay")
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

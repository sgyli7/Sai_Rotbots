"""Revalidate the selected closure, femoral and pelvic substitutions in isolation."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

from model import G, ROOT, fmt, read, save, sha
from option_hand5_check import OPTION, BASE, RETIRED, SIDES, calibrate, datum_for, trial
from screen import FourBar, PITCH
from verify import need

OLD = OPTION/"hold"
TARGET = OPTION/"hold_curve"
CAD = OPTION/"curve"
MASS = OPTION/"mass_curve"
CASES = {"light":"rigid_000.json","nominal":"rigid.json","heavy":"rigid_222.json"}
KITS = {"hatch_upper_curve":18,"hatch_forearm_curve":14,"hatch_thigh_curve":18,
        "femoral_curve":4,"pelvis_curve":2}
TOUCHED = {"pelvis"}|{f"{n}_{s}" for n in ("thigh","upper_arm","forearm") for s in SIDES}


def delta():
    before, after = OPTION/"fit", CAD
    aprior = read(before/"manifest.json")
    placed = read(after/"manifest.json")
    previous = {p["name"]:p for p in aprior["parts"]}
    parts = {p["name"]:p for p in placed["parts"]}
    need(set(previous)==set(parts) and len(placed["parts"])==len(parts)==1583,"CAD roster")
    expected=set()
    kit_sources={}
    for label,count in KITS.items():
        file=OPTION.parent/"parts"/label/"index.json"
        kit_sources[label]=sha(file)
        names=set(read(file)["modules"])
        need(len(names)==count and names.isdisjoint(expected) and names<=set(parts),label+" replacement set")
        need(placed["metadata"]["details"][label]["sha256"]==kit_sources[label],label+" assembly binding")
        expected.update(names)
    need(len(expected)==56,"replacement inventory")
    changes = {}
    for key,p in parts.items():
        former=previous[key]
        a,b = sha(before/former["mesh_stl"]),sha(after/p["mesh_stl"])
        need(p["link"]==former["link"],key+" source link")
        if a!=b:
            need(key in expected,key+" unexpected surface change")
            changes[key]=dict(old=a,updated=b)
    shells = {f"{part}_{s}" for part in ("thigh_hatch","forearm_service_bridge",
                                          "humerus_rear_closure") for s in SIDES}
    need(shells<=set(changes),"six changed covers")
    need({f"{n}_{s}" for n in ("thigh_femoral_fork","thigh_cooling_inlet") for s in SIDES}
         <=set(changes),"thigh changes")
    need(len([n for n in changes if parts[n]["link"]=="pelvis"])==2,"two pelvic changes")
    need(aprior['metadata']['details']['wrist_trial']==placed['metadata']['details']['wrist_trial'],"unchanged wrist")
    return dict(previous_sha256=sha(before/"manifest.json"),current_sha256=sha(after/"manifest.json"),
                roster=len(parts),kit=sorted(expected),kit_sources=kit_sources,changed_stl=changes)


def bound(name, manifest):
    suffix="" if name=="nominal" else name
    previous=OLD/suffix
    source_path=MASS/CASES[name]
    before=read(previous/"result.json")
    need(sha(previous/"result.json")==read(OLD/"summary.json")["variants"][name]["result_sha256"],"old receipt")
    need(before["plant_sha256"]==sha(previous/"fixed_pose.xml"),"old plant")
    need(before["manifest_sha256"]==manifest["previous_sha256"],"old geometry")
    source=read(source_path)
    need(source['source_manifest_sha256']==manifest["current_sha256"],"new geometry")
    need(before["parent_sha256"]==sha(BASE/"robot.xml") and before["contract_sha256"]==sha(BASE/"contract.json"),"C base")
    for p,digest in source["source_hashes"].items():
        need(sha(ROOT/p)==digest,p)
    prior=read(OPTION/"mass"/CASES[name])
    need(set(source["bodies"])==set(prior["bodies"]),"motion inventory")
    for n in set(source["bodies"])-TOUCHED:
        need(source["bodies"][n]==prior["bodies"][n],f"{n} must retain its original inertia")
    for s in SIDES:
        axis=datum_for(read(CAD/"manifest.json"),s,read(BASE/"contract.json"))
        for k,r in (("axis","axis_cad"),("anchor_mm","anchor_cad_mm")):
            np.testing.assert_allclose(axis[k],source['new_yaw'][s][r],atol=1.e-8)
            np.testing.assert_allclose(axis[k],before["fixed_wrist_reference"][s][k],atol=1.e-8)
    return previous, TARGET/suffix, before,source,source_path


def recompile(name,manifest):
    previous,out,before,source,source_path=bound(name,manifest)
    old=previous/"fixed_pose.xml"
    original=mj.MjModel.from_xml_path(str(old))
    initial=mj.MjData(original)
    mj.mj_forward(original,initial)
    xml=ET.parse(old).getroot()
    xml.set("model","hand5_curved_hatch_posture_check_only")
    diffs={}
    for b in xml.iter("body"):
        n=b.get("name")
        rec=source["bodies"][n]
        center=np.array(rec["com_mm"])*.001-initial.body(n).xpos
        I=np.array(rec["inertia_com_kg_m2"])
        delta_kg=rec["mass_kg"]-original.body(n).mass[0]
        if abs(delta_kg)>1.e-9:
            diffs[n]=delta_kg
        b.find("inertial").attrib.update(mass=str(rec["mass_kg"]),pos=fmt(center),
            fullinertia=fmt(I[[0,1,2,0,0,1],[0,1,2,1,2,2]]))
    need(set(diffs)==TOUCHED,f"unexpected mass differences {diffs}")
    out.mkdir(parents=True,exist_ok=True)
    file=out/"fixed_pose.xml"
    ET.indent(xml)
    file.write_text(ET.tostring(xml,encoding="unicode")+"\n")
    model=mj.MjModel.from_xml_path(str(file))
    data=mj.MjData(model)
    mj.mj_forward(model,data)
    need(model.nbody==50 and model.nu==26 and model.neq==10 and model.nexclude==0
        and not model.body_gravcomp.any() and model.nmocap==0 and not model.dof_damping[:6].any()
        and model.joint("base").type[0]==mj.mjtJoint.mjJNT_FREE,"unassisted base")
    for key in ("jnt_type","jnt_pos","jnt_axis","jnt_range","jnt_stiffness","body_pos","body_quat",
                "geom_solref","geom_solimp","geom_type","geom_size","geom_pos","geom_quat","geom_contype",
                "dof_damping","dof_armature","actuator_trnid","actuator_ctrlrange","eq_data","qpos0"):
        np.testing.assert_array_equal(getattr(model,key),getattr(original,key),err_msg=key)
    need(model.opt.iterations==64 and model.opt.timestep==.001,"solver")
    pad=[i for i in range(model.ngeom) if model.geom(i).name=="ground" or "_pad_" in model.geom(i).name]
    need(len(pad)==9 and np.all(model.geom_solref[pad,0]==.004),"4 ms tread")
    names=before["actuators"]
    need(tuple(model.actuator(i).name for i in range(model.nu))==tuple(names),"actuator order")
    need(RETIRED.isdisjoint(model.joint(i).name for i in range(model.njnt)),"wrist fixture")
    need(not any(a and b for a,b in data.contact.geom),"unsupported initial contact")
    center=data.subtree_com[1]
    np.testing.assert_allclose(center*1000,source["com_mm"],atol=1.e-6,rtol=0.)
    np.testing.assert_allclose(model.body_mass.sum(),source["mass_kg"],atol=1.e-7,rtol=0.)
    total=np.zeros((3,3))
    worst=0.
    for n,rec in source["bodies"].items():
        i=model.body(n).id
        np.testing.assert_allclose(data.xipos[i]*1000,rec["com_mm"],atol=1.e-6,rtol=0.)
        R=data.ximat[i].reshape(3,3)
        I=(R*model.body_inertia[i])@R.T
        worst=max(worst,np.linalg.norm(I-rec["inertia_com_kg_m2"])/np.linalg.norm(I))
        v=data.xipos[i]-center
        total+=I+model.body_mass[i]*(np.eye(3)*np.dot(v,v)-np.outer(v,v))
    rel=np.linalg.norm(total-source["inertia_com_kg_m2"])/np.linalg.norm(total)
    need(worst<2e-5 and rel<2e-5,"fixed assembly tensors")
    info={k:before[k]for k in ("parent_sha256","contract_sha256","fixed_wrist_reference","installed_parts",
        "wrist_config","actuators","output_axes","body_count","collision_shapes","hand_proxy_count",
        "model_step_s","control_interval_s","end_effectors","command_to_axis","command_to_input","profile","caution")}
    info.update(scenario=name,runtime=mj.mj_versionString(),program_sha256=sha(Path(__file__)),
        rigid_sha256=sha(source_path),manifest_sha256=manifest["current_sha256"],plant_sha256=sha(file),
        prior_fixed_pose_sha256=sha(old),prior_result_sha256=sha(previous/"result.json"),
        sources={s:sha(Path(__file__).with_name(s))for s in ("model.py","screen.py","option_check.py","option_hand5_check.py")},
        mass_kg=model.body_mass.sum(),com_mm=center*1000,inertia_com_kg_m2=total,
        mass_delta_vs_previous_kg=model.body_mass.sum()-before["mass_kg"],change_by_body_kg=diffs,
        com_delta_vs_previous_mm=center*1000-before["com_mm"],total_inertia_error=rel,
        max_body_inertia_error=worst,training_release=False,hardware_release=False)
    bars=[FourBar(read(BASE/"contract.json"),n)for n in PITCH]
    for bar in bars:
        bar.motor=names.index(bar.name)
    return out,model,names,bars,info


def replay(name,manifest):
    out,model,names,bars,info=recompile(name,manifest)
    c=read(BASE/"contract.json")
    calibs={n:calibrate(model,bars,k)for n,k in (("ambient",-44.),("hot",-39.))}
    save(out/"initial_conditions.json",calibs)
    info["initial_conditions_sha256"]=sha(out/"initial_conditions.json")
    tests=[]
    for hot in (False,True):
        config=calibs["hot" if hot else "ambient"]
        for mode,seconds in (("hold",30.),("arm",5.),("sway",5.)):
            record=trial(model,c,names,bars,config,mode,hot,seconds)
            tests.append(record)
            print(name,mode,hot,record['passed'],record['critical'],record['peak_ratio'],flush=True)
    negative=trial(model,c,names,bars,calibs["ambient"],"unpowered",False,1.)
    verdict=(all(t["passed"] for t in tests) and not negative["passed"] and not negative['warning_count']
             and negative["pelvis_height_change_mm"]>200.)
    info.update(tests=tests,negative=negative,screen_only_pass=verdict)
    save(out/"result.json",info)


def audit(manifest):
    report=dict(geometry=manifest,checker_sha256=sha(Path(__file__)),variants={},screens=0,passed=0,
                scope="Upper arms, forearms, thighs and pelvis refitted. Existing rigid-body contact approximations retained. No powered wrist yaw, finger sweep, grasp, payload, drive cycle, walking, training or hardware claim.",
                hardware_release=False,training_release=False)
    for name in CASES:
        previous,out,before,source,source_path=bound(name,manifest)
        rec=read(out/"result.json")
        for p,k in [(source_path,"rigid_sha256"),(out/"fixed_pose.xml","plant_sha256"),(BASE/"robot.xml","parent_sha256"),
                    (BASE/"contract.json","contract_sha256"),(CAD/"manifest.json","manifest_sha256"),
                    (out/"initial_conditions.json","initial_conditions_sha256"),(Path(__file__),"program_sha256"),
                    (previous/"result.json","prior_result_sha256"),(previous/"fixed_pose.xml","prior_fixed_pose_sha256")]:
            need(sha(p)==rec[k],k)
        for k,v in rec["sources"].items():
            need(sha(Path(__file__).with_name(k))==v,k)
        need(len(rec["tests"])==6 and rec["negative"]["pelvis_height_change_mm"]>200,"test inventory")
        holding={}
        for side in SIDES:
            n="hand_"+side
            axis=source["new_yaw"][side]
            part=source["bodies"][n]
            moment_arm=(np.array(part["com_mm"])-axis["anchor_cad_mm"])*.001
            holding[side]=-np.dot(axis["axis_cad"],np.cross(moment_arm,[0.,0.,-G*part["mass_kg"]]))
        report["screens"]+=len(rec["tests"])
        report["passed"]+=sum(x["passed"] for x in rec["tests"])
        report["variants"][name]=dict(result_sha256=sha(out/"result.json"),mass_kg=rec["mass_kg"],
            mass_delta_vs_previous_kg=rec["mass_delta_vs_previous_kg"],com_delta_vs_previous_mm=rec["com_delta_vs_previous_mm"],
            static_fixture_reaction_nm=holding,peak_fraction=max(t["peak_ratio"]for t in rec["tests"]),
            largest_error_deg=max(t["tracking_error_deg"]for t in rec["tests"]),
            largest_slip_mm=max(t["slip_mm"]for t in rec["tests"]),
            power_off_drop_s=rec["negative"]["seconds"])
    save(TARGET/"summary.json",report)
    print(report["passed"],"/",report["screens"],report["variants"]["nominal"])
    need(report["passed"]==report["screens"],"bounded stance screen")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-only",action="store_true")
    args=parser.parse_args()
    geometry=delta()
    if not args.audit_only:
        with ProcessPoolExecutor(max_workers=3) as pool:
            jobs=[pool.submit(replay,key,geometry) for key in CASES]
            for job in jobs:
                job.result()
    audit(geometry)

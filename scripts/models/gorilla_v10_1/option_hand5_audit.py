"""Cross-check fixed five-finger option variants and frozen wrist load at datum."""
from pathlib import Path
import numpy as np
import mujoco as mj
from model import G, ROOT, read, save, sha
from option_hand5_check import OPTION, BASE, RETIRED, SIDES, need


def main():
    report=dict(checker_sha256=sha(Path(__file__)),variants={},screens=0,passed=0,
                scope="Stationary unladen wrist at the assembly datum. Reaction is the fixture torque opposing the distal hand's gravitational moment about the unpowered axis. It excludes inertial, cable, grasp and shock loads.",
                hardware_release=False,training_release=False)
    for label,ledger_file in (("light","rigid_000.json"),("nominal","rigid.json"),("heavy","rigid_222.json")):
        out=OPTION/"hold"/("" if label=="nominal" else label)
        ledger=OPTION/"mass"/ledger_file
        rec=read(out/"result.json")
        source=read(ledger)
        xml=out/"fixed_pose.xml"
        for p,k in [(ledger,"rigid_sha256"),(xml,"plant_sha256"),(BASE/"robot.xml","parent_sha256"),
                    (BASE/"contract.json","contract_sha256"),(OPTION/"fit/manifest.json","manifest_sha256"),
                    (out/"initial_conditions.json","initial_conditions_sha256"),
                    (Path(__file__).with_name("option_hand5_check.py"),"program_sha256")]:
            need(sha(p)==rec[k],k)
        for k,v in source["source_hashes"].items():
            need(sha(ROOT/k)==v,k)
        for k,v in rec["sources"].items():
            need(sha(Path(__file__).with_name(k))==v,k)
        m=mj.MjModel.from_xml_path(str(xml))
        d=mj.MjData(m)
        mj.mj_forward(m,d)
        need(m.nbody==50 and m.nu==26 and all(m.joint(i).name not in RETIRED for i in range(m.njnt)),
             "fixed mechanism")
        need(len(rec["tests"])==6 and rec["negative"]["pelvis_height_change_mm"]>200,"test inventory")
        holding={}
        for side in SIDES:
            n="hand_"+side
            site="unpowered_axis_"+side
            axis=d.site(site).xmat.reshape(3,3)[:,2]
            origin=d.site(site).xpos
            np.testing.assert_allclose(axis,source["new_yaw"][side]["axis_cad"],atol=1.e-8)
            np.testing.assert_allclose(origin*1000,source["new_yaw"][side]["anchor_cad_mm"],atol=1.e-7)
            force=-G*m.body(n).mass[0]*np.array([0.,0.,1.])
            holding[side]=-axis@np.cross(d.body(n).xipos-origin,force)
        report["screens"]+=len(rec["tests"])
        report["passed"]+=sum(x["passed"] for x in rec["tests"])
        report["variants"][label]=dict(result_sha256=sha(out/"result.json"),mass_kg=rec["mass_kg"],
            static_fixture_reaction_nm=holding,peak_fraction=max(t["peak_ratio"]for t in rec["tests"]),
            largest_error_deg=max(t["tracking_error_deg"]for t in rec["tests"]),
            largest_slip_mm=max(t["slip_mm"]for t in rec["tests"]),
            power_off_drop_s=rec["negative"]["seconds"])
    save(OPTION/"hold/summary.json",report)
    print(report["passed"],"/",report["screens"],report["variants"]["nominal"])


if __name__=="__main__":
    main()

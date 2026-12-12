"""Generate a model-pinned restricted command sidecar and replay it on crank drives.

The sidecar is independent of robot.xml. Its action windows only bound
targets. It never substitutes a range check for a swept-volume or power test.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np

from frames import JOINTS, MOTORS, SIDES, motor_joint
from model import OUTPUT, RAD, read, save, sha
from screen import FourBar, PITCH, crank_model, motion, pulse, run

PATTERNS = ("hold", "transfer", "turn", "fast_flex", "elbow", "mixed")


def command(mode, t, neutral, hot):
    if mode == "elbow":
        out = neutral.copy()
        for side in SIDES:
            out[MOTORS.index("elbow_pitch_"+side)] += 2.8*RAD*pulse(t,.84,1.18)
            out[MOTORS.index("wrist_pitch_"+side)] -= 1.2*RAD*pulse(t,.84,1.18)
        return out
    # Distinct bounded double-support probes. The full single-leg request is
    # preserved in stress.json. Do not silently convert it into a pass.
    scales = dict(hold=1., transfer=.08 if hot else .6, turn=.50, fast_flex=.075, mixed=.50)
    return neutral + scales[mode]*(motion(mode,t,neutral)-neutral)


def restricted(c, hot):
    base = c["hot_start"] if hot else c
    neutral = np.asarray(base["qref"])
    duration = 2.
    dt = c["control_dt_s"]
    goals = np.array([[command(p,i*dt,neutral,hot) for i in range(round(duration/dt))]
                      for p in PATTERNS])
    rows = []
    for name in JOINTS:
        index = [i for i,m in enumerate(MOTORS) if motor_joint(m)==name]
        g = goals[:,:,index[0]]
        for k in index[1:]:
            np.testing.assert_array_equal(g,goals[:,:,k])
        source = c["command_ranges_rad"][JOINTS.index(name)]
        if g.min()<source[0]-1.e-10 or g.max()>source[1]+1.e-10:
            raise ValueError(f"{name} outside source")
        rows.append(dict(name=name, neutral_rad=neutral[index[0]],
                         active=bool(np.ptp(g)>1e-10), command_rad=[g.min(),g.max()],
                         slew_rad_s=np.max(abs(np.diff(g,axis=1)))/dt,
                         plant_command_rad=source))
    return dict(reference="hot_start" if hot else "start", commands=rows,
                duration_s=duration, patterns=PATTERNS,
                action_interval_s=dt, command_order=JOINTS)


def transmission(c, bars):
    spec = {}
    for bar in bars:
        drive = c["motors"][bar.name]
        qu = [-3.,3.] if bar.name.startswith("elbow") else [-1.3,1.3]
        rows = []
        for deg in np.linspace(*qu,27):
            _,_,j = bar.evaluate(deg*RAD)
            rows.append(dict(angle_deg=deg, crank_to_output_speed_ratio=j,
                             continuous_output_nm=drive["continuous_nm"]*abs(j),
                             hot_output_nm=drive["continuous_nm"]*c["hot_factor"]*abs(j),
                             reflected_output_kgm2=drive["armature_kgm2"]*j*j,
                             rated_output_rad_s=drive["rated_rad_s"]/abs(j),
                             no_load_output_rad_s=drive["no_load_rad_s"]/abs(j)))
        spec[bar.name] = dict(sampled_output_window_deg=qu,
                               minimum_continuous_nm=min(r["continuous_output_nm"] for r in rows),
                               minimum_hot_nm=min(r["hot_output_nm"] for r in rows),
                               conservative_rated_rad_s=min(r["rated_output_rad_s"] for r in rows),
                               table=rows)
    return spec


def filter_target(vector, last, profile):
    """Clamp target magnitude and physical slew. Input is absolute joint radians."""
    vector,last = np.asarray(vector,dtype=float),np.asarray(last,dtype=float)
    if (vector.shape!=(len(JOINTS),) or last.shape!=vector.shape
            or not np.isfinite(vector).all() or not np.isfinite(last).all()):
        raise ValueError("Invalid joint vector")
    lo,hi = np.array([r['command_rad'] for r in profile['commands']]).T
    if np.any(last<lo-1e-10) or np.any(last>hi+1e-10):
        raise ValueError("Start from matching support and calibration")
    step = np.array([r['slew_rad_s'] for r in profile['commands']])*profile["action_interval_s"]
    return np.clip(np.clip(vector,last-step,last+step),lo,hi)


def build(root, out):
    cases = ("nominal","light","heavy")
    pins,records = {},[]
    for name in cases:
        folder=root/name
        xml=folder/"robot.xml"
        c=read(folder/"contract.json")
        if c["model_sha256"]!=sha(xml) or c["drives_sha256"]!=sha(root/"drives.json"):
            raise ValueError("Plant or drive source changed")
        pins[name] = dict(contract=sha(folder/"contract.json"),model=sha(xml),mci=sha(folder/"mci.json"))
        bars = [FourBar(c,n) for n in PITCH]
        if name=="nominal":
            tables = {"ambient":restricted(c,False), "hot":restricted(c,True)}
            lever = transmission(c,bars)
            nominal = c
        m=crank_model(xml,bars)
        for hot in (False,True):
            profile=tables["hot" if hot else "ambient"]
            # Timing and complete target order exactly match the replay.
            q0=np.array([r["neutral_rad"] for r in profile["commands"]])
            motor_indices=np.array([JOINTS.index(motor_joint(n)) for n in MOTORS])
            axes=np.array([list(map(motor_joint,MOTORS)).index(n) for n in JOINTS])
            springs=[None]
            if name=="heavy" and hot:
                springs += [282.,337.]
            for k in springs:
                for pattern in PATTERNS:
                    last=q0.copy()
                    def target(mode,t,neutral):
                        nonlocal last
                        desired=command(mode,t,neutral,hot)
                        limited=filter_target(desired[axes],last,profile)
                        last=limited
                        return limited[motor_indices]
                    r=run(m,c,bars,pattern,True,hot=hot,shallow=hot,spring=k,target=target)
                    records.append(r)
                    if not r["completed_without_rejection"]:
                        print(name,pattern,hot,k,r["first"],flush=True)
    table=dict(schema="gorilla_v101_restricted_commands_v1", plant_pins=pins,
               drive_sha256=sha(root/"drives.json"), source_manifest_sha256=nominal["cad_manifest_sha256"],
               input="28 absolute angles in joint_order including two fixed grips. Both knee channels take the same target.",
               revision=nominal.get("assembly","before_revision_c"), profiles=tables, pitch_linkages=lever,
               carrier="Actual four-bar drive at rear crank in screening copy. Torque(T_output)=T_crank*dcrank/doutput. No transmission friction or backlash added.",
               rate="Recompute leverage per physics step. Limit crank using actual crank velocity and continuous torque with rated-to-no-load absolute-speed roll-off.",
               guards=dict(rocker_absolute_max_deg=1.,pin_error_max_mm=.5,follower_error_max_rad=.001,
                           self_contact_allowed=False,saturation_allowed=False,
                           stop_on_unchecked_angle=True),
               excludes=["Single-leg stance and walking", "Unsampled combinations and initial states", "Hardware output and thermal release"],
               training_eligible=False,physical_release=False,
               scope="Independent restricted double-support diagnostics. Bounds do not certify arbitrary combinations. Force, collision and real pose guards remain mandatory.")
    out.mkdir(exist_ok=True,parents=True)
    save(out/"limits.json",table)
    rejects=[r for r in records if not r["completed_without_rejection"]]
    result=dict(table_sha256=sha(out/"limits.json"),script_sha256=sha(Path(__file__)),
                crank_script_sha256=sha(Path(__file__).with_name("screen.py")),
                completed=len(records)-len(rejects),rejected=len(rejects),
                peak_requested_fraction=max(r["max_request_to_continuous"] for r in records),
                max_rocker_angle_deg=max(r["rocker_deg"] for r in records),
                tests=records,overall_physical_release=False)
    save(out/"limits_check.json",result)
    print("limited probes",len(records),"rejections",len(rejects),"utilization",result["peak_requested_fraction"])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path,nargs="?",default=OUTPUT/"integrated")
    ap.add_argument("--out",type=Path)
    args=ap.parse_args()
    build(args.root,args.out or args.root.parent)

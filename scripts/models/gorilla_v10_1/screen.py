"""Bounded preflight replays and explicit four-bar torque comparison.

No policy, stepping target or external stabilizer. The second plant drives
four actual CAD cranks. It changes no CAD, masses, torque source, command
sequence, or contact geometry. The servo still observes output angles.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

from frames import JOINTS, MOTORS, SIDES, motor_joint
from model import G, OUTPUT, RAD, read, save, sha

TESTS = ("hold", "transfer", "leg_swing", "fast_flex", "turn", "elbow", "mixed")
PITCH = tuple(n + "_pitch_" + s for s in SIDES for n in ("elbow", "wrist"))


class FourBar:
    """Exact planar inverse-kinematics branch continuously connected to CAD."""

    def __init__(self, c, name):
        side = name[-1]
        tag = name.split("_")[0]
        self.crank = tag + "_crank_" + side
        self.rod = tag + "_rod_" + side
        self.name = name
        self.motor = MOTORS.index(name)

        def yz(row):
            _, y, z = row["anchor_cad_mm"]
            return complex(y, z)

        p, t, r = (yz(c["joints"][n]) for n in (name, self.crank, self.rod))
        b = yz(next(x for x in c["loops"] if x["name"] == tag + "_loop_" + side))
        self.base, self.input, self.rod_arm, self.output = p-t, r-t, b-r, b-p
        self.bend = np.angle(self.rod_arm / self.input)

    def evaluate(self, q):
        u, v = self.input, self.rod_arm
        h = self.output * complex(math.cos(q), math.sin(q))
        p = self.base + h
        cosine = (abs(p)**2 - abs(u)**2 - abs(v)**2) / (2 * abs(u) * abs(v))
        if abs(cosine) >= 1:
            raise ValueError(f"{self.name} outside assembly branch")
        phase = math.copysign(math.acos(cosine), self.bend)
        theta = phase - self.bend
        raw = u + v * complex(math.cos(theta), math.sin(theta))
        a = p / raw
        bar = p - a*u
        # Differentiate fixed rod length while the output turns about its axis.
        ratio = (h.conjugate() * bar).imag / ((a*u).conjugate() * bar).imag
        return math.atan2(a.imag, a.real), theta, ratio

    def audit(self, c, m):
        j = JOINTS.index(self.name)
        low, high = c["command_ranges_rad"][j]
        torque = c["motors"][self.name]["continuous_nm"]
        rated = c["motors"][self.name]["rated_rad_s"]
        d = mj.MjData(m)
        samples = []
        error = 0.
        for q in sorted(set(np.linspace(low, high, 117).tolist() + [0.])):
            a, rod, ratio = self.evaluate(q)
            der = (self.evaluate(q+1e-6)[0]-self.evaluate(q-1e-6)[0])/2.e-6
            np.testing.assert_allclose(ratio, der, atol=1e-7, rtol=0.)
            d.joint(self.name).qpos[0] = q
            d.joint(self.crank).qpos[0] = a
            d.joint(self.rod).qpos[0] = rod
            mj.mj_forward(m, d)
            eq = d.efc_pos[d.efc_type == mj.mjtConstraint.mjCNSTR_EQUALITY]
            error = max(error, float(abs(eq).max() * 1000))
            samples.append(dict(output_deg=q/RAD, crank_deg=a/RAD, rod_deg=rod/RAD,
                                dcrank_doutput=ratio, continuous_at_output_nm=abs(ratio)*torque,
                                rated_output_speed_rad_s=rated/abs(ratio)))
        if error > 1.e-5:
            raise ValueError("Four-bar solution is not on the CAD branch")
        return dict(n=len(samples), worst_pin_mm=error, neutral=next(x for x in samples if not x["output_deg"]),
                    least_leverage=min(samples, key=lambda x: abs(x['dcrank_doutput'])),
                    greatest_leverage=max(samples, key=lambda x: abs(x['dcrank_doutput'])))


def crank_model(xml, bars):
    root = ET.parse(xml).getroot()
    for bar in bars:
        actuator = root.find(f"actuator/motor[@name='{bar.name}']")
        actuator.set("joint", bar.crank)
        crank = root.find(f".//body/joint[@name='{bar.crank}']")
        out = root.find(f".//body/joint[@name='{bar.name}']")
        # Swap the high-speed inertia and the passive numerical allowance.
        crank.attrib['armature'], out.attrib['armature'] = out.get("armature"), crank.get("armature")
    return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))


def pulse(t, center, duration):
    s = (t-center)/duration
    return .5+.5*math.cos(2.*math.pi*s) if abs(s)<.5 else 0.


def motion(mode, t, neutral):
    goal = neutral.copy()
    def add(key, delta):
        for i, name in enumerate(MOTORS):
            if motor_joint(name) == key:
                goal[i] += delta*RAD
    g = pulse(t, .84, 1.18)
    if mode == "transfer":
        # Coupled hip roll on fixed-width feet, no root motion prescribed.
        for s in SIDES:
            add("hip_roll_"+s, 1.45*g)
    elif mode == "leg_swing":
        # Unilateral forward flexion request. Check actual unloading and lift.
        for s in SIDES:
            add("hip_roll_"+s, -1.60*g)
        swing = pulse(t, .84, .64)
        add("knee_pitch_R", -5.*swing)
        add("hip_pitch_R", 6.8*swing)
        add("ankle_pitch_R", -1.8*swing)
    elif mode == "fast_flex":
        for s in SIDES:
            delta = pulse(t,.66,.40)
            add("knee_pitch_"+s, -5*delta)
            add("hip_pitch_"+s, 2.5*delta)
            add("ankle_pitch_"+s, 2.5*delta)
    elif mode == "turn":
        add("waist_yaw", 7.5*g)
    elif mode == "elbow":
        for s in SIDES:
            add("elbow_pitch_"+s, 11.5*g)
            add("wrist_pitch_"+s, -9*g)
    elif mode == "mixed":
        # Same absolute design-datum angles for normal and raised stance.
        f = math.sin(2*math.pi*t)*min(1.,t/.30)
        h = math.sin(math.pi*t)*min(1.,t/.30)
        for s, sign in zip(SIDES, (1,-1)):
            add("shoulder_pitch_"+s, sign*2.5*f)
            add("elbow_pitch_"+s, sign*.40*h)
            add("wrist_pitch_"+s, -sign*.50*h)
            add("hip_pitch_"+s, -.079*h)
            add("knee_pitch_"+s, .078*h)
            add("ankle_pitch_"+s, -.035*h)
        add("waist_yaw", .11*f)
    return goal


def run(m, c, bars, mode, real, hot=False, shallow=False, spring=None, target=motion):
    if spring is not None:
        import copy
        m = copy.copy(m)
        for s in SIDES:
            m.jnt_stiffness[m.joint("knee_pitch_"+s).id] = spring
    d = mj.MjData(m)
    balance = c["hot_start"] if shallow else c
    d.qpos[:] = balance["start"]
    mj.mj_forward(m,d)
    q, v = np.array(c["qpos_indices"]), np.array(c["dof_indices"])
    neutral = np.asarray(balance["qref"])
    ff = np.asarray(balance["ff"]).copy()
    if spring is not None:
        # Use the actual assumed spring rate in feedforward before release.
        for i, name in enumerate(MOTORS):
            if motor_joint(name).startswith('knee_pitch'):
                ff[i] += .5*(spring-c["knee_spring_nm_per_rad"])*neutral[i]
    kp, kd = np.array(c["kp"]), np.array(c["kd"])
    limit = np.array(c["limit"]) * (c["hot_factor"] if hot else 1.)
    no_load = np.array([c["motors"][n]["no_load_rad_s"] for n in MOTORS])
    rated = np.array([c["motors"][n]["rated_rad_s"] for n in MOTORS])
    eta = np.array([c["motors"][n]["eta"] for n in MOTORS])
    bus = c["bus_hot_low"] if hot else c["bus"]
    motor_v = m.jnt_dofadr[m.actuator_trnid[:,0]]
    cmd = np.array([c["command_ranges_rad"][JOINTS.index(motor_joint(n))] for n in MOTORS])
    count = np.zeros(m.nu, dtype=int)
    max_ratio = np.zeros(m.nu)
    max_speed = np.zeros(m.nu)
    max_angle = np.zeros(m.nu)
    first, contacts = None, set()
    high = np.zeros(13)
    root = m.body("pelvis").id
    boot = d.xpos[root].copy()
    feet = [m.body(p+"_"+s).id for s in SIDES for p in ("forefoot","heel")]
    qr = [m.joint(p+"_"+s).qposadr[0] for s in SIDES for p in ("forefoot","heel")]
    support_min = np.full(2, np.inf)
    initial = d.xpos[feet].copy()
    unloaded_steps = 0
    before_clip = 0.
    dt = float(m.opt.timestep)
    # Simulation and PD at 1 kHz, targets held for 20 ms.
    for i in range(round(2.0/dt)):
        if not i % c['substeps']:
            goal = target(mode, dt*i, neutral)
            if np.any(goal < cmd[:,0]-1e-10) or np.any(goal > cmd[:,1]+1e-10):
                raise ValueError(mode+" target outside declared range")
        effort = ff + kp*(goal-d.qpos[q]) - kd*d.qvel[v]
        if real:
            try:
                for bar in bars:
                    lever = bar.evaluate(d.qpos[q[bar.motor]])[2]
                    if abs(lever) < .02:
                        raise ValueError(f"{bar.name} close to toggle")
                    effort[bar.motor] /= lever
            except ValueError as exc:
                first = first or [d.time, str(exc)]
                break
        velocity = d.qvel[motor_v]
        max_speed = np.maximum(max_speed, abs(velocity))
        max_angle = np.maximum(max_angle, abs(d.qpos[q]-neutral))
        avail = limit*np.clip((no_load-abs(velocity))/(no_load-rated),0.,1.)
        clipped = np.clip(effort,-avail,avail)
        mask = abs(effort-clipped)>1.e-7
        max_ratio = np.maximum(max_ratio,abs(effort)/limit)
        count += mask
        if mask.any() and first is None:
            first = [d.time,"drive cap", [MOTORS[j] for j in np.flatnonzero(mask)]]
            before_clip = float(np.max(abs(effort)/limit))
        powers = clipped*velocity
        discharge = np.sum(np.maximum(powers,0)/eta)+bus["aux_w"]
        regen = np.sum(np.maximum(-powers,0)*eta)
        high[9] = max(high[9],discharge)
        high[10] = max(high[10],regen)
        if discharge>bus["discharge_w"] or regen>bus["regen_w"]:
            first = first or [d.time, "discharge budget" if discharge>bus["discharge_w"] else "regen budget"]
        d.ctrl[:] = clipped
        mj.mj_step(m,d)
        if not np.all(np.isfinite(d.qpos)) or d.time < (i+.9)*dt:
            first = first or [d.time, "invalid state"]
            break
        if i%2:
            continue
        loads = np.zeros(2)
        w = np.zeros(6)
        for k,ct in enumerate(d.contact):
            a,b = (int(m.geom_bodyid[g]) for g in ct.geom)
            if a==0 and b in feet:
                mj.mj_contactForce(m,d,k,w)
                loads[feet.index(b)//2] += w[:3]@ct.frame.reshape(3,3)[:,2]
            elif a and b:
                contacts.add("/".join(m.geom(z).name for z in ct.geom))
        support_min = np.minimum(support_min, loads)
        unloaded_steps += int(loads[1] < .01*c["mass_kg"]*G)
        tilt = math.acos(np.clip(d.xmat[root,8],-1.,1.))/RAD
        dz = abs(d.xpos[root,2]-boot[2])*1000
        dx = abs(d.xpos[root,0]-boot[0])*1000
        eq = d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY
        flags = m.eq_type[d.efc_id[eq]]==mj.mjtEq.mjEQ_CONNECT
        pin = np.linalg.norm(d.efc_pos[eq][flags].reshape(-1,3),axis=1).max()*1000
        follower = abs(d.efc_pos[eq][~flags]).max()
        rocker = abs(d.qpos[qr]).max()/RAD
        offset = (d.xpos[feet]-initial)*1000
        lift = offset[2:,2].min()
        yaw = abs(d.joint("waist_yaw").qpos[0])/RAD
        slip = np.linalg.norm(offset[:,:2],axis=1).max()
        high = np.maximum(high,[tilt,dz,dx,rocker,pin,follower,lift,yaw,slip,discharge,regen,
                         max(abs(d.qpos[q]-goal))/RAD,max(abs(velocity)/no_load)])
        for fail, reason in ((contacts,"self contact"),(rocker>1.,"rocker outside checked travel"),
                      (pin>.5,"pin closure"),(follower>.001,"wishbone error"),
                      (discharge>bus["discharge_w"],"discharge budget"),(regen>bus["regen_w"],"regen budget"),
                      (tilt>8.,"root tilt"),(dz>100.,"height excursion")):
            if fail:
                first = first or [d.time,reason]
        if tilt>20. or dz>200.:
            break
    warnings = sum(int(w.number) for w in d.warning)
    limits = {MOTORS[i]:int(z) for i,z in enumerate(count) if z}
    if mode=="leg_swing" and high[6]<5.:
        first = first or [d.time, "no 5 mm both-rocker lift measured"]
    return dict(test=mode, torque_source="crank" if real else "joint", scenario=c["scenario"],
             hot=hot,shallow=shallow,knee_spring_nm_per_rad=spring or c["knee_spring_nm_per_rad"],
             elapsed_s=d.time, first=first, warnings=warnings,
             completed_without_rejection=bool(not warnings and first is None and d.time>=1.999),
             max_request_to_continuous=float(max(max_ratio)),critical_motor=MOTORS[int(np.argmax(max_ratio))],
             per_motor_requested_fraction=dict(zip(MOTORS,max_ratio)),
             per_motor_max_rad_s=dict(zip(MOTORS,max_speed)),max_angle_delta_deg=dict(zip(MOTORS,max_angle/RAD)),
             first_clip_ratio=before_clip,clipped_steps_by_motor=limits, contacts=sorted(contacts),
             min_foot_normal_n=support_min,near_unloaded_R_s=unloaded_steps*2*dt,
             **dict(zip(("tilt_deg","height_delta_mm","lateral_mm","rocker_deg","loop_mm","follower_rad",
                          "both_R_rockers_up_mm","waist_turn_deg","max_pad_xy_mm","estimated_discharge_W",
                          "estimated_regen_W","peak_target_error_deg","speed_fraction"),high)))


def main(root,out):
    evidence = dict(runtime=mj.mj_versionString(),screen_sha256=sha(Path(__file__)),
                    mode="2 s bounded replays. Only the four crank motors differ between plants. No external wrench, PPO or root support.",
                    limits="The 1 degree rocker limit is an assembly screen. Power is estimated at the shafts with fixed efficiency. Slip is total pad travel including aerial motion. No walking or lifetime claim.",
                    sources={}, tests=[])
    for case in ("nominal","light","heavy"):
        folder = root/case
        xml = folder/"robot.xml"
        c = read(folder/"contract.json")
        if sha(xml)!=c["model_sha256"] or sha(root/'drives.json')!=c["drives_sha256"]:
            raise ValueError('model or actuator identity')
        evidence["sources"][case] = dict(plant=sha(xml),contract=sha(folder/"contract.json"))
        m = mj.MjModel.from_xml_path(str(xml))
        bars = [FourBar(c,n) for n in PITCH]
        if case=="nominal":
            evidence["four_bar"]={b.name:b.audit(c,m) for b in bars}
        crank = crank_model(xml,bars)
        for real, model in ((False,m),(True,crank)):
            cases = [(mode,False,False,None) for mode in TESTS]
            if case=="heavy":
                for shallow in (False,True):
                    cases.extend((mode,True,shallow,None) for mode in ("hold","mixed"))
                    cases.extend(("hold",True,shallow,k) for k in (282.,337.))
            for mode,hot,raised,spring in cases:
                r=run(model,c,bars,mode,real,hot,raised,spring)
                evidence["tests"].append(r)
                print(case,r["torque_source"],mode,hot,raised,spring,r["first"],
                      round(r["max_request_to_continuous"],3),r["critical_motor"],
                      "rocker",round(r["rocker_deg"],4),flush=True)
    save(out,evidence)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path,nargs="?",default=OUTPUT/"integrated")
    ap.add_argument("--out",type=Path,default=OUTPUT/"stress.json")
    args=ap.parse_args()
    main(args.root,args.out)

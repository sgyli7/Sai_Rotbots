"""Generate CAD-bound MuJoCo dynamics for Gorilla V10.1.

Use together with frames.py and the mass register of the SAME posed CAD.
Reference world axes are X right / Y forward / Z up. The identity floating
base is the eight-degree-forward design attitude. A horizontal motor is
modelled by its *output* coordinate, except ankle pitch at the input rocker.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

from frames import GROUPS, JOINTS, MOTORS, POLICY, SIDES, body_for, motor_joint

ROOT = Path(__file__).resolve().parents[3]
V10 = ROOT / "artifacts/gorilla_v0_2/v10_1"
OUTPUT = V10 / "runtime_work"
RAD = np.pi/180.
G = 9.80665
X = np.array([1.,0.,0.])
Y = np.array([0.,1.,0.])
Z = np.array([0.,0.,1.])
E = ET.SubElement
# Proposed design travel, command window, PD shares. These are not end-stop
# measurements. Limits refer to the current CAD datum relative to neutral axes.
# Kp and Kd at the active joint (divide by two for the paired knee).
SETTINGS = {
    # hard degrees, control degrees, proportional, derivative
    "waist_yaw":      (-24, 24, -11,11, 480,150),
    "waist_pitch":    (-13, 22, -9,17, 10900,310),
    "hip_yaw":        (-14, 28, -10,22, 4000,124),
    "hip_roll":       (-22, 22, -10,18, 23000,1000),
    "hip_pitch":      (-31, 86, -27,79, 19000,640),
    "knee_pitch":     (-90, 1, -85,0, 17200,500),
    "ankle_pitch":    (-10,54, -8,50, 14800,520),
    "shoulder_pitch": (-61, 93,-55,84, 4400,330),
    "shoulder_roll":  (-1.2, 1.2,-1,1, 4600,320),
    "shoulder_yaw":   (-43, 43,-36,8, 1050,50),
    "elbow_pitch":    (-15, 15,-12,12, 2100,108),
    "forearm_roll":   (-22,22, -17,17, 350,14),
    "wrist_pitch":    (-15,20, -12,17, 340,12),
    "wrist_yaw":      (-13,13, -9,9, 280,10),
    "grip":           (-3,30, 0,0, 36,.65),
}


def fmt(v):
    return " ".join(f"{float(x):.15g}" for x in v)


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False,
                               default=lambda x:x.tolist())+"\n")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def identity_snapshot(src, mci_file, drive_file):
    """Reject stale CAD, a stale drive table or a second rotor inertia."""
    manifest = src / 'manifest.json'
    mapper = Path(__file__).with_name('frames.py')
    raw = [f.read_bytes() for f in (manifest, mci_file, drive_file)]
    doc, mci, drives = map(json.loads, raw)
    cad_id, mci_id, dr_id = (hashlib.sha256(b).hexdigest() for b in raw)
    if mci['source_manifest_sha256'] != cad_id or mci['mapper_sha256'] != sha(mapper):
        raise ValueError('The mass ledger does not refer to this CAD or rigid-body assignment')
    if mci['drive_file_sha256'] != dr_id or mci['reflected_inertia_in_body_tensor'] is not False:
        raise ValueError('Mismatched drive table or embedded spin inertia')
    if set(drives['motors']) != set(MOTORS) or drives['knee_spring_neutral_rad'] != 0:
        raise ValueError('Unexpected actuator count, naming or spring zero')
    if not (0 < drives['hot_factor'] <= 1 and drives['knee_spring_nm_per_rad'] > 0):
        raise ValueError('Invalid hot factor or knee return')
    spin = dict.fromkeys(JOINTS, 0.)
    for channel, drive in drives['motors'].items():
        if not (0 < drive['continuous_nm'] <= drive['peak_nm']
                and 0 < drive['rated_rad_s'] < drive['no_load_rad_s']
                and drive['armature_kgm2'] > 0):
            raise ValueError(f'Invalid drive envelope: {channel}')
        expected = drive['rotor_kgm2'] * drive['ratio']**2 + drive.get('gear_reflected_kgm2', 0.)
        np.testing.assert_allclose(drive['armature_kgm2'], expected, atol=1e-10, rtol=0.)
        spin[motor_joint(channel)] += drive['armature_kgm2']
    for joint, increment in spin.items():
        np.testing.assert_allclose(increment, mci['spin_increment_by_command_kg_m2'][joint],
                                   atol=1e-10, rtol=0., err_msg=joint)
    parts = {p['name']: p for p in doc['parts']}
    extra = set(mci['reserve_ids'])
    if (len(parts) != len(doc['parts']) or set(parts) != set(mci['mesh_sha256'])
            or set(parts) != set(mci['mesh_stl']) or extra.intersection(parts)
            or set(mci['part_body']) != set(parts).union(extra)
            or set(mci['part_body'].values()) != set(GROUPS)):
        raise ValueError('CAD, mass roster and moving-body inventory differ')
    for name, part in parts.items():
        if mci['part_body'][name] != body_for(part):
            raise ValueError(f'Rigid-body mismatch: {name}')
        file = src / part['mesh_stl']
        if sha(file) != mci['mesh_sha256'][name]:
            raise ValueError(f'CAD triangle change: {name}')
    pins = dict(cad_manifest_sha256=cad_id, drives_sha256=dr_id, ledger_sha256=mci_id,
                mapper_sha256=sha(mapper), generator_sha256=sha(Path(__file__)),
                cad_occurrences=len(parts), non_mesh_mass_occurrences=len(extra))
    return doc, parts, mci, drives, raw[2], pins


def stem(name):
    return name[:-2] if name.endswith(("_L","_R")) else name


def ranges_deg(name, revision_c=False):
    """Bounds for a single axis. Simultaneous controls still need contact checks."""
    hard_min, hard_max, cmd_min, cmd_max = SETTINGS[stem(name)][:4]
    if revision_c:
        if stem(name) == "shoulder_roll":
            # The re-cut yoke opens outward. Positive is inward on both sides.
            hard_min, hard_max, cmd_min, cmd_max = -12., 1.2, -10., 1.
        elif stem(name) == "shoulder_yaw":
            # Coupled deep flexion and inward roll close hand/knee space.
            hard_min, hard_max, cmd_min, cmd_max = -36., 2., -36., 2.
    if name in ('hip_yaw_L', 'hip_roll_L', 'shoulder_yaw_L'):
        # These left and right hinges share a signed axis in CAD. Only roll
        # at the shoulder and grasp at the hand already use mirrored axes.
        return -hard_max, -hard_min, -cmd_max, -cmd_min
    return hard_min, hard_max, cmd_min, cmd_max


class Robot:
    def __init__(self,src,parts,frames,mass,drives,dt,revision_c=False):
        self.revision_c=revision_c
        self.src=src;self.parts=parts;self.frames=frames;self.mass=mass;self.motors=drives["motors"]
        self.knee_spring=drives["knee_spring_nm_per_rad"]
        self.xml=ET.Element("mujoco",model="gorilla_v10_1")
        E(self.xml,"compiler",angle="radian",inertiafromgeom="false",autolimits="true")
        E(self.xml,"option",timestep=str(dt),gravity=f"0 0 {-G}",integrator="implicitfast",
          cone="elliptic",iterations="64" if revision_c else "24",
          tolerance="1e-10",jacobian="dense",impratio="5")
        self.world=E(self.xml,"worldbody")
        self.eq=E(self.xml,"equality")
        self.act=E(self.xml,"actuator")
        self.ids={}
        self.joints={}
        self.joint_motors=defaultdict(list)
        for channel in MOTORS:
            if not self.motors[channel]["continuous_nm"]>0: raise ValueError(channel)
            self.joint_motors[motor_joint(channel)].append(channel)
        self.loops=[]
        self.followers=[]
        self.contact=dict(friction=".80 .003 .0001",solref=".003 1",solimp=".995 .999 .0005",condim="3")
        self.tread={**self.contact,"solref":".004 1"} if revision_c else self.contact
        E(self.world,"geom",name="ground",type="plane",size="5 5 .05",group="0",rgba=".53 .56 .58 1",**self.tread)
        self.make_tree()
        if set(self.ids)!=set(mass["bodies"]):raise ValueError(set(self.ids)^set(mass["bodies"]))
        for channel in MOTORS:
            torq=self.motors[channel]["peak_nm"]
            E(self.act,"motor",name=channel,joint=motor_joint(channel),gear="1",ctrlrange=fmt([-torq,torq]))
        self.make_contact()
        ET.indent(self.xml)

    def add(self,parent,body,origin,joint=None,axis=X,ref=0.,limits=None,spring=0.,damp=1.5,rotor=.001,kind="hinge",springref=0.):
        obj,pos=self.ids[parent] if parent else (self.world,np.zeros(3))
        b=E(obj,"body",name=body,pos=fmt((origin-pos)*.001))
        mci=self.mass["bodies"][body]
        I=np.asarray(mci["inertia_com_kg_m2"]);com=np.asarray(mci["com_mm"])
        if min(np.linalg.eigvalsh(I)) <= 0 or mci["mass_kg"] <= 0: raise ValueError(body)
        E(b,"inertial",mass=str(mci["mass_kg"]),pos=fmt((com-origin)*.001),
          fullinertia=fmt(I[[0,1,2,0,0,1],[0,1,2,1,2,2]]))
        self.ids[body]=b,origin
        if not parent:
            E(b,"freejoint",name="base")
            return
        if joint in JOINTS:
            limits=np.array(ranges_deg(joint,self.revision_c)[:2])*RAD
            rotor=sum(self.motors[n]["armature_kgm2"]for n in self.joint_motors[joint])
        attrs=dict(name=joint,type=kind,axis=fmt(axis),ref=str(ref),damping=str(damp),
                   stiffness=str(spring),armature=str(rotor),springref=str(springref))
        if limits is not None:attrs.update(range=fmt(limits),solreflimit=".005 1")
        E(b,"joint",**attrs)
        self.joints[joint]=dict(parent=parent,body=body,axis_cad=axis,
             anchor_cad_mm=origin,ref=ref,kind=kind,armature=rotor,damping=damp,
             stiffness=spring,springref=springref,limits=limits,motors=self.joint_motors.get(joint,[]))

    def close(self,name,rod,output,point):
        E(self.eq,"connect",name=name,body1=rod,body2=output,
          anchor=fmt((point-self.ids[rod][1])*.001),solref=".003 1",solimp=".999 .9999 .0002")
        self.loops.append(dict(name=name,rod=rod,output=output,anchor_cad_mm=point))

    def make_tree(self):
        def place(key,x,y,z):
            return (self.frames[key]@np.array([x,y,z,1.]))[:3]
        def vec(key,v):return self.frames[key][:3,:3]@v
        def at(n):return np.array(self.parts[n]["com_mm"],float)
        self.add(None,"pelvis",place("root",0,0,1295))
        self.add("pelvis","waist_yaw",place("root",0,-30,1455),"waist_yaw",vec("root",Z))
        self.add("waist_yaw","torso",place("root",0,-30,1520),"waist_pitch",-X)
        for side,sign in (("_L",-1),("_R",1)):
            def xyz(key,x,y,z):return place(key,x*sign,y,z)
            def arm(n): return at(n+side)
            self.add("pelvis","hip_yaw"+side,xyz("root",215,-35,1385),"hip_yaw"+side,vec("root",Z))
            self.add("hip_yaw"+side,"hip_roll"+side,xyz("root",258,-35,1320),"hip_roll"+side,vec("root",Y))
            self.add("hip_roll"+side,"thigh"+side,xyz("root",318,0,1295),"hip_pitch"+side,X,30.2*RAD)
            self.add("thigh"+side,"shin"+side,xyz("shin",400,40,745),"knee_pitch"+side,X,-44*RAD,damp=3.,spring=self.knee_spring)
            self.add("shin"+side,"ankle_carrier"+side,xyz("foot",400,55,155),"ankle_output"+side,
                     X,21.8*RAD,limits=np.array([-11,67])*RAD,damp=.8)
            self.add("ankle_carrier"+side,"foot"+side,xyz("foot",400,55,105),"ankle_roll"+side,
                     Y,limits=np.array([-5,5])*RAD,spring=280.,damp=9.)
            for tag,sign_x,reach,preload,link_y in (
                    ("forefoot", 1,.098,104.,248.),
                    ("heel",    -1,.084, 94.,-122.)):
                # Positive compression at either rocker. Both the main rocker
                # and the outboard arms rotate about their own CAD bearing
                # axes. The lower abutment is modeled as a sliding follower,
                # matching vertical motion to first order at the landing.
                pin=arm("foot_hinge_pin_"+tag)
                pivot=at("foot_r12_arm_pin_"+tag+side+"_in")
                rocker=tag+side
                wish=tag+"_wishbone"+side
                k=500000.*reach**2
                self.add("foot"+side,rocker,pin,rocker,X*sign_x,
                         limits=np.array([-1.,1.] if self.revision_c else [-2.,5.])*RAD,spring=k,
                         springref=-preload/k,damp=950.*reach**2,rotor=.0005)
                self.add("foot"+side,wish,pivot,wish,X*sign_x,damp=.03,rotor=.0001)
                ratio=(link_y-pin[1])/(link_y-pivot[1])
                E(self.eq,"joint",name=tag+"_follower"+side,joint1=wish,joint2=rocker,
                  polycoef=fmt([0,ratio,0,0,0]),solref=".003 1",solimp=".999 .9999 .0002")
                self.followers.append(dict(name=tag+"_follower"+side,joint1=wish,joint2=rocker,
                                           polycoef=[0,ratio,0,0,0]))
            self.add("shin"+side,"forward_drive"+side,xyz("shin",400,55,449),"ankle_pitch"+side,X,21.8*RAD)
            self.add("forward_drive"+side,"forward_tendon"+side,arm("forward_tendon_pin_drive"),
                     "rod"+side,X,-21.8*RAD,damp=.5)
            self.close("ankle_loop"+side,"forward_tendon"+side,"ankle_carrier"+side,arm("forward_tendon_pin_ankle"))
            self.add("torso","shoulder_pitch"+side,xyz("root",395,-105,1945),"shoulder_pitch"+side,X,-2*RAD)
            self.add("shoulder_pitch"+side,"shoulder_roll"+side,xyz("arm",475,-105,1945),"shoulder_roll"+side,vec("arm",Y)*sign)
            self.add("shoulder_roll"+side,"upper_arm"+side,xyz("arm",545,-125,1845),"shoulder_yaw"+side,vec("arm",Z))
            elbow=arm("elbow_knuckle_hub");wrist=xyz("arm",675,-15,1175)
            self.add("upper_arm"+side,"elbow"+side,elbow,"elbow_pitch"+side,X)
            # Forearm pronation around the bearing line between elbow and wrist.
            roll=elbow-wrist
            self.add("elbow"+side,"forearm"+side,(wrist+elbow)*.5,"forearm_roll"+side,roll/np.linalg.norm(roll),damp=.3)
            self.add("forearm"+side,"wrist_pitch"+side,wrist,"wrist_pitch"+side,X,damp=.2)
            palm_rot=Rotation.from_rotvec(X*np.arctan2(180.,380.)).as_matrix()
            self.add("wrist_pitch"+side,"hand"+side,arm("wrist_gimbal_drum"),"wrist_yaw"+side,vec("arm",palm_rot@Y),damp=.25)
            self.add("hand"+side,"grip"+side,arm("hand_mcp_axle"),"grip"+side,vec("arm",palm_rot@Y)*sign,damp=.06)
            for tag,parent,output,shaft,top,bottom in [
                ("elbow","upper_arm","elbow","humerus_elbow_motor_shaft","elbow_pushrod_pin_top","elbow_pushrod_pin_bot"),
                ("wrist","forearm","wrist_pitch","forearm_wrist_pitch_shaft","forearm_tendon_pin_wp_top","forearm_tendon_pin_wp_bot")
            ]:
                crank=tag+"_crank"+side;rod=tag+"_rod"+side
                # Generalised drive is joint output. The real pitch loop's
                # moving inertias are carried by two independent passive bodies.
                self.add(parent+side,crank,arm(shaft),crank,X,damp=.10,rotor=.0005)
                self.add(crank,rod,arm(top),rod,X,damp=.02,rotor=.0001)
                self.close(tag+"_loop"+side,rod,output+side,arm(bottom))
        imu=next((at(n)for n in self.parts if n.startswith("imu_wt")),None)
        if imu is not None:
            b,p=self.ids["torso"]
            imu_q=Rotation.from_matrix(self.frames["root"][:3,:3]).as_quat()[[3,0,1,2]]
            E(b,"site",name="imu_site",size=".008",pos=fmt((imu-p)*.001),quat=fmt(imu_q),group="4",rgba="0 0 0 0")
            sensors=E(self.xml,"sensor")
            for kind in ("gyro","accelerometer"):
                E(sensors,kind,name="imu_"+kind,site="imu_site")

    def make_contact(self):
        metal=".40 .43 .46 1"; chalk=".90 .88 .85 1"; dark=".16 .17 .19 1"; amber=".9 .58 .08 1"
        def proxy(name,key,typ,c,size,tail=None,col=chalk):
            b,o=self.ids[key]
            f=lambda p:(np.asarray(p)-o)*.001
            if tail is None:attrs=dict(pos=fmt(f(c)),size=fmt(np.atleast_1d(size)*.001))
            else:attrs=dict(fromto=fmt(np.r_[f(c),f(tail)]),size=str(size*.001))
            contact=self.tread if "_pad_" in name else self.contact
            E(b,"geom",name=name,type=typ,group="1",rgba=col,**attrs,**contact)
        proxy("pelvis_tray","pelvis","box",[0,-12,1190],[145,196,85],col=dark)
        proxy("pelvis_keel","pelvis","capsule",[0,156,1250],80,[0,207,1250],col=metal)
        proxy("pelvis_lower","pelvis","box",[0,0,1060],[117,132,67],col=dark)
        proxy("pelvis_bridge","pelvis","capsule",[-204,3,1302],65,[204,3,1302],col=chalk)
        proxy("torso_base","torso","box",[0,15,1580],[247,260,133],col=metal)
        proxy("torso_primary","torso","box",[0,5,1830],[355,292,184])
        proxy("torso_crown","torso","capsule",[-240,-25,2020],125,[240,-25,2020])
        proxy("torso_rear","torso","box",[0,-157,2040],[308,95,85])
        proxy("torso_brow","torso","capsule",[-223,178,1982],115,[223,178,1982])
        proxy("torso_prow","torso","capsule",[0,310,1875],130,[0,306,1606],col=dark)
        for side,sign in (("_L",-1),("_R",1)):
            def part(tag,link,p,s,q=None,col=chalk):
                mirror=np.array([sign,1,1])
                proxy(tag+side,link+side, "capsule" if q else ("sphere" if np.isscalar(s) else "box"),
                      np.array(p)*mirror,s,None if q is None else np.array(q)*mirror,col)
            part("hip","thigh",[330,22,1192],87,[440,34,1172],dark)
            part("upper_leg","thigh",[393,78,1137],137,[399,229,811])
            part("knee","thigh",[286,260,708],97,[514,260,708],metal)
            part("lower_leg","shin",[400,255,623],101,[400,92,266])
            part("ankle_link","shin",[519,-19,198],23,[519,101,466],metal)
            part("ankle","ankle_carrier",[326,43,161],56,[488,43,161],dark)
            part("foot_bridge","foot",[400,65,84],[110,126,43],col=metal)
            for tag,y,hy,hw in [("forefoot",235,118,144),("heel",-115,78,136)]:
                for j,label in [(-1,"in"),(1,"out")]:
                    part(tag+"_pad_"+label,tag,[400+j*(hw+7)/2,y,6],[(hw-7)/2,hy,6],col=dark)
                part(tag+"_shell",tag,[400,262 if y>0 else -125,38],[123,72 if y>0 else 62,23])
            part("shoulder","shoulder_roll",[538,-66,1942],142,[540,135,1881])
            part("shoulder_edge","shoulder_roll",[627,-69,1830],94,[613,103,1832])
            part("bicep","upper_arm",[590,-40,1690],110,[649,-114,1597])
            part("upper_guard","upper_arm",[680,1,1669],90,[685,-110,1588])
            part("elbow","elbow",[635,-155,1492],67,[720,-155,1492],metal)
            part("lower_arm","forearm",[685,-118,1344],112,[695,-56,1185])
            part("palm","hand",[695,-14,984],[88,94,75],col=metal)
            part("thumb","hand",[663,69,1000],18,[596,118,924],dark)
            part("four_fingers","grip",[681,-30,854],52,[681,46,854],dark)
            part("tip","grip",[614,-18,826],24,[617,67,826],dark)

    def compile(self):
        return mj.MjModel.from_xml_string(ET.tostring(self.xml,encoding="unicode"))


def state(m, knee_deg=-44., ankle_deg=21.8, arm_roll_deg=0.):
    """Solve balance at the reference pose, then refine suspension equilibrium.

    Distribute vertical reaction using the moment of the actual centre of mass,
    with both feet as supports. The differential toe/heel spring stroke is
    accommodated by shifting pad reaction centres (within their actual flat
    tread), not by pinning a foot or applying a wrench to the floating base.
    """
    d=mj.MjData(m)
    mj.mj_forward(m,d)
    # Adjust the two legs simultaneously; solve the actual base height and
    # fore/aft displacement from the fixed sole datum before precompression.
    base_sole=d.body("foot_R").xpos.copy()
    for side in SIDES:
        for tag,value in {"knee_pitch":knee_deg, "hip_pitch":8.-knee_deg-ankle_deg,
                          "ankle_pitch":ankle_deg, "ankle_output":ankle_deg,
                          "rod":-ankle_deg,"shoulder_roll":arm_roll_deg}.items():
            d.joint(tag+"_"+side).qpos[0]=value*RAD
    mj.mj_forward(m,d)
    shift=base_sole-d.body("foot_R").xpos
    d.qpos[:3]+=shift
    mj.mj_forward(m,d)
    for side,sign in zip(SIDES,(-1,1)):
        np.testing.assert_allclose(d.body("foot_"+side).xpos,[sign*.4,.055,.105],atol=1.e-9)
        np.testing.assert_allclose(d.body("foot_"+side).xmat,np.eye(3).ravel(),atol=1.e-9)
    np.testing.assert_allclose(d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY], 0., atol=1e-6)
    qids=m.jnt_qposadr[m.actuator_trnid[:,0]]
    vids=m.jnt_dofadr[m.actuator_trnid[:,0]]
    weight=m.body_mass.sum()*G
    passive=[f"{x}_{s}"for s in SIDES for x in ("forefoot","heel","ankle_roll","forefoot_wishbone","heel_wishbone")]
    balance=d.qpos.copy()
    # Preloaded coil-overs support the flat CAD datum. Start with a two
    # micron contact seed; at rest the subsequent deflection is solver-owned.
    balance[2]-=2.e-6
    d.qpos[:]=balance; mj.mj_forward(m,d)
    demand=d.qfrc_bias-d.qfrc_passive
    jac=np.empty((3,m.nv))
    for sign,side in [(-1,"L"),(1,"R")]:
        point=[sign*.4,d.subtree_com[1,1],0.]
        fraction=.5+sign*d.subtree_com[1,0]/.8
        mj.mj_jac(m,d,jac,None,point,m.body("foot_"+side).id)
        demand-=jac[2]*(weight*fraction)
    shape=d.efc_J.reshape(-1,m.nv)[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]
    B=np.eye(m.nv)[:,vids]
    free=np.ones(m.nv,dtype=bool);free[:6]=False
    free[[m.joint(n).dofadr[0]for n in passive]]=False
    M=np.c_[B,shape.T]
    x=np.linalg.lstsq(M[free],demand[free],rcond=1e-10)[0]
    error=np.max(np.abs((M@x-demand)[free]))
    if error>1e-6:raise ValueError(f"Static inverse residual {error} Nm")
    return balance,x[:m.nu],qids,vids,dict(inverse_residual_nm=error,initial_rocker_angle_rad=0.,
            com_mm=d.subtree_com[1].copy()*1000,weight_n=weight)


def contract(robot,m):
    q,ff,qids,vids,info=state(m)
    kp,kd,lim,peak=[],[],[],[]
    for name in MOTORS:
        a=motor_joint(name)
        K,D=SETTINGS[stem(a)][4:6]
        kp.append(K/len(robot.joint_motors[a]));kd.append(D/len(robot.joint_motors[a]))
        lim.append(robot.motors[name]["continuous_nm"])
        peak.append(robot.motors[name]["peak_nm"])
    h,hff,_,_,hinfo=state(m,-39,21.8)
    hot_start=dict(start=h,qref=h[qids],ff=hff,initial_balance=hinfo,
                   rationale="Fixed sole pose at knee -39 deg, ankle 21.8 deg and torso forward lean 8 deg. Lower knee holding load. No power or gravity changes.")
    return dict(hot_start=hot_start,schema="gorilla_v10_1_plant_v1",robot_id="gorilla_v0_2",revision="v10_1",
        axes="X right, Y forward, Z up. SI. Base identity is CAD forward-leaning pose.",
        joint_order=list(JOINTS),actuator_order=list(MOTORS),policy_joints=list(POLICY),
        motor_to_joint=list(map(motor_joint,MOTORS)),motors=robot.motors,
        passive_joints=[x for x in robot.joints if x not in JOINTS],
        joints=robot.joints,loops=robot.loops,joint_equalities=robot.followers,
        body_order=[m.body(i).name for i in range(1,m.nbody)],
        timestep_s=float(m.opt.timestep),control_dt_s=.02,substeps=round(.02/m.opt.timestep),
        command_ranges_rad=[np.array(ranges_deg(n,robot.revision_c)[2:4])*RAD for n in JOINTS],
        hard_ranges_rad=[m.joint(n).range.copy()for n in JOINTS],
        grip_values=[0.,0.],start=q,qref=q[qids],ff=ff,kp=kp,kd=kd,limit=lim,peak=peak,
        qpos_indices=qids,dof_indices=vids,initial_balance=info,
        mass_kg=float(m.body_mass.sum()),knee_spring_nm_per_rad=robot.knee_spring,
        training_eligible=False,physical_release=False)


def build(src,mci_file,drive_file,out,dt=.001,revision_c=False):
    if not (0 < dt <= .001) or abs(round(.02 / dt) * dt - .02) > 1e-10:
        raise ValueError("Physics must divide 20 ms exactly and be no coarser than 1 ms")
    doc,parts,mci,drives,raw_drive,pins=identity_snapshot(src,mci_file,drive_file)
    frames={k:np.array(v)for k,v in doc['metadata']['stance']['world_transforms_mm'].items()}
    out.mkdir(parents=True,exist_ok=True)
    (out/'drives.json').write_bytes(raw_drive)
    for case in ('nominal','light','heavy'):
        folder=out/case;folder.mkdir(parents=True,exist_ok=True)
        data=mci['scenarios'][case]
        robot=Robot(src,parts,frames,data,drives,dt,revision_c)
        xmlfile=folder/'robot.xml'
        xmlfile.write_text(ET.tostring(robot.xml,encoding='unicode')+'\n')
        m=mj.MjModel.from_xml_path(str(xmlfile))
        c=contract(robot,m)
        if revision_c:
            c.update(assembly="revision_c", contact_tread_s=.004, contact_other_s=.003,
                     transmission_screen="Analytical pitch cranks and restricted test trajectories in the separate limits table. The plant drives equivalent output axes.",
                     contact_scope="Simplified dynamic proxies. Not an all-pairs CAD swept-clearance guarantee.",
                     rocker_scope="Preloaded torsion equivalent 104 Nm fore / 94 Nm heel. Passive rocker travel limited to +/- 1 degree. Wishbone vertical motion linearized at the seating point.")
        save(folder/'mci.json',data)
        for name in ('bus','bus_full','bus_hot_low','hot_factor'):
            if name in drives:c[name]=drives[name]
        c.update(scenario=case,model_sha256=sha(xmlfile),mci_sha256=sha(folder/'mci.json'),
            **pins,
            source_stage=str(mci.get('status','provisional')),
            provisional=bool(mci.get('provisional',False) or drives.get('provisional',False)))
        save(folder/'contract.json',c)
        print(case,m.nq,m.nv,m.nu,m.nbody-1,m.ngeom-1,m.neq,c['mass_kg'],np.round(c['ff'][:16],2),flush=True)


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--revision-c',action='store_true',help='Use revision C geometry and restricted ranges')
    a.add_argument('--src',type=Path)
    a.add_argument('--mci',type=Path)
    a.add_argument('--drives',type=Path,default=V10/'owner/drives.json')
    a.add_argument('--out',type=Path)
    a.add_argument('--dt',type=float,default=.001)
    args=a.parse_args()
    base=V10/'revision_c' if args.revision_c else V10
    build(args.src or base/'posed',args.mci or base/'mass_work/final/mci.json',args.drives,
          args.out or base/'runtime_work/integrated',args.dt,args.revision_c)

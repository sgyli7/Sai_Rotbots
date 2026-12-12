"""Constrained periodic whole-body reference screen for a specified V10.1 robot, not a released controller.

Generalized forces use the compiled body masses and inertia tensors. All arm,
wrist and hand closures outside the active arm-swing variables are held at
their CAD references but contribute inertia, gravity and holding torque.
The ankle parallelogram is reduced by virtual work. A separate MuJoCo replay
checks unrestricted joint reactions and closure errors. Contact is optimized
as a finite set of corner forces; success of an inverse trajectory never
implies stability of a free feedback rollout.
"""

import copy
import json
from pathlib import Path
import numpy as np
import mujoco as mj
import casadi as ca
from scipy.spatial.transform import Rotation
from gorilla_v101_run_planar import (
    OUT,
    POSE as POSE,
    FOOT,
    G,
    SIDES,
    digest as digest,
    write as write,
    load_model,
    seed as seed,
)

ROOTS = ["root_x", "root_y", "root_z", "root_pitch", "root_roll", "root_yaw"]
COMMON = ["waist_yaw", "waist_pitch"]
ONE = [
    "hip_yaw",
    "hip_roll",
    "hip_pitch",
    "knee_pitch",
    "ankle_pitch",
    "ankle_roll",
    "shoulder_pitch",
    "shoulder_roll",
]
MIRROR = np.array([-1, -1, 1, 1, 1, -1, 1, 1])
ACTIVE = COMMON + [name + "_" + s for s in SIDES for name in ONE]
NAMES = ROOTS + ACTIVE
N = len(NAMES)
IX = [*range(8), *range(16, 24), *range(8, 16)]
SIG = np.array([-1, 1, 1, 1, -1, -1, -1, 1, *MIRROR, *MIRROR])
PATCH = [np.array([x, y, -0.105]) for y in FOOT for x in (-0.126, 0.126)]
F_ORDER = [1, 0, 3, 2]
SIMDIR = OUT.parent / "runtime_work/integrated"
DRIVE = OUT.parent / "owner/drives.json"
SCOPE = "Periodic stride. Free root Newton-Euler collocation. Rigid contact shoe approximation. Zero commanded swing of non-optimized distal joints. No controller stability, impact, thermal or CAD clearance qualification."


def body_basis(v):
    return ca.vertcat(
        ca.horzcat(0.0, -v[2], v[1]), ca.horzcat(v[2], 0.0, -v[0]), ca.horzcat(-v[1], v[0], 0.0)
    )


def turn(axis, angle):
    A = body_basis(axis)
    return ca.DM.eye(3) + ca.sin(angle) * A + (1.0 - ca.cos(angle)) * (A @ A)


def motor_name(n):
    if n.startswith("k_"):
        return "knee_pitch_" + n[-1]
    return n


def closure_joint(j):
    if j.startswith("ankle_output"):
        return "ankle_pitch_" + j[-1], 1
    if j.startswith("rod_"):
        return "ankle_pitch_" + j[-1], -1
    return j, 1


def owner_to_specs(owner):
    dct = {}
    for channel, vals in owner["motors"].items():
        name = motor_name(channel)
        if name not in dct:
            dct[name] = copy.deepcopy(vals)
        else:
            assert abs(dct[name]["ratio"] - vals["ratio"]) < 1e-8
            for field in ("continuous_nm", "peak_nm", "armature_kgm2"):
                dct[name][field] += vals[field]
    return dct


class Spatial:
    def __init__(self, path, owner=None, variant="A"):
        self.path = Path(path).resolve()
        source = self.path / "robot.xml"
        self.src = load_model(source)
        self.model = m = mj.MjModel.from_xml_path(str(source))
        self.mass = float(m.body_mass.sum())
        self.owner = copy.deepcopy(owner or json.loads(DRIVE.read_text()))
        self.add_masses()
        self.specs = owner_to_specs(self.owner)
        self.case = variant
        self.enabled = sorted(self.specs)
        self.q0 = np.zeros(N)
        self.q0[:3] = m.qpos0[:3]
        self.lo = np.zeros(N)
        self.hi = np.zeros(N)
        self.lo[:6] = [-0.22, -3, 0.865, -0.23, -0.27, -0.28]
        self.hi[:6] = [0.22, 3, 1.30, 0.20, 0.27, 0.28]
        self.map = {}
        for i in range(1, m.njnt):
            j = m.joint(i)
            name, sign = closure_joint(j.name)
            if name in ACTIVE:
                idx = NAMES.index(name)
                self.map[i] = idx, sign
                if name == j.name:
                    self.q0[idx] = m.qpos0[j.qposadr[0]]
                    self.lo[idx], self.hi[idx] = m.jnt_range[i]
        self.lo[[11, 19]] = -1.85
        self.hi[[11, 19]] = -0.117
        self.lo[[12, 20]] = max(-0.172, self.lo[12])
        self.hi[[12, 20]] = min(1.13, self.hi[12])
        self.lo[[14, 22]] = -0.58
        self.hi[[14, 22]] = 0.60
        # Keep the swing volume modest so the visual and collision geometry
        # can be checked without disabling contacts.
        self.lo[[15, 23]] = -0.15
        self.hi[[15, 23]] = 0.21
        contract = json.loads((self.path / "contract.json").read_text())
        self.contract = contract
        for name, (lo, hi) in zip(contract["joint_order"], contract["command_ranges_rad"], strict=True):
            if name in NAMES:
                idx = NAMES.index(name)
                self.lo[idx] = max(lo, self.lo[idx])
                self.hi[idx] = min(hi, self.hi[idx])
        self.idx = [NAMES.index(n) for n in ACTIVE if n in self.specs]
        self.passive = [NAMES.index("ankle_roll_" + s) for s in SIDES]
        self.rows = {}
        orient = np.zeros(9)
        self.armature = np.zeros(N)
        self.damping = np.zeros(N)
        self.stiffness = np.zeros(N)
        self.spring_rest = np.zeros(N)
        for i in range(1, m.nbody):
            b = m.body(i)
            index = m.body_jntadr[i]
            assert m.body_jntnum[i] == 1 and np.allclose(m.body_quat[i], [1, 0, 0, 0])
            assert index == 0 or np.allclose(m.jnt_pos[index], 0)
            mj.mju_quat2Mat(orient, m.body_iquat[i])
            mat = orient.reshape(3, 3)
            I = mat @ np.diag(m.body_inertia[i]) @ mat.T
            primary = self.map.get(index, None)
            parent = int(m.body_parentid[i])
            pos = b.pos.copy()
            if primary or index == 0:
                row = dict(
                    parent=parent,
                    motion=primary,
                    axis=m.jnt_axis[index].copy(),
                    pos=pos,
                    elements=[],
                    name=b.name,
                )
                self.rows[i] = row
                target = i
                shift = np.zeros(3)
            else:
                target = i
                shift = np.zeros(3)
                while target not in self.rows:
                    shift += m.body_pos[target]
                    target = int(m.body_parentid[target])
            self.rows[target]["elements"].append((float(b.mass[0]), b.ipos + shift, I, b.name))
            if primary:
                idx, sign = primary
                vid = m.jnt_dofadr[index]
                qid = m.jnt_qposadr[index]
                self.armature[idx] += m.dof_armature[vid]
                self.damping[idx] += m.dof_damping[vid]
                spring = m.jnt_stiffness[index]
                self.stiffness[idx] += spring
                self.spring_rest[idx] += spring * (self.q0[idx] + (m.qpos_spring[qid] - m.qpos0[qid]) * sign)
        self.inertia_before = self.armature.copy()
        self.parameter_changes = {}
        for i in self.idx:
            name = NAMES[i]
            address = m.joint(name).dofadr[0]
            prev = float(m.dof_armature[address])
            nxt = self.specs[name]["armature_kgm2"]
            self.armature[i] += nxt - prev
            if abs(prev - nxt) > 1.0e-10:
                m.dof_armature[address] = nxt
                self.parameter_changes[name + "_armature"] = [prev, nxt]
        self.stiffness[[11, 19]] = self.owner["knee_spring_nm_per_rad"]
        self.spring_rest[[11, 19]] = (
            self.owner.get("knee_spring_neutral_rad", 0.0) * self.owner["knee_spring_nm_per_rad"]
        )
        for side in SIDES:
            idx = m.joint("knee_pitch_" + side).id
            if abs(m.jnt_stiffness[idx] - self.stiffness[11]) > 1.0e-8:
                self.parameter_changes["knee_pitch_" + side + "_stiffness"] = [
                    float(m.jnt_stiffness[idx]),
                    float(self.stiffness[11]),
                ]
                m.jnt_stiffness[idx] = self.stiffness[11]
        if self.parameter_changes:
            mj.mj_setConst(m, mj.MjData(m))
        for row in self.rows.values():
            ls = row["elements"]
            mass = row["m"] = sum(q[0] for q in ls)
            center = row["com"] = sum(x[0] * x[1] for x in ls) / mass
            I = np.zeros((3, 3))
            for w, c, b, n in ls:
                d = c - center
                I += b + w * ((d @ d) * np.eye(3) - np.outer(d, d))
            assert mass > 0 and min(np.linalg.eigvalsh(I)) > 0
            row["I"] = I
        self.mass = sum(q["m"] for q in self.rows.values())
        self.qref = self.q0.copy()
        self.fun = self.dynamics()

    def add_masses(self):
        """Apply estimates as signed point masses to the actual thigh inertials.
        Update the MJCF in memory so the independent check uses identical MCI.
        """
        m = self.model
        for delta in self.owner.get("layout_perturbation", []):
            b = m.body(delta["body"])
            i = b.id
            point = np.array(delta["com_in_body_m"])
            weight = delta["kg"]
            old = float(m.body_mass[i])
            mass = old + weight
            assert mass > 0.0
            p = m.body_ipos[i].copy()
            R = Rotation.from_quat(np.roll(m.body_iquat[i], -1)).as_matrix()
            J = R @ np.diag(m.body_inertia[i]) @ R.T
            offset = point - p
            J += old * weight / mass * ((offset @ offset) * np.eye(3) - np.outer(offset, offset))
            eig, axes = np.linalg.eigh(J)
            if np.linalg.det(axes) < 0:
                axes[:, 0] *= -1.0
            assert min(eig) > 0 and 2 * eig.max() <= eig.sum() + 1.0e-10
            m.body_mass[i] = mass
            m.body_ipos[i] = p + weight / mass * offset
            m.body_iquat[i] = np.roll(Rotation.from_matrix(axes).as_quat(), 1)
            m.body_inertia[i] = eig
        if self.owner.get("layout_perturbation"):
            mj.mj_setConst(m, mj.MjData(m))

    def arm_projections(self, ref, gravity):
        """Exact virtual work at locked distal arm axes in the shoulder-roll frame.
        Passive coupler rates follow from the compiled closure Jacobian. Each
        body's local twist under a unit virtual joint velocity is constant
        because the distal shape is fixed. Include its true inertia and CoM.
        """
        m = self.model
        data = mj.MjData(m)
        mj.mj_forward(m, data)
        J = data.efc_J.reshape(-1, m.nv)[data.efc_type == mj.mjtConstraint.mjCNSTR_EQUALITY]
        self.hold = []
        output = []
        for side in SIDES:
            names = [
                n + "_" + side
                for n in ("shoulder_yaw", "elbow_pitch", "forearm_roll", "wrist_pitch", "wrist_yaw", "grip")
            ]
            self.hold.extend(names)

            def dof(name):
                return int(m.joint(name).dofadr[0])

            group = [dof(n) for n in names]
            aux = [dof(n + "_" + side) for n in ("elbow_crank", "elbow_rod", "wrist_crank", "wrist_rod")]
            V = np.eye(m.nv)[:, group]
            V[aux] = np.linalg.lstsq(J[:, aux], -J[:, group], rcond=1e-10)[0]
            assert np.max(abs(J @ V)) < 1e-8
            bs = m.body("shoulder_roll_" + side).id
            state = ref[bs]
            R = state["R"]
            a = R.T @ (state["ac"] - gravity)
            al = R.T @ state["al"]
            w = R.T @ state["w"]
            torque = ca.SX.zeros(len(group))
            for mass, c, I, name in self.rows[bs]["elements"]:
                Jp = np.zeros((3, m.nv))
                Jw = Jp.copy()
                mj.mj_jacBodyCom(m, data, Jp, Jw, m.body(name).id)
                force = mass * (a + ca.cross(al, c) + ca.cross(w, ca.cross(w, c)))
                moment = I @ al + ca.cross(w, I @ w)
                torque += (Jp @ V).T @ force + (Jw @ V).T @ moment
            output.append(torque)
        return ca.vertcat(*output)

    def dynamics(self):
        q = ca.SX.sym("q", N)
        v = ca.SX.sym("v", N)
        a = ca.SX.sym("a", N)
        forces = ca.SX.sym("f", 3, 8)
        x, y, z = np.eye(3)
        gravity = ca.DM([0, 0, -G])
        zero = ca.DM.zeros(3)
        ref = {}
        d = q - self.q0
        tau = self.armature * a + self.damping * v + self.stiffness * q - self.spring_rest
        com = zero
        sole = [None] * 2
        B = [None] * 2
        corners = [None] * 8
        for i, row in self.rows.items():
            parent = row["parent"]
            if parent == 0:
                R = ca.DM.eye(3)
                w = zero
                al = zero
                p = q[:3]
                ac = a[:3]
                for idx, ax in enumerate((x, y, z), 3):
                    gaxis = R @ ax
                    al = al + gaxis * a[idx] + ca.cross(w, gaxis) * v[idx]
                    w = w + gaxis * v[idx]
                    R = R @ turn(ax, d[idx])
                axis = zero
            else:
                pil = ref[parent]
                shift = pil["R"] @ row["pos"]
                p = pil["p"] + shift
                ac = pil["ac"] + ca.cross(pil["al"], shift) + ca.cross(pil["w"], ca.cross(pil["w"], shift))
                idx, sign = row["motion"]
                axis = pil["R"] @ row["axis"] * sign
                al = pil["al"] + axis * a[idx] + ca.cross(pil["w"], axis) * v[idx]
                w = pil["w"] + axis * v[idx]
                R = pil["R"] @ turn(row["axis"], d[idx] * sign)
            c = R @ row["com"]
            com = com + (p + c) * (row["m"] / self.mass)
            I = R @ row["I"] @ R.T
            F = row["m"] * (ac + ca.cross(al, c) + ca.cross(w, ca.cross(w, c)) - gravity)
            M = I @ al + ca.cross(w, I @ w) + ca.cross(c, F)
            if row["name"] in ("foot_R", "foot_L"):
                j = SIDES.index(row["name"][-1])
                sole[j] = p
                B[j] = R
                for k, local in enumerate(PATCH):
                    radius = R @ local
                    fo = forces[:, 4 * j + k]
                    corners[j * 4 + k] = p + radius
                    F -= fo
                    M -= ca.cross(radius, fo)
            ref[i] = dict(p=p, R=R, w=w, al=al, ac=ac, F=F, M=M, axis=axis)
        for i, row in reversed(list(self.rows.items())):
            parent = row["parent"]
            now = ref[i]
            if parent == 0:
                tau[:3] = now["F"]
                tau[3:6] = now["M"]
            else:
                idx, sign = row["motion"]
                tau[idx] += ca.dot(now["M"], now["axis"])
                target = ref[parent]
                target["F"] += now["F"]
                target["M"] += now["M"] + ca.cross(now["p"] - target["p"], now["F"])
        self.arm_hold = ca.Function("arm_hold", [q, v, a], [self.arm_projections(ref, gravity)])
        self.corner_rate = ca.Function(
            "corner_rate", [q, v], [ca.reshape(ca.jtimes(ca.vec(ca.horzcat(*corners)), q, v), 3, 8)]
        )
        return ca.Function(
            "spatial_dynamics",
            [q, v, a, forces],
            [tau, ca.horzcat(*corners), ca.horzcat(*B), com, ca.horzcat(*sole)],
        )

    def mjstate(self, q, v, a):
        m = self.model
        p = m.qpos0.copy()
        u = np.zeros(m.nv)
        b = np.zeros(m.nv)
        p[:3] = q[:3]
        u[:3] = v[:3]
        b[:3] = a[:3]
        R = np.eye(3)
        omega = np.zeros(3)
        alpha = np.zeros(3)
        for i, axis in enumerate(np.eye(3), 3):
            s = R @ axis
            alpha += s * a[i] + np.cross(omega, s) * v[i]
            omega += s * v[i]
            R = R @ Rotation.from_rotvec(q[i] * axis).as_matrix()
        p[3:7] = np.roll(Rotation.from_matrix(R).as_quat(), 1)
        u[3:6] = R.T @ omega
        b[3:6] = R.T @ alpha
        for ji, (i, sign) in self.map.items():
            iv = m.jnt_dofadr[ji]
            p[m.jnt_qposadr[ji]] += sign * (q[i] - self.q0[i])
            u[iv] = sign * v[i]
            b[iv] = sign * a[i]
        return p, u, b, R

    def mjbalance(self, q, v, a, forces, data=None):
        m = self.model
        data = data or mj.MjData(m)
        pos, vel, acc, rot = self.mjstate(q, v, a)
        data.qpos[:] = pos
        data.qvel[:] = vel
        mj.mj_forward(m, data)
        inv = np.empty(m.nv)
        mj.mj_mulM(m, data, inv, acc)
        inv += data.qfrc_bias - data.qfrc_passive
        feet = []
        for j, s in enumerate(SIDES):
            idx = m.body("foot_" + s).id
            for k, pt in enumerate(PATCH):
                point = data.xpos[idx] + data.xmat[idx].reshape(3, 3) @ pt
                feet.append(point)
                pad = m.body(("heel_" if k < 2 else "forefoot_") + s).id
                mj.mj_applyFT(
                    m, data, -np.ascontiguousarray(forces[:, 4 * j + k]), np.zeros(3), point, pad, inv
                )
        projected = np.zeros(N)
        projected[:3] = inv[:3]
        projected[3:6] = rot @ inv[3:6]
        for j, (i, sign) in self.map.items():
            projected[i] += sign * inv[m.jnt_dofadr[j]]
        return dict(
            projected=projected,
            all_force=inv,
            points=np.array(feet).T,
            com=data.subtree_com[1].copy(),
            qpos=pos,
            qvel=vel,
            qacc=acc,
        )

    def verify_projection(self, n=6):
        rng = np.random.default_rng(42)
        errors = []
        for i in range(n):
            q = self.q0.copy()
            if i:
                q += rng.uniform(-1, 1, N) * 0.07
            v = rng.uniform(-1, 1, N) * 6 if i else np.zeros(N)
            a = rng.uniform(-1, 1, N) * 50 if i else np.zeros(N)
            forces = rng.uniform(-1, 1, (3, 8)) * 100
            x = self.mjbalance(q, v, a, forces)
            r = self.fun(q, v, a, forces)
            e = np.array(r[0]).ravel() - x["projected"]
            errors.append(
                [
                    max(abs(e)),
                    np.max(abs(np.array(r[1]) - x["points"])),
                    np.max(abs(np.array(r[3]).ravel() - x["com"])),
                ]
            )
            if errors[-1][0] > 1.0e-5:
                print("Largest error:", NAMES[np.argmax(abs(e))], e)
        return np.max(errors, axis=0)


if __name__ == "__main__":
    s = Spatial(SIMDIR / "nominal")
    print(s.mass, s.verify_projection(), s.armature)

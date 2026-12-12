"""Recompute collocation and between-node demands; preserve failures by time and mechanism.

The contact forces are required wrenches for the candidate trajectory. They do
not drive the real robot, do not become hidden support in a training model, and
must not be treated as measured contact. The required compliant-pad motion is
screened separately, never counted as a rigid-contact pass.
"""

import argparse
import collections
from pathlib import Path
import json
import numpy as np
import mujoco as mj
from gorilla_v101_run_spatial import Spatial, NAMES, IX, SIG, SIMDIR, OUT, SIDES, G, write, digest, motor_name


def knot(ref, i):
    stride, j = divmod(i, ref["N"])
    Q, V, A, F = [np.array(ref[k][j]) for k in ("q", "v", "a", "f")]
    if stride % 2:
        Q, V, A = [m[IX] * SIG for m in (Q, V, A)]
        F = F[:, [5, 4, 7, 6, 1, 0, 3, 2]]
        F[0] *= -1.0
    Q[1] += stride * ref["speed"] * ref["T"]
    return Q, V, A, F


def interpolate(ref, step, dense):
    i, j = divmod(step, dense)
    if j == 0:
        return knot(ref, i)
    Q, V, A, F = knot(ref, i)
    _, _, An, Fn = knot(ref, i + 1)
    w = j / dense
    t = w * ref["T"] / ref["N"]
    dA = (An - A) * w
    return Q + V * t + (0.5 * A + dA / 6) * t * t, V + t * (A + dA / 2.0), A + dA, F + w * (Fn - F)


def vectors(s):
    names = [s.model.actuator(i).name for i in range(s.model.nu)]
    specs = s.owner["motors"]
    return names, {
        k: np.array([specs[n][k] for n in names])
        for k in ("peak_nm", "continuous_nm", "no_load_rad_s", "rated_rad_s", "eta")
    }


def demand(torque, omega, specs, owner, mode):
    eff = specs["eta"]
    cold = specs["continuous_nm"]
    cap = cold * (owner["hot_factor"] if mode == "bus_hot_low" else 1.0)
    power = owner[mode]
    speed = specs["no_load_rad_s"]
    knee = specs["rated_rad_s"]
    w = abs(omega)
    wscale = np.clip((speed - w) / (speed - knee), 0.0, 1.0)
    available = wscale * cap
    time_ratio = np.maximum(abs(torque) / cap, w / speed + (1.0 - knee / speed) * abs(torque) / cap)
    mech = torque * omega
    loss = cold * knee * (1.0 / eff - 1.0) * (torque / cold) ** 2
    dc = power["aux_w"] + np.sum(mech.clip(min=0) / eff + loss, axis=-1)
    regen = np.sum(-mech.clip(max=0), axis=-1)
    return dict(
        cap_nm=available,
        normalized_inequality=time_ratio,
        loss_w=loss,
        mechanical_w=mech,
        dc_w=dc,
        regen_w=regen,
        speed_use=w / speed,
        power_use=dc / power["discharge_w"],
        excess_regen_w=(regen - power["regen_w"]).clip(min=0.0),
    )


def chain_forces(s, data, inv):
    """Minimum-norm closure reactions, with axial redundancy, actual linkage Jacobians."""
    m = s.model
    E = data.efc_J.reshape(-1, m.nv)[data.efc_type == mj.mjtConstraint.mjCNSTR_EQUALITY]
    row_counts = [3 if typ == mj.mjtEq.mjEQ_CONNECT else 1 for typ in m.eq_type]
    assert len(E) == sum(row_counts)
    passive = [
        m.joint(n + "_" + side).dofadr[0]
        for n in ("ankle_output", "rod", "elbow_crank", "elbow_rod", "wrist_crank", "wrist_rod")
        for side in SIDES
    ]
    passive.extend(
        [m.joint(n + "_wishbone_" + side).dofadr[0] for n in ("heel", "forefoot") for side in SIDES]
    )
    lam, _, rank, _ = np.linalg.lstsq(E[:, passive].T, inv[passive], rcond=1e-10)
    r = inv - E.T @ lam
    tau = np.array(
        [
            r[m.joint(motor_name(m.actuator(i).name)).dofadr[0]]
            / (2.0 if m.actuator(i).name.startswith("k_") else 1.0)
            for i in range(m.nu)
        ]
    )
    rod = np.repeat(np.asarray(row_counts) == 3, row_counts)
    return (
        tau,
        lam[rod].reshape(-1, 3),
        float(abs(r[passive]).max()),
        float(abs(data.efc_pos[: len(E)][rod]).max()),
        rank,
        r,
        lam[~rod],
        float(abs(data.efc_pos[: len(E)][~rod]).max()),
    )


def reconstruct(s, q, v, a, f, data):
    model = s.model
    raw = s.mjbalance(q, v, a, f, data)
    inv = raw["all_force"]
    external = np.zeros(4)
    for j, side in enumerate(SIDES):
        for k, n in enumerate(("heel", "forefoot")):
            axis = data.xaxis[model.joint(n + "_" + side).id]
            external[2 * j + k] = axis @ (f[:, 4 * j + 2 * k] + f[:, 4 * j + 2 * k + 1])
    tau, lam, residual, closure, rank, net, follower, eqerr = chain_forces(s, data, inv)
    # The optimization is a rigid-shoe relaxation. The real hinged pads
    # and follower linkages are independent tests. Use their actual axes
    # and loaded torque arms, including preloads and reflected follower work.
    names = [n + "_" + side for side in SIDES for n in ("heel", "forefoot")]
    ix = np.array([model.joint(name).id for name in names])
    raw["passive_shoe_error_nm"] = net[model.jnt_dofadr[ix]]
    raw["passive_shoe_delta_rad"] = -raw["passive_shoe_error_nm"] / model.jnt_stiffness[ix]
    raw["follower_reaction_nm"] = follower
    raw["follower_error_rad"] = eqerr
    raw["arm_projection_error_nm"] = np.max(
        abs(np.asarray(s.arm_hold(q, v, a)).ravel() - [tau[model.actuator(h).id] for h in s.hold])
    )
    raw["corner_velocity_m_s"] = np.asarray(s.corner_rate(q, v))
    raw["foot_rotation"] = np.stack(
        [data.xmat[model.body("foot_" + k).id].reshape(3, 3).copy() for k in SIDES]
    )
    raw["torque_nm"] = tau
    raw["motor_rad_s"] = raw["qvel"][model.jnt_dofadr[model.actuator_trnid[:, 0]]]
    raw["rod_reactions_N"] = lam
    raw["rod_error_mm"] = closure * 1e3
    raw["rod_equilibrium_error_nm"] = residual
    raw["constraint_rank"] = rank
    raw["sole_eq_stroke_mm"] = np.array([0.162, 0.216, 0.162, 0.216]) * raw["passive_shoe_delta_rad"] * 1000.0
    raw["roller_load_N"] = external
    raw["joint_overshoot_rad"] = max(
        [
            max(
                0.0,
                model.jnt_range[i, 0] - raw["qpos"][model.jnt_qposadr[i]],
                raw["qpos"][model.jnt_qposadr[i]] - model.jnt_range[i, 1],
            )
            for i in range(1, model.njnt)
            if model.jnt_limited[i]
        ]
    )
    raw["roll_residual_nm"] = np.max(abs(raw["projected"][s.passive]))
    raw["base_force_error_N"] = np.linalg.norm(raw["projected"][:3])
    raw["base_moment_error_Nm"] = np.linalg.norm(raw["projected"][3:6])
    raw["force_N"] = f
    raw["force_bodyweight"] = f[2].sum() / (s.mass * G)
    raw["moment_about_com_Nm"] = np.sum(np.cross((raw["points"] - raw["com"][:, None]).T, f.T), axis=0)
    raw["self_overlaps"] = []
    raw["ground_others"] = []
    for c in data.contact:
        a1, a2 = [model.geom(int(g)).name for g in c.geom]
        if "ground" in (a1, a2):
            other = a2 if a1 == "ground" else a1
            if "pad" not in other and c.dist < -1e-5:
                raw["ground_others"].append([other, float(c.dist * 1000)])
        elif c.dist < -1e-5:
            raw["self_overlaps"].append([a1, a2, float(c.dist * 1000)])
    return raw


def diagnostic(ref, s, dense=4):
    assert ref["source_sha"] == s.src["sha"]
    m = s.model
    data = mj.MjData(m)
    ns = 2 * ref["N"] * dense
    dt = ref["T"] / ref["N"] / dense
    rows = []
    for i in range(ns):
        q, v, a, f = interpolate(ref, i, dense)
        F = f * (s.mass * G)
        r = reconstruct(s, q, v, a, F, data)
        check, points, _, com, _ = s.fun(q, v, a, F)
        r["symbolic_error"] = float(np.max(abs(np.array(check).ravel() - r["projected"])))
        r["com_error_mm"] = float(1e3 * np.linalg.norm(np.array(com).ravel() - r["com"]))
        r["time_s"] = i * dt
        r["q_sag"] = q
        r["v_sag"] = v
        rows.append(r)
    arrays = {
        k: np.stack([r[k] for r in rows]) for k in rows[0] if k not in ("self_overlaps", "ground_others")
    }
    names, specs = vectors(s)
    tau = arrays["torque_nm"]
    omega = arrays["motor_rad_s"]
    t = arrays["time_s"]
    f = arrays["force_N"]
    p = arrays["points"]
    arrays["motor_names"] = np.array(names)
    arrays["reduced_names"] = np.array(NAMES)
    arrays["closure_names"] = np.array(
        [m.eq(i).name for i in range(m.neq) if m.eq_type[i] == mj.mjtEq.mjEQ_CONNECT]
    )
    arrays["follower_names"] = np.array(
        [m.eq(i).name for i in range(m.neq) if m.eq_type[i] == mj.mjtEq.mjEQ_JOINT]
    )
    pad_names = [n + "_" + side for side in SIDES for n in ("heel", "forefoot")]
    arrays["pad_names"] = np.asarray(pad_names)
    arrays["corner_names"] = np.asarray([n + "_" + x for n in pad_names for x in ("xmin", "xmax")])
    lim = np.array([m.joint(n).range for n in pad_names])
    compression = arrays["passive_shoe_delta_rad"]
    arrays["shoe_eq_excess_rad"] = np.maximum(compression - lim[:, 1], lim[:, 0] - compression).clip(min=0)
    # The PD target inferred from the ideal torque is diagnostic. A 50 Hz
    # sample-and-hold implementation can introduce additional tracking errors.
    contract = s.contract
    pos = arrays["qpos"][:, m.jnt_qposadr[m.actuator_trnid[:, 0]]]
    ff = np.asarray(contract["ff"])
    ranges = np.asarray(
        [
            contract["command_ranges_rad"][contract["joint_order"].index(nm)]
            for nm in contract["motor_to_joint"]
        ]
    )
    target = pos + (tau - ff + omega * contract["kd"]) / contract["kp"]
    arrays["required_pd_target_rad"] = target
    pd_err = np.maximum(target - ranges[:, 1], ranges[:, 0] - target).clip(min=0)
    arrays["pd_excess_rad"] = pd_err
    grip = np.array([n.startswith("grip_") for n in names])
    arrays["pd_motion_excess_rad"] = pd_err[:, ~grip]
    arrays["grip_torque_error_nm"] = tau[:, grip] - ff[grip]

    speed = arrays["corner_velocity_m_s"]
    load_mask = f[:, 2] > s.mass * G * 0.005
    arrays["ground_speed"] = np.linalg.norm(speed, axis=1) * load_mask
    arrays["ground_offset_mm"] = np.where(load_mask, p[:, 2], 0.0) * 1000
    peak_t = np.max(abs(tau), axis=0)
    fmag = np.linalg.norm(f[:, :2, :], axis=1)
    arrays["friction_excess_n"] = np.maximum(0.0, fmag - ref["mu"] * f[:, 2])
    arrays["pad_impulse_cumulative_ns"] = np.cumsum(f.reshape(ns, 3, 4, 2).sum(axis=3) * dt, axis=0)
    arrays["total_angular_impulse_cumulative_nms"] = np.cumsum(arrays["moment_about_com_Nm"] * dt, axis=0)
    arrays["hip_height_m"] = arrays["qpos"][:, 2]
    arrays["foot_pitch_rad"] = np.arctan2(
        arrays["foot_rotation"][:, :, 2, 1], arrays["foot_rotation"][:, :, 2, 2]
    )
    arrays["knee_spring_nm"] = -s.owner["knee_spring_nm_per_rad"] * arrays["q_sag"][:, [11, 19]]

    summaries = []
    for j, name in enumerate(names):
        i = int(np.argmax(abs(tau[:, j])))
        k = int(np.argmax(abs(omega[:, j])))
        summaries.append(
            dict(
                name=name,
                peak_nm=peak_t[j],
                t_peak_nm=t[i],
                omega_at_peak_nm=omega[i, j],
                peak_rad_s=abs(omega[k, j]),
                t_peak_speed=t[k],
                nm_at_speed=tau[k, j],
                rms_nm=np.sqrt(np.mean(tau[:, j] ** 2)),
                rated_nm=specs["continuous_nm"][j],
                no_load_rad_s=specs["no_load_rad_s"][j],
                peak_mark=specs["peak_nm"][j],
            )
        )
    motor_modes = {}
    power_loads = OUT.parent / "power_work/power_loads.json"
    power_hash = digest(power_loads) if power_loads.is_file() else None
    arrays["actual_power_sign"] = np.sign(omega * tau)
    rated = specs["continuous_nm"]
    peak = specs["peak_nm"]
    w0 = specs["no_load_rad_s"]
    droop = 1.0 - specs["rated_rad_s"] / w0
    peak_gauge = np.maximum(abs(tau) / peak, abs(omega) / w0 + droop * abs(tau) / peak)
    arrays["unqualified_peak_envelope"] = peak_gauge
    peak_bad = np.any(peak_gauge > 1.00001, axis=1)
    arrays["cumulative_positive_work_j"] = np.cumsum(np.maximum(0.0, tau * omega) * dt, axis=0)
    arrays["cumulative_negative_work_j"] = np.cumsum(np.minimum(0.0, tau * omega) * dt, axis=0)
    for i, entry in enumerate(summaries):
        z = int(np.argmax(abs(tau[:, i] * omega[:, i])))
        entry.update(
            peak_abs_joint_w=abs(tau[z, i] * omega[z, i]),
            t_peak_abs_joint_w=t[z],
            simultaneous_nm=tau[z, i],
            simultaneous_omega=omega[z, i],
            rms_per_cont=entry["rms_nm"] / rated[i],
            mean_loss_reserve_w=(entry["rms_nm"] / rated[i]) ** 2
            * rated[i]
            * specs["rated_rad_s"][i]
            * (1.0 / specs["eta"][i] - 1.0),
            positive_work_j=arrays["cumulative_positive_work_j"][-1, i],
            negative_work_j=arrays["cumulative_negative_work_j"][-1, i],
        )

    for mode in ("bus", "bus_hot_low", "bus_full"):
        v = demand(tau, omega, specs, s.owner, mode)
        for k, ar in v.items():
            arrays[mode + "_" + k] = ar
        u = v["normalized_inequality"]
        i, j = np.unravel_index(u.argmax(), u.shape)
        rejected = []
        for k in range(ns):
            bad = []
            for l in np.where((abs(tau[k]) > v["cap_nm"][k] + 1e-4) | (v["speed_use"][k] > 1.0 + 1e-5))[0]:
                bad.append(
                    (names[l], round(tau[k, l], 3), round(omega[k, l], 3), round(v["cap_nm"][k, l], 3))
                )
            reason = []
            if bad:
                reason.append("motor")
            if v["power_use"][k] > 1.00001:
                reason.append("bus_input")
            if v["excess_regen_w"][k] > 0.01:
                reason.append("bus_regen")
            if reason:
                rejected.append(
                    dict(
                        sample=k,
                        time_s=t[k],
                        failures=reason,
                        motor_nm_speed_cap=bad,
                        discharge_W=v["dc_w"][k],
                        gross_regen_W=v["regen_w"][k],
                    )
                )
        reassessed = {}
        original = s.owner[mode]
        loads = (270.0, 300.0) if mode == "bus_hot_low" else (250.0, 270.0)
        for watts in loads:
            label = "aux_" + str(int(watts)) + "_w"
            delta = watts - original["aux_w"]
            watts_in = v["dc_w"] + delta
            arrays[mode + "_" + label + "_input_w"] = watts_in
            hits = np.flatnonzero(watts_in > original["discharge_w"] + 0.01)
            reassessed[label] = dict(
                peak_dc_w=watts_in.max(),
                mean_dc_w=watts_in.mean(),
                peak_headroom_w=original["discharge_w"] - watts_in.max(),
                n_over=len(hits),
                first_over_s=t[hits[0]] if len(hits) else None,
            )
        gauge_knots = u[::dense]
        ki, kj = np.unravel_index(gauge_knots.argmax(), gauge_knots.shape)
        knot_over = np.flatnonzero(np.any(gauge_knots > 1.00001, axis=1))
        motor_modes[mode] = dict(
            original_aux_w=original["aux_w"],
            auxiliary_sensitivity=reassessed,
            peak_knot_load_gauge=gauge_knots[ki, kj],
            peak_knot_motor=names[kj],
            first_motor_overload_at_knot_s=t[knot_over[0] * dense] if len(knot_over) else None,
            peak_knot_dc_w=np.max(v["dc_w"][::dense]),
            peak_knot_regen_w=np.max(v["regen_w"][::dense]),
            peak_dc_w=v["dc_w"].max(),
            peak_regen_w=v["regen_w"].max(),
            peak_discharge_time_s=t[v["dc_w"].argmax()],
            peak_regen_time_s=t[v["regen_w"].argmax()],
            mean_input_w=v["dc_w"].mean(),
            mean_regen_w=v["regen_w"].mean(),
            loss_10s_j=10.0 * np.mean(v["loss_w"].sum(axis=1)),
            gross_positive_work_j_per_stride=np.sum(v["mechanical_w"].clip(min=0)) * dt,
            gross_negative_work_j_per_stride=np.sum(v["mechanical_w"].clip(max=0)) * dt,
            peak_loss_w=np.max(v["loss_w"].sum(axis=1)),
            mean_loss_w=v["loss_w"].sum(axis=1).mean(),
            mean_positive_joint_w=v["mechanical_w"].clip(min=0).sum(axis=1).mean(),
            mean_negative_joint_w=v["mechanical_w"].clip(max=0).sum(axis=1).mean(),
            peak_positive_joint_w=v["mechanical_w"].clip(min=0).sum(axis=1).max(),
            ten_s_steady_equiv_input_Wh=v["dc_w"].mean() / 360.0,
            ten_s_steady_equiv_gross_regen_Wh=v["regen_w"].mean() / 360.0,
            axis=names[j],
            time_s=t[i],
            largest_motor_inequality=u[i, j],
            Nm=tau[i, j],
            omega_rad_s=omega[i, j],
            permitted_nm=v["cap_nm"][i, j],
            first_overload=rejected[0] if rejected else None,
            num_rejected=len(rejected),
            total_samples=ns,
            initial_scope="periodic right heel touchdown, no start/acceleration or stop",
        )
    tests = {}
    for tag, sl in [
        ("positive_step_knots", slice(0, ns // 2, dense)),
        ("both_steps_knots", slice(None, None, dense)),
        ("both_steps_dense", slice(None)),
    ]:
        tests[tag] = {
            k: float(np.max(abs(arrays[k][sl])))
            for k in (
                "rod_error_mm",
                "rod_equilibrium_error_nm",
                "roll_residual_nm",
                "base_force_error_N",
                "base_moment_error_Nm",
                "symbolic_error",
                "com_error_mm",
                "joint_overshoot_rad",
                "ground_speed",
                "ground_offset_mm",
                "force_bodyweight",
                "sole_eq_stroke_mm",
                "shoe_eq_excess_rad",
                "follower_error_rad",
                "arm_projection_error_nm",
                "friction_excess_n",
                "passive_shoe_error_nm",
                "pd_motion_excess_rad",
                "grip_torque_error_nm",
            )
        }
    badcontacts = [(i, r["time_s"], r["self_overlaps"]) for i, r in enumerate(rows) if r["self_overlaps"]]
    badground = [(i, r["time_s"], r["ground_others"]) for i, r in enumerate(rows) if r["ground_others"]]
    collision_count = collections.Counter(tuple(sorted(x[:2])) for _, _, z in badcontacts for x in z)
    peaks = int(np.argmax(f[:, 2].sum(axis=1)))
    flight = f[:, 2].sum(axis=1) < 0.001 * s.mass * G

    def mm(key):
        a = arrays[key]
        return [a.min(), a.max()]

    def first(mask):
        i = np.flatnonzero(mask)
        return None if len(i) == 0 else {"sample": int(i[0]), "s": float(t[i[0]])}

    timing = {
        "passive_shoe_residual_above_1nm": first((abs(arrays["passive_shoe_error_nm"]) > 1.0).any(axis=1)),
        "linearized_hinge_overrun": first((arrays["shoe_eq_excess_rad"] > 1.0e-5).any(axis=1)),
        "pd_motion_target": first((arrays["pd_motion_excess_rad"] > 1.0e-5).any(axis=1)),
        "shoe_penetration_below_minus_half_mm": first((p[:, 2] < -0.0005).any(axis=1)),
        "base_residual_over_1pct_BW_or_BWm": first(
            np.maximum(arrays["base_force_error_N"], arrays["base_moment_error_Nm"]) > 0.01 * s.mass * G
        ),
    }
    metrics = dict(
        method="Prescribed 3D mirrored trajectory inverse dynamics; no free closed-loop start, control tracking or speed verification.",
        version="v10_1_run_screen_v2",
        first_inconsistent_sample=timing,
        power_loads_sha256=power_hash,
        auxiliary_sensitivity_scope="Same trajectory, additive auxiliary input scenarios only. No credit for negative mechanical work cancellation.",
        peak_gauge_unqualified=peak_gauge.max(),
        peak_excess_first=first(peak_bad),
        rms_limit_ratio=np.sqrt(np.mean((tau / rated) ** 2, axis=0)).max(),
        pd_target_scope="Inverting nominal per-motor PD at each instant, held fingers reported independently. Off-baseline variants use A gains and feedforward.",
        passive_shoe_scope="Hinged pads + followers are fixed at zero angles in the relaxation. Reaction needed to hold them is reported. Linear equivalent travel uses the loaded angular imbalance divided by the actual hinge stiffness, not observed deflection or a force-plate trace.",
        pad_impulse_ns_Rheel_Rtoe_Lheel_Ltoe=arrays["pad_impulse_cumulative_ns"][-1].T,
        hip_height_m=mm("hip_height_m"),
        foot_pitch_degrees=np.rad2deg(mm("foot_pitch_rad")),
        arm_pitch_degrees=np.rad2deg(
            [arrays["q_sag"][:, [14, 22]].min(), arrays["q_sag"][:, [14, 22]].max()]
        ),
        knee_pitch_degrees=np.rad2deg(
            [arrays["q_sag"][:, [11, 19]].min(), arrays["q_sag"][:, [11, 19]].max()]
        ),
        pressure_envelope_checked=False,
        foot_compliance_validated=False,
        mass_case=s.contract["scenario"],
        candidate=ref["case"],
        mjcf_sha256=s.src["sha"],
        mass_kg=s.mass,
        speed_mps=ref["speed"],
        period_s=2 * ref["T"],
        step_length_m=ref["speed"] * ref["T"],
        support_s=ref["T"] * ref["support"] / ref["N"],
        stance_halfwidth_m=ref["width"],
        flight_s_each=max(0.0, ref["T"] * (1 - ref["support"] / ref["N"])),
        samplings_per_interval=dense,
        dense_samples=ns,
        dt_s=dt,
        flight_samples=int(flight.sum()),
        impulse_residual_Ns=(f.sum(axis=2).mean(axis=0) - [0.0, 0.0, s.mass * G]) * (2 * ref["T"]),
        peak_floor_force_N=f[peaks].sum(axis=1),
        peak_floor_time_s=t[peaks],
        peak_grf_bw=f[peaks, 2].sum() / (s.mass * G),
        angular_impulse_residual_Nms=arrays["moment_about_com_Nm"].mean(axis=0) * (2 * ref["T"]),
        peak_contact_penetration_mm=max(0.0, -1000 * p[:, 2].min()),
        self_overlap_samples=len(badcontacts),
        first_self_overlap=badcontacts[0] if badcontacts else None,
        self_overlap_pairs=collision_count.most_common(12),
        nonground_pad_collisions=len(badground),
        first_nonground_pad_collision=badground[0] if badground else None,
        min_rank=arrays["constraint_rank"].min(),
        checks=tests,
        cases=motor_modes,
        required=summaries,
        collocation_success=ref["success"],
        collocation_status=ref["status"],
        scaled_limit_objective=ref["U"],
        signed_gait_pass=False,
        physical_release=False,
        control_policy_verified=False,
    )
    return metrics, arrays


def compact(d):
    u = d["cases"]["bus"]
    n = d["checks"]["both_steps_dense"]
    return dict(
        speed=d["speed_mps"],
        T=round(d["period_s"] / 2, 4),
        U=round(d["scaled_limit_objective"] or 0.0, 3),
        motor=round(u["largest_motor_inequality"], 3),
        bottleneck=u["axis"],
        dc_W=round(u["peak_dc_w"], 1),
        back_W=round(u["peak_regen_w"], 1),
        peak_bw=round(d["peak_grf_bw"], 2),
        overlaps=d["self_overlap_samples"],
        pad_mm=round(n["sole_eq_stroke_mm"], 3),
        between_N=round(n["base_force_error_N"], 1),
        between_Nm=round(n["base_moment_error_Nm"], 1),
        symbolic=round(n["symbolic_error"], 9),
        collocation=d["collocation_success"],
        knot_closure=round(n["rod_error_mm"], 5),
    )


def audit(folder, model, stem, dense=4):
    p = folder / (stem + ".json")
    r = json.loads(p.read_bytes())
    s = Spatial(model, r["drive"], r["case"])
    d, arrays = diagnostic(r, s, dense)
    np.savez_compressed(folder / (stem + "_signals.npz"), **arrays)
    d["signals_sha256"] = digest(folder / (stem + "_signals.npz"))
    d["trajectory_sha256"] = digest(p)
    write(folder / (stem + "_evaluation.json"), d)
    print(stem, compact(d), flush=True)
    return d


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("stems", nargs="+")
    args.add_argument("--model", type=Path, default=SIMDIR / "nominal")
    args.add_argument("--folder", type=Path, default=OUT)
    args.add_argument("--dense", type=int, default=4)
    a = args.parse_args()
    for name in a.stems:
        audit(a.folder, a.model, name, a.dense)

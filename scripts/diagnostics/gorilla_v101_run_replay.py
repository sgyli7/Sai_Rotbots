"""Finite free-base replay, with no external loads or balance assistance.

The periodic inverse reference is not executable evidence. This replay measures
actual contacts and speed starting on the motion, under a fixed-rate position
controller. Rejection applies only to this motion and controller.
"""

from pathlib import Path
import argparse
import json
import numpy as np
import mujoco as mj
from gorilla_v101_run_spatial import Spatial, SIMDIR, OUT, digest, write
from gorilla_v101_run_audit import vectors, demand


def governor(wants, omega, spec, owner, mode):
    """NumPy evaluation of the continuous-drive envelope with peak disabled."""
    c = spec["continuous_nm"]
    n = spec["no_load_rad_s"]
    p = owner[mode]
    rated = spec["rated_rad_s"]
    eff = spec["eta"]
    limit = c * (owner["hot_factor"] if mode == "bus_hot_low" else 1.0)
    cap = limit * np.clip((n - abs(omega)) / (n - rated), 0.0, 1.0)
    raw = np.clip(wants, -cap, cap)
    mech = raw * omega
    back = max(0.0, -np.minimum(mech, 0.0).sum())
    sink = min(1.0, p["regen_w"] / back) if back > 0 else 1.0
    raw = np.where(mech < 0, raw * sink, raw)
    forward = (np.maximum(mech, 0.0) / eff).sum()
    reserve = (c * rated * (1.0 / eff - 1.0) * (raw / c) ** 2).sum()
    available = p["discharge_w"] - p["aux_w"]
    scale = min(1.0, 2.0 * available / max(1e-16, forward + np.sqrt(forward**2 + 4.0 * reserve * available)))
    effort = raw * scale
    received = effort.astype(np.float32)
    received = np.where(
        abs(received.astype(float)) > abs(effort), np.nextafter(received, np.float32(0.0)), received
    )
    return received.astype(float), cap, sink, scale


def command_at(arrays, contract, names, time_s, period):
    """Ideal PD inverse sampled once per control tick. Clip to the actual 28-axis range."""
    k = (time_s % period) * len(arrays["time_s"]) / period
    i = int(k)
    u = k - i
    t = arrays["required_pd_target_rad"]
    angle = (1.0 - u) * t[i % len(t)] + u * t[(i + 1) % len(t)]
    # Commands are shared by both knee motors. Do not prescribe independent targets.
    lo, hi = np.asarray(contract["command_ranges_rad"]).T
    ix = np.asarray([contract["joint_order"].index(nm) for nm in contract["motor_to_joint"]])
    unique = np.bincount(ix, weights=angle) / np.bincount(ix)
    clipped = np.clip(unique, lo, hi)
    return clipped[ix], np.max(abs((clipped - unique)[hi > lo]))


def replay(folder, stem, sim=SIMDIR, horizon=10.0, mode="bus", start="motion", dt=None):
    ref = json.loads((folder / (stem + ".json")).read_text())
    tag = stem + "_free_" + mode + "_" + start + ("" if dt is None else "_" + str(round(dt * 1e6)) + "us")
    src = folder / (stem + "_signals.npz")
    with np.load(src, allow_pickle=False) as f:
        arrays = {k: f[k] for k in ("qpos", "qvel", "required_pd_target_rad", "time_s", "motor_names")}
    s = Spatial(sim / ref["mass_case"], ref["drive"], ref["case"])
    c = s.contract
    m = s.model
    if dt is not None:
        m.opt.timestep = dt
    assert ref["source_sha"] == s.src["sha"]
    assert ref["contract_sha256"] == digest(s.path / "contract.json")
    assert all(m.actuator_gainprm[:, 0] == 1.0) and not np.any(m.actuator_biasprm)
    d = mj.MjData(m)
    names, spec = vectors(s)
    assert names == list(arrays["motor_names"]) == c["actuator_order"]
    assert [m.joint(i).name for i in m.actuator_trnid[:, 0]] == c["motor_to_joint"]
    qix = m.jnt_qposadr[m.actuator_trnid[:, 0]]
    vix = m.jnt_dofadr[m.actuator_trnid[:, 0]]
    ff, kp, kd = [np.asarray(c[k]) for k in ("ff", "kp", "kd")]
    dt0 = m.opt.timestep
    ticks = round(c["control_dt_s"] / dt0)
    assert abs(ticks * dt0 - c["control_dt_s"]) < 1e-10
    duration = 2.0 * ref["T"]
    if start == "motion":
        d.qpos[:] = arrays["qpos"][0]
        d.qvel[:] = arrays["qvel"][0]
    elif start == "standing":
        d.qpos[:] = c["start"]
        d.qvel[:] = 0.0
    else:
        raise ValueError(start)
    mj.mj_forward(m, d)
    assert np.allclose(d.xfrc_applied, 0) and np.allclose(d.qfrc_applied, 0)
    records = []
    flags = {}
    impulse = np.zeros((4, 3))
    force = np.zeros(6)

    def mark(event, obs):
        if event not in flags:
            flags[event] = dict(time_s=i * dt0, **obs)

    yn = d.qpos[1]
    pads = {}
    for gid in range(m.ngeom):
        name = m.geom(gid).name
        if "_pad_" in name:
            pads[gid] = ["R", "L"].index(name[-1]) * 2 + int(name.startswith("forefoot"))
    ground = m.geom("ground").id
    end = "duration"
    for i in range(round(horizon / dt0)):
        if i % ticks == 0:
            target, err = command_at(arrays, c, names, i * dt0 + 0.5 * ticks * dt0, duration)
            if err > 1e-6:
                mark("motion_command_clipped", {"radians": float(err)})
        q = d.qpos[qix]
        w = d.qvel[vix]
        want = ff + kp * (target - q) - kd * w
        u, cap, sink, scale = governor(want, w, spec, s.owner, mode)
        if abs(want - u).max() > 1.0e-3:
            j = int(np.argmax(abs(want - u)))
            mark("effort_clipped", dict(motor=names[j], requested_nm=want[j], actual_nm=u[j], rad_s=w[j]))
        if sink < 1.0 - 1.0e-6:
            mark("regen_limited", dict(multiplier=sink))
        if scale < 1.0 - 1.0e-6:
            mark("input_limited", dict(multiplier=scale))
        d.ctrl[:] = u
        p = d.qpos.copy()
        v = d.qvel.copy()
        mj.mj_step(m, d)
        if np.any(d.warning.number) or not np.isfinite(d.qpos).all():
            end = "simulator_warning"
            mark(end, dict(warning_counts=d.warning.number.tolist()))
            break
        feet = np.zeros((4, 3))
        fail = None
        for j in range(d.ncon):
            con = d.contact[j]
            a, b = map(int, con.geom)
            if con.dist >= 0.0:
                continue
            if ground not in (a, b):
                if con.dist < -0.0001:
                    mark("self_overlap", dict(pair=[m.geom(a).name, m.geom(b).name], mm=-1000.0 * con.dist))
                continue
            other = b if a == ground else a
            if other not in pads:
                fail = "body_ground"
                mark(fail, dict(geom=m.geom(other).name, mm=-1000.0 * con.dist))
                continue
            mj.mj_contactForce(m, d, j, force)
            feet[pads[other]] += (1.0 if a == ground else -1.0) * (con.frame.reshape(3, 3).T @ force[:3])
        impulse += feet * dt0
        tilt = np.arccos(np.clip(1.0 - 2.0 * np.sum(p[4:6] ** 2), -1.0, 1.0))
        if p[2] < 0.72:
            fail = "pelvis_below_0p72m"
        if tilt > 0.88:
            fail = "pelvis_tilt_over_0p88rad"
        if fail:
            mark(fail, dict(height_m=p[2], tilt_rad=tilt))
        if abs(p[1] - yn - i * dt0 * ref["speed"]) > 0.20:
            mark(
                "fore_aft_error_above_0p20m",
                dict(y_m=p[1], displacement_error_m=p[1] - yn - i * dt0 * ref["speed"]),
            )
        records.append(
            dict(
                qpos=p,
                qvel=v,
                time_s=i * dt0,
                torque_nm=u,
                motor_rad_s=w,
                wanted_nm=want,
                pd_target=target,
                allowed_nm=cap,
                pad_grf_N=feet,
                input_scale=scale,
                regen_scale=sink,
                tilt_rad=tilt,
                com_m=d.subtree_com[1].copy(),
            )
        )
        if fail:
            end = fail
            break
    assert records
    raw = {k: np.stack([r[k] for r in records]) for k in records[0]}
    raw["pad_names"] = np.asarray(["heel_R", "forefoot_R", "heel_L", "forefoot_L"])
    raw["motor_names"] = np.asarray(names)
    budget = demand(raw["torque_nm"], raw["motor_rad_s"], spec, s.owner, mode)
    for k in ("dc_w", "regen_w", "mechanical_w", "loss_w"):
        raw[k] = budget[k]
    raw["ending_qpos"] = d.qpos.copy()
    raw["ending_qvel"] = d.qvel.copy()
    floor = raw["pad_grf_N"].sum(axis=1)
    elapsed = len(records) * dt0
    np.savez_compressed(folder / (tag + ".npz"), **raw)
    result = dict(
        source_mjcf_sha256=s.src["sha"],
        motion_digest=digest(src),
        signal_sha256=digest(folder / (tag + ".npz")),
        case=s.case,
        speed_target_mps=ref["speed"],
        source_mass_kg=s.mass,
        mode=mode,
        start=start,
        horizon_s=horizon,
        dt=dt0,
        ticks=ticks,
        model_scope="Free base. No external force. 50 Hz sampled inverse PD target, continuous torque and gross bus governor every physics step. Initial motion velocity is imposed only at t=0 when start=motion. Not a learned balance policy.",
        stop=end,
        elapsed_s=elapsed,
        first_events=flags,
        actual_pelvis_mean_mps=(d.qpos[1] - yn) / elapsed,
        actual_displacement_m=d.qpos[1] - yn,
        peak_vertical_grf_n=floor[:, 2].max(),
        peak_vertical_grf_bw=floor[:, 2].max() / (s.mass * 9.80665),
        impulses_Rheel_Rtoe_Lheel_Ltoe_ns=impulse,
        max_tilt_rad=raw["tilt_rad"].max(),
        min_height_m=raw["qpos"][:, 2].min(),
        peak_discharge_w=raw["dc_w"].max(),
        peak_regen_w=raw["regen_w"].max(),
        energy_wh=raw["dc_w"].sum() * dt0 / 3600.0,
        physical_release=False,
        validation_10s=False,
    )
    write(folder / (tag + ".json"), result)
    print(
        tag,
        end,
        round(elapsed, 4),
        round(result["actual_pelvis_mean_mps"], 3),
        round(result["peak_vertical_grf_bw"], 2),
        flush=True,
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("names", nargs="+")
    p.add_argument("--folder", type=Path, default=OUT / "delivery")
    p.add_argument("--sim", type=Path, default=SIMDIR)
    p.add_argument("--mode", default="bus")
    p.add_argument("--start", default="motion")
    p.add_argument("--dt", type=float)
    a = p.parse_args()
    for name in a.names:
        replay(a.folder, name, a.sim, mode=a.mode, start=a.start, dt=a.dt)

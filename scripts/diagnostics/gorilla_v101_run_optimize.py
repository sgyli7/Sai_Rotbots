"""Nonlinear collocation of a periodic mirrored step subject to 3D load closure.

No learned controller or joint support is introduced. One free-base step is
optimized, and its left-right mirror is independently checked. A solution
(or a failed trajectory) is scoped to the knot grid, model and contact schedule.
"""

import argparse
import time
import math
import numpy as np
from pathlib import Path
import casadi as ca
import json
from gorilla_v101_run_spatial import Spatial, NAMES, IX, SIG, PATCH, SIMDIR, OUT, N, POSE, G, seed, write


def initial(s, speed, n, support, h, t, T):
    plan = seed(s.src, speed, n, support, h, t, T)
    new = {"T": T, "width": 0.348, "f": np.zeros((n, 3, 8))}
    for key in ("q", "v", "a"):
        p = plan[key]
        x = np.tile(s.q0 if key == "q" else np.zeros(N), (n, 1))
        x[:, 1:4] = p[:, :3]
        if key == "q":
            x[:, 3] -= POSE[2]
        x[:, [10, 11, 12, 14, 18, 19, 20, 22]] = p[:, 3:]
        if key == "q":
            x[:, 9] = 0.045
            x[:, 17] = -0.045
            x[:, 13] = -0.045
            x[:, 21] = 0.045
        new[key] = x
    for i in range(n):
        for j in range(2):
            fy, fz, _ = plan["f"][i, j * 3 : j * 3 + 3]
            k = j * 4
            if i + j * n <= support:
                k += 2 if i + j * n >= support - t else 0
                new["f"][i, :, k : k + 2] = np.array([[-0.1 * (1 - 2 * j) * fz, fy, fz]]).T / 2
                if i + j * n >= h and i + j * n <= support - t:
                    for m in range(4):
                        new["f"][i, :, 4 * j + m] = np.array([-0.10 * (1 - 2 * j) * fz, fy, fz]) / 4
    return new


def optimize(
    s,
    speed,
    n,
    support,
    heel,
    toe,
    t0,
    tmin,
    tmax,
    lift=0.065,
    mu=0.75,
    warm=None,
    max_iter=280,
    verbose=False,
    hot=False,
    bus=True,
    roll=5.0,
    toe_force=1.88,
    active_roll=False,
    peak=False,
    smooth=1.0,
    contact_speed=0.045,
    body_sway=0.14,
    command=False,
    midpoint=False,
):
    """Minimize a common time-local torque/speed/power limit scale U, plus a small regularizer."""
    assert heel + toe < support and 1 < support < 2 * n - 1
    assert min(n, heel, toe) > 0
    mg = s.mass * G
    opts = ca.Opti()
    T = opts.variable()
    U = opts.variable()
    width = opts.variable()
    dt = T / n
    opts.subject_to(opts.bounded(tmin, T, tmax))
    opts.subject_to(opts.bounded(0.21, width, 0.42))
    opts.subject_to(opts.bounded(0.04, U, 60.0))
    start = initial(s, speed, n, support, heel, toe, t0) if warm is None else warm
    opts.set_initial(T, float(start["T"]))
    opts.set_initial(U, 2.0)
    opts.set_initial(width, float(start["width"]))
    q = opts.variable(N, n)
    v = opts.variable(N, n)
    a = opts.variable(N, n)
    forces = [opts.variable(3, 8) for i in range(n)]
    for mat, k, fac in ((q, "q", 1.0), (v, "v", 10.0), (a, "a", 120.0)):
        opts.set_initial(mat, np.asarray(start[k]).T / fac)
    for i, F in enumerate(forces):
        opts.set_initial(F, np.array(start["f"][i]))

    def state(i):
        if i < n:
            return q[:, i], v[:, i] * 10.0, a[:, i] * 120.0, forces[i]
        p = q[IX, 0] * SIG + ca.vertcat(0, speed * T, ca.DM.zeros(N - 2))
        fn = ca.diag(ca.DM([-1.0, 1.0, 1.0])) @ forces[0][:, [5, 4, 7, 6, 1, 0, 3, 2]]
        return p, v[IX, 0] * SIG * 10.0, a[IX, 0] * SIG * 120.0, fn

    ids = s.idx
    specs = [s.specs[NAMES[idx]] for idx in ids] + [s.specs[name] for name in s.hold]

    def spec(name):
        return ca.DM([float(m[name]) for m in specs])

    max_speed = spec("no_load_rad_s")
    rated = spec("rated_rad_s")
    cont = spec("continuous_nm")
    cap = (spec("peak_nm") if peak else cont) * (s.owner["hot_factor"] if hot else 1.0)
    eta = spec("eta")
    loss = cont * rated * (1.0 / eta - 1.0)
    slope = 1.0 - rated / max_speed
    power = s.owner["bus_hot_low" if hot else "bus"]
    mu8 = mu * math.cos(math.pi / 8)
    poly = ca.DM([[math.cos(k * math.pi / 4), math.sin(k * math.pi / 4), -mu8] for k in range(8)])
    lo = s.lo.copy()
    hi = s.hi.copy()
    lo[[13, 21]] = -np.deg2rad(roll)
    hi[[13, 21]] = np.deg2rad(roll)
    objective = 0.0
    if command:
        c = s.contract
        channel_names = [NAMES[i] for i in ids] + s.hold
        slots = np.array([c["motor_to_joint"].index(nm) for nm in channel_names])
        split = np.array([c["motor_to_joint"].count(nm) for nm in channel_names])
        FF = np.asarray(c["ff"])[slots]
        KP = np.asarray(c["kp"])[slots]
        KD = np.asarray(c["kd"])[slots]
        limits = np.array([c["command_ranges_rad"][c["joint_order"].index(nm)] for nm in channel_names])
        actuated = np.where(limits[:, 1] - limits[:, 0] > 0.01)[0].tolist()
        mean = (limits[:, 0] + limits[:, 1]) / 2
        half = 0.5 * (limits[:, 1] - limits[:, 0])
        max_cmd = np.maximum(half * 0.995, 0.001)
    odeq = 0
    for i in range(n):
        Q, V, A, F = state(i)
        Qn, Vn, An, Fn = state(i + 1)
        opts.subject_to((Qn - Q - dt * V - dt**2 * (A / 3.0 + An / 6.0)) / 0.07 == 0)
        opts.subject_to((Vn - V - dt * 0.5 * (A + An)) / 2.0 == 0)
        opts.subject_to(opts.bounded(lo, Q, hi))
        opts.subject_to(
            opts.bounded(speed - min(1.7, 0.58 * speed + 0.2), V[1], speed + min(0.58 * speed + 0.2, 1.7))
        )
        opts.subject_to(opts.bounded(-2.8, V[0], 2.8))
        opts.subject_to(opts.bounded(-3.1, V[2], 3.1))
        opts.subject_to(opts.bounded(-6.0, V[3:6], 6.0))
        opts.subject_to(opts.bounded(-18.0, V[6:], 18.0))
        tau, feet, B, com, sole = s.fun(Q, V, A, F * mg)
        opts.subject_to(tau[:6] / mg == 0.0)
        if midpoint:
            mQ = Q + 0.5 * dt * V + dt**2 * (5 * A + An) / 48.0
            mV = V + dt * (3 * A + An) / 8.0
            mA = (A + An) / 2.0
            mF = 0.5 * (F + Fn) * mg
            mt, *_ = s.fun(mQ, mV, mA, mF)
            mtau = ca.vertcat(mt[ids], s.arm_hold(mQ, mV, mA))
            mom = ca.vertcat(mV[ids], ca.DM.zeros(len(s.hold)))
            opts.subject_to(opts.bounded(-U, mtau / cap, U))
            for sign in (-1.0, 1.0):
                opts.subject_to(
                    opts.bounded(
                        -U + sign * mtau / cap * slope, mom / max_speed, U - sign * mtau / cap * slope
                    )
                )
            objective += 12000.0 * ca.sumsqr(mt[:6] / mg) + 120.0 * ca.sumsqr(mt[s.passive] / 200.0)
            if command:
                pos = ca.vertcat(mQ[ids], ca.DM.zeros(len(s.hold)))
                merr = (pos + (mtau / split - FF + KD * mom) / KP - mean) / max_cmd
                opts.subject_to(opts.bounded(-1.0, merr[actuated], 1.0))

        Vfoot = s.corner_rate(Q, V)
        opts.subject_to(opts.bounded(-body_sway, Q[4], body_sway))
        opts.subject_to(opts.bounded(-0.16, Q[3], 0.15))
        if active_roll:
            opts.subject_to(opts.bounded(-U, tau[s.passive] / 200.0, U))
        else:
            opts.subject_to(tau[s.passive] / 200.0 == 0.0)
        tor = ca.vertcat(tau[ids], s.arm_hold(Q, V, A))
        omega = ca.vertcat(V[ids], ca.DM.zeros(len(s.hold)))
        if command:
            pos = ca.vertcat(Q[ids], ca.DM.zeros(len(s.hold)))
            target = pos + (tor / split - FF + KD * omega) / KP
            err = (target - mean) / max_cmd
            opts.subject_to(opts.bounded(-1.0, err[actuated], 1.0))
        opts.subject_to(opts.bounded(-U, tor / cap, U))
        for sign in (-1.0, 1.0):
            opts.subject_to(
                opts.bounded(-U + sign * tor / cap * slope, omega / max_speed, U - sign * tor / cap * slope)
            )
        # Smooth upper bounds to avoid underestimating split positive and negative work.
        if bus:
            p = tor * omega
            pabs = ca.sqrt(p**2 + 12.0**2)
            regen = ca.sum1(0.5 * (pabs - p))
            dc = ca.sum1(0.5 * (pabs + p) / eta + loss * (tor / cont) ** 2)
            opts.subject_to(regen / power["regen_w"] <= U)
            opts.subject_to(dc / (power["discharge_w"] - power["aux_w"]) <= U)
        rms = ca.sumsqr(tor / cont)
        odeq += 0.003 * rms
        for j in (0, 1):
            t = i + j * n
            side = 1 - 2 * j
            # The right step is at y=0, left at -speed*T. Constrain non-slip
            # toe/heel edges without any knee or hip anchoring.
            ox = width * side
            oy = -j * speed * T
            opts.subject_to(sole[0, j] * side >= 0.16)
            if t <= support:
                R = B[:, 3 * j : 3 * j + 3]
                opts.subject_to(R[1, 0] == 0)
                opts.subject_to(R[2, 0] == 0)
                opts.subject_to(R[0, 0] >= 0.8)
                onheel = t <= support - toe
                ontoe = t >= heel
                # A line contact at one end or a full rigid plane pose.
                active = 0 if onheel else 2
                pt = feet[:, j * 4 + active]
                opts.subject_to(pt == ca.vertcat(ox - 0.126, oy + PATCH[active][1], 0.0))
                if onheel and ontoe:
                    opts.subject_to(feet[2, j * 4 + 2] == 0.0)
                elif onheel:
                    opts.subject_to(feet[2, j * 4 + 2] >= 0.0)
                else:
                    opts.subject_to(feet[2, j * 4] >= 0.0)
                for patch, enabled in [(j * 4, onheel), (j * 4 + 2, ontoe)]:
                    if enabled:
                        rate_limit = contact_speed * (2.5 if t in (0, support, heel, support - toe) else 1.0)
                        opts.subject_to(
                            opts.bounded(-rate_limit, ca.vec(Vfoot[:, patch : patch + 2]), rate_limit)
                        )
                if t == 0 or t == support:
                    opts.subject_to(F[:, j * 4 : j * 4 + 4] == 0.0)
                else:
                    onheel = onheel and (t < support - toe or toe == 0)
                    ontoe = ontoe and (t > heel or heel == 0)
                    start_k = j * 4 + (0 if onheel else 2)
                    end_k = j * 4 + (4 if ontoe else 2)
                    block = F[:, start_k:end_k]
                    opts.subject_to(ca.vec(poly @ block) <= 0.0)
                    opts.subject_to(ca.sum2(block[2, :]) >= 0.010)
                    opts.subject_to(ca.sum2(block[2, :]) <= (1.68 if speed <= 1.4 else 3.35))
                    for cc, valid in [(j * 4, onheel), (j * 4 + 2, ontoe)]:
                        if valid:
                            opts.subject_to(ca.sum2(F[2, cc : cc + 2]) <= toe_force)
                        else:
                            opts.subject_to(F[:, cc : cc + 2] == 0.0)
            else:
                lift_at = lift * math.sin(math.pi * (t - support) / (2 * n - support)) ** 2
                opts.subject_to(feet[2, j * 4 : j * 4 + 4] >= lift_at)
                opts.subject_to(F[:, j * 4 : j * 4 + 4] == 0)
        fz = ca.sum2(F[2, :])
        opts.subject_to(fz <= (1.76 if speed <= 1.4 else 3.35))
        jerk = (An - A) / 120.0
        objective += (
            1.2 * ca.sumsqr(jerk)
            + 0.09 * ca.sumsqr(A / 120)
            + 4.0 * ca.sumsqr(Fn - F)
            + 1.5 * ca.sumsqr(F)
            + 0.75 * (fz - 1.0) ** 2
            + 0.13 * ca.sumsqr(tor / cont)
            + 1.6 * ca.sumsqr(V[3:8])
            + 1.25 * ca.sumsqr(Q[3:8])
            + 0.13 * ca.sumsqr(V[8:] / 4.0)
            + 1.6 * ca.sumsqr(V[2])
            + 0.012 * ca.sumsqr(F)
            + 0.010 * ca.sumsqr(omega / max_speed)
            + 0.002 * ca.sumsqr(tor / cont)
            + 0.07 * (V[1] - speed) ** 2
            + 0.075 * ca.sumsqr(Q[3:8])
            + 0.22 * ca.sumsqr(Q[[15, 23]])
            + 0.04 * ca.sumsqr(Q[[14, 22]])
            + 0.08 * ca.sumsqr(V[0])
            + 0.065 * (Q[2] - 1.196) ** 2
        )
    if midpoint:
        total = sum(ca.sum2(F) for F in forces)
        opts.subject_to((total[1:] - ca.DM([0.0, n])) / 0.1 == 0.0)
    opts.minimize(2.1 * U + smooth * objective / n)
    opts.solver(
        "ipopt",
        {"print_time": verbose, "expand": False},
        {
            "print_level": 5 if verbose else 0,
            "tol": 2.0e-6,
            "constr_viol_tol": 2.0e-6,
            "acceptable_tol": 1.0e-4,
            "acceptable_iter": 6,
            "acceptable_constr_viol_tol": 1.0e-5,
            "sb": "yes",
            "mu_strategy": "adaptive",
            "max_iter": max_iter,
            "bound_relax_factor": 1.0e-9,
        },
    )
    now = time.monotonic()
    try:
        sol = opts.solve()
    except RuntimeError as err:
        if verbose:
            print(err)
        sol = opts.debug
    stats = sol.stats()

    def val(x):
        return np.asarray(sol.value(x))

    return dict(
        midpoint=midpoint,
        command=command,
        speed=speed,
        N=n,
        support=support,
        heel=heel,
        toe=toe,
        mu=mu,
        lift=lift,
        hot=hot,
        bus=bus,
        toe_force=toe_force,
        contact_speed=contact_speed,
        smoothing=smooth,
        active_roll=active_roll,
        peak=peak,
        low=lo,
        high=hi,
        case=s.case,
        T=float(val(T)),
        U=float(val(U)),
        width=float(val(width)),
        q=val(q).T,
        v=val(v).T * 10.0,
        a=val(a).T * 120.0,
        f=np.array([val(f) for f in forces]),
        elapsed_s=time.monotonic() - now,
        success=bool(stats.get("success")),
        status=stats.get("return_status"),
        iterations=stats.get("iter_count"),
        source_sha=s.src["sha"],
        drive=s.owner,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=SIMDIR / "nominal")
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--out", type=Path, default=OUT / "spatial.json")
    parser.add_argument("--warm", type=Path)
    parser.add_argument("--n", type=int, default=14)
    parser.add_argument("--s", type=int, default=19)
    parser.add_argument("--heel", type=int, default=2)
    parser.add_argument("--toe", type=int, default=3)
    parser.add_argument("--t", type=float, default=0.43)
    parser.add_argument("--min", type=float, default=0.24)
    parser.add_argument("--max", type=float, default=0.63)
    parser.add_argument("--lift", type=float, default=0.065)
    parser.add_argument("--iters", type=int, default=250)
    parser.add_argument("--smooth", type=float, default=0.02)
    parser.add_argument("--contact-speed", type=float, default=0.045)
    parser.add_argument("--hot", action="store_true")
    parser.add_argument("--peak", action="store_true")
    parser.add_argument("--nobus", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    opts = parser.parse_args()
    src = Spatial(opts.model)
    warm = None if not opts.warm else json.loads(opts.warm.read_text())
    res = optimize(
        src,
        opts.speed,
        opts.n,
        opts.s,
        opts.heel,
        opts.toe,
        opts.t,
        opts.min,
        opts.max,
        lift=opts.lift,
        warm=warm,
        max_iter=opts.iters,
        verbose=opts.verbose,
        hot=opts.hot,
        peak=opts.peak,
        bus=not opts.nobus,
        smooth=opts.smooth,
        contact_speed=opts.contact_speed,
    )
    write(opts.out, res)
    print({k: v for k, v in res.items() if not isinstance(v, (dict, list, np.ndarray))})


if __name__ == "__main__":
    main()

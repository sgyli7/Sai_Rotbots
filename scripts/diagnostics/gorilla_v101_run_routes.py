"""Recompute the speed screen on alternate drive layouts and mass cases.

Only A is an assembled model. B and C are hardware trade studies, with signed
changes to the thigh mass, first moments, inertia, reflected input inertia and
loss budget. All variants retain the same CAD joint and contact station axes.
No policy, model edits, contact assistance or training.
"""

import argparse
import copy
import csv
import json
from pathlib import Path
import math
import numpy as np
import mujoco as mj
from gorilla_v101_run_audit import audit, interpolate
from gorilla_v101_run_optimize import optimize
from gorilla_v101_run_spatial import Spatial, SIDES, OUT, SIMDIR, write, digest

DEFAULT = OUT / "delivery"


def resize(template, ratio, eta, gear):
    """Output limits given motor-shaft catalog values and screening gear losses."""
    new = copy.deepcopy(template)
    k = ratio / template["ratio"]
    for name in ("continuous_nm", "peak_nm"):
        new[name] *= k * eta / template["eta"]
    for name in ("rated_rad_s", "no_load_rad_s"):
        new[name] /= k
    new.update(
        ratio=ratio,
        eta=eta,
        gear_reflected_kgm2=gear * ratio**2,
        armature_kgm2=(new["rotor_kgm2"] + gear) * ratio**2,
        grade="what-if sizing only, gear and drive cooling undemonstrated",
    )
    return new


def variant(model, case, components=None):
    """Construct a self-contained dynamics delta, preserving measured geometry anchors."""
    owner = json.loads((model.parent / "drives.json").read_text())
    if case == "A":
        return owner
    if case in ("no_spring", "k250", "k282", "k284", "k336", "k337"):
        owner["knee_spring_nm_per_rad"] = {
            "no_spring": 0.0,
            "k250": 250.0,
            "k282": 282.0,
            "k284": 284.51,
            "k336": 336.4,
            "k337": 337.0,
        }[case]
        return owner
    m = mj.MjModel.from_xml_path(str(model / "robot.xml"))
    data = mj.MjData(m)
    mj.mj_forward(m, data)

    def shift(body, p, w, label):
        owner.setdefault("layout_perturbation", []).append(
            dict(body=body, kg=w, id=label, com_in_body_m=p.tolist())
        )

    if case[0] in "BC":
        if components is None:
            raise ValueError("Pass the posed components.csv corresponding to the model")
        with components.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        owner["source_components_sha256"] = digest(components)
    for side in SIDES:
        body = "thigh_" + side
        thigh = m.body(body).id
        knee = m.body("shin_" + side).pos
        for line in ("medial", "lateral"):
            channel = "k_" + line + "_" + side
            ref = owner["motors"][channel]
            gear = ref["gear_reflected_kgm2"] / ref["ratio"] ** 2
            if case[0] in "BC":
                parts = [r for r in rows if r["allocation_id"] == "knee_motor_" + line + "_" + side]
                assert len(parts) == 2 and all(r["mass_owner"] == body for r in parts)
                mass = [float(r[model.name + "_kg"]) for r in parts]
                center = sum(
                    np.array([float(r["com_" + a + "_mm"]) for a in "xyz"]) * 0.001 * w
                    for r, w in zip(parts, mass)
                ) / sum(mass)
                R = data.xmat[thigh].reshape(3, 3)
                pt = R.T @ (center - data.xpos[thigh])
                assert np.linalg.norm((pt - knee)[1:]) < 0.003
            if case[0] == "A":
                ratio = int(case[1:])
                new = resize(ref, ratio, ref["eta"], gear)
            elif case[0] == "B":
                # Twin higher-speed motors. Retain the A gear input inertia at
                # the new ratio, so the non-rotor inertia is never erased.
                donor = owner["motors"]["hip_yaw_" + side]
                ratio = int(case[1:] or "64")
                new = resize(donor, ratio, ref["eta"], gear)
                delta = sum(mass) * (donor["motor_kg"] / ref["motor_kg"] - 1.0)
                shift(body, pt, delta, channel + "_motor_mass_delta")
                owner["route_scope"] = (
                    "RI85-PH KV85 pair in A centers. Keep carrier + gear mass and intrinsic body tensor, update signed point mass. Different gear ratio reflected with same input gear inertia assumption. Reducer fit unverified."
                )
            elif case == "C":
                # Proximal motor center is 20% of hip-to-knee span. Each
                # mirrored motor keeps its CAD lateral offset. Gear stays at
                # knee. Include the mass and polar inertia of the high-speed
                # transfer tube and the estimated two end stages, per path.
                proximal = pt.copy()
                proximal[1:] = 0.2 * knee[1:]
                L = float(np.linalg.norm(proximal - pt))
                ro = 0.008
                ri = 0.005
                rho = 7850.0
                tube = math.pi * (ro**2 - ri**2) * rho * L
                ends = 0.20
                J = 0.5 * tube * (ro**2 + ri**2) + 0.5 * ends * 0.016**2
                shift(body, pt, -sum(mass), channel + "_removed")
                shift(body, proximal, sum(mass), channel + "_proximal")
                # Two Gauss stations preserve the beam's first and second axial moments.
                for k, sign in enumerate((-1.0, 1.0)):
                    at = pt + (0.5 + sign * math.sqrt(1 / 12)) * (proximal - pt)
                    shift(body, at, tube / 2, channel + "_shaft_" + str(k))
                    shift(body, (pt, proximal)[k], ends / 2, channel + "_end_" + str(k))
                new = resize(ref, 32, 0.8 * 0.92, gear + J)
                new["shaft_allowance"] = dict(
                    length_m=L,
                    od_m=2 * ro,
                    id_m=2 * ri,
                    shaft_kg=tube,
                    ends_kg=ends,
                    polar_increment_at_input_kgm2=J,
                    extra_efficiency=0.92,
                )
                owner["route_scope"] = (
                    "RI115 pair 20% down thighs, same output gearbox at knee. Per path 16/10 mm steel shaft, two end stages 0.20 kg total at equivalent 16 mm radius, 92% transmission assumption. No coupler life, fit, compliance or thermal claim."
                )
            else:
                raise ValueError(case)
            owner["motors"][channel] = new
    return owner


def sampled(ref, n):
    if ref is None:
        return None
    if ref["N"] == n:
        return ref
    out = dict(T=ref["T"], width=ref["width"])
    states = [interpolate(ref, k * ref["N"], n) for k in range(n)]
    for i, name in enumerate(("q", "v", "a", "f")):
        out[name] = np.asarray([q[i] for q in states])
    return out


def evaluate(
    model, case, components, folder, stem, parameters, warm_path=None, reference_only=False, dense=6
):
    owner = variant(model, case, components)
    s = Spatial(model, owner, case)
    if case == "A":
        assert not s.parameter_changes, s.parameter_changes
    drives = model.parent / "drives.json"
    assert s.contract["drives_sha256"] == digest(drives)
    assert s.contract["model_sha256"] == digest(model / "robot.xml")
    assert s.contract["mci_sha256"] == digest(model / "mci.json")
    projection = s.verify_projection()
    assert projection[0] < 1.0e-6 and np.max(projection[1:]) < 1.0e-8
    warm = json.loads(warm_path.read_text()) if warm_path else None
    if reference_only:
        r = copy.deepcopy(warm)
        # Preserve *dimensional* contact forces when the assigned mass changes.
        # The resulting free-base residual is reported, not silently compensated.
        original_mass = Spatial(model, warm["drive"], warm["case"]).mass
        r["f"] = np.array(warm["f"]) * original_mass / s.mass
        r.update(
            case=case,
            drive=owner,
            source_sha=s.src["sha"],
            status="paired_replay_only",
            success=False,
            U=None,
        )
    else:
        r = optimize(s, **parameters, warm=sampled(warm, parameters["n"]))
    r.update(
        mass_case=model.name,
        changes=s.parameter_changes,
        projection_max_abs=projection,
        solver_parameters=parameters,
        incoming_trajectory_sha256=digest(warm_path) if warm_path else None,
        reference_only=reference_only,
        nominal_drive_sha256=digest(drives),
        mci_sha256=digest(model / "mci.json"),
        contract_sha256=digest(model / "contract.json"),
    )
    if warm_path:
        r["initialization"] = dict(
            path=str(warm_path.relative_to(folder)) if warm_path.is_relative_to(folder) else warm_path.name,
            sha256=digest(warm_path),
            role="paired motion" if reference_only else "numerical seed only",
        )
    write(folder / (stem + ".json"), r)
    return audit(folder, model, stem, dense)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=SIMDIR / "nominal")
    parser.add_argument("--case", default="A")
    parser.add_argument("--components", type=Path)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    parser.add_argument("--name", required=True)
    parser.add_argument("--warm", type=Path)
    parser.add_argument("--paired", action="store_true")
    parser.add_argument("--params", help="Optional serialized JSON overrides")
    parser.add_argument("--dense", type=int, default=6)
    args = parser.parse_args()
    params = {}
    if args.warm:
        old = json.loads(args.warm.read_text())
        params = dict(
            speed=old["speed"],
            n=old["N"],
            support=old["support"],
            heel=old["heel"],
            toe=old["toe"],
            t0=old["T"],
            tmin=0.15,
            tmax=0.385 if old["speed"] > 2 else 0.95,
            lift=old["lift"],
            mu=old["mu"],
            max_iter=160,
            hot=old["hot"],
            bus=old["bus"],
            smooth=old["smoothing"],
            peak=old["peak"],
        )
    if args.params:
        params.update(json.loads(args.params))
    evaluate(
        args.model,
        args.case,
        args.components,
        args.out,
        args.name,
        params,
        args.warm,
        args.paired,
        args.dense,
    )


if __name__ == "__main__":
    main()

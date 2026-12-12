"""Reproducible whole-body route comparison. Run with a root containing runtime_work/integrated.

The template supplies numerical seeds and schedules, never robot masses or
limits. The robot, mass ledger and drive table are pinned again at each run.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import os

for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[k] = "1"
from gorilla_v101_run_routes import evaluate
from gorilla_v101_run_replay import replay
from gorilla_v101_run_spatial import OUT, write, digest
from gorilla_v101_run_audit import audit

TRIALS = [
    "a_5",
    "b_5",
    "c_5",
    "a_0p5",
    "a_1",
    "heavy_5",
    "light_5",
    "peak_5",
    "a_0p1",
    "a_0p2",
    "a_0p3",
    "a_2",
    "a_3p5",
    "short_5",
    "long_5",
    "flight_5",
    "stance_5",
    "heavy_0p5",
    "heavy_1",
    "mid_5",
]
PAIRED = [
    "A24",
    "A30",
    "A36",
    "A40",
    "A50",
    "A56",
    "k250",
    "k282",
    "k284",
    "k336",
    "k337",
    "no_spring",
    "B",
    "C",
]
CHECK = ["a_5", "a_0p5", "a_1"]


def run_trial(job):
    root, template, dest, stem, dense, recheck = job
    sim = root / "runtime_work/integrated"
    src = template / (stem + ".json")
    old = json.loads(src.read_text())
    model = sim / old["mass_case"]
    if recheck:
        assert dest == template
        d = audit(dest, model, stem, dense)
    else:
        init = dest / "seeds" / (stem + ".json")
        write(init, {k: old[k] for k in ("N", "T", "width", "speed", "q", "v", "a", "f")})
        params = old["solver_parameters"].copy()
        params["t0"] = old["T"]
        d = evaluate(
            model, old["case"], root / "mass_work/final/components.csv", dest, stem, params, init, dense=dense
        )
    if d["collocation_success"]:
        replay(dest, stem, sim, mode="bus_hot_low" if old["hot"] else "bus")
    return stem, d["collocation_status"]


def paired(job):
    root, dest, name, dense = job
    model = root / "runtime_work/integrated/nominal"
    evaluate(
        model,
        name,
        root / "mass_work/final/components.csv",
        dest,
        "paired_" + name,
        {},
        dest / "a_5.json",
        reference_only=True,
        dense=dense,
    )
    return name


def extra_checks(job):
    root, dest, stem, mode, start, dt = job
    return replay(dest, stem, root / "runtime_work/integrated", mode=mode, start=start, dt=dt)["stop"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--seeds", type=Path, default=OUT / "delivery")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--dense", type=int, default=6)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--names", nargs="+")
    parser.add_argument(
        "--recheck",
        action="store_true",
        help="Use archived solution as-is and rerun full audit plus finite control.",
    )
    parser.add_argument("--only-extras", action="store_true")
    parser.add_argument("--skip-extras", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    dest = (args.out or root / "run_work/delivery").resolve()
    src = dest if args.recheck else args.seeds.resolve()
    assert root.is_dir() and src.is_dir()
    assert args.recheck or args.only_extras or dest != src
    sim = root / "runtime_work/integrated"
    for mass in ("nominal", "light", "heavy"):
        folder = sim / mass
        c = json.loads((folder / "contract.json").read_text())
        for name, sha in [
            ("robot.xml", "model_sha256"),
            ("mci.json", "mci_sha256"),
            ("../drives.json", "drives_sha256"),
        ]:
            assert c[sha] == digest(folder / name), (mass, name)
    assert (root / "mass_work/final/components.csv").is_file()
    names = args.names or TRIALS
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        if not args.only_extras:
            jobs = [(root, src, dest, t, args.dense, args.recheck) for t in names]
            stats = dict(pool.map(run_trial, jobs))
            print("Collocation terminal states", stats, flush=True)
        if not args.skip_extras:
            list(pool.map(paired, [(root, dest, k, args.dense) for k in PAIRED]))
            checks = [(root, dest, k, "bus", "motion", dt) for k in CHECK for dt in (0.0005, 0.00025)]
            checks.extend([(root, dest, k, "bus", "standing", None) for k in CHECK])
            checks.extend([(root, dest, k, "bus_full", "motion", None) for k in CHECK])
            list(pool.map(extra_checks, checks))


if __name__ == "__main__":
    main()

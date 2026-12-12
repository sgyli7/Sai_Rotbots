"""Reevaluate explicit-force inverse references when only the pad contact time changed.

Checks the whole XML, contracts and evaluated inverse functions before using
a reference. Regenerates solver contacts and all free trajectories. Fails
closed on a changed joint, mass, inertia, shape, transmission or control law.
"""

import argparse
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
import numpy as np
from gorilla_v101_run_spatial import Spatial, digest, write, G
from gorilla_v101_run_audit import audit
from gorilla_v101_run_replay import replay


def contact_difference(root, mass):
    old = root / "runtime_work/contact3ms/integrated" / mass
    new = root / "runtime_work/integrated" / mass
    assert digest(old / "mci.json") == digest(new / "mci.json")
    assert digest(old.parent / "drives.json") == digest(new.parent / "drives.json")
    original = ET.parse(old / "robot.xml")
    revised = ET.parse(new / "robot.xml")
    changed = []
    for node in original.findall(".//geom"):
        name = node.attrib["name"]
        if name == "ground" or "_pad_" in name:
            assert node.attrib["solref"] == ".003 1"
            changed.append(name)
            node.attrib["solref"] = ".004 1"
    assert len(changed) == 9
    assert ET.tostring(original.getroot()) == ET.tostring(revised.getroot())
    x, y = [json.loads((f / "contract.json").read_text()) for f in (old, new)]
    allowed = {"contact_tread_s", "contact_other_s", "generator_sha256", "model_sha256"}
    delta = {k: [x.get(k), y.get(k)] for k in x.keys() | y.keys() if x.get(k) != y.get(k)}
    assert delta.keys() <= allowed
    assert y["contact_tread_s"] == 0.004
    for folder, c in [(old, x), (new, y)]:
        assert c["model_sha256"] == digest(folder / "robot.xml")
        assert c["mci_sha256"] == digest(folder / "mci.json")
        assert c["drives_sha256"] == digest(folder.parent / "drives.json")
    return dict(
        changed_geoms=changed,
        contract_delta=delta,
        original_sha256=x["model_sha256"],
        final_sha256=y["model_sha256"],
        unchanged_mci_sha256=x["mci_sha256"],
    )


def regenerate(root, folder, names):
    dest = root / "run_work/final4ms"
    src = folder or root / "run_work/delivery"
    for name in names:
        source = src / (name + ".json")
        r = json.loads(source.read_text())
        mass = r["mass_case"]
        comparison = contact_difference(root, mass)
        old = root / "runtime_work/contact3ms/integrated" / mass
        new = root / "runtime_work/integrated" / mass
        assert r["source_sha"] in (comparison["original_sha256"], comparison["final_sha256"])
        assert r["mci_sha256"] == digest(new / "mci.json")
        assert r["nominal_drive_sha256"] == digest(new.parent / "drives.json")
        assert r["contract_sha256"] in {digest(x / "contract.json") for x in [old, new]}
        f1 = Spatial(old, r["drive"], r["case"])
        f2 = Spatial(new, r["drive"], r["case"])
        worst = 0.0
        for q, v, a, f in zip(r["q"], r["v"], r["a"], r["f"], strict=True):
            state = q, v, a, np.asarray(f) * f1.mass * G
            e1 = f1.fun(*state)
            e2 = f2.fun(*state)
            for x, y in zip(e1, e2, strict=True):
                worst = max(worst, float(np.max(abs(np.asarray(x) - np.asarray(y)))))
            worst = max(
                worst, float(np.max(abs(np.asarray(f1.arm_hold(q, v, a)) - np.asarray(f2.arm_hold(q, v, a)))))
            )
        assert worst < 1e-10
        comparison.update(
            optimized_against=r["source_sha"],
            original_trajectory_sha256=digest(source),
            inverse_all_knots_max_abs=worst,
            reason="Same explicit forces and geometry, contact time enters only the independently repeated free simulation.",
        )
        r.update(
            source_sha=digest(new / "robot.xml"),
            contract_sha256=digest(new / "contract.json"),
            reference_transfer=comparison,
            projection_max_abs=f2.verify_projection(),
        )
        init = Path(r["initialization"]["path"])
        assert init.parent == Path("seeds") and r["initialization"]["sha256"] == digest(src / init)
        (dest / init.parent).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / init, dest / init)
        write(dest / (name + ".json"), r)
        audit(dest, new, name, 6)
        if r["success"]:
            replay(dest, name, new.parent, mode="bus_hot_low" if r["hot"] else "bus")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--from-folder", type=Path)
    p.add_argument("names", nargs="+")
    a = p.parse_args()
    regenerate(a.root.resolve(), a.from_folder, a.names)

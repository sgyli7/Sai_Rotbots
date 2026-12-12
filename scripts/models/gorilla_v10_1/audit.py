"""Read-only cross-check of the final V10.1 dynamics and evidence tree."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from frames import JOINTS, MOTORS
from limits import filter_target
from model import V10, identity_snapshot, read, sha
from verify import bound, need


def check(base):
    src = base/"posed"
    model_root = base/"runtime_work"
    root = model_root/"integrated"
    dr = root/"drives.json"
    _, _, mci, drives, _, pins = identity_snapshot(src,base/"mass_work/final/mci.json",dr)
    need(not mci["provisional"] and mci["native"]["integration"]=="native central volume tensor", "native source")
    need(sha(dr)==sha(V10/"owner/drives.json"),"owner drive snapshot")
    cold,stress,table,bounded,visual = [read(model_root/file) for file in (
        "cold.json","stress.json","limits.json","limits_check.json","visual/visual.json")]
    here=Path(__file__).parent
    need(cold['verifier_sha256']==sha(here/'verify.py') and stress['screen_sha256']==sha(here/'screen.py'),
         "replay script")
    need(bounded['script_sha256']==sha(here/'limits.py') and
         bounded['crank_script_sha256']==stress['screen_sha256'], "limiter source")
    need(cold["hold_s"]>=60 and cold["local_screen_pass"],"baseline stationarity")
    need(bounded["table_sha256"]==sha(model_root/"limits.json"),"sidecar identity")
    need(table["source_manifest_sha256"]==visual["cad_manifest_sha256"]==pins["cad_manifest_sha256"],
         "assembly identity")
    need(table["drive_sha256"]==cold["drives_sha256"]==pins["drives_sha256"],"drive identity")
    for case in ("nominal","light","heavy"):
        folder=root/case
        _,c,assembly=bound(folder,drives)
        need(all(c[k]==v for k,v in pins.items()),"contract source")
        need(c["scenario"]==case and c["assembly"]=="revision_c" and not c["provisional"],"candidate")
        need(not c["training_eligible"] and not c["physical_release"],"release boundary")
        need(read(folder/"mci.json")==mci["scenarios"][case],"per-body source")
        cold_case=cold["cases"][case]
        for file in ("robot.xml","contract.json","mci.json"):
            need(sha(folder/file)==cold_case['files'][file],"cold read "+file)
        for record in (table["plant_pins"][case],stress["sources"][case]):
            need(record["contract"]==sha(folder/"contract.json") and record.get("model",record.get("plant"))==sha(folder/"robot.xml"),
                 "transmission replay")
        need(cold_case["local_screen_pass"] and len(cold_case['negative_controls'])==2,"cold controls")
        print(case,assembly['body_count'],assembly['total_mass_kg'],len(cold_case["tests"]))
    for p in table["profiles"].values():
        need(tuple(p["command_order"])==JOINTS,"target ABI")
        x0=np.array([r["neutral_rad"] for r in p["commands"]])
        lo,hi=np.array([r["command_rad"] for r in p["commands"]]).T
        for sign in (-1,1):
            y=filter_target(x0+sign*10,x0,p)
            need(np.all((lo-1e-10<=y)&(y<=hi+1e-10)), "clipping")
        try:
            filter_target(x0*np.nan,x0,p)
        except ValueError:
            pass
        else:
            raise ValueError("Non-finite action not rejected")
    need(len(stress["tests"])==58 and any(not x['completed_without_rejection'] for x in stress["tests"]),
        "missing failed controls")
    need(len(bounded["tests"])==48 and sum(bool(x["completed_without_rejection"]) for x in
         bounded["tests"])==bounded["completed"],"bounded motion inventory")
    for rec in stress["tests"]+bounded["tests"]:
        need(set(rec["per_motor_requested_fraction"])==set(MOTORS),"motor roster")
    need(visual["model_sha256"]==sha(root/"nominal/robot.xml") and
         visual["visual_sha256"]==sha(model_root/"visual/visual.xml"),"visual MJCF")
    need(visual["comparison_max_qpos_error"]<1e-7 and visual["max_mesh_bounds_error_mm"]<.005,"visual registration")
    for key,mesh in visual["meshes"].items():
        need(sha(model_root/f"visual/meshes/{key}.stl")==mesh["sha256"],"mesh identity")
    print("Source and test identities matched. Limited cases:",bounded["completed"],"/ 48. No release conferred.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base",type=Path,default=V10/"revision_c")
    check(ap.parse_args().base)

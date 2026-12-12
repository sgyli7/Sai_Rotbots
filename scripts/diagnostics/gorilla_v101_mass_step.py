"""Read geometric central inertias from individually named solids, without effective-density guesses.
Output unit inertia (m²) times assigned kg gives the component tensor (kg m²).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing as mp
from pathlib import Path
import math
import numpy as np
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
import build123d as cad
from gorilla_v101_mass import WORK, FRAME, sha, rel, read, require, tensor, dump

_OCCURRENCES = {}


def properties(shape):
    ex = TopExp_Explorer(shape, TopAbs_SOLID)
    count = 0
    while ex.More():
        count += 1
        ex.Next()
    require(count==1,f"Expected one solid, found {count}")
    gp = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape,gp,1e-8)
    volume = float(gp.Mass())
    require(math.isfinite(volume) and volume>0,"Invalid integral volume")
    mat = gp.MatrixOfInertia()
    I = np.array([[mat.Value(i+1,j+1) for j in range(3)] for i in range(3)])/volume * 1e-6
    return dict(unit_inertia_m2=tensor(I,"STEP"),com_mm=list(gp.CentreOfMass().Coord()),
                volume_mm3=volume)


def inspect(name):
    try:
        return name, properties(_OCCURRENCES[name])
    except Exception as exc:
        raise RuntimeError(f"Native integration failed on {name}") from exc


def test_origin():
    xyz=[1000.0, -423.56, 2058.1]
    cube = cad.Pos(*xyz)*cad.Box(42,15,12)
    props = properties(cube.wrapped)
    np.testing.assert_allclose(props['com_mm'],xyz,rtol=0,atol=1e-8)
    square=np.square([42,15,12])
    expect=np.diag((square.sum()-square)/12e6)
    np.testing.assert_allclose(props['unit_inertia_m2'],expect,atol=1.e-13,rtol=1.e-9)
    rotated=properties((cad.Rot(0,0,45)*cube).wrapped)
    r=np.sqrt(.5)
    R=np.array([[r,-r,0],[r,r,0],[0,0,1]])
    np.testing.assert_allclose(rotated['unit_inertia_m2'],R@expect@R.T,atol=1.e-13,rtol=1.e-9)


def run(src,step,out,workers):
    record=src/'manifest.json'
    sm,ss=sha(record),sha(step)
    test_origin()
    objects=cad.import_step(step)
    data=read(record)
    by_name={r['name']:r for r in data['parts']}
    _OCCURRENCES.clear()
    _OCCURRENCES.update({c.label:c.wrapped for c in objects.children})
    require(len(_OCCURRENCES)==len(objects.children)==len(data['parts']) and
            set(by_name)==set(_OCCURRENCES),"Duplicate or missing STEP names")
    print(f'Loaded {len(by_name)} STEP occurrences',flush=True)
    with ProcessPoolExecutor(workers,mp_context=mp.get_context('fork')) as pool:
        native=dict(pool.map(inspect,sorted(by_name),chunksize=2))
    max_dc=(0,'');max_dv=(0,'')
    for n,r in native.items():
        p=by_name[n]
        dv=abs(r['volume_mm3']-p['volume_mm3'])
        dc=float(np.linalg.norm(np.subtract(r['com_mm'],p['com_mm'])))
        require(dc<.03 and dv<.005001+1e-5*r['volume_mm3'],f"{n} CAD/STEP mismatch {dv} mm³ {dc} mm")
        max_dc=max(max_dc,(dc,n));max_dv=max(max_dv,(dv,n))
    require(sha(record)==sm and sha(step)==ss,"STEP or manifest mutated while reading")
    receipt=dict(source_manifest=rel(record),source_manifest_sha256=sm,source_step=rel(step),
                 source_step_sha256=ss,script_sha256=sha(__file__),integration_tolerance=1e-8,
                 max_centroid_delta_mm=max_dc,max_volume_delta_mm3=max_dv,parts=native)
    out.parent.mkdir(exist_ok=True,parents=True)
    dump(out,receipt)
    print(max_dc,max_dv,sha(out),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=FRAME)
    parser.add_argument("--step",type=Path)
    parser.add_argument("--out",type=Path,default=WORK/'frame_native.json')
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    run(args.source,args.step or args.source/read(args.source/'manifest.json')['step_file'],args.out,args.workers)

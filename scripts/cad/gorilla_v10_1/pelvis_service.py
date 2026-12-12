"""One-pose, unloaded workshop service geometry for V10.1.

Use --step <new posed STEP> --manifest <its placed manifest> for whole-robot
validation. Default overlays the new pelvic kit onto frozen V10 Frame only.
All distances below in mm. Never feed workshop supports into a running robot.
"""
from pathlib import Path
import argparse, itertools, json, math, sys
from collections import Counter
import numpy as np
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from pelvis import *
sys.path.insert(0,str(ROOT/'scripts/diagnostics'))
import gorilla_v10_occt as check

FRAME = ROOT/'robots/gorilla_v0_2/cad/exports/v10_frame/gorilla_frame.step'
MANIFEST = W/'frame_review/complete/manifest.json'
MODULE = H/'parts/pelvis'
index=json.loads((MODULE/'index.json').read_text())
tol=2.e-5


def apply(obj,m):
    tr=gp_Trsf()
    tr.SetValues(*m[:3,:].ravel().tolist())
    return bd.Compound.cast(obj.wrapped.Moved(TopLoc_Location(tr)))


def bound(obj):
    b=Bnd_Box()
    BRepBndLib.AddOptimal_s(obj.wrapped,b,False,True)
    return np.array(b.Get()).reshape((2,3))


def import_model(args):
    module_hash=hashfile(MODULE/'index.json')
    manifest_hash=hashfile(args.manifest)
    record=json.loads(args.manifest.read_text())
    r={p['name']:p for p in record['parts']}
    f=hashfile(args.step)
    if args.step==FRAME:
        assert f==json.loads((W/'frame_review/check.json').read_text())['source_sha256']['gorilla_v10.step']
    assembly=bd.import_step(args.step)
    q=np.linalg.inv(np.array(record['metadata']['stance']['world_transforms_mm']['root']))
    parts={o.label:apply(o,q) for o in assembly.children}
    assert len(parts)==len(r)==len(assembly.children) and set(parts)==set(r)
    if args.step==FRAME:
        for n in index['removed']:parts.pop(n)
        for n,mod in index['modules'].items():
            file=MODULE/(n+'.brep')
            assert hashfile(file)==mod['h1']['brep_sha256']
            parts[n]=bd.import_brep(file)
    else:
        assert record['metadata']['hardware']['pelvis']['source']==module_hash
        assert not set(index['removed']).intersection(parts)
        for n,mod in index['modules'].items():
            assert n in parts
            assert np.max(abs(bound(parts[n])-np.array(mod['bbox_mm']))) < .01,n
            assert abs(props(parts[n])[0] / mod['volume_mm3']-1.) < 1.e-4,n
    boxes={n:bound(p) for n,p in parts.items()}
    assert f==hashfile(args.step)
    assert manifest_hash==hashfile(args.manifest) and module_hash==hashfile(MODULE/'index.json')
    return parts,boxes,q,dict(step_sha256=f,manifest_sha256=manifest_hash,
                              module_sha256=module_hash,
                              source=('V10 Frame plus pelvis only' if args.step==FRAME else 'native placed V10.1 STEP'),
                              robot_parts=len(parts),unpose_to_workshop=q)


def inter(a,b):
    return np.minimum(a[1],b[1])-np.maximum(a[0],b[0])


def common(a,b):
    check.SHAPES[:]=[a.wrapped,b.wrapped]
    r=check.common((0,1))
    if r.get('error') or r.get('negative_fragments_mm3'):raise RuntimeError(r)
    return r.get('common_mm3',0.)


def gap(a,b):
    g=BRepExtrema_DistShapeShape(a.wrapped,b.wrapped)
    assert g.IsDone()
    return g.Value()


def static(parts,boxes):
    rows=[];names=set(index['modules'])
    for n,r in itertools.combinations(parts,2):
        if not (n in names or r in names) or np.any(inter(boxes[n],boxes[r]) < -tol):continue
        v=common(parts[n],parts[r])
        rows.append([n,r,v])
        if v>1.e-6:print('interference',n,r,round(v,5),flush=True)
    return dict(pairs=len(rows),total_named=len(names)*(2*len(parts)-len(names)-1)//2,rows=rows,
                positive=[x for x in rows if x[2]>1.e-6])


def run(args):
    parts,boxes,q,report=import_model(args)
    print(report['source'],len(parts),'AABB obtained',flush=True)
    report['static']=static(parts,boxes)
    print('static',report['static']['pairs'],report['static']['positive'],flush=True)
    dump(args.out,report)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--step',type=Path,default=FRAME)
    ap.add_argument('--manifest',type=Path,default=MANIFEST)
    ap.add_argument('--out',type=Path,default=WORK/'service.json')
    run(ap.parse_args())

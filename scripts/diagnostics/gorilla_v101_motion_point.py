"""Independent witness against kernel zero-volume decisions on the yaw shoulder."""
from pathlib import Path
import argparse
import numpy as np
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN,TopAbs_OUT,TopAbs_ON
from gorilla_v101_motion_native import H, read, save, sha, ck, bd


def test(obj,q):
    b=bd.Compound.cast(obj)
    assert len(b.solids())==1
    point=gp_Pnt(*q)
    c=BRepClass3d_SolidClassifier(b.solids()[0].wrapped)
    c.Perform(point,1.e-6)
    status={TopAbs_IN:'inside',TopAbs_OUT:'outside',TopAbs_ON:'surface'}.get(c.State(),'unknown')
    v=BRepBuilderAPI_MakeVertex(point).Vertex()
    distances=[]
    for shell in b.shells():
        dist=BRepExtrema_DistShapeShape(v,shell.wrapped)
        assert dist.IsDone()
        distances.append(dist.Value())
    assert len(distances)>0
    return dict(status=status,nearest_shell_mm=min(distances))


def run(root,step):
    report=dict(script=sha(Path(__file__)),files={},cases=[])
    if step:
        posed=root/'posed'
        mf=read(posed/'manifest.json')
        tr=np.array(mf['metadata']['stance']['world_transforms_mm']['arm'])
        assert mf['metadata']['source_manifest_sha256']==sha(root/'neutral/manifest.json')
        sp=posed/mf['step_file']
        report['files'][sp.name]=sha(sp)
        shapes={o.label:o.wrapped for o in bd.import_step(sp).children}
        assert len(shapes)==len(mf['parts'])
    else:
        tr=np.eye(4)
    for side,sign in [('R',1),('L',-1)]:
        names=['shoulder_yaw_drum_'+side,'humerus_outer_cortical_bone_'+side]
        q0=[481.01*sign,-122.,1818.06]
        q=(tr@np.r_[q0,1.])[:3]
        ck.SHAPES.clear()
        hits={}
        for n in names:
            if step:
                obj=shapes[n]
            else:
                p=root/'neutral/native'/(n+'.brep')
                report['files'][p.name]=sha(p)
                obj=bd.import_brep(p).wrapped
            ck.SHAPES.append(obj)
            hits[n]=test(obj,q)
        common=ck.common((0,1))
        pair_hit=all(t['status']=='inside'for t in hits.values())
        r=dict(side=side,neutral_mm=q0,point_mm=q,parts=hits,common=common,both_inside=pair_hit)
        print(r,flush=True)
        report['cases'].append(r)
    filename='point_step.json'if step else 'point_brep.json'
    save(root/'motion_work'/filename,report)
    return int(any(r['both_inside']for r in report['cases']))


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--root',type=Path,default=H)
    cli.add_argument('--step',action='store_true')
    a=cli.parse_args()
    raise SystemExit(run(a.root,a.step))

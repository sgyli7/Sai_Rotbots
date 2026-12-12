"""Reopen local BREP seats. Verify both interfaces and exact OCC intersections
for every nearby field part. Exclude no intended mating face.
"""
from rib_fit import *
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
import itertools
from multiprocessing import get_context
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
def apply(obj,T):
    tr=gp_Trsf()
    tr.SetValues(*T[:3,:].ravel().tolist())
    return bd.Compound.cast(obj.wrapped.Moved(TopLoc_Location(tr)))

def check(pair):
    a,b=pair
    left=parts[a]
    right=parts[b] if b in parts else source(b)
    op=BRepAlgoAPI_Common(left.wrapped,right.wrapped)
    assert op.IsDone(),pair
    p=GProp_GProps()
    BRepGProp.VolumeProperties_s(op.Shape(),p)
    v=p.Mass()
    d=None
    if b in kit['extra']['interfaces'][a]:
        q=BRepExtrema_DistShapeShape(left.wrapped,right.wrapped)
        assert q.IsDone(),pair
        d=q.Value()
    rec=dict(pair=pair,volume_mm3=v,gap_mm=d)
    if abs(v)>1.e-6 or (d or 0.)>.0001:print('check',rec,flush=True)
    return rec

if __name__=='__main__':
    kit=json.loads((DEST/'index.json').read_text())
    assert kit['extra']['field_sha256']==hashfile(FIELD/'manifest.json')
    parts={};boxes={};poses=REF['metadata']['stance']['world_transforms_mm']
    for n,r in kit['modules'].items():
        f=DEST/(n+'.brep')
        assert hashfile(f)==r['h1']['brep_sha256']
        parts[n]=bd.import_brep(f)
        assert parts[n].is_valid and len(parts[n].solids())==1
        s=apply(parts[n],np.asarray(poses[frame_tag(r)]))
        b=s.bounding_box()
        boxes[n]=np.array([list(b.min),list(b.max)])
    other={n:np.array(r['bbox_mm'])for n,r in ROWS.items()}
    todo=[]
    for n,(a,b) in boxes.items():
        for k,(u,v)in {**other,**boxes}.items():
            if n==k or (k,n)in todo or np.any(np.minimum(b,v)<np.maximum(a,u)-.4):continue
            if k not in boxes:
                assert frame_tag(ROWS[k])=='root',(n,k,frame_tag(ROWS[k]))
            todo.append((n,k))
    print('near',len(todo),sorted({b for a,b in todo}),flush=True)
    with get_context('fork').Pool(5)as p:
        records=p.map(check,todo,chunksize=1)
    contact=[r for r in records if r['gap_mm'] is not None]
    assert len(contact)==len(parts)*2
    faults=[r for r in records if abs(r['volume_mm3'])>1.e-6 or (r['gap_mm'] or 0.)>.0001]
    dump(DEST/'contact.json',dict(index_sha256=hashfile(DEST/'index.json'),tests=len(records),contacts=len(contact),
          faults=faults,probes=records,scope=__doc__))
    print('result',len(records),len(contact),len(faults))

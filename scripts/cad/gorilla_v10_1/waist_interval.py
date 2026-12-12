"""Between-grid lower distances on the tested rigid mesh pairs only.
Moving any point by at most d cannot reduce its set-to-set distance by more than d.
This result has no CAD tolerance, thermal or elastic deformation credit.
"""
from pathlib import Path
import math, json, hashlib
import numpy as np
H=Path(__file__).resolve().parents[3]/'artifacts/gorilla_v0_2/v10_1'
OUT=H/'waist_work'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def at_radius(bounds,center,axis):
    lo,hi=np.asarray(bounds)
    return float(np.linalg.norm(np.delete(np.maximum(abs(lo-center),abs(hi-center)),axis)))
def run():
    data=read(OUT/'sweep.json')
    reg=H/'parts/waist_fit/index.json'
    assert data['kit']==sha(reg)
    rows=read(reg)['modules']
    summary={}
    for frame,axis,c in [('pelvis',2,[0,-30,1455]),('torso',0,[0,-30,1520])]:
        test=data['checks'][frame];lo,hi,step=test['range_deg']
        assert not test['suspect']
        assert set(test['closest'])==set(rows)
        metrics={}
        for key,row in rows.items():
            R=at_radius(row['bbox_mm'],np.asarray(c),axis)+.001
            offset=2*R*math.sin(math.radians(step)/4)
            d,q,other=test['closest'][key]
            # One micron numerical allowance. No deduction claimed for
            # CAD tessellation error, thread tolerances or physical flex.
            gap=d-offset-.001
            assert gap>0,(frame,key,gap)
            metrics[key]=dict(maximum_bbox_radius_mm=R,between_sample_motion_mm=offset,sampled_mm=d,mesh_bound_mm=gap,nearest=other,at_deg=q)
        summary[frame]=dict(minimum_mesh_bound_mm=min(g['mesh_bound_mm']for g in metrics.values()),
                            range_deg=[lo,hi,step],occurrences=metrics)
    dump=dict(script=sha(Path(__file__)),mesh_grid=sha(OUT/'sweep.json'),kit=data['kit'],checks=summary,
              limits='Only waist_fit versus the same fixed comparator meshes included in sweep.json. Nearest sample angular deviation is at most 0.25 degrees. No certified machining tolerances, no external limb checks, no compliance.',
              scope='mesh separation lower bound after 0.001 mm numerical allowance',certified_hardware=False)
    (OUT/'interval.json').write_text(json.dumps(dump,indent=2,allow_nan=False)+'\n')
    print({k:v['minimum_mesh_bound_mm']for k,v in summary.items()})
if __name__=='__main__':run()

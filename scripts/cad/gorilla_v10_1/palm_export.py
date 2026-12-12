"""Export the added and modified mechanical parts as independent, named STEP solids.
The vendor-derived finger meshes stay in GLB. No faceted solids are substituted.
"""
from pathlib import Path
import json
import numpy as np
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
from OCP.BRepCheck import BRepCheck_Analyzer
from hand_trial import H,arms,hashfile,dump
from v101_kit import bd,one,props,mirror_x
ROOT=Path(__file__).resolve().parents[3]
OUTPUT=ROOT/'robots/gorilla_v0_2/cad/exports/v10_1_hands'
SRC=H/'hand5/fit'

def moved(s,t):
    g=gp_Trsf()
    g.SetValues(*t[:3].ravel().tolist())
    return one(bd.Compound.cast(s.wrapped.Moved(TopLoc_Location(g))))

def export(path,curve=False):
    doc=json.loads((SRC/'manifest.json').read_bytes())
    tf={k:np.array(v) for k,v in doc['metadata']['stance']['world_transforms_mm'].items()}
    keep={p['name']:p for p in doc['parts']}
    parts=[]; expected={}; bounds_review={}
    def append(n,s):
        assert n not in expected
        r=keep[n]
        s.label=n;s.color=bd.Color(*r['rgba'])
        v,c=props(s)
        a=s.bounding_box()
        bounds=np.array([list(a.min),list(a.max)])
        delta=float(np.max(abs(bounds-r['bbox_mm'])))
        if delta>.4:
            # OCCT's conservative box includes untrimmed spline extrema. Locate
            # actual face samples/extrema by independent fine triangulation.
            from OCP.BRepTools import BRepTools
            BRepTools.Clean_s(s.wrapped)
            pts,_=s.tessellate(.008,.04)
            xyz=np.array([list(u)for u in pts])
            db=float(np.max(np.abs(np.array([xyz.min(0),xyz.max(0)])-r['bbox_mm'])))
            bounds_review[n]={'conservative_bound_delta_mm':delta,'resampled_delta_mm':db}
            print(n,bounds_review[n],flush=True)
            if db>.4:raise RuntimeError(('sampled bounds',n,db))
        parts.append(s)
        expected[n]=[v,c]
    for kit in ['wrist_forearm','hatch_upper','hatch_forearm','hatch_thigh']+(['femoral_curve','pelvis_curve'] if curve else []):
        if curve and kit.startswith('hatch_'):kit+='_curve'
        d=H/'parts'/kit
        assert hashfile(d/'index.json')==doc['metadata']['details'][kit]['sha256']
        for n,r in json.loads((d/'index.json').read_bytes())['modules'].items():
            f=d/(n+'.brep')
            assert hashfile(f)==r['h1']['brep_sha256']
            append(n,moved(bd.import_brep(f),tf['root' if kit.startswith('pelvis') else 'thigh' if kit.startswith(('hatch_thigh','femoral')) else 'arm']))
    for n in doc['metadata']['details']['wrist_trial']['components']:
        obj=bd.import_brep(SRC/'native'/(n+'.brep'))
        for s in 'RL':
            append('dg_'+n+'_'+s,moved(obj if s=='R' else mirror_x(obj),tf['arm']@arms(s)))
    bd.export_step(bd.Compound(label='Gorilla V10.1 service and wrist additions only',children=parts),path)
    disk=bd.import_step(path)
    assert len(disk.children)==len(expected)
    assert set(x.label for x in disk.children)==set(expected)
    errors={}
    for s in disk.children:
        assert len(s.solids())==1 and BRepCheck_Analyzer(s.wrapped).IsValid(),s.label
        v,c=props(s)
        ve,ce=expected[s.label]
        rel=abs(v-ve)/ve
        dc=np.linalg.norm(np.subtract(c,ce))
        assert rel<1e-5 and dc<.03,(s.label,rel,dc)
        errors[s.label]=dict(volume_mm3=v,centroid_mm=c,volume_rel=rel,com_error_mm=dc)
    dump(path.with_suffix('.json'),dict(sha256=hashfile(path),manifest=hashfile(SRC/'manifest.json'),
        parts=errors,bounds_review=bounds_review,count=len(parts),scope='Only the wrist castings, replacement bones, grilles and detachable service sets, assembly coordinates mm. Vendor-derived mesh hands and unmodified parent parts excluded.'))
    print('STEP native parts',len(parts))
if __name__=='__main__':
    import sys
    curve='--curve' in sys.argv
    if curve:SRC=H/'hand5/curve'
    export(OUTPUT/('fitted_service.step' if curve else 'wrist_service.step'),curve)

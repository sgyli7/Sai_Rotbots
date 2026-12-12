"""Recompute six air volumes on complete merged geometry, with negative controls."""
from air import *
import gorilla_v10_flush_cooling as fc
import gorilla_v10_occt as ck
import argparse
import os
from concurrent.futures import ProcessPoolExecutor
import multiprocessing as mp
from scipy.spatial.transform import Rotation
import shutil

def overlay(out,coolant):
    data=json.loads((SRC/'manifest.json').read_text())
    rows={r['name']:r for r in data['parts']}
    edits={}
    for kit in (DIR,coolant):
        d=json.loads((kit/'index.json').read_text())
        for n in d['removed']:rows.pop(n,None)
        for n,r in d['modules'].items():
            assert n not in edits,n
            rows[n]=r;edits[n]=kit
    out.mkdir(exist_ok=True,parents=True)
    (out/'meshes').mkdir(exist_ok=True)
    for n,r in rows.items():
        path=edits[n]/(n+'.stl')if n in edits else SRC/r['mesh_stl']
        dest=out/r['mesh_stl']
        if not dest.exists() or hashfile(path)!=hashfile(dest):
            shutil.copyfile(path,dest)
    data['parts']=list(rows.values())
    dump(out/'manifest.json',data)
    return rows,edits

def static(rows,edits):
    names=list(rows);ids={n:i for i,n in enumerate(names)}
    ck.SHAPES=[None]*len(names)
    pairs=[]
    for n,k in edits.items():
        if k!=DIR:continue
        lo,hi=np.array(rows[n]['bbox_mm'])
        for m,r in rows.items():
            if edits.get(m)==DIR and m<=n:continue
            a,b=np.array(r['bbox_mm'])
            if np.min(np.minimum(b,hi)-np.maximum(a,lo))<-.00001:continue
            for key in (m,n):
                i=ids[key]
                if ck.SHAPES[i]is None:
                    ck.SHAPES[i]=one(bd.import_brep(edits.get(key,SRC/'native')/(key+'.brep'))).wrapped
            pairs.append((ids[n],ids[m]))
    print('checking',len(pairs),flush=True)
    failures=[]
    with ProcessPoolExecutor(3,mp_context=mp.get_context('fork'))as pool:
        for (i,j),r in zip(pairs,pool.map(ck.common,pairs)):
            if r.get('common_mm3',0)>1.e-4 or 'negative_fragments_mm3'in r or 'error'in r:
                rec=dict(a=names[i],b=names[j],**r);failures.append(rec);print(rec,flush=True)
    return dict(pairs=len(pairs),failures=failures,inputs={d.name:hashfile(d/'index.json') for d in set(edits.values())})

def inspect(source,out):
    probes=fc.passages()
    result=fc.audit(source,probes)
    report=dict(assemblies=dict(single=result),inputs=dict(source=hashfile(source/'manifest.json'),
       air=hashfile(DIR/'index.json'),checker=hashfile(Path(__file__)),probe=hashfile(Path(fc.__file__))))
    dump(out/'connectivity.json',report)
    return report

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--coolant',type=Path,default=H/'parts/coolant')
    a.add_argument('--source',type=Path)
    a.add_argument('--out',type=Path,default=OUT)
    q=a.parse_args();q.out.mkdir(exist_ok=True,parents=True)
    if q.source is None:
        q.source=q.out/'assembly'
        rows,edits=overlay(q.source,q.coolant)
        dump(q.out/'static.json',static(rows,edits))
    data=inspect(q.source,q.out)
    print('connected',data['assemblies']['single']['all_routes_contiguous'])

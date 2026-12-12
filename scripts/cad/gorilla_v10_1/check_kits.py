"""Non-destructive neutral BREP delta audit. Calls every candidate involving an edited object."""
from parent_cache import *
import argparse,multiprocessing as mp,itertools
import gorilla_v10_occt as ck
def run(keys,dest,workers,only):
    allrows=dict(OLDPART);edited={}
    for key in keys:
        d=H/'parts'/key
        pkg=json.loads((d/'index.json').read_text())
        for n in pkg['removed']:del allrows[n]
        for n,row in pkg['modules'].items():
            if n in edited: raise KeyError(n)
            allrows[n]=row
            edited[n]=d/(n+'.brep')
    names=list(allrows)
    load={};adj={};pairs=[]
    for n in edited:
        if only=='R'and n.endswith('_L'):continue
        row=allrows[n]; b=np.array(row['bbox_mm'])
        for m,r in allrows.items():
            if m==n or (m,n)in adj:continue
            u=np.array(r['bbox_mm'])
            if np.any(np.minimum(b[1],u[1])<np.maximum(b[0],u[0])-.05):continue
            adj[n,m]=1
            for key in [n,m]:
                if key not in load:
                    obj=bd.import_brep(edited[key]) if key in edited else parent(key)
                    load[key]=len(ck.SHAPES)
                    ck.SHAPES.append(obj.wrapped)
            pairs.append((load[n],load[m]))
    ids=list(load)
    print('narrow',len(pairs),len(ids),flush=True)
    records=[]
    with mp.get_context('fork').Pool(workers)as pool:
        for i,j in zip(pairs,pool.imap(ck.common,pairs,chunksize=4)):
            if j:
                r=dict(pair=[ids[h] for h in i],**j)
                records.append(r);print(r,flush=True)
    fails=[r for r in records if r.get('common_mm3',0)>0.02 or r.get('negative_fragments_mm3') or r.get('error')]
    dump(dest,dict(keys=keys,side=only,pair_count=len(pairs),narrow_reports=records,failures=fails))
    return len(fails)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--kits',nargs='+',required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=5)
    p.add_argument('--side',default='all')
    a=p.parse_args()
    raise SystemExit(1 if run(a.kits,a.out,a.workers,a.side)else 0)

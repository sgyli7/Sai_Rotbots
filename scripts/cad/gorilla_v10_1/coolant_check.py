"""Non-destructive C assembly delta audit, no clipping operations."""
from coolant_tools import *
import gorilla_v10_occt as ck
from multiprocessing import get_context

def run(tag,keys):
    replaced={};rows=dict(P);raw={}
    for key in keys:
        folder=W/key
        if not (folder/'index.json').exists():folder=H/'parts'/key
        pkg=json.loads((folder/'index.json').read_text());raw[key]=hashfile(folder/'index.json')
        for n in pkg['removed']:rows.pop(n,None)
        for n,r in pkg['modules'].items():
            if n in replaced:
                # The touch kit is followed by its revised seat and backrest.
                assert key=='touch_fix' and replaced[n].parent.name=='touch' and n=='torso_dorsal_service_hatch'
            replaced[n]=folder/(n+'.brep');rows[n]=r
    jobs=[];names=[];indices={};b={n:np.asarray(p['bbox_mm'])for n,p in rows.items()}
    for n in replaced:
        lo,hi=b[n]
        for m,(a,c) in b.items():
            if m==n or (m in replaced and m<n):continue
            if np.any(np.maximum(lo,a)>np.minimum(hi,c)+.015):continue
            for v in [n,m]:
                if v not in indices:indices[v]=len(names);names.append(v)
            jobs.append((indices[n],indices[m]))
    print(len(jobs),'pairs',len(names),'bodies',flush=True)
    ck.SHAPES[:]=[(bd.import_brep(replaced[n]) if n in replaced else source(n)).wrapped for n in names]
    reports=[]
    with get_context('fork').Pool(5)as pool:
        for (i,j),r in zip(jobs,pool.imap(ck.common,jobs)):
            if r:print(names[i],names[j],r,flush=True)
            reports.append(dict(pair=[names[i],names[j]],**r))
    dump(W/(tag+'.json'),dict(parent=hashfile(SRC/'manifest.json'),kits=raw,pairs=reports))
if __name__=='__main__':run(sys.argv[1],sys.argv[2:])

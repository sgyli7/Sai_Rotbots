"""Cross-check changed rotary parts against neutral and selected posed solids."""
from v101_kit import *
from parent_cache import parent
from itertools import product
from concurrent.futures import ProcessPoolExecutor
import multiprocessing as mp
import argparse
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from gorilla_v10_forward_pose import frame_tag,solve
import gorilla_v10_occt as ck
from functools import lru_cache

def run(kits,workers=4):
    rows=dict(OLDPART); edited={};sources={}
    for key in kits:
        d=H/'parts'/key
        if not (d/'index.json').exists():raise FileNotFoundError(d)
        sources[key]=hashfile(d/'index.json')
        kit=json.loads((d/'index.json').read_text())
        for n in kit['removed']: rows.pop(n,None)
        for n,r in kit['modules'].items():
            if n in edited: raise ValueError(n)
            rows[n]=r;edited[n]=d/(n+'.brep')
    names=list(rows)
    tags=np.array([frame_tag(r)for r in rows.values()])
    active=np.array([n in edited and edited[n].parent.name=='rotary' for n in names])
    ii,jj=np.triu_indices(len(names),1)
    choose=active[ii]|active[jj]
    ii=ii[choose];jj=jj[choose]
    corners=np.array([list(product(*np.array(p['bbox_mm']).T)) for p in rows.values()])
    def common(k,angles):
        if k==0:points=corners
        else:
            _,matrices,_=solve(rows,*angles)
            M=np.array([matrices[t]for t in tags])
            points=corners@M[:,:3,:3].transpose(0,2,1)+M[:,None,:3,3]
        lo,hi=points.min(axis=1),points.max(axis=1)
        keep=(np.minimum(hi[ii],hi[jj])>=np.maximum(lo[ii],lo[jj])-1.e-5).all(axis=1)
        if k:keep&=tags[ii]!=tags[jj]
        i,j=ii[keep],jj[keep];pairs=list(zip(i.tolist(),j.tolist()))
        ck.SHAPES=[None]*len(names)
        for x in set(i.tolist()+j.tolist()):
            n=names[x]
            ob=bd.import_brep(edited[n])if n in edited else parent(n)
            if k:
                tr=gp_Trsf();tr.SetValues(*matrices[tags[x]][:3,:].ravel().tolist())
                ob=bd.Compound.cast(ob.wrapped.Moved(TopLoc_Location(tr)))
            ck.SHAPES[x]=ob.wrapped
        print('Checking',angles,len(pairs),'pairs',flush=True)
        bad=[]
        with ProcessPoolExecutor(workers,mp_context=mp.get_context('fork'))as pool:
            for (a,b),res in zip(pairs,pool.map(ck.common,pairs,chunksize=4)):
                if res.get('common_mm3',0)>1.e-4 or 'negative_fragments_mm3'in res or 'error'in res:
                    entry=dict(a=names[a],b=names[b],**res);bad.append(entry);print(entry,flush=True)
        return dict(angles=angles,count=len(pairs),errors=bad)
    report=dict(source=sources,threshold_mm3=.0001,poses=[])
    for k,q in enumerate(([0,0,0,0],[-44,21.8,8,-2],[-75.55,36.332,3,10])):
        report['poses'].append(common(k,q))
    assert sources=={s:hashfile(H/'parts'/s/'index.json') for s in kits}
    report['passed']=not any(r['errors']for r in report['poses'])
    report['scope']='All rotary kit parts against parent plus named kits. Neutral all pairs, then only pairs with relative motion at two selected coupled poses. No tolerance, wiring, service motion, contact, loaded deflection or strength verdict.'
    dump(H/'rotary_work'/('check_'+'_'.join(kits)+'.json'),report)
    if not report['passed']:raise SystemExit(1)
if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--kits',nargs='+',default=['rotary'])
    args.add_argument('--workers',type=int,default=3)
    a=args.parse_args();run(a.kits,a.workers)

"""Static check against actual selected Field kit shapes in the displayed pose."""
from shoulder_fit import *
from gorilla_v101_motion_native import exact, ck, move
from gorilla_v10_forward_pose import frame_tag
from multiprocessing import get_context
from itertools import combinations
def setup(tag):
    root=OUT/tag
    pkg=json.loads((root/'index.json').read_text())
    data=json.loads((FIELD/'manifest.json').read_text())
    tf={k:np.asarray(v)for k,v in data['metadata']['stance']['world_transforms_mm'].items()}
    edited=pkg['modules']
    rows={r['name']:r for r in data['parts']}
    paths={}
    bounds={}
    for n,r in rows.items():
        paths[n]=SRC/'native'/(n+'.brep')
        if n in edited:
            paths[n]=root/(n+'.brep')
            lo,hi=bd.import_brep(paths[n]).bounding_box().min,bd.import_brep(paths[n]).bounding_box().max
            R=tf[frame_tag(r)];xyz=np.array([R@np.r_[x,y,z,1.] for x in [lo.X,hi.X]for y in [lo.Y,hi.Y]for z in [lo.Z,hi.Z]])[:,:3]
            bounds[n]=np.array([xyz.min(0),xyz.max(0)])
        else:
            bounds[n]=np.asarray(r['bbox_mm'])
            owner=r.get('h1',{}).get('kit','')
            cand=H/'parts'/owner/(n+'.brep')
            if owner and cand.exists() and hashfile(cand)==r.get('h1',{}).get('brep_sha256'):paths[n]=cand
    return rows,edited,bounds,paths,tf

def run(tag):
    rows,edited,bounds,paths,tf=setup(tag)
    jobs=[];names=[];indices={};data=[]
    for n in edited:
        lo,hi=bounds[n]
        for m,(a,b)in bounds.items():
            if m==n or (m in edited and m<n) or np.any(np.maximum(lo,a)>np.minimum(hi,b)+.025):continue
            for key in [n,m]:
                if key not in indices:indices[key]=len(names);names.append(key)
            jobs.append((indices[n],indices[m],np.eye(4)[:3],False))
    print(len(jobs),'pairs',len(names),'bodies',flush=True)
    ck.SHAPES[:]=[move(bd.import_brep(paths[k]).wrapped,tf[frame_tag(rows[k])])for k in names]
    with get_context('fork').Pool(4)as pool:
        for (i,j,t,w),res in zip(jobs,pool.imap(exact,jobs)):
            a,b=names[i],names[j]
            if res:print(a,b,res,flush=True)
            data.append(dict(pair=[a,b],**res))
    dump(OUT/tag/'static.json',dict(edges=data,source=hashfile(FIELD/'manifest.json'),kit=hashfile(OUT/tag/'index.json')))
if __name__=='__main__':run(sys.argv[1])

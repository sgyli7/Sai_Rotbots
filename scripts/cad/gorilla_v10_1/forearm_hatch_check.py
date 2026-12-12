from forearm_hatch import *
import gorilla_v10_occt as ck
from concurrent.futures import ProcessPoolExecutor
import multiprocessing as mp
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from functools import lru_cache
import sys
from scipy.spatial.transform import Rotation
from itertools import product
from gorilla_v10_1.frames import body_for

DIR=OUT/'variant' if __import__('os').getenv('FORE_TEST') else H/'parts/hatch_forearm'
NEW=json.loads((DIR/'index.json').read_text())['modules']
old={p['name']:p for p in json.loads((SRC/'manifest.json').read_text())['parts']}
allparts={**old,**NEW}

@lru_cache(None)
def solid(n):
    return one(bd.import_brep((DIR if n in NEW else SRC/'native')/(n+'.brep')))

def static():
    names=list(allparts)
    indices={n:i for i,n in enumerate(names)}
    ck.SHAPES=[None]*len(names)
    pairs=[]
    for a in NEW:
        A=np.array(allparts[a]['bbox_mm'])
        for b in allparts:
            if b in NEW and a>=b:continue
            B=np.array(allparts[b]['bbox_mm'])
            if np.min(np.minimum(A[1],B[1])-np.maximum(A[0],B[0]))<-.01:continue
            for n in (a,b):ck.SHAPES[indices[n]]=solid(n).wrapped
            pairs.append((indices[a],indices[b]))
    print(len(pairs),'pairs',flush=True)
    data=[]
    with ProcessPoolExecutor(4,mp_context=mp.get_context('fork'))as pool:
        for (i,j),r in zip(pairs,pool.map(ck.common,pairs)):
            if r.get('common_mm3',0)>1.e-4 or 'negative_fragments_mm3'in r or 'error'in r:
                rec=dict(a=names[i],b=names[j],**r)
                data.append(rec);print(rec,flush=True)
    contacts={}
    for side in ['R','L']:
        for i in range(3):
            a=f'forearm_service_foot_{i}_'+side
            b='forearm_outer_cortical_bone_'+side
            c='forearm_service_bridge_'+side
            d=f'forearm_service_cap_{i}_'+side
            for x,y in [(a,b),(a,c),(a,d),(c,d)]:
                dist=BRepExtrema_DistShapeShape(solid(x).wrapped,solid(y).wrapped)
                contacts[x+' / '+y]=dist.Value()
                if dist.Value()>.0001:print('gap',x,y,dist.Value())
    dump(OUT/'static.json',dict(index_sha256=hashfile(DIR/'index.json'),source=hashfile(SRC/'manifest.json'),count=len(pairs),errors=data,gaps=contacts))
    print('done',len(data),flush=True)

if __name__=='__main__': static()

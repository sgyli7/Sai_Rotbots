"""Flag volumetric intersections at custom hand interfaces independently of FCL contacts."""
from pathlib import Path
import json,itertools,sys
import numpy as np
import manifold3d as md
import trimesh
import build123d as bd
from v101_kit import hashfile,dump
from gorilla_v10_occt import common
import gorilla_v10_occt as ck
def run(path,side):
    src=path/'manifest.json'
    parts={i['name'][3:-2]:i for i in json.loads(src.read_bytes())['parts']if i['name'].startswith('dg_')and i['name'].endswith('_'+side)}
    objects={};bounds={};native={};open_parts=[]
    for n,r in parts.items():
        b=path/'native'/(n+'.brep')
        if b.exists():native[n]=bd.import_brep(b)
        g=trimesh.load_mesh(path/r['mesh_stl'])
        bounds[n]=g.bounds
        m=md.Manifold(md.Mesh64(np.array(g.vertices,dtype='float64'),np.array(g.faces,dtype='uint64')))
        if m.status()!=md.Error.NoError:open_parts.append(n)
        else:objects[n]=m
    overlap=[];tested=0;unknown=[]
    for a,b in itertools.combinations(parts,2):
        v=np.minimum(bounds[a][1],bounds[b][1])-np.maximum(bounds[a][0],bounds[b][0])
        if min(v)<-.0001:continue
        tested+=1
        if a in native and b in native:
            ck.SHAPES=[native[a].wrapped,native[b].wrapped]
            result=common((0,1))
            if result:overlap.append(dict(pair=[a,b],rep='native',result=result))
        elif a in objects and b in objects:
            vol=(objects[a]^objects[b]).volume()
            if vol>.02:overlap.append(dict(pair=[a,b],rep='mesh',volume=vol))
        else:unknown.append([a,b])
    o=dict(source=hashfile(src),side=side,native_count=len(native),tested=tested,unknown=unknown,overlap=overlap,open_parts=open_parts)
    dump(path/('audit_'+side+'.json'),o)
    print(path,side,tested,len(unknown),len(overlap),open_parts,overlap[:12],flush=True)
if __name__=='__main__':
    for s in sys.argv[1:]:
        for side in 'RL':run(Path(s),side)

"""Orthographic approach test: what fraction of the linkage is recessed?
For each ray hitting the selected mechanism, compare its outermost point to the
outermost cortical bone along the same ray. Tested on right arm and left arm.
These numbers do not predict impact loads, debris ingress or off-pose coverage.
"""
import numpy as np
import trimesh, argparse,json
from gorilla_v10_idle_scene import W,sha,Path
GROUPS={'upper':('humerus_elbow_pushrod','elbow_pushrod_pin','humerus_elbow_motor_crank','elbow_amber_bellcrank'),
        'lower':('forearm_wrist_pitch_pushrod','forearm_wrist_grasp_pushrod','forearm_tendon_pin','forearm_wrist_pitch_amber_crank','forearm_wrist_grasp_crank')}

def zbuf(tri,step):
    depth=np.full((int(1400/step)+1,int(1200/step)+1),-np.inf)
    x,y,z = [tri[:,:,i] for i in range(3)]
    x=(x+700)/step-.43;y=(y-800)/step-.32
    lo=np.stack((np.ceil(x.min(1)),np.ceil(y.min(1))),1).astype(int)
    hi=np.stack((np.floor(x.max(1)),np.floor(y.max(1))),1).astype(int)
    lo=np.maximum(lo,0);hi=np.minimum(hi,np.array(depth.shape)-1)
    sizes=(hi-lo+1).clip(min=0)
    weights=sizes.prod(axis=1)
    for indices in np.array_split(np.arange(len(tri)),max(1,int(sum(weights)//200000))):
        counts=weights[indices]; idx=np.repeat(indices,counts)
        if not len(idx):continue
        pos=np.arange(len(idx))-np.repeat(np.cumsum(counts)-counts,counts)
        i=lo[idx,0]+pos//sizes[idx,1];j=lo[idx,1]+pos%sizes[idx,1]
        a=x[idx,1]-x[idx,0];b=x[idx,2]-x[idx,0];c=y[idx,1]-y[idx,0];d=y[idx,2]-y[idx,0]
        area=a*d-b*c
        du=i-x[idx,0];dv=j-y[idx,0]
        with np.errstate(divide='ignore',invalid='ignore'):
            m=(du*d-dv*b)/area;n=(dv*a-du*c)/area
        with np.errstate(invalid="ignore"):keep=(m>=0)&(n>=0)&(m+n<=1)&(abs(area)>1e-10)
        k=idx[keep]
        q=z[k,0]+m[keep]*(z[k,1]-z[k,0])+n[keep]*(z[k,2]-z[k,0])
        np.maximum.at(depth,(i[keep],j[keep]),q)
    return depth

def check(folder,step):
    doc=json.loads((folder/'manifest.json').read_text())
    out=dict(sha=sha(folder/'manifest.json'),groups={})
    for side,sign in [('R',1),('L',-1)]:
        for name,prefix in GROUPS.items():
            objs={};bones={}
            for p in doc['parts']:
                n=p['name']
                if not n.endswith('_'+side):continue
                if n.startswith(prefix):group=objs
                elif n.startswith(('humerus_',) if name=='upper' else ('forearm_','radius_')) and p['material']=='graphic_chalk_white':group=bones
                else:continue
                group[n]=trimesh.load(folder/p['mesh_stl'],process=False).triangles
            values=out['groups'][name+side]=dict(exoskeleton=list(bones),mechanism=list(objs),test={})
            for deg in [0,-30,30]:
                t=np.deg2rad(deg);c,s=np.cos(t),np.sin(t)
                mat=np.array([[-sign*s,0,sign*c],[c,0,s],[0,1,0]])
                # Centre X coordinates before projecting, so the grid covers both arms.
                def cast(group):return zbuf((np.concatenate(list(group.values()))-[700*sign,0,0])@mat,step)
                target=cast(objs);skin=cast(bones);mask=np.isfinite(target)
                delta=skin[mask]-target[mask]
                values['test'][str(deg)]=dict(samples=int(mask.sum()),recessed_fraction=float((delta>0).mean()),recessed_by_3mm=float((delta>3).mean()))
            print(name,side,[round(t['recessed_by_3mm'],3)for t in values['test'].values()],list(bones),flush=True)
    return out
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('folder',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--step',type=float,default=1.)
    a=ap.parse_args()
    data=dict(grid_mm=a.step,method=__doc__,source=sha(Path(__file__)),baseline=check(W/'forward_r2',a.step),candidate=check(a.folder,a.step))
    a.out.write_text(json.dumps(data,indent=2))

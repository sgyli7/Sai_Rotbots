"""Conservative interval bounds using only native enclosures and joint rotations."""
from thigh_hatch_motion import *
from collections import defaultdict
BOX=WORK/'motion_cells.json'
cells=json.loads(BOX.read_text())
assert cells['pins']==pins
FIX=WORK/'motion_fixed.json'
extra=json.loads(FIX.read_text())
assert extra['pins']==pins
assert not any(rec['extras']for rec in cells['subset'].values())
corners=np.array(list(product([-1,1],repeat=3)))
def prove(name,side,goal,threshold):
    active,fixed=subjects(side,name)
    a=[];labels=[]
    for n in active:
        if n=='thigh_hatch_'+side:
            for j,t in enumerate(cells['tiles'][side]):
                a.append(t['bounds']);labels.append(n+':'+str(j))
        else:
            a.append(cells['parts'][n]['bounds']);labels.append(n)
    a=np.array(a)
    old=fixed;fixed=[];bb=[]
    for n in old:
        for j,t in enumerate(extra['regions'].get(n,[cells['parts'][n]])):
            fixed.append(n+':'+str(j))
            bb.append(t['bounds'])
    b=np.array(bb)
    A=a.mean(axis=1);B=b.mean(axis=1)
    wa=(a[:,1]-a[:,0])*.5+.002;wb=(b[:,1]-b[:,0])*.5+.002
    ver=A[:,None,:]+corners[None,:,:]*wa[:,None,:]
    jts=[joint(tag+'_'+side)for tag in GROUPS[name]]
    full=np.array([j[-1]for j in jts])
    pairs=np.indices((len(A),len(B))).reshape(2,-1)
    stack=[(full[:,0],full[:,1],*pairs)]
    best=(np.inf,); rejected=[];count=0;worst=0;checks=0
    while stack:
        lo,hi,i,k=stack.pop()
        count+=1
        if count>30000:raise RuntimeError('Box partition needs refinement')
        q=(lo+hi)*.5
        T=relative(side,name,q)
        P=A@T[:3,:3].T+T[:3,3]
        delta=P[i]-B[k]
        extentA=wa@abs(T[:3,:3]).T
        extentB=wb@abs(T[:3,:3])
        d1=np.maximum(0,abs(delta)-extentA[i]-wb[k])
        d2=np.maximum(0,abs(delta@T[:3,:3])-wa[i]-extentB[k])
        clearance=np.sqrt(np.maximum(np.einsum('ij,ij->i',d1,d1),np.einsum('ij,ij->i',d2,d2)))
        # Also test the nine cross-product separating directions of
        # oriented box edges. Normalise before comparing distances.
        axes=np.cross(T[:3,:3].T[:,None,:],np.eye(3)[None,:,:]).reshape((-1,3))
        axes=axes[np.linalg.norm(axes,axis=1)>1.e-7]
        axes=axes/np.linalg.norm(axes,axis=1)[:,None]
        h1=wa@abs(T[:3,:3].T@axes.T)
        h2=wb@abs(axes.T)
        edge_sep=abs(delta@axes.T)-h1[i]-h2[k]
        clearance=np.maximum(clearance,edge_sep.max(axis=1))
        # Exact telescoping angular error from the centre of every cell.
        # Move parent axes before children. Upstream transformations are
        # rigid and downstream ones still equal their centre values.
        err=np.zeros((len(jts),len(a)))
        v=ver
        for j in reversed(range(len(jts))):
            pivot,axis,_=jts[j]
            u=v-pivot
            normal=u-(u@axis)[:,:,None]*axis
            radii=np.sqrt(np.sum(normal*normal,axis=2).max(axis=1))
            err[j]=radii*(2.*math.sin(math.radians(hi[j]-lo[j])/4.))
            M=rotate(GROUPS[name][j]+'_'+side,-q[j]if name=='shin'else q[j])
            v=v@M[:3,:3].T+M[:3,3]
        assert np.max(abs(v.mean(axis=1)-P))<1.e-7
        slack=clearance-err[:,i].sum(axis=0)
        checks+=len(i)
        small=slack<=goal
        if np.any(~small):
            r=np.argmin(np.where(small,np.inf,slack))
            if slack[r]<best[0]:best=(slack[r],labels[i[r]],fixed[k[r]],lo,hi,clearance[r],err[:,i[r]])
        if np.any(small):
            i=i[small];k=k[small]
            spread=err[:,i].max(axis=1)
            if np.sum(spread)<threshold:
                rejected.append(dict(lo=lo,hi=hi,pairs=[(labels[u],fixed[v])for u,v in zip(i,k)]))
                if len(rejected)>100:break
                continue
            j=int(spread.argmax())
            l=lo.copy();h=hi.copy()
            l[j]=h[j]=q[j]
            stack.extend([(lo,h,i,k),(l,hi,i,k)])
    print(name,side,'bounds',count,checks,'best',best,'pending',len(rejected),rejected[:1],flush=True)
    return dict(order=GROUPS[name],limits_deg=full,moving_count=len(active),fixed_count=len(old),fixed_boxes=len(fixed),cells=count,
                box_pairs=checks,worst_cleared=best,unresolved=rejected,fully_bound=not rejected and not stack)
def run():
    output=dict(fixed_sha256=hashfile(FIX),pins=pins,cells_sha256=hashfile(BOX),
       scope='Nominal dry geometry only. Same-side shin, hip and pelvis. Parent yaw and roll cancel when applied to both bodies. No approval of the remaining body pairs.',
       method='Native OCCT AABBs of each solid and up to 20 mm horizontal hatch sections with 0.002 mm numerical margin per box face. At interval centres, use separation of enclosing boxes in each part frame and along normalised cross-product axes, subtract sum of maximum displacements about each joint. Each axis uses 2r sin((high-low)/4) with r bounded by the maximum perpendicular distance of the eight downstream box corners, evaluated after child rotations at their centre values. Subdivide only unresolved pairs.',
       cases={})
    goals=[('shin',50.),('hip_roll',62.),('hip_yaw',14.),('pelvis',16.)]
    if CURVE:goals=[('shin',12.),('hip_roll',41.),('hip_yaw',12.),('pelvis',15.)]
    for side in 'RL':
        for name,goal in goals:
            output['cases'][name+'_'+side]=prove(name,side,goal,.8)
    output['clear']=all(x['fully_bound']for x in output['cases'].values())
    output['minimum_certified_mm']=min(x['worst_cleared'][0] for x in output['cases'].values())if output['clear']else None
    dump(WORK/'motion_bound.json',output)
    assert output['clear']
if __name__=='__main__':run()

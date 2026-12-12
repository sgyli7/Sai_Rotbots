"""Rebind hand-study poses to simultaneous cover, femoral and pelvic changes."""
from pathlib import Path
import argparse
from collections import Counter
import numpy as np
import mujoco as mj
import manifold3d as md
import trimesh
from gorilla_v101_options_motion import C,H,Overlay,TRI,KINDS,read,sha,save,body_for,stem,relative,same_transform_key,fcl
import gorilla_v101_options_motion_wrist as w

ROOT=H/'hand5'
EVIDENCE=ROOT/'clearance'
NEW=tuple(k+'_curve'for k in KINDS)+('femoral_curve','pelvis_curve')


def bind(path):
    old=ROOT/'fit'
    m=Overlay(old)
    doc=read(path/'manifest.json')
    previous=read(old/'manifest.json')
    assert doc['metadata']['service_parent']==sha(old/'manifest.json')
    assert doc['metadata']['stance']==previous['metadata']['stance']
    rows={r['name']:r for r in doc['parts']}
    assert set(rows)==set(m.names) and len(rows)==1583
    changed={}
    mapped={}
    sources={}
    for tag in NEW:
        p=H/'parts'/tag/'index.json'
        sources[tag]=sha(p)
        assert sources[tag]==doc['metadata']['details'][tag]['sha256']
        pack=read(p)
        if tag.startswith('hatch_'):
            assert set(pack['modules'])==set(read(H/'parts'/tag.removesuffix('_curve')/'index.json')['modules'])
        for n,r in pack['modules'].items():
            assert body_for(r)==m.bodies[m.names.index(n)] and n not in mapped
            assert sha(p.parent/(n+'.stl'))==r['h1']['stl_sha256']
            assert sha(p.parent/(n+'.brep'))==r['h1']['brep_sha256']
            mapped[n]=tag
    assert len(mapped)==56
    for i,n in enumerate(m.names):
        p=path/rows[n]['mesh_stl']
        pin=sha(p)
        if pin!=m.mesh_sha[i]:
            assert n in mapped,n
            changed[n]=pin
            v=np.fromfile(p,dtype=TRI,offset=84)['v'].reshape(-1,3)
            m.tris+=(len(v)-len(m.pts[i]))//3
            m.pts[i]=v
            m.bounds[i]=np.array([v.min(0),v.max(0)])
            m.center[i]=m.bounds[i].mean(0)
            m.radius[i]=(m.bounds[i,1]-m.bounds[i,0])*.5
            m.mesh_sha[i]=pin
        if n in mapped:m.kinds[i]=mapped[n]
        m.paths[i]=p
    m.panels=np.array([i for i,n in enumerate(m.names)if n in mapped and mapped[n].startswith('hatch_')],dtype=int)
    m.edited=np.array([i for i,n in enumerate(m.names)if n in mapped],dtype=int)
    m.edits=set(m.edited)
    m.focus={}
    m.pins.update(curve=sha(path/'manifest.json'),script=sha(Path(__file__)))
    m.pins['prior_screen']=sha(EVIDENCE/'fit/screen.json')
    m.pins['angular_helper']=sha(Path(w.__file__))
    m.pins['kit_index']=sources
    m.pins['changed_meshes']=changed
    return m, mapped


def prepare():
    xml=C/'runtime_work/integrated/nominal/robot.xml'
    model=mj.MjModel.from_xml_path(str(xml))
    d=mj.MjData(model)
    mj.mj_forward(model,d);ref=d.xpos.copy()*1000
    return model,d,ref


def state_for(plant,m,q,label):
    model,d,ref=plant
    d.qpos[:]=q
    mj.mj_forward(model,d)
    assert np.max(np.abs(d.efc_pos[d.efc_type==mj.mjtConstraint.mjCNSTR_EQUALITY]))<1.e-8
    R=d.xmat.reshape(-1,3,3)
    tr=d.xpos*1000-np.einsum('ijk,ik->ij',R,ref)
    world=np.dstack((R,tr))
    return dict(label=label,body_transforms_mm={x:world[model.body(x).id]for x in m.body_names},
                outside_command=[],qpos=d.qpos.copy())


def groups(outside,case,setup,m):
    model,d,ref=setup
    lead=outside.get('leading_arm_roll_deg')
    cap=outside.get('maximum_other_roll_deg')
    d.qpos[:]=case['qpos']
    if cap is not None:
        for side in ('R','L'):
            x=d.joint('shoulder_roll_'+side).qpos
            x[0]=min(x[0],np.radians(cap))
    if lead is not None and case['label'].startswith(('swing_','reach_')):
        d.joint('shoulder_roll_'+case['label'].split('_')[1].upper()).qpos[0]=np.radians(lead)
    return state_for(setup,m,d.qpos.copy(),case['label'])


def matrix(A):
    return np.vstack((A,np.array([0,0,0,1.])))


def possible_inside(m,inner,outer,T):
    """Without a surface crossing, a connected mesh has constant inside state.

    Check one actual vertex per connected component in target coordinates.
    Keep ambiguous or non-volume targets for explicit review.
    """
    if not hasattr(m,'rays'):
        m.rays={};m.vertices={};m.ray_counts=Counter()
    if inner not in m.vertices:
        geom=trimesh.load_mesh(m.paths[inner])
        m.vertices[inner]=[p.vertices[0]for p in geom.split(only_watertight=False,repair=False)]
    if outer not in m.rays:
        geom=trimesh.load_mesh(m.paths[outer])
        target=md.Manifold(md.Mesh(np.asarray(geom.vertices,np.float32),np.asarray(geom.faces,np.uint32)))
        m.rays[outer]=target if geom.is_volume and target.status()==md.Error.NoError else None
    target=m.rays[outer]
    if target is None or not m.vertices[inner]:
        m.ray_counts['unresolved']+=1
        return True
    for pt in m.vertices[inner]:
        q=T[:3,:3]@pt+T[:3,3]
        if np.any(q<m.bounds[outer,0]-.001)or np.any(q>m.bounds[outer,1]+.001):continue
        parity=[len(target.ray_cast(q,q+direction))%2 for direction in
                (np.array([3151.12,-621.17,514.63]),np.array([111.38,1067.31,3198.54]))]
        if any(parity):
            m.ray_counts['inside_or_ambiguous']+=1
            return True
    m.ray_counts['outside']+=1
    return False


def inspect_block(m,idx,fixed,U,V):
    # U = N x 4 x 4 transformations of a moving assembly, in the forearm
    # frame. V = each changed cover's placement in that same frame.
    u=U[:,:3,:3]
    v=V[:,:3,:3]
    cm=m.center[idx]@np.swapaxes(u,1,2)+U[:,None,:3,3]
    hm=m.radius[idx]@np.swapaxes(np.abs(u),1,2)
    cv=np.einsum('ijk,ik->ij',v,m.center[fixed])+V[:,:3,3]
    hv=np.einsum('ijk,ik->ij',np.abs(v),m.radius[fixed])
    # Wide grouping first, then component boxes. Retain all possible cases.
    minimum=np.inf
    ids=[]
    for j in range(len(fixed)):
        lower=np.abs(cm-cv[j])-hm-hv[j]
        lower=np.maximum(lower,0.)
        d=np.einsum('ijk,ijk->ij',lower,lower)
        minimum=min(minimum,float(d.min()))
        si,mi=np.where(d<1e-8)
        for t,k in zip(si,mi):
            a,b=int(fixed[j]),int(idx[k])
            tr=relative(V[j],U[t])
            key=same_transform_key(a,b,tr)
            if key not in m.cache:
                A,B=m.obj(a),m.obj(b)
                A.setTransform(fcl.Transform())
                B.setTransform(fcl.Transform(tr[:,:3],tr[:,3]))
                result=fcl.CollisionResult()
                collision=bool(fcl.collide(A,B,fcl.CollisionRequest(num_max_contacts=1),result))
                pl,ph=cm[t,k]-hm[t,k],cm[t,k]+hm[t,k]
                ql,qh=cv[j]-hv[j],cv[j]+hv[j]
                nested=not collision and (
                    np.all(ql<=pl+.001) and np.all(qh>=ph-.001) and possible_inside(m,b,a,tr) or
                    np.all(pl<=ql+.001) and np.all(ph>=qh-.001) and possible_inside(m,a,b,relative(U[t],V[j])))
                m.cache[key]=None
                if collision or nested:
                    m.cache[key]=len(m.checked)
                    m.checked.append(dict(pair=[m.names[a],m.names[b]],indices=[a,b],
                        bodies=[m.bodies[a],m.bodies[b]],classification='moving_pair',
                        transform_B_in_A=tr,event='surface'if collision else 'nested_bounds'))
            if m.cache[key] is not None:ids.append((int(t),m.cache[key]))
    return float(np.sqrt(minimum)),ids


class Angular:
    def __init__(self,m):
        self.m=m
        self.pitch,self.yaw,self.axis,self.residual=w.transforms(m,.25,54.5,'mount_y')
        self.parts={};self.seen={}
        for side in ('R','L'):
            for tag in ('hand','wrist_pitch','wrist_crank','wrist_rod'):
                self.parts[side,tag]=np.array([i for i,v in enumerate(m.bodies) if v==tag+'_'+side])
    def test(self,s,side,pp,yy):
        m=self.m
        fixed=m.edited
        bodies=s['body_transforms_mm']
        invert=np.linalg.inv(matrix(bodies['forearm_'+side]))
        V=np.array([invert@matrix(bodies[m.bodies[i]])for i in fixed])
        key=(side,tuple(pp),tuple(yy),*V.round(7).ravel())
        if key in self.seen:return self.seen[key]
        steps=[]; possible=[]
        for tag in ('hand','wrist_pitch','wrist_crank','wrist_rod'):
            idx=self.parts[side,tag]
            grouped=tag if tag!='hand' else 'wrist_pitch'
            part=grouped+'_'+side
            if tag=='hand':
                az=[(p,a)for p in pp for a in yy]
                U=np.array([self.pitch[p][part]@self.yaw[side][a]for p,a in az])
            else:
                az=[(p,None)for p in pp]
                U=np.array([self.pitch[p][part]for p in pp])
            low,hits=inspect_block(m,idx,fixed,U,V)
            steps.append(low)
            for k,query in hits:
                p,a=az[k]
                possible.append(dict(pitch=p,yaw=a,query=query))
        info=dict(lower_bound_mm=min(steps),angular_candidates=possible)
        self.seen[key]=info
        return info


def summarize_hits(q):
    return [dict(label=r['case'],side=r['side'],pitch_deg=c['pitch_deg'],yaw_deg=c['yaw_deg'],
                 pairs=[p['pair']for p in c['hits']])for r in q['rows']for c in r['impacts']]


def run(path,out):
    old=EVIDENCE/'fit'
    m,mapped=bind(path)
    print('revision',m.pins['curve'],'changed',len(m.pins['changed_meshes']),flush=True)
    setup=prepare()
    states={}
    def sample(s):
        k=tuple(np.array(s['qpos']).round(11))
        if k not in states:
            states[k]=dict(index=len(states),**m.pose(s))
        return states[k]['index']
    refs=dict(poses=[sample(s)for s in m.records])
    refs['abduct']=[sample(state_for(setup,m,r['qpos'],r['original']))for r in read(old/'abduct.json')['rows']]
    print('base + lead',len(states),'queries',len(m.checked),flush=True)
    solver=Angular(m)
    cases={}
    payload={}
    angular=list(sorted(old.glob('corners*.json')))+list(sorted(old.glob('dense_all*.json')))
    for src in angular:
        q=read(src)
        assert q['pins']['fit']==m.pins['fit']
        assert q['local_z_mm']==2.
        failures=summarize_hits(q)
        assert len(failures)==q['hit_configurations']
        old_same=[];old_edited=[]
        for f in failures:
            for dest,changed in ((old_same,False),(old_edited,True)):
                pairs=[p for p in f['pairs']if bool(set(p).intersection(mapped))==changed]
                if pairs:dest.append({**f,'pairs':pairs})
        cases[src.stem]=dict(source=sha(src),unmodified_hits=old_same,prior_changed_targets=old_edited,prior_hit_count=len(failures),
                            samples=q['side_configurations'],case_count=60)
        rows=[]
        for original in m.records:
            state=groups(q,original,setup,m)
            sid=sample(state)
            for side in ('R','L'):
                entry=solver.test(state,side,q['pitch_deg'],q['yaw_mount_y_deg'])
                rows.append(dict(state=sid,label=state['label'],side=side,**entry))
        payload[src.stem]=rows
        print(src.stem,'cases',len(rows),'unique',len(states),'queries',len(m.checked),'min',min(r['lower_bound_mm']for r in rows),flush=True)
    for name in ('fine',):
        q=read(old/(name+'.json'))
        assert q['pins']['fit']==m.pins['fit']
        state=m.records[0]
        rows=[dict(state=0,label='datum',side=s,**solver.test(state,s,q['pitch_deg'],q['yaw_deg']))for s in ('R','L')]
        payload[name]=rows
        cases[name]=dict(source=sha(old/(name+'.json')),unmodified_hits=[],prior_hit_count=0,
                      samples=len(rows)*len(q['pitch_deg'])*len(q['yaw_deg']),case_count=2)
    for name,d in cases.items():
        d['min_angular_aabb_mm']=min(r['lower_bound_mm']for r in payload[name])
        d['angular_queries']=sum(len(r['angular_candidates'])for r in payload[name])
    assert sha(path/'manifest.json')==m.pins['curve']
    m.pins['fit_base']=m.pins['fit']
    m.pins['fit']=m.pins['curve']
    sky=dict(scope=__doc__+' Only pairs involving the changed kits. Prior collisions that do not involve a changed part remain valid. Angles in degrees, rigid cover and linkage models, discrete checks only.',
        pins=m.pins,occurrences=len(m.names),kit_slots=Counter(mapped.values()),changed=len(m.pins['changed_meshes']),
        same_binary_count=len(m.names)-len(m.pins['changed_meshes']),kit_index_sha256=m.pins['kit_index'],
        changes={m.names[i]:dict(kind=m.kinds[i],body=m.bodies[i],mesh_sha256=m.mesh_sha[i])for i in range(len(m.names))if m.kinds[i]!='retained'},
        linked_checks=cases,nesting_rechecks=getattr(m,'ray_counts',{}),query_groups=payload,
        refs=refs,records=list(states.values()),queries=m.checked)
    save(out/'screen.json',sky)
    print('all',len(states),sum(r['samples']for r in cases.values()),len(m.checked),flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--fit',type=Path,default=ROOT/'curve')
    cli.add_argument('--out',type=Path,default=EVIDENCE/'curve')
    a=cli.parse_args()
    run(a.fit,a.out)

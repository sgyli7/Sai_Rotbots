"""Reopen the field delta from checked native sources. Separate visual-only links.

For a non-closed visual hand, test whether actual triangle vertices and face
samples lie strictly inside the target solid. Do not invent a hand volume.
"""
from pathlib import Path
import argparse
from collections import Counter
import multiprocessing as mp
import numpy as np
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_IN
from OCP.gp import gp_Pnt
import trimesh
import manifold3d as md
from gorilla_v101_motion_native import bd,ck,move,exact,fw
from gorilla_v101_options_motion import H,C,sha,read,save,fcl,Overlay
from gorilla_v101_options_motion_curve import possible_inside
from gorilla_v101_options_motion_field import HOME


def shapes(path,doc,r,n):
    if n.startswith('dg_'):
        file=path/'native'/(n[3:-2]+'.brep')
        if not file.exists():return None,None
        ob=bd.import_brep(file)
        if n.endswith('_L'):ob=ob.mirror(bd.Plane.YZ)
        pose=np.asarray(doc['metadata']['stance']['world_transforms_mm']['arm'])
        tf=pose@doc['metadata']['details']['mount_in_arm_frame'][n[-1]]
    else:
        info=r.get('h1',{})
        file=H/'parts'/info.get('kit','_unavailable_')/(n+'.brep')
        if not file.is_file():
            assert info.get('kit')not in doc['metadata']['field_kits']
            file=C/'neutral/native'/(n+'.brep')
        elif info.get('brep_sha256'):
            assert sha(file)==info['brep_sha256'],n
        ob=bd.import_brep(file)
        tf=doc['metadata']['stance']['world_transforms_mm'][fw.frame_tag(r)]
    assert ob.is_valid and len(ob.solids())==1,n
    s=move(ob.solids()[0].wrapped,tf)
    if not n.startswith('dg_'):
        props=ck.properties(s,adaptive=True)
        assert np.linalg.norm(np.subtract(props.CentreOfMass().Coord(),r['com_mm']))<.03,n
        assert abs(props.Mass()-r['volume_mm3'])<.01+2.e-5*r['volume_mm3'],n
    return s,file


def patch_check(geometry,facets,solid):
    # Re-test only the FCL-identified faces. Do not infer the separation of
    # a whole component from the distance of this patch.
    stats=[]
    for j in facets:
        pts=geometry[j]
        poly=BRepBuilderAPI_MakePolygon(*(gp_Pnt(*x)for x in pts),True)
        face=BRepBuilderAPI_MakeFace(poly.Wire()).Face()
        args,tools=ck.TopTools_ListOfShape(),ck.TopTools_ListOfShape()
        args.Append(solid);tools.Append(face)
        op=ck.BRepAlgoAPI_Common()
        op.SetArguments(args);op.SetTools(tools)
        op.SetNonDestructive(True);op.SetRunParallel(False);op.SetToFillHistory(False);op.Build()
        assert op.IsDone() and not op.Shape().IsNull() and ck.BRepCheck_Analyzer(op.Shape()).IsValid()
        area=0.
        for patch in ck.leaves(op.Shape(),ck.TopAbs_FACE):
            g=GProp_GProps()
            BRepGProp.SurfaceProperties_s(patch,g)
            area+=g.Mass()
        ds=BRepExtrema_DistShapeShape(solid,face)
        assert ds.IsDone()
        stats.append(dict(face=j,area_mm2=area,distance_mm=ds.Value()))
    return stats


def visual(m,rec,key,solids,rays):
    a,b=rec['pair']; T=np.eye(4);T[:3]=rec['transform_B_in_A']
    if key==a:
        a,b=b,a
        T=np.linalg.inv(T)
    assert a in solids and b==key
    ia,ib=m.names.index(a),m.names.index(b)
    A,B=m.obj(ia),m.obj(ib)
    A.setTransform(fcl.Transform());B.setTransform(fcl.Transform(T[:3,:3],T[:3,3]))
    if rec['event']=='nested_bounds':
        suspect=possible_inside(m,ib,ia,T)
        dist=fcl.distance(A,B,fcl.DistanceRequest(),fcl.DistanceResult())
        return dict(result='outside'if not suspect and dist>0 else 'unresolved',mesh_gap_mm=dist)
    obj=ck.SHAPES[solids[a]]
    if a not in rays:
        target=trimesh.load_mesh(m.paths[ia])
        model=md.Manifold(md.Mesh(np.asarray(target.vertices,np.float32),np.asarray(target.faces,np.uint32)))
        assert model.status()==md.Error.NoError and target.is_volume,a
        rays[a]=(model,BRepClass3d_SolidClassifier(obj),target.bounds)
    ray,solid,(low,high)=rays[a]
    def interior(q):
        if not len(ray.ray_cast(q,q+np.array([1007.,-613.,3131.])))%2:return False
        solid.Perform(gp_Pnt(*q),.0001)
        return solid.State()==TopAbs_IN
    pts=m.pts[ib]@T[:3,:3].T+T[:3,3]
    vertices=np.unique(pts,axis=0)
    d=np.min(np.minimum(vertices-low,high-vertices),axis=1)
    for i in np.argsort(-d):
        if d[i]<.001:break
        if interior(vertices[i]):return dict(result='intrusion',target=a,vertex_in_target_mm=vertices[i])
    response=fcl.CollisionResult()
    count=fcl.collide(A,B,fcl.CollisionRequest(num_max_contacts=10000,enable_contact=True),response)
    assert 0<count<10000,(a,b,count)
    faces=sorted({int(c.b2)for c in response.contacts})
    triangles=pts.reshape(-1,3,3)
    for level in (4,12):
        grid=np.array([(u,v,level-u-v)for u in range(level+1)for v in range(level-u+1)],float)/level
        for p in (grid@triangles[faces]).reshape(-1,3):
            if interior(p):return dict(result='intrusion',target=a,triangle_sample_in_target_mm=p)
    stats=patch_check(triangles,faces,obj)
    separated=all(x['area_mm2']==0 and x['distance_mm']>.0001 for x in stats)
    return dict(result='separated_patch'if separated else 'unresolved',target=a,faces=stats)


def run(path,out,workers):
    record=read(out/'screen.json')
    doc=read(path/'manifest.json')
    m=Overlay(path)
    assert sha(path/'manifest.json')==record['pins']['field']
    parts={p['name']:p for p in doc['parts']}
    inputs={}
    solids={};vectors=[];jobs=[];indices=[];results=[]
    ck.SHAPES.clear()
    def load(n):
        if n not in solids:
            obj,p=shapes(path,doc,parts[n],n)
            if obj is None:return None
            inputs[n]=dict(path=str(p.relative_to(H)),sha256=sha(p))
            solids[n]=len(ck.SHAPES)
            ck.SHAPES.append(obj)
        return solids[n]
    for i,q in enumerate(record['queries']):
        names=q['pair']
        ids=list(map(load,names))
        answer=dict(query=i,pair=names,classification=q['classification'],event=q['event'])
        results.append(answer)
        if None in ids:
            assert ids.count(None)==1
            vectors.append((i,q,names[ids.index(None)]))
        else:
            jobs.append((*ids,np.array(q['transform_B_in_A']),False))
            indices.append(i)
    print('solid queries',len(jobs),'visual tests',len(vectors),flush=True)
    with mp.get_context('fork').Pool(workers)as pool:
        for index,res in zip(indices,pool.imap(exact,jobs,chunksize=3)):
            status='unresolved' if res.get('error') or res.get('negative_fragments_mm3') else (
                'positive' if res.get('common_mm3',0)>.02 else 'small_positive'if res.get('common_mm3',0)>0 else 'no_common')
            results[index].update(mode='native',result=status,**res)
            if status!='no_common':print('solid alert',results[index],flush=True)
    native=[r for r in results if r.get('mode')=='native']
    save(out/'solid_results.json',dict(inputs=inputs,screen_sha256=sha(out/'screen.json'),native=native))
    print('solid statuses',Counter(r['result']for r in native),flush=True)
    rays={}
    for i,q,key in vectors:
        try:
            result=visual(m,q,key,solids,rays)
        except Exception as exc:
            result=dict(result='unresolved',error=repr(exc))
        results[i].update(mode='visual',**result)
    assert record['pins']['field']==sha(path/'manifest.json')
    counts={mode:Counter(r['result']for r in results if r['mode']==mode)for mode in ('native','visual')}
    save(out/'verification.json',dict(scope=__doc__+' Visual witnesses in stationary target coordinates. No closed-volume conclusion from non-watertight meshes.',
         source=record['pins']['field'],script=sha(Path(__file__)),screen_sha256=sha(out/'screen.json'),
         sources=inputs,summary=counts,results=results))
    print(counts,flush=True)
    return int(any(r['result']in ('positive','small_positive','unresolved')for r in results))


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--fit',type=Path,default=HOME/'posed')
    cli.add_argument('--out',type=Path,default=HOME/'clearance')
    cli.add_argument('--workers',type=int,default=4)
    a=cli.parse_args()
    raise SystemExit(run(a.fit,a.out,a.workers))

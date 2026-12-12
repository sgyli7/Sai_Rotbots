"""Generate the optional precision display from the immutable field pose.
Preserves grouped masses, inertias, assembly transforms, material and finish.
Relative deflection is disabled on each rebuilt OCCT surface.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import os
import shutil
import numpy as np
import trimesh
from hand_trial import H, hashfile, frame_tag, dump
import build123d as bd
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IMeshTools import IMeshTools_Parameters
from OCP.StlAPI import StlAPI_Writer
from OCP.BRepTools import BRepTools
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Pnt,gp_Vec

SRC=H/'field/posed'
OUT=H/'field/precision'
PART=H/'parts'
TABLE={'pelvis_fair':('pelvis_monocoque_core','hip_yaw_drum_','pelvis_rear_arch_'),
       'hatch_upper_curve':('humerus_rear_closure_',),
       'hatch_forearm_curve':('forearm_service_bridge_',),
       'hatch_thigh_final':('thigh_hatch_',),
       'coolant':('torso_dorsal_side_duct_',),
       'femoral_final':('thigh_femoral_fork_','thigh_cooling_inlet_')}

def selected(r):
    return r['name'].startswith(TABLE.get(r.get('h1',{}).get('kit'),()))

def data(file):return json.loads(file.read_bytes())
def ntri(path):
    with open(path,'rb')as f:
        f.seek(80)
        n=int.from_bytes(f.read(4),'little')
    assert path.stat().st_size==84+50*n,path
    return n

def deposit(f,q):
    # No output path ever resolves to a writable source mesh.
    assert q.is_relative_to(OUT)
    if q.exists():
        assert q.samefile(f)
        return
    q.parent.mkdir(exist_ok=True,parents=True)
    os.link(f,q)

def source(r):
    n=r['name'];h=r['h1']
    base=PART/h['kit']
    path=base/(n+'.brep')
    assert hashfile(path)==h['brep_sha256'],n
    assert hashfile(path.with_suffix('.stl'))==h['stl_sha256'],n
    return path

def detail(n):
    if n.startswith(('thigh_cooling_inlet','torso_dorsal_side_duct')):
        return dict(linear_mm=.007,interior_mm=.0048,angle_rad=.095,internal_angle_rad=.08)
    return dict(linear_mm=.012,interior_mm=.008,angle_rad=.14,internal_angle_rad=.13)

def prepare(path,policy):
    obj=bd.import_brep(path)
    assert obj.is_valid and len(obj.solids())==1
    BRepTools.Clean_s(obj.wrapped)
    cfg=IMeshTools_Parameters()
    cfg.Relative=False
    cfg.Deflection=policy['linear_mm']
    cfg.DeflectionInterior=policy['interior_mm']
    cfg.MinSize=.003
    cfg.Angle=policy['angle_rad']
    cfg.AngleInterior=policy['internal_angle_rad']
    cfg.ControlSurfaceDeflection=True
    cfg.EnableControlSurfaceDeflectionAllSurfaces=True
    cfg.InternalVerticesMode=True
    cfg.InParallel=True
    mesh=BRepMesh_IncrementalMesh(obj.wrapped,cfg)
    assert mesh.IsDone()
    return obj

def measurements(obj):
    s=GProp_GProps();v=GProp_GProps()
    BRepGProp.SurfaceProperties_s(obj.wrapped,s,1.e-7)
    BRepGProp.VolumeProperties_s(obj.wrapped,v,1.e-8)
    g=GProp_GProps()
    eps=BRepGProp.VolumePropertiesGK_s(obj.wrapped,g,1.e-7,True,True)
    assert eps>0 and g.Mass()>0,(eps,g.Mass())
    return dict(area_mm2=s.Mass(),volume_mm3=g.Mass(),volume_gk_error_estimate=eps,
        field_volume_mm3=v.Mass(),field_com_mm=list(v.CentreOfMass().Coord()),
        volume_vs_field_percent=100*(g.Mass()/v.Mass()-1.))

def evaluate(t,ref,r):
    assert t.is_volume,(r['name'],t.volume,t.is_watertight)
    delta=t.volume/ref['volume_mm3']-1
    field_delta=t.volume/ref['field_volume_mm3']-1
    return dict(count=len(t.faces),area_mm2=t.area,volume_mm3=t.volume,
        area_error_percent=100*(t.area/ref['area_mm2']-1),volume_error_percent=100*delta,
        hypothetical_mass_error_g=1000*r['mass_kg']*delta,
        hypothetical_delta_to_field_g=1000*r['mass_kg']*field_delta,
        max_facet_mm2=t.area_faces.max(),max_edge_mm=t.edges_unique_length.max())

def closed(path):
    m=trimesh.load_mesh(path)
    if m.is_volume:return m,0
    use=m.unique_faces() & m.nondegenerate_faces()
    count=int((~use).sum())
    m.update_faces(use)
    m.remove_unreferenced_vertices()
    if not m.is_volume:raise ValueError(('open surface after exact degeneracy cleanup',path))
    m.export(path)
    result=trimesh.load_mesh(path)
    assert result.is_volume
    return result,count

def one(r,poses):
    path=source(r)
    old=SRC/r['mesh_stl']
    dest=OUT/r['mesh_stl']
    dest.parent.mkdir(exist_ok=True,parents=True)
    assert not dest.exists() or not dest.samefile(old)
    n=r['name']
    tf=np.asarray(poses[frame_tag(r)])
    assert abs(np.linalg.det(tf[:3,:3])-1)<1.e-8
    refsha=hashfile(old)
    policy=detail(n)
    obj=prepare(path,policy)
    ref=measurements(obj)
    assert abs(ref['field_volume_mm3']/r['volume_mm3']-1)<1.e-7
    probe=OUT/'neutral_display'/path.with_suffix('.stl').name
    probe.parent.mkdir(exist_ok=True,parents=True)
    stl=StlAPI_Writer()
    stl.ASCIIMode=False
    assert stl.Write(obj.wrapped,str(probe))
    fine,nc=closed(probe)
    fine.apply_transform(tf)
    assert fine.is_volume,(n,fine.is_watertight,fine.volume)
    tmp=dest.with_suffix('.new.stl')
    fine.export(tmp)
    loaded,pc=closed(tmp)
    prior=trimesh.load_mesh(old)
    before=evaluate(prior,ref,r)
    after=evaluate(loaded,ref,r)
    shift=np.max(np.abs(loaded.bounds-prior.bounds))
    assert shift<2,(n,'pose',shift)
    assert abs(after['volume_error_percent'])<.2,(n,after)
    assert hashfile(old)==refsha
    tmp.replace(dest)
    orig_bbox=r['bbox_mm']
    r['bbox_mm']=loaded.bounds.tolist()
    r['display']=dict(original_posed_sha256=refsha,source_neutral_stl_sha256=r['h1']['stl_sha256'],
        source_brep_sha256=r['h1']['brep_sha256'],new_neutral_sha256=hashfile(probe),
        posed_sha256=hashfile(dest),policy=policy)
    return dict(frame=frame_tag(r),removed_degenerate_faces=dict(neutral=nc,posed=pc),transform=tf,original_bounds_mm=orig_bbox,max_bounds_change_mm=shift,
        kit=r['h1']['kit'],native=ref,before=before,after=after,display=r['display'])

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    assert not (OUT/'manifest.json').exists(),'A generated precision manifest already exists.'
    token=hashfile(SRC/'manifest.json')
    data0=data(SRC/'manifest.json')
    rows=data0['parts']
    targets=[r for r in rows if selected(r)]
    assert len(targets)==17
    for kit in TABLE:
        assert data0['metadata']['details'][kit]['sha256']==hashfile(PART/kit/'index.json'),kit
    assert all(r['host'] not in {p['name']for p in targets}for r in data(SRC/'ink/manifest.json')['parts'])
    for folder in ('native','ink'):
        shutil.copytree(SRC/folder,OUT/folder,copy_function=lambda a,b:deposit(Path(a),Path(b)),dirs_exist_ok=True)
    for name in ['wrist.step','LICENSE.Tesollo']:
        if (SRC/name).is_file():deposit(SRC/name,OUT/name)
    meshes={};totals=0;unchanged={}
    for r in rows:
        path=SRC/r['mesh_stl']
        totals+=ntri(path)
        if not selected(r):
            deposit(path,OUT/r['mesh_stl'])
            unchanged[r['name']]=hashfile(path)
    for r in targets:
        n=r['name']
        meshes[n]=one(r,data0['metadata']['stance']['world_transforms_mm'])
        metrics=meshes[n]['after']
        print(n,metrics['count'],round(float(metrics['volume_error_percent']),5),flush=True)
        dump(OUT/'mesh_check.json',meshes)
    final=sum(ntri(OUT/r['mesh_stl'])for r in rows)
    b=np.array([p['bbox_mm']for p in rows])
    ink=sum(ntri(OUT/'ink'/p['mesh_stl'])for p in data(OUT/'ink/manifest.json')['parts'])
    assert 7_000_000<=final+ink<=8_000_000,(final,ink)
    assert token==hashfile(SRC/'manifest.json')
    assert len(rows)==len(unchanged)+len(meshes)
    assert all((OUT/r['mesh_stl']).samefile(SRC/r['mesh_stl']) and
               unchanged[r['name']]==hashfile(OUT/r['mesh_stl']) for r in rows if not selected(r))
    dump(OUT/'source_links.json',unchanged)
    data0['summary'].update(bbox_min_mm=b[:,0].min(axis=0),bbox_max_mm=b[:,1].max(axis=0))
    data0['metadata']['display_precision']=dict(source_posed_manifest_sha256=token,
       scope='Same field pose with display-only re-tessellation. h1 refers to original neutral kit files. display binds the new neutral and posed STL. All mass, material and link records retained.',
       replacements=list(meshes),unchanged_hardlinks=len(unchanged),
       before_triangles=totals,display_triangles=final,ink_triangles=ink,total_triangles=final+ink,
       before_after_sha256=hashfile(OUT/'mesh_check.json'),retained_sha256=hashfile(OUT/'source_links.json'))
    dump(OUT/'manifest.ready',data0)
    (OUT/'manifest.ready').replace(OUT/'manifest.json')
    print('ready',len(meshes),len(unchanged),totals,final,ink,final+ink,hashfile(OUT/'manifest.json'))

def dot(a,b):return np.einsum('ij,ij->i',a,b)
def size(a):return np.sqrt(dot(a,a))
def summary(x,w):
    # Quantiles by surface area prevent microscopic sliver faces from
    # dominating the result. Unweighted maxima are always kept too.
    order=np.argsort(x)
    w0=np.cumsum(w[order])
    values=np.interp(np.array([.50,.95,.99,.999])*w0[-1],w0,x[order])
    return dict(max=float(x.max()),rms=float(np.sqrt(np.average(x*x,weights=w))),
                p50=values[0],p95=values[1],p99=values[2],p999=values[3])

def smooth_edges(m):
    angles=np.degrees(m.face_adjacency_angles)
    spans=np.linalg.norm(np.diff(m.vertices[m.face_adjacency_edges],axis=1)[:,0,:],axis=1)
    accept=np.isfinite(angles)&(angles<24.)&(spans>1.e-5)
    return dict(length_weighted_deg=summary(angles[accept],spans[accept]),
                evaluated=int(np.count_nonzero(accept)),excluded=int(np.count_nonzero(~accept)))

def surface_data(face,number):
    loc=TopLoc_Location()
    triangles=BRep_Tool.Triangulation_s(face.wrapped,loc)
    assert triangles and triangles.HasUVNodes()
    n=triangles.NbNodes()
    uv=np.array([triangles.UVNode(i+1).Coord()for i in range(n)])
    xyz=np.array([triangles.Node(i+1).Coord()for i in range(n)])
    if not loc.IsIdentity():
        t=loc.Transformation()
        mat=np.array([[t.Value(i+1,j+1)for j in range(4)]for i in range(3)])
        xyz=xyz@mat[:,:3].T+mat[:,3]
    indices=np.array([triangles.Triangle(i+1).Get() for i in range(triangles.NbTriangles())])-1
    corners=xyz[indices]
    dirs=np.cross(corners[:,1]-corners[:,0],corners[:,2]-corners[:,0])
    area=size(dirs)*.5
    ok=area>1.e-10
    pt=uv[indices[ok]].mean(axis=1)
    delta=corners[ok].mean(axis=1)
    area=area[ok]
    tri=dirs[ok]/(2*area[:,None])
    if len(pt)==0:return None
    if face.geom_type==bd.GeomType.PLANE:
        return np.c_[area,np.zeros((len(area),3)),np.full(len(area),number)]
    surf=BRep_Tool.Surface_s(face.wrapped)
    p=gp_Pnt()
    u,v,uu,vv,uvd=(gp_Vec()for i in range(5))
    def derive(a,b):
        surf.D2(a,b,p,u,v,uu,vv,uvd)
        return p.Coord(),u.Coord(),v.Coord(),uu.Coord(),vv.Coord(),uvd.Coord()
    positions,du,dv,duu,dvv,duv=np.array([derive(a,b) for a,b in pt]).transpose(1,0,2)
    raw=np.cross(du,dv)
    det=dot(raw,raw)
    assert np.min(det)>1.e-28
    normal=raw/np.sqrt(det[:,None])
    cosine=np.clip(np.abs(dot(normal,tri)),0,1)
    deg=np.degrees(np.arccos(cosine))
    chord=np.abs(dot(positions-delta,normal))
    E,F,G=dot(du,du),dot(du,dv),dot(dv,dv)
    L,B,N=dot(duu,normal),dot(duv,normal),dot(dvv,normal)
    gauss=(L*N-B**2)/det
    mean=.5*(E*N-2*F*B+G*L)/det
    kabs=np.abs(mean)+np.sqrt(np.maximum(mean**2-gauss,0))
    return np.c_[area,deg,chord,kabs,np.full(len(area),number)]

def inspect_one(pair):
    r,record=pair
    f=source(r)
    body=prepare(f,record['display']['policy'])
    data0=[surface_data(face,i)for i,face in enumerate(body.faces())]
    d=np.vstack([item for item in data0 if item is not None])
    assert np.isfinite(d).all()
    mm2,angular,normal,curvature,face=d.T
    assert abs(mm2.sum()/record['after']['area_mm2']-1)<.0002
    w=mm2
    before=trimesh.load_mesh(SRC/r['mesh_stl'])
    after=trimesh.load_mesh(OUT/r['mesh_stl'])
    bodydata=dict(faces=len(data0),evaluated_facet_centres=len(d),area_checked_mm2=mm2.sum(),
         analytic_principal_curvature_abs_per_mm=summary(curvature,w),
         tangent_normal_deviation_deg=summary(angular,w),
         normal_displacement_mm=summary(normal,w),
         worst_normal_face=int(face[angular.argmax()]),worst_chord_face=int(face[normal.argmax()]),
         before_smooth_edges=smooth_edges(before),after_smooth_edges=smooth_edges(after))
    print(r['name'],len(d),round(float(angular.max()),4),round(float(normal.max()),5),
          round(float(curvature.max()),4),flush=True)
    return r['name'],bodydata

def audit():
    import multiprocessing as mp
    poses=data(OUT/'manifest.json')
    ref=data(OUT/'mesh_check.json')
    records=[(r,ref[r['name']]) for r in poses['parts']if selected(r)]
    assert len(records)==17
    for r,rec in records:
        assert hashfile(OUT/r['mesh_stl'])==rec['display']['posed_sha256']
        assert hashfile(SRC/r['mesh_stl'])==rec['display']['original_posed_sha256']
    measured={}
    with mp.get_context('spawn').Pool(2)as proc:
        for n,metric in proc.imap_unordered(inspect_one,records,chunksize=1):
            measured[n]=metric
            dump(OUT/'normal_detail.json',measured)
    receipt=dict(source=hashfile(SRC/'manifest.json'),manifest=hashfile(OUT/'manifest.json'),
       check=hashfile(OUT/'mesh_check.json'),scope='Mesh quality check, display use only. Evaluate first and second derivatives at triangle UV centroids of the regenerated BREP tessellation before final float32 rounding. Curvature is the maximum absolute principal curvature. Triangle normal disagreement uses unsigned normals. Chord statistic is displacement along the surface normal, not a Hausdorff certificate. Plane facets have zero model error. Edge statistics disregard dihedrals >=24 degrees, corresponding to the review smooth-shading threshold. Surface statistics are area weighted and edge quantiles are length weighted. Absolute sampled maxima are unweighted. Mass is hypothetical at source density. No ledger changes.',
       by_occurrence=measured)
    dump(OUT/'surface_quality.json',receipt)

def area_at(obj):
    total=0.;triangles_count=0
    for face in obj.faces():
        loc=TopLoc_Location()
        t=BRep_Tool.Triangulation_s(face.wrapped,loc)
        points=np.array([t.Node(i+1).Coord()for i in range(t.NbNodes())])
        tri=np.array([t.Triangle(i+1).Get() for i in range(t.NbTriangles())])-1
        a,b,c=points[tri].transpose(1,0,2)
        total+=.5*size(np.cross(b-a,c-a)).sum()
        triangles_count+=len(tri)
    return dict(area_mm2=total,count=triangles_count)

def bracket():
    """Independent refinement study for integration-sensitive surface areas."""
    src=data(OUT/'manifest.json')
    reference=data(OUT/'mesh_check.json')
    report=dict(manifest=hashfile(OUT/'manifest.json'),
        scope='Numerical convergence cross-check for the two largest integration discrepancies. Uses two smaller OCCT deflection settings. A finer triangulation is an estimate, not an analytical or certified true area. Standard OCCT area results vary with tolerance on these trimmed faces.',by_occurrence={})
    for r in src['parts']:
        n=r['name']
        if n not in reference or abs(reference[n]['after']['area_error_percent'])<.01:continue
        f=source(r)
        obj=bd.import_brep(f)
        direct={}
        for eps in [1.e-5,1.e-7,1.e-8,1.e-9,1.e-10]:
            gp=GProp_GProps()
            returned=BRepGProp.SurfaceProperties_s(obj.wrapped,gp,eps)
            direct[str(eps)]=dict(returned=returned,area_mm2=gp.Mass())
        refined=[]
        for scale in [.5,.25]:
            policy=dict(linear_mm=.012*scale,interior_mm=.008*scale,
                        angle_rad=.14*math.sqrt(scale),internal_angle_rad=.13*math.sqrt(scale))
            measurement=area_at(prepare(f,policy))
            refined.append(dict(policy=policy,**measurement))
        current=reference[n]['after']['area_mm2']
        item=dict(conventional_surface_properties=direct,triangle_areas=refined,
            current_area_mm2=current,
            relative_to_finer_percent=100*(current/refined[-1]['area_mm2']-1))
        report['by_occurrence'][n]=item
        print(n,current,refined[0]['area_mm2'],refined[1]['area_mm2'],item['relative_to_finer_percent'],flush=True)
    dump(OUT/'area_crosscheck.json',report)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit',action='store_true')
    parser.add_argument('--area-bracket',action='store_true')
    args=parser.parse_args()
    if args.audit:audit()
    elif args.area_bracket:bracket()
    else:main()

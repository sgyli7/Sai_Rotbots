"""Section and exact overlap checks for the contact pad. Millimetres."""
from pathlib import Path
import math, json, hashlib, sys
import numpy as np
import manifold3d as md
import trimesh
import build123d as bd
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.gp import gp_Pnt,gp_Lin,gp_Dir
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
import gorilla_v10_occt as ck
from build_gorilla_frame_preview import read_glb,array
ROOT=Path(__file__).resolve().parents[2]
H=ROOT/'artifacts/gorilla_v0_2/v10_1'
OUT=H/'field/pad'
NAMES=['forearm_crate_hug_pad_','forearm_outer_cortical_bone_','forearm_service_bridge_']
def sha(f):
    with open(f,'rb')as a:return hashlib.file_digest(a,'sha256').hexdigest()
def measure(folder):
    data={}
    for f in folder.glob('gorilla_service*.glb'):
        s,b=read_glb(f)
        sides={}
        for side in 'RL':
            ms=[]
            for n in NAMES:
                t=next(r for r in s['meshes'] if r['name']==n+side)['primitives'][0]
                v=array(s,b,t['attributes']['POSITION']).astype(float);z=array(s,b,t['indices']).reshape(-1,3)
                m=trimesh.Trimesh(1000*v,z)
                x=md.Manifold(md.Mesh64(np.array(m.vertices),np.array(m.faces,dtype=np.uint64)))
                assert x.status()==md.Error.NoError
                ms.append(x)
            sides[side]=dict(triangles=[m.num_tri()for m in ms],pad_bone_mm3=(ms[0]^ms[1]).volume(),pad_hatch_mm3=(ms[0]^ms[2]).volume())
        data[f.name]=dict(sha256=sha(f),sides=sides)
    return data

def native(s):
    file=[d/(n+s+'.brep')for n,d in zip(NAMES,[H/'revision_c/neutral/native',H/'parts/wrist_forearm',H/'parts/hatch_forearm_curve'])]
    pad,main,cover=map(bd.import_brep,file)
    rows=[]
    for a,b in [(pad,main),(main,pad),(pad,cover)]:
        ck.SHAPES=[a.wrapped,b.wrapped]
        r=ck.common((0,1))
        assert not r or 'common_mm3'in r
        rows.append(dict(common=r,gap_mm=a.distance_to(b)))
    face=max(pad.faces(),key=lambda f:f.area)
    c=np.array(list(face.center()));normal=np.array(list(face.normal_at()))
    axis=np.array(list(max(face.edges(),key=lambda e:e.length).tangent_at()))
    if axis[2]<0:axis*=-1
    span=np.cross(axis,normal)
    def cast(ob):
        cb=IntCurvesFace_ShapeIntersector()
        cb.Load(ob.wrapped,1.e-7)
        def ray(u,v):
            o=c+u*axis+v*span
            line=gp_Lin(gp_Pnt(*o),gp_Dir(*(-normal)))
            cb.Perform(line,-24.,78.)
            return sorted(set(round(cb.WParameter(i+1),6)for i in range(cb.NbPnt())))
        return ray
    rubber,bone=cast(pad),cast(main)
    counts={'contact':0,'gap':0,'no_backing':0,'overlap':0}
    samples=[]
    # Restrict the support query to the nominal 145.6 x 57.2 planar face.
    for u in np.linspace(-72,72,73):
        for v in np.linspace(-28,28,29):
            a,b=rubber(u,v),bone(u,v)
            if not a:continue
            if not b:result='no_backing'
            elif b[0]<a[-1]-.001:result='overlap'
            elif b[0]>a[-1]+.001:result='gap'
            else:result='contact'
            counts[result]+=1
            if v==0:samples.append([float(u),a,b])
    section=[]
    for i in np.linspace(-56,56,561):section.append([round(i,2),rubber(0,i),bone(0,i)])
    return dict(objects={f.name:sha(f)for f in file},ordered_intersections=rows,face_mm2=face.area,
          grid_step_mm=2,counts=counts,centre_mm=c.tolist(),long=axis.tolist(),normal=normal.tolist(),
          longitudinal_samples=samples,transverse_samples=section)
if __name__=='__main__':
    OUT.mkdir(exist_ok=True,parents=True)
    for side in 'RL':
        p=OUT/(side+'.json')
        if not p.exists():p.write_text(json.dumps(native(side),indent=2))
        d=json.loads(p.read_bytes())
        print(side,d['counts'],d['ordered_intersections'],d['transverse_samples'][280],flush=True)
    for study,f in [('old',H/'options/pre_amber'),('final',Path(sys.argv[1]))]:
        result=measure(f)
        print(study,str(result)[:340],flush=True)
        (OUT/(study+'.json')).write_text(json.dumps(result,indent=2))

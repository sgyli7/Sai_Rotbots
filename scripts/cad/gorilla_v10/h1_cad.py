"""Gorilla H1 mechanical fit study. CAD in neutral frame, millimetres.
Nominal fit volumes, engineering assumptions and supplier geometry are separate.
"""
from pathlib import Path
import math,json,hashlib,sys
import numpy as np
import build123d as bd
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepTools import BRepTools
import trimesh

ROOT=Path(__file__).resolve().parents[3]
W=ROOT/'artifacts/gorilla_v0_2/v10'
H=ROOT/'artifacts/gorilla_v0_2/h1_integration'
BASE=W/'integral_final_neutral'
OLD=json.loads((BASE/'manifest.json').read_text())
OLDPART={p['name']:p for p in OLD['parts']}
FINISH=json.loads((W/'backplane/candidate/manifest.json').read_text())['metadata']['finish']['colors_srgb']
FINISH.update(basalt='444B49',warm='B7AE9B',pcb='424C43',nickel='C3C4B9',bronze='AB8052',sun='E2A11D',pad='282D2B',lid='AAAFA7',edge='818581',cell='71786A',aluminium='D2D1C8')
BASE_MAT=dict(OLD['materials'])
for k,d,v in [('alu',2700,'Machined aluminum, grade pending'),('nylon',1150,'Insulating PA model'),('gf',1550,'Glass-filled insulating plate, density allowance'),('elastomer',1180,'Interface layer density allowance'),('copper',8960,'Copper'),('loom',2750,'Harness equivalent section'),('steel',7850,'Steel'),('fr4',1850,'Board dielectric model'),('foil',1400,'Dielectric sheet')]:
    BASE_MAT[k]=dict(density_kg_m3=d,desc=v,rgba=[.4,.4,.4,1.])

def box(x0,x1,y0,y1,z0,z1,r=0,axis=2):
    if min(x1-x0,y1-y0,z1-z0)<=0:raise ValueError((x0,x1,y0,y1,z0,z1))
    sh=bd.Solid.make_box(x1-x0,y1-y0,z1-z0,bd.Plane(origin=(x0,y0,z0)))
    if r:sh=sh.fillet(r,sh.edges().filter_by([bd.Axis.X,bd.Axis.Y,bd.Axis.Z][axis]))
    return sh

def cyl(axis,a,b,u,v,r,ri=0):
    direction=np.eye(3)[axis]
    pt=np.insert(np.array([u,v],float),axis,a)
    def shaft(offset,length,radius):return bd.Solid.make_cylinder(radius,length,bd.Plane(origin=tuple(pt+offset*direction),z_dir=tuple(direction)))
    sh=shaft(0,b-a,r)
    if ri: sh=one(sh.cut(shaft(-1,b-a+2,ri)))
    return sh

def cx(a,b,y,z,r,ri=0):return cyl(0,a,b,y,z,r,ri)
def cy(a,b,x,z,r,ri=0):return cyl(1,a,b,x,z,r,ri)
def cz(a,b,x,y,r,ri=0):return cyl(2,a,b,x,y,r,ri)

def one(s):
    v=s.solids()
    if len(v)!=1:raise ValueError(('split volume',[round(k.volume,4)for k in v]))
    return v[0]

def prism(points,y0,y1,r=0):
    face=bd.Face(bd.Wire.make_polygon([(x,y0,z)for x,z in points]))
    if r:face=face.fillet_2d(r,face.vertices())
    return bd.Solid.extrude(face,(0,y1-y0,0))

def screw_y(x,z,face,diam=4,length=10,sign=1):
    r=diam/2;t=diam*.85;rh=diam*.875
    def a(b,c,r):return cy(*sorted((face+sign*b,face+sign*c)),x,z,r)
    h=a(-t,0,rh)
    h=h.chamfer(.27,None,h.edges().filter_by(bd.GeomType.CIRCLE))
    u=one(h.fuse(a(-.5,length,r)))
    poly=[(x+math.sin(j*math.pi/3)*r*.85,z+math.cos(j*math.pi/3)*r*.85)for j in range(6)]
    return one(u.cut(prism(poly,*sorted((face-sign*(t+1),face-sign*t*.5)))))
def screw_z(x,y,face,diam=4,length=10,sign=-1):
    return bd.Pos(x,y,face)*bd.Rot(90,0,0)*screw_y(0,0,0,diam,length,sign)
def mirror_x(s):return s.mirror(bd.Plane.YZ)
def props(s):
    q=GProp_GProps()
    BRepGProp.VolumeProperties_s(s.wrapped,q,1.e-8)
    return q.Mass(),list(q.CentreOfMass().Coord())
def hashfile(path):
    with open(path,'rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def dump(f,obj):f.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False,default=lambda a:a.tolist())+'\n')

class Kit:
    def __init__(self,key):
        self.dir=H/'parts'/key
        self.dir.mkdir(parents=True,exist_ok=True)
        self.rows={}; self.removed=[];self.materials={};self.key=key;self.details={}
    def drop(self,*names):
        for n in names:
            assert n in OLDPART
            self.removed.append(n)
    def add(self,n,s,group,link,mat,finish,role,kg=None,basis='CAD',ref='',comment='',tol=.055):
        s=one(s)
        assert s.is_valid and BRepCheck_Analyzer(s.wrapped).IsValid(),n
        vol,com=props(s);bounds=s.bounding_box()
        assert vol>0 and n not in self.rows and n not in self.removed,n
        if kg is not None:
            code='h1_'+n
            self.materials[code]=dict(density_kg_m3=kg*1e9/vol,desc='Equivalent density for mass ledger only. '+str(mat),rgba=[.5,.5,.5,1.])
        else:
            code=mat;kg=vol*BASE_MAT[mat]['density_kg_m3']*1.e-9
            if mat not in OLD['materials']:self.materials[mat]=BASE_MAT[mat]
        rgb=[v/255. for v in bytes.fromhex(FINISH[finish])]+[1.]
        brep=self.dir/(n+'.brep');stl=self.dir/(n+'.stl')
        bd.export_brep(s,brep)
        for t in (tol,tol*.38):
            BRepTools.Clean_s(s.wrapped)
            bd.export_stl(s,stl,tolerance=t,angular_tolerance=.11)
            m=trimesh.load(stl)
            if not m.is_volume:
                m.update_faces(m.nondegenerate_faces() & m.unique_faces())
                m.remove_unreferenced_vertices()
                if m.is_volume:
                    m.export(stl);m=trimesh.load(stl)
            if m.is_volume:break
        assert m.is_volume,(n,m.is_watertight,m.volume,vol)
        assert abs(m.volume/vol-1)<.015,(n,'mesh volume',m.volume,vol)
        self.rows[n]=dict(name=n,mesh_stl='meshes/'+n+'.stl',link=link,subassembly=group,role=role,valid_brep=True,material=code,volume_mm3=vol,mass_kg=kg,com_mm=com,bbox_mm=[list(bounds.min),list(bounds.max)],finish=finish,rgba=rgb,
        h1=dict(kit=self.key,kind=basis,source=ref,comment=comment,physical_material=mat,brep_sha256=hashfile(brep),stl_sha256=hashfile(stl)))
    def leg(self,n,s,m,f,role,group='leg_upper',link='thigh',**kw):
        for side in ('R','L'):
            self.add(n+'_'+side,s if side=='R'else mirror_x(s),group+'_'+side,link+'_'+side,m,f,role,**kw)
    def done(self):
        rem=[*self.removed,*[n for n in self.rows if n in OLDPART]]
        sums=dict(count=len(self.rows),removed_count=len(rem),removed_kg=sum(OLDPART[n]['mass_kg']for n in rem),kg=sum(r['mass_kg']for r in self.rows.values()))
        sums['delta']=sums['kg']-sums['removed_kg']
        dump(self.dir/'index.json',dict(key=self.key,source=hashfile(BASE/'manifest.json'),modules=self.rows,materials=self.materials,removed=self.removed,summary=sums,extra=self.details))
        print(self.key,sums,flush=True)

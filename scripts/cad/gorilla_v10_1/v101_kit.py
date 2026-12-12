"""Branch the known-good neutral parent, preserving its original hardware sources.
All CAD is neutral in mm. Outputs are isolated by candidate and subassembly.
"""
import sys
from pathlib import Path
_ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(_ROOT/'scripts/cad/gorilla_v10'))
import h1_cad as _v1
from h1_cad import *
H=ROOT/'artifacts/gorilla_v0_2/v10_1'
BASE=ROOT/'artifacts/gorilla_v0_2/h1_integration/main_review/neutral'
OLD=json.loads((BASE/'manifest.json').read_text())
OLDPART={p['name']:p for p in OLD['parts']}
BASE_MAT={**_v1.BASE_MAT,**OLD['materials']}
FINISH={**FINISH,**json.loads((W/'frame_review/complete/manifest.json').read_text())['metadata']['finish']['colors_srgb']}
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
            code='v101_'+n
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

"""Publish paired heat exchangers and the common wet side from the same geometry."""
from coolant_build import *
from shutil import copyfile
import os

def pack():
    from v101_kit import OLDPART
    k=Kit('coolant')
    wet=W/'wet';wet.mkdir(exist_ok=True)
    frozen={}
    for tag in ['exchanger_2','machinery_2']:
        d=W/tag; m=json.loads((d/'index.json').read_text())
        frozen[tag]=hashfile(d/'index.json')
        assert m['extra']['parent']==hashfile(SRC/'manifest.json')
        k.materials.update(m['materials'])
        for n,r in m['modules'].items():
            for ext in ['brep','stl']:
                f=d/(n+'.'+ext)
                assert hashfile(f)==r['h1'][ext+'_sha256']
                copyfile(f,k.dir/f.name)
            k.rows[n]=r
        for n,h in m['extra']['water'].items():
            f=d/(n+'.water.brep')
            assert hashfile(f)==h
            copyfile(f,wet/(n+'.brep'))
    k.details=dict(parent=hashfile(SRC/'manifest.json'),frame_tag='root',frozen=frozen,
        path=['collector','pump','AGX lid','parallel splitter','rear L/R radiators','left / right stock returns','collector'],
        assumptions='Rigid packaging study. Pump drive 170 g incl. 25 g rotor, custom pump head. Hydraulic duty point and seals unverified. Liquid is separate in coolant_work/fluid.json.')
    k.done()

def fluid():
    wet=W/'wet'
    start=gp((288,-362,1744));slope=np.array([0.,math.sin(math.radians(17)),-math.cos(math.radians(17))])
    arch=bd.Edge.make_bezier(start,start+75*slope,(249,-321,1562),(201,-302,1562),(110,-302,1562))
    section=bd.Plane(origin=start,z_dir=slope)*bd.Circle(11.5)
    hose=one(bd.Solid.sweep(section.faces()[0],bd.Wire([arch])))
    for stem,obj in [('coolant_return',hose),('cooler_ferrule',cyl(start,gp((288,-362,1768)),11.5)),
                 ('collector_ferrule',cyl((82,-302,1562),(110,-302,1562),11.5))]:
        for side in ['R','L']:
            bd.export_brep(obj if side=='R'else mirror_x(obj),wet/(D+stem+'_'+side+'.brep'))
    items=[]
    for f in sorted(wet.glob('*.brep')):
        shape=one(bd.import_brep(f))
        assert shape.is_valid
        prop=GProp_GProps()
        BRepGProp.VolumeProperties_s(shape.wrapped,prop,1.e-8)
        m=prop.Mass()/1.e6
        inertia=prop.MatrixOfInertia()
        tensor=[[inertia.Value(i,j)*1.e-12 for j in [1,2,3]]for i in [1,2,3]]
        items.append(dict(id='liquid_'+f.stem,kg=[.96*m,m,1.10*m],com_mm=list(prop.CentreOfMass().Coord()),
            inertia_kgm2=tensor,basis='Neutral, closed liquid cavity; 0.96 / 1.00 / 1.10 kg/L. No entrained gas.',cavity_sha256=hashfile(f)))
    totals=np.sum([p['kg']for p in items],axis=0)
    dump(W/'fluid.json',dict(groups=items,total_kg=totals,frame='C neutral mm; tensors in kg m^2 about each centroid at 1 kg/L; scale once with density',
        kit=hashfile(H/'parts/coolant/index.json')))
    print('cavities',len(items),'kg',totals,flush=True)
if __name__=='__main__':pack();fluid()

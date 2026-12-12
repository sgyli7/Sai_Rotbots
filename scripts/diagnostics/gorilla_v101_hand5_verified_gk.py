"""Converged knot-span Gauss-Kronrod audit for the two final femoral forks."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
import build123d as bd
import trimesh
from gorilla_v101_mass import ROOT,sha,read,dump,rel,require,tensor
from gorilla_v101_hand5_field import FIELD,PARTS,DEST,NEW_CAD,stamped

SAVE=FIELD/'verified_mass'
REPORT=SAVE/'fork_integral.json'
PRECISION=FIELD/'precision'


def integrate(name):
    source=PARTS/'femoral_final'/(name+'.brep')
    mesh=PRECISION/'neutral_display'/(name+'.stl')
    pins={rel(f):sha(f)for f in [source,mesh,Path(__file__)]}
    check=stamped(PRECISION/'mesh_check.json',pins)[name]
    record=stamped(FIELD/'mechanical/verification.json',pins)['knot_integrals'][name]['source']['levels'][-1]
    manifest=stamped(NEW_CAD,pins)
    item=next(r for r in manifest['parts']if r['name']==name)
    require(item['h1']['brep_sha256']==sha(source),name+' source mismatch')
    T=np.asarray(manifest['metadata']['stance']['world_transforms_mm']['thigh'])
    np.testing.assert_allclose(T,check['transform'],rtol=0.,atol=1.e-10)
    R=T[:3,:3]
    body=bd.import_brep(source)
    require(len(body.solids())==1 and body.is_valid,'Expected one original solid')
    props=GProp_GProps()
    eps=BRepGProp.VolumePropertiesGK_s(body.wrapped,props,1.e-8,True,True,True,True,False)
    require(0<=eps<1.e-5 and props.Mass()>0,'GK integration failed')
    volume=props.Mass()
    local=np.asarray(props.CentreOfMass().Coord())
    m=props.MatrixOfInertia()
    unit=tensor(np.array([[m.Value(i,j)for j in (1,2,3)]for i in(1,2,3)])/volume*1.e-6,name)
    pt=R@local+T[:3,3]
    fine=trimesh.load_mesh(mesh)
    require(fine.is_volume,'Precision surface not closed')
    mesh_delta=np.linalg.norm(fine.moment_inertia/fine.volume*1.e-6-unit)/np.linalg.norm(unit)
    mesh_dc=np.linalg.norm(fine.center_mass-local)
    mesh_dv=abs(fine.volume-volume)/volume
    require(mesh_delta<.002 and mesh_dc<.08 and mesh_dv<.0005,'Precision triangulation vs GK discrepancy')
    np.testing.assert_allclose(volume,record['volume_mm3'],rtol=1.e-6,atol=.01)
    np.testing.assert_allclose(pt,record['centroid_mm'],rtol=0.,atol=.005)
    np.testing.assert_allclose(volume,check['native']['volume_mm3'],rtol=1.e-6,atol=.01)
    rho=manifest['materials'][item['material']]['density_kg_m3']
    require(abs(item['volume_mm3']*rho*1.e-9-item['mass_kg'])<.00001,'Density assumption changed')
    mass=volume*rho*1.e-9
    return dict(name=name,source_hashes=pins,volume_mm3=volume,com_mm=pt,unit_inertia_m2=R@unit@R.T,
        inertia_com_kg_m2=mass*(R@unit@R.T),mass_kg=mass,delta_kg=mass-item['mass_kg'],
        historical_volume_mm3=item['volume_mm3'],historical_kg=item['mass_kg'],density_kg_m3=rho,
        integration_eps=eps,mesh_rel_tensor_error=mesh_delta,mesh_com_error_mm=mesh_dc,
        mesh_rel_volume_error=mesh_dv,method='OCCT GK, knot spans enabled, 1e-8, centroid and tensor enabled')


def main():
    SAVE.mkdir(exist_ok=True,parents=True)
    names=['thigh_femoral_fork_'+s for s in ('R','L')]
    with ProcessPoolExecutor(2)as pool:values=list(pool.map(integrate,names))
    for value in values:
        print(value['name'],value['volume_mm3'],value['delta_kg'],value['mesh_rel_tensor_error'])
        for f,h in value['source_hashes'].items():
            require(sha(ROOT/f)==h,'Evidence changed: '+f)
    dump(REPORT,{r['name']:r for r in values})


if __name__=='__main__':main()

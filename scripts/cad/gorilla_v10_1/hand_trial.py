"""Non-destructive trial. Vendor mesh units in metres, all transforms below in mm.
No substitute mass properties, exercise controllers or policies are generated here.
"""
import argparse, json, os, shutil
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
import trimesh
import build123d as bd
from v101_kit import H, hashfile, dump, one, props
from gorilla_v10_forward_pose import frame_tag

SRC=H/'revision_c/posed'
BASE=H/'dg4f'
VENDOR=BASE/'tesollo_model/dg4f'
URDF=VENDOR/'dg4f.urdf'
POSE={'_1':0.,'_2':79.,'_3':19.,'_4':15.}
def xyz(s):return np.fromstring(s,sep=' ')
def tr(r,t):
    a=np.eye(4)
    a[:3,:3]=r
    a[:3,3]=t
    return a
def origin(node):
    if (o:=node.find('origin')) is None:return np.eye(4)
    return tr(Rotation.from_euler('xyz',xyz(o.get('rpy','0 0 0'))).as_matrix(),xyz(o.get('xyz','0 0 0'))*1000)
def dae_mount(file):
    d=ET.parse(file)
    assert d.find('.//{*}up_axis').text=='Z_UP' and d.find('.//{*}unit').get('meter')=='1'
    assert np.allclose(xyz(d.find('.//{*}matrix').text).reshape(4,4),np.eye(4))
    v=xyz(d.find('.//{*}float_array').text).reshape(-1,3)
    f=np.fromstring(d.find('.//{*}triangles/{*}p').text,sep=' ',dtype=int)[::2].reshape(-1,3)
    return trimesh.Trimesh(v,f)
def vendor():
    robot=ET.parse(URDF)
    tf={'l_dg_mount':np.eye(4)}
    q={}
    joints=robot.findall('joint')
    for j in joints:
        n=j.get('name')
        if j.get('type')=='fixed' or j.find('mimic') is not None:continue
        q[n]=np.deg2rad(POSE.get(n[-2:],0.))
    assert len(q)==18
    while joints:
        for j in joints.copy():
            par=j.find('parent').get('link')
            if par not in tf:continue
            n=j.get('name')
            frame=tf[par]@origin(j)
            if j.get('type')=='revolute':
                m=j.find('mimic')
                if m is not None:
                    q[n]=float(m.get('multiplier','1'))*q[m.get('joint')]+float(m.get('offset','0'))
                a=q[n]
                lim=j.find('limit')
                assert float(lim.get('lower'))<=a<=float(lim.get('upper'))
                frame=frame@tr(Rotation.from_rotvec(xyz(j.find('axis').get('xyz'))*a).as_matrix(),np.zeros(3))
            tf[j.find('child').get('link')]=frame
            joints.remove(j)
    meshes={}
    for l in robot.findall('link'):
        n=l.get('name')
        v=l.find('visual')
        if v is None:continue
        f=VENDOR/v.find('geometry/mesh').get('filename').removeprefix('package://')
        m=dae_mount(f) if f.suffix=='.dae' else trimesh.load_mesh(f)
        m.apply_scale(1000)
        m.apply_transform(tf[n]@origin(v))
        meshes[n]=m
    return q,meshes
def adapter():
    a=bd.Solid.make_cylinder(30,20,bd.Plane(origin=(0,0,-20)))
    a=a.chamfer(.65,None,a.edges().filter_by(bd.GeomType.CIRCLE))
    for x,y,r in [(0,0,15)]+[(s*25/np.sqrt(2),t*25/np.sqrt(2),3) for s in (-1,1) for t in (-1,1)]:
        a=one(a.cut(bd.Solid.make_cylinder(r,22,bd.Plane(origin=(x,y,-21)))))
    assert a.is_valid
    bd.export_step(a,BASE/'interface.step')
    bd.export_stl(a,BASE/'interface.stl',tolerance=.02,angular_tolerance=.08)
    return trimesh.load_mesh(BASE/'interface.stl'),props(a)[0]*2.7e-6
def arms(s):
    rx=lambda x:Rotation.from_euler('x',x).as_matrix()
    r=rx(np.arctan2(180,380))
    return tr(r@rx(np.pi),np.array([675 if s=='R'else -675,-15,1175])+r@[0,0,-52.5])
def copy(s,d):
    if Path(d).exists():raise FileExistsError(d)
    try:os.link(s,d)
    except OSError:shutil.copyfile(s,d)
def fit(out,kits,bare):
    data=json.loads((SRC/'manifest.json').read_bytes())
    tf=data['metadata']['stance']['world_transforms_mm']
    rows={r['name']:r for r in data['parts']}
    (out/'meshes').mkdir(parents=True)
    shutil.copytree(SRC/'ink',out/'ink',copy_function=copy)
    changes={};details={}
    if not bare:
        gone=json.loads((BASE/'mass/retired_cad.json').read_bytes())
        assert len(gone)==90
        for n in gone:del rows[n]
        q,meshes=vendor()
        meshes['adapter'],kg=adapter()
        for side in ('R','L'):
            matrix=np.asarray(tf['arm'])@arms(side)
            for name,m in meshes.items():
                n='dg_'+name+'_'+side
                mesh=m.copy().apply_transform(matrix)
                changes[n]=mesh
                # A non-production CMF trial on exact vendor geometry.
                tone='373B3C'
                if name.endswith(('_5','_4')):tone='565B59'
                if name.endswith(('inner','outer')) or name in ('l_dg_mount','adapter'):tone='777B77'
                if name in ('l_dg_base',):tone='464A49'
                if name=='l_dg_logo':tone='C4C8C0'
                rgba=[c/255 for c in bytes.fromhex(tone)]+[1.]
                rows[n]=dict(name=n,mesh_stl='meshes/'+n+'.stl',link='hand_'+side,subassembly='arm_'+side,
                    role='Interface envelope, hardware unqualified' if name=='adapter' else 'Tesollo DG-4F vendor visual mesh in selected static pose',
                    material='graphite_fit',rgba=rgba,finish='graphite',com_mm=mesh.centroid.tolist(),bbox_mm=mesh.bounds.tolist())
        details.update(retired=gone,urdf_sha256=hashfile(URDF),adapter_kg_each=kg,q_rad=q,
            vendor_commit='2ce9aca00945af09bb1ad038f3f509824167119e',vendor_mesh_bounds_mm=np.array([np.min([m.bounds[0]for n,m in meshes.items()if n!='adapter'],0),np.max([m.bounds[1]for n,m in meshes.items()if n!='adapter'],0)]),
            mount_in_arm_frame={s:arms(s)for s in ('R','L')})
    for key in kits:
        d=H/'parts'/key
        kit=json.loads((d/'index.json').read_bytes())
        details[key]=dict(sha256=hashfile(d/'index.json'),summary=kit['summary'])
        for n in kit['removed']:del rows[n]
        for n,r in kit['modules'].items():
            f=d/(n+'.stl')
            assert hashfile(f)==r['h1']['stl_sha256']
            t=np.array(tf[frame_tag(r)])
            m=trimesh.load_mesh(f).apply_transform(t)
            changes[n]=m
            rows[n]=dict(r,com_mm=(t@np.r_[r['com_mm'],1])[:3],bbox_mm=m.bounds)
    for n,r in rows.items():
        dest=out/r['mesh_stl']
        if n in changes:changes[n].export(dest)
        else:copy(SRC/r['mesh_stl'],dest)
    bounds=np.array([r['bbox_mm']for r in rows.values()])
    data['parts']=list(rows.values())
    data['summary']=dict(part_count=len(rows),assembly_name='V10.1 inspection trial',bbox_min_mm=bounds[:,0].min(0),bbox_max_mm=bounds[:,1].max(0))
    data['step_file']=None
    data['metadata']=dict(stance=data['metadata']['stance'],source_sha256=hashfile(SRC/'manifest.json'),details=details,scope='Visual and clearance study only. No mass or dynamics contract. No production joints.')
    dump(out/'manifest.json',data)
    print(out,len(rows),details.get('adapter_kg_each'),details.get('vendor_mesh_bounds_mm'),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--kits',nargs='*',default=[])
    p.add_argument('--bare',action='store_true',help='Retain parent hands and drives')
    a=p.parse_args()
    fit(a.out,a.kits,a.bare)

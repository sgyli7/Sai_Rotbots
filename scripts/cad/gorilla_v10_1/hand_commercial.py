"""Standard or short Tesollo DG-5F pair on the unchanged trial flange, in neutral review pose.

Import every URDF visual (including multipart COLLADA material groups).
The USD, force and tactile variants are deliberately excluded.
No control or production hardware contract is created by this installation.
"""
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import shutil
import numpy as np
from scipy.spatial.transform import Rotation
import trimesh
from hand_trial import BASE, arms, copy, origin, tr, xyz, hashfile, dump, H

SOURCE=BASE/'gripper'
VENDOR=BASE/'tesollo_model/dg5f'
ROOT=H/'dg5f'
OUT=ROOT/'stock'
# Right-hand URDF angles in deg. The little finger first cups at the palm.
POSE=((49.,-14.,19.,14.),(-3.,11.,22.,12.),(-.5,13.,25.,14.),
      (1.5,16.,29.,16.),(8.,3.5,24.,27.))

def visual(f):
    tree=ET.parse(f)
    assert tree.find('.//{*}up_axis').text=='Z_UP'
    assert float(tree.find('.//{*}unit').get('meter'))==1
    assert len(tree.findall('.//{*}geometry'))==1
    assert np.allclose(xyz(tree.find('.//{*}matrix').text).reshape(4,4),np.eye(4))
    # Multiple materials on the palm, base and distal pads. Restrict only
    # indices (vertex offsets), never the material groups.
    source=tree.find('.//{*}vertices/{*}input').get('source')[1:]
    verts=xyz(tree.find(f".//{{*}}source[@id='{source}']/{{*}}float_array").text).reshape(-1,3)
    faces=[]
    for group in tree.findall('.//{*}triangles'):
        props=group.findall('{*}input')
        stride=1+max(int(n.get('offset')) for n in props)
        offset=next(int(n.get('offset')) for n in props if n.get('semantic')=='VERTEX')
        arr=np.fromstring(group.find('{*}p').text,sep=' ',dtype=int)[offset::stride].reshape(-1,3)
        assert len(arr)==int(group.get('count'))
        faces.append(arr)
    return trimesh.Trimesh(1000*verts,np.concatenate(faces),process=False)

def hand(side,world,pose=POSE,short=False):
    fname='dg5f_'+('right' if side=='R' else 'left')+('_short' if short else '')+'.urdf'
    path=VENDOR/fname
    robot=ET.parse(path)
    # Local +X is palmar, +Z distal. Right thumb +Y, left thumb -Y.
    clock=180 if side=='R' else 0
    mount=arms(side)@tr(Rotation.from_euler('z',clock,degrees=True).as_matrix(),np.zeros(3))
    W=world@mount
    tf={'link_mount':np.eye(4)}
    q={}
    axes={}
    parents={}
    for joint in robot.findall('joint'):
        name=joint.get('name')
        par=joint.find('parent').get('link')
        child=joint.find('child').get('link')
        parents[child]=par
        m=tf[par]@origin(joint)
        if joint.get('type')=='revolute':
            finger,n=map(int,name.split('_')[1:])
            axis=xyz(joint.find('axis').get('xyz'))
            # A mirror across vendor Y flips axial vectors on X and Z.
            sign=-1. if side=='L' and axis[1]==0. else 1.
            a=sign*np.deg2rad(pose[finger-1][n-1])
            lim=joint.find('limit')
            assert float(lim.get('lower'))<=a<=float(lim.get('upper')),name
            q[name]=float(a)
            axes[name]=dict(axis=axis,axis_world=W[:3,:3]@m[:3,:3]@axis,
                            origin_mm=(W@m)[:3,3],q_deg=np.rad2deg(a))
            m=m@tr(Rotation.from_rotvec(axis*a).as_matrix(),np.zeros(3))
        else: assert joint.get('type')=='fixed'
        tf[child]=m
    assert len(q)==20 and len(tf)==28
    assert np.isclose(np.linalg.det(W[:3,:3]),1)
    assert np.allclose(W[:3,0],[-1 if side=='R' else 1,0,0])
    assert (1 if side=='R' else -1)*W[1,1]>.95
    out={};meta={};mass=0.;moment=np.zeros(3)
    for link in robot.findall('link'):
        n=link.get('name')
        visual_node,=link.findall('visual')
        shape=visual_node.find('geometry/mesh')
        assert shape.get('scale') in (None,'1 1 1')
        f=VENDOR/shape.get('filename').removeprefix('package://')
        m=visual(f)
        m.apply_transform(tf[n]@origin(visual_node))
        out[n]=m
        inertia=link.find('inertial')
        kg=float(inertia.find('mass').get('value'))
        cm=(W@tf[n]@origin(inertia))[:3,3]
        mass+=kg
        moment+=cm*kg
        meta[n]=dict(vendor_mesh=str(f.relative_to(VENDOR)),sha256=hashfile(f),
                     link_to_mount=tf[n],parent=parents.get(n),triangles=len(m.faces),
                     kg=kg,com_mm=cm)
    bounds=np.array([v.bounds for v in out.values()])
    assert abs(bounds[:,0,2].min())<1.e-4
    for m in out.values():m.apply_transform(W)
    info=dict(filename=fname,urdf_sha256=hashfile(path),dof=len(q),q_rad=q,
              clock_deg=clock,mount_in_arm_frame=mount,mount_world=W,
              axes=axes,links=meta,urdf_kg=mass,urdf_com_mm=moment/mass,
              vendor_mesh_bounds_mm=np.array([bounds[:,0].min(axis=0),bounds[:,1].max(axis=0)]))
    return out,info

def fit(out=OUT,short=False):
    style='short' if short else 'standard'
    data=json.loads((SOURCE/'manifest.json').read_bytes())
    tf=np.asarray(data['metadata']['stance']['world_transforms_mm']['arm'])
    keep=[r for r in data['parts']if not r['name'].startswith('dg_') or r['name'].startswith('dg_adapter_')]
    assert len(data['parts'])-len(keep)==58
    retained={r['name']:r for r in keep}
    extra={};hands={}
    for s in ('R','L'):
        meshes,details=hand(s,tf,short=short)
        hands[s]=details
        for link,m in meshes.items():
            n='dg_'+link+'_'+s
            material='373B3C'
            if link in ('link_mount',):material='777B77'
            if link in ('link_base','link_palm'):material='464A49'
            if link.endswith(('_3','_4')):material='565B59'
            if link.endswith('_tip'):material='282B2C'
            extra[n]=m
            rgba=[c/255 for c in bytes.fromhex(material)]+[1.]
            retained[n]=dict(name=n,mesh_stl='meshes/'+n+'.stl',link='hand_'+s,subassembly='arm_'+s,
                role=f'Tesollo DG-5F {style} vendor visual mesh in selected static pose',
                material='graphite_fit',rgba=rgba,finish='graphite',com_mm=details['links'][link]['com_mm'],
                bbox_mm=m.bounds)
    (out/'meshes').mkdir(parents=True)
    shutil.copytree(SOURCE/'ink',out/'ink',copy_function=copy)
    shutil.copyfile(VENDOR.parent/'LICENSE',out/'LICENSE.Tesollo')
    for n,r in retained.items():
        dest=out/r['mesh_stl']
        if n in extra:extra[n].export(dest)
        else:copy(SOURCE/r['mesh_stl'],dest)
    details=data['metadata']['details']
    for k in ('urdf_sha256','q_rad','vendor_mesh_bounds_mm','mount_in_arm_frame'):
        details[k]={s:h[k]for s,h in hands.items()}
    details['vendor_standard']=f'Tesollo DG-5F {style}, bilateral URDF'
    details['degrees_of_freedom_per_hand']=20
    details['hand_reference_file']='hands.json'
    dump(out/'hands.json',hands)
    rows=list(retained.values())
    bounds=np.array([r['bbox_mm']for r in rows])
    data['parts']=rows
    data['summary']=dict(part_count=len(rows),assembly_name=f'V10.1 Tesollo DG-5F {style} visual trial',
                       bbox_min_mm=bounds[:,0].min(0),bbox_max_mm=bounds[:,1].max(0))
    data['metadata']['donor_sha256']=hashfile(SOURCE/'manifest.json')
    data['metadata']['scope']='Bilateral DG-5F static visual fit. Original wrist adapter geometry retained. No mass, dynamics, fit or hardware qualification.'
    dump(out/'manifest.json',data)
    print(out,len(retained),len(extra))
    for s,h in hands.items():
        print(s,h['vendor_mesh_bounds_mm'],h['urdf_kg'],h['urdf_com_mm'])
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--short',action='store_true')
    args=parser.parse_args()
    fit(ROOT/'short' if args.short else OUT,short=args.short)

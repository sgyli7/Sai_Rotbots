"""Cross-check wrist mounting and 20-DoF kinematics independent of the DAE importer.

Mesh sections are indicative, not a thread or fastener specification.
Only vendor model files are read, no change to vendor physics.
"""
from pathlib import Path
import json
import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.sparse import coo_matrix
from scipy.spatial.distance import cdist
import trimesh
import mujoco as mj
from hand_commercial_check import ROOT,OUT,sha,hands,mesh

def rings(m,h):
    lines=trimesh.intersections.mesh_plane(m,[0,0,1],[0,0,h])
    points,inv=np.unique(lines.reshape(-1,3).round(5),axis=0,return_inverse=True)
    links=inv.reshape(-1,2)
    adj=coo_matrix((np.ones(len(links)),(links[:,0],links[:,1])),shape=(len(points),)*2)
    count,tags=connected_components(adj,directed=False)
    circles=[]
    for i in range(count):
        ring=points[tags==i,:2]
        low=ring.min(axis=0)
        high=ring.max(axis=0)
        xy=(high+low)*.5
        circles.append(dict(center_mm=xy.tolist(),pitch_diameter_mm=float(2*np.linalg.norm(xy)),
                            extent_mm=(high-low).tolist()))
    return circles
def inspect(s):
    metadata=hands[s]
    inv=np.linalg.inv(metadata['mount_world'])
    mount=mesh('dg_link_mount_'+s).copy().apply_transform(inv)
    adapter=mesh('dg_adapter_'+s).copy().apply_transform(inv)
    face=rings(mount,.25)
    wrist=rings(adapter,-.8)
    def centers(objects):
        c=np.array([p['center_mm']for p in objects if abs(p['pitch_diameter_mm']-50)<.05])
        assert c.shape==(4,2)
        return c
    mismatch=cdist(centers(face),centers(wrist)).min(axis=1)
    f=ROOT.parent/'dg4f/tesollo_model/dg5f'/Path(metadata['filename']).with_suffix('.xml')
    model=mj.MjModel.from_xml_path(str(f))
    assert model.nq==20
    sim=mj.MjData(model)
    mapping={}
    names={model.joint(i).name for i in range(model.njnt)}
    for name,q in metadata['q_rad'].items():
        target=name if name in names else name.replace('joint','joing')
        mapping[name]=target
        sim.joint(target).qpos[0]=q
    mj.mj_forward(model,sim)
    errors=[]
    for i in range(1,model.nbody):
        link=model.body(i).name
        t=np.array(metadata['links'][link]['link_to_mount'])
        e1=float(np.linalg.norm(sim.body(i).xpos*1000-t[:3,3]))
        e2=float(np.linalg.norm(sim.body(i).xmat.reshape(3,3)-t[:3,:3]))
        errors.append(dict(name=link,position_error_mm=e1,rotation_matrix_norm_error=e2))
    assert max(a['position_error_mm'] for a in errors)<1e-4
    assert max(a['rotation_matrix_norm_error']for a in errors)<1e-6
    collisions=[dict(a=model.mesh(model.geom(c.geom1).dataid[0]).name,
                     b=model.mesh(model.geom(c.geom2).dataid[0]).name,
                     distance_mm=float(c.dist*1000))for c in sim.contact]
    return dict(model_sha256=sha(f),joint_mapping=mapping,kinematic_crosscheck=errors,
                xml_collision_contacts=collisions,
                mount_bounds_mm=mount.bounds.tolist(),adapter_bounds_mm=adapter.bounds.tolist(),
                axial_gap_with_tessellation_error_mm=float(mount.bounds[0,2]-adapter.bounds[1,2]),
                mount_face_z_0p25_mm=face,adapter_face_z_minus_0p8_mm=wrist,
                worst_radial_hole_center_mismatch_mm=float(max(mismatch)))
if __name__=='__main__':
    report=dict(review=__doc__,manifest=sha(OUT/'manifest.json'),hands=sha(OUT/'hands.json'),mujoco=mj.__version__,
                catalog_reference='https://www.tesollo.com/resources/robotic-hand-product-comparison',
                catalog_standard_kg=1.763,catalog_length_mm=285.6,catalog_wrist_mm=69.8,
                limitations='Vendor DAE wrist sections show four shared mounting locations. The mesh does not show a central cable passage through the vendor mount. Contact data below are from stock MJCF convex mesh proxies, not proof of actual component interference. Verify collision proxies before building a live actuator model.',
                by_side={s:inspect(s)for s in ('R','L')})
    if OUT.name=='short':
        del report['catalog_standard_kg']
        report.update(catalog_length_mm=237.6,catalog_short_including_cable_kg=1.570,catalog_wrist_mm=22.)
    for s,k in report['by_side'].items():
        print(s,k['worst_radial_hole_center_mismatch_mm'],k['axial_gap_with_tessellation_error_mm'],len(k['xml_collision_contacts']))
    (ROOT/(OUT.name+'_datum.json')).write_text(json.dumps(report,indent=2)+'\n')

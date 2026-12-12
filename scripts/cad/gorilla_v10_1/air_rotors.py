"""Analytic full-turn radial/axial clearances and sources for display."""
from air import *
from scipy.spatial.transform import Rotation

def run():
    report={}
    for family,stator,impeller,x,y,z in SITES:
        f=FANS[family]
        for tag in ('R','L'):
            name=impeller+'_'+tag
            pts=trimesh.load(DIR/(name+'.stl'),process=False).vertices.copy()
            if tag=='L':pts[:,0]*=-1.
            if family=='rear':
                ori=np.array([0.,-310.,1887.])
                pts=(pts-ori)@Rotation.from_euler('x',-17,degrees=True).as_matrix().T+ori
            pts-=np.array([x,y,z])
            radius=np.linalg.norm(pts[:,[0,2]],axis=1).max()
            bore=2. if family=='upper'else 3.
            check=dict(max_rotor_radius_mm=radius,blade_wall_mm=f['bore']-radius,
                blade_to_bridge_mm=pts[:,1].min()-2.45,blade_to_stator_mm=pts[:,1].min()-4.70,
                rotor_to_inlet_mm=15-pts[:,1].max(),spindle_nominal_radial_mm=.18)
            assert min(check.values())>0.
            report[name]=check
    data=dict(kit=hashfile(DIR/'index.json'),results=report,
        scope='Coaxial cylinders and planar limits. Radius and axial coordinates are invariant through 360 degrees about the local fan axis. Blade outer edge is ruled between polygon sections, with maximum radius at a vertex. Nominal sizing only; no runout, tolerance, wire-exit or mounting qualification.',
        sources={s:dict(url=f['source'],pdf_pages=f['pages'],sha256=hashfile(OUT/(f['sku']+'.pdf'))if (OUT/(f['sku']+'.pdf')).is_file()else None)for s,f in FANS.items()})
    dump(OUT/'rotors.json',data)
    print(report)
if __name__=='__main__':run()

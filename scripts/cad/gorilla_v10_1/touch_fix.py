"""Rebind six legacy cap representations to a removable mechanical hatch.
Load after touch. The aperture and all screen occurrences remain unchanged.
"""
from touch import *
import v101_kit as vk
Q=H/'parts/touch'
FIX=H/'parts/touch_fix'
SPINE='torso_dorsal_spine'
def build():
    k=Kit('touch_fix')
    prev=json.loads((Q/'index.json').read_text())
    old={**REG,**prev['modules']}
    hatch=local(one(bd.import_brep(Q/(HATCH+'.brep'))))
    wall=local(source(SPINE))
    moved=[]
    def add(n,s,mat,tone,role):
        k.add(n,world(one(s)),'torso_dorsal_pack','torso',mat,tone,role,
              comment='Mechanism study, nominal tolerance and thread cylinders only. Validate torque, finish, fatigue and sealing.',tol=.048)
        if n in old:moved.append(n)
    pairs=[]
    for i,z in enumerate((-100.5,-39.5,35.5)):
        for side,sg in [('L',-1),('R',1)]:
            x=53*sg
            n='torso_dorsal_hatch_screw_'+str(i)+'_'+side
            mid=local(source(n)).bounding_box().center()
            assert abs(mid.X-x)+abs(mid.Z-z)<1.e-5
            # Close around the original perimeter lip without interrupting
            # its seal. Integral post and arm run around the seal from behind.
            rear_arm=box(48.5,86.,20.5,26.,z-5.3,z+5.3,3.8,1)
            heel=box(80.25,86.,11.25,25.,z-5.3,z+5.3,1.6,1)
            one_side=one(rear_arm.fuse(heel,cy(5.,26.,53,z,5.25)))
            if sg<0:one_side=mirror_x(one_side)
            # Round left and slotted right registration at the middle station.
            # The datum lip remains captive on the threaded post after release.
            thru=cy(-1,6,x,z,2.25)
            if i==1:
                one_side=one(one_side.fuse(cy(2.15,5.8,x,z,3.2)))
                if sg<0:thru=cy(-1.,6.,x,z,3.30)
                else:thru=box(x-3.85,x+3.85,-1.,6.,z-3.3,z+3.3,3.28,1)
            one_side=one(one_side.cut(cy(1.75,5.,x,z,2.25),cy(5.,15.25,x,z,2.)))
            wall=one(wall.fuse(one_side))
            hatch=one(hatch.cut(thru,cy(-.4,.8,x,z,5.10)))
            add(n,screw_y(x,z,0.,4.,14.,1),'steel','graphite','M4x14 through hatch, 9 mm nominal engagement at integral receiver')
            add('touch_capture_washer_'+str(i)+'_'+side,cy(0,.8,x,z,4.90,2.20),'steel','graphite','Retained silhouette. 9.8 mm OD recessed load washer')
            pairs.append(dict(screw=n,position_mm=[x,0.,z],thread_engagement_mm=9.,counterbore_depth_mm=.80,
                              seat='round' if i==1 and sg<0 else ('slot' if i==1 else 'clearance')))
    for n,sh,role in [(HATCH,hatch,'Retain 6 face seats at original centers. One round and one expansion slot locate the door.'),
                      (SPINE,wall,'Original dorsal spine with six integral returned thread bosses. External form unchanged.')]:
        r=old[n];add(n,sh,r['material'],r['finish'],role)
    k.details.update(source_revision_c=hashfile(C/'manifest.json'),required_touch=hashfile(Q/'index.json'),
        sequential_overwrite=[HATCH],pairs=pairs,limits=['Concept receiver with idealized threads. Manufacture, screw-head tooling, fatigue, seal compression and vibration retention not approved.','Requires disconnecting the HMI pigtail before moving the hatch.'])
    # Kit bookkeeping references the installed touch hatch, not the pre-cut C.
    prev_kg=sum(old[n]['mass_kg']for n in moved)
    k.done()
    ix=json.loads((FIX/'index.json').read_text())
    ix['summary'].update(removed_kg=prev_kg,delta=ix['summary']['kg']-prev_kg)
    dump(FIX/'index.json',ix)
    print(ix['summary'])
    total=ix['summary']['kg']
    dump(FIX/'selection.json',dict(groups=[dict(id='touch_lock',sku='Integral receiver and M4x14 retention',grade='geometry',
        basis='Neutral CAD volumes and material densities, includes modified spine and drilled hatch',members=list(k.rows),
        kg=[total*.95,total,total*1.05],source='scripts/cad/gorilla_v10_1/touch_fix.py')],replacements={n:[n]for n in moved},retired={}))
if __name__=='__main__':build()

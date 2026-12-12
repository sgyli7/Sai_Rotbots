"""Concealed field rib seats. Neutral millimetres. Static interface proposals,
not load-tested or hydraulic hardware. Retain every existing occurrence.
"""
from parent_cache import *
from hand_trial import frame_tag
import json
from pathlib import Path
import numpy as np
from functools import lru_cache

FIELD=H/'field/posed'
REF=json.loads((FIELD/'manifest.json').read_text())
ROWS={r['name']:r for r in REF['parts']}
DEST=H/'parts/rib_fit'
BULK='torso_flank_bulkhead_frame'

@lru_cache(None)
def source(n):
    r=ROWS[n]
    h=r.get('h1',{})
    if h.get('kit') and (H/'parts'/h['kit']/(n+'.brep')).is_file():
        f=H/'parts'/h['kit']/(n+'.brep')
        assert hashfile(f)==h['brep_sha256'],n
        return bd.import_brep(f)
    return parent(n)

def build():
    k=Kit('rib_fit')
    interfaces={}
    frame=source(BULK)
    for side,sign in [('R',1),('L',-1)]:
        def name(s):return 'torso_'+s+'_'+side
        rib=name('flank_bionic_ribs')
        unit=name('side_rib_manifold')
        def orient(s):return s if sign==1 else mirror_x(s)
        def register(stem,body,mates,role,material='alu',tone='iron'):
            key=name('thoracic_'+stem)
            k.add(key,body,'torso','torso',material,tone,role,tol=.03)
            interfaces[key]=mates
            print(key,round(k.rows[key]['mass_kg'],5),flush=True)
        for tag,y,z,a,b,near,R in [('heel',-143,1719,181,218,196,6.1),('apex',-231,1833,220,254,235,5.8)]:
            # Matched relief on both sides. Retain only the component
            # between the side frame and the inside face of the rib.
            rough=orient(cx(a,b,y,z,R))
            candidates=rough.cut(frame,source(rib)).solids()
            pick=[s for s in candidates if s.is_inside((near*sign,y,z))]
            assert len(pick)==1,(tag,[s.volume for s in candidates])
            register('rib_'+tag,pick[0],[BULK,rib],'Profiled bonded saddle joining rib inner wall to fixed flank frame')
        for tag,y in [('aft',-80),('fore',45)]:
            core=box(194,217,y-7,y+7,1679.,1685.,1,0)
            register('web_'+tag,orient(core),[BULK,unit],'Lower hidden manifold shear seat on internal rail')
            top=box(194,200,y-7,y+7,1718.9,1721.6,.6,0)
            register('upper_'+tag,orient(top),[BULK,unit],'Upper anti-rocking pad, clear of manifold wall edges')
        register('plug_seat',orient(cx(238,242,-18,1682,10.45,5.8)),[unit,name('side_manifold_cap')],'Recessed retainer ring in existing cap counterbore')
        for name0,y,r in [('flex_hose',24.,9.2),('copper_line',-34.,6.8)]:
            body=cz(1640.5,1642.,222,y,r,r*.65)
            register('socket_'+name0,orient(body),[unit,name('ribcage_'+name0)],'Nominal union ferrule at existing manifold port. Fluid passages and seals unqualified.')
    k.details=dict(field_sha256=hashfile(FIELD/'manifest.json'),interfaces=interfaces,
        scope=__doc__,method='Fixed bonded or integral seats on existing faces. No adhesive thickness, holding strength, vibration, hydraulic continuity or energized use approved.')
    return k
if __name__=='__main__':
    build().done()

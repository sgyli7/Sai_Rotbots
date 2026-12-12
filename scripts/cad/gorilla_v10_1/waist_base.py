"""Common field pose / neutral CAD lookup for the revised, two-axis waist."""
from v101_kit import *
from power_service import common,distance,obb,read
import functools
S=H/'revision_c/neutral'
F=H/'field/posed'
OUT=H/'waist_work'
OLD_RODS=['waist_'+r+'_strut_'+s for r in ('front_stabilizer','rear_spine') for s in 'RL']
YOKE='waist_gimbal_yoke'
PITCH='waist_pitch_actuator_drum'
YAW='waist_yaw_stator_drum'
ROWS={r['name']:r for r in read(S/'manifest.json')['parts']}
POSED=read(F/'manifest.json')
CURRENT={r['name']:r for r in POSED['parts']}
NATIVE={}
for key in POSED['metadata']['field_kits']:
    d=H/'parts'/key
    ix=read(d/'index.json')
    assert POSED['metadata']['details'][key]['sha256']==hashfile(d/'index.json')
    for n in ix['removed']:ROWS.pop(n,None)
    for n,r in ix['modules'].items():ROWS[n]=r;NATIVE[n]=d/(n+'.brep')
@functools.lru_cache(None)
def solid(n):
    return one(bd.import_brep(NATIVE.get(n,S/'native'/(n+'.brep'))))
def candidates(sh,near,ex=()):
    a,b=obb(sh)
    for n,r in ROWS.items():
        if n in ex:continue
        u,v=np.array(r['bbox_mm'])
        if np.max(np.maximum(u-b,a-v))<=near:yield n
def diag():
    entries={}
    for n in OLD_RODS:
        s=solid(n)
        assert np.isclose(s.volume,CURRENT[n]['volume_mm3'])
        d={}
        for label,(z0,z1)in [('lower',(1423.,1438.5)),('upper',(1493.5,1509.))]:
            cap=bd.Compound(children=s.intersect(box(-140,140,-190,170,z0,z1)).solids())
            ds=[]
            for m in candidates(cap,85,OLD_RODS):
                ds.append((distance(cap,solid(m)),m,ROWS[m]['link']))
            d[label]=sorted(ds)[:6]
            print(n,label,d[label][:4],flush=True)
        entries[n]=d
    dump(OUT/'original_gaps.json',dict(kit=hashfile(F/'manifest.json'),end_region_mm=15,evidence=entries))
if __name__=='__main__':diag()

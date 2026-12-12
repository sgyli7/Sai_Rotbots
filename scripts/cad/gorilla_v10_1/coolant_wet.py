"""Hydraulic continuity audit on C plus the final heat, air and display kits.
Each node is an actual closed wetted cavity. An edge must share a positive 2D
port area and have no positive common volume. No edits to assembly bodies.
"""
from coolant_tools import *
import gorilla_v10_occt as ck
from multiprocessing import get_context
from itertools import pairwise
WET={}
def port(pair):
    a,b=pair
    u,v=WET[a],WET[b]
    try:
        g=u.fuse(v)
        area=(u.area+v.area-g.area)/2.
        return dict(a=a,b=b,area_mm2=area,solid_count=len(g.solids()),valid=g.is_valid)
    except Exception as exc:return dict(a=a,b=b,error=repr(exc))
def check(field=False):
    wet=W/'wet';limits={};pins={}
    rows=dict(P)
    inputs={k:SRC/'native'/(k+'.brep')for k in rows}
    for key in ['coolant','air','touch']+(['touch_fix']if field else []):
        d=H/'parts'/key
        if not (d/'index.json').exists():continue
        patch=json.loads((d/'index.json').read_text())
        pins[key]=hashfile(d/'index.json')
        for n in patch['removed']:rows.pop(n,None)
        for n,r in patch['modules'].items():
            rows[n]=r;inputs[n]=d/(n+'.brep')
    for f in wet.glob('*.brep'):
        g=one(bd.import_brep(f))
        assert g.is_valid
        WET[f.stem]=g
        bb=g.bounding_box();limits[f.stem]=np.array([list(bb.min),list(bb.max)])
    manifold=D+'collector'
    main=[manifold,*['coolant_'+s for s in ('suction','pump_head','rising_main','compute_plate','hot_takeoff','degas_tee','hot_downcomer','distribution')]]
    edges=list(pairwise(main))+[('coolant_degas_tee','coolant_volume_compensator')]
    for side in '_R','_L':
        path=[main[-1],*[stem+side for stem in ('torso_coolant_manifold','coolant_radiator','coolant_outlet','coolant_expander',
             D+'cooler_ferrule',D+'coolant_return',D+'collector_ferrule')],manifold]
        edges+=list(pairwise(path))
    assert set(WET)=={n for p in edges for n in p}
    jobs=[];names=list(WET);idx={n:i for i,n in enumerate(names)}
    ck.SHAPES[:]=[WET[n].wrapped for n in names]
    for n,(a,b) in limits.items():
        for m,r in rows.items():
            l,h=np.array(r['bbox_mm'])
            if np.all(np.maximum(a,l)<=np.minimum(b,h)+.01):
                name=m+'(dry)'
                if name not in idx:
                    idx[name]=len(names);names.append(name)
                    ck.SHAPES.append(bd.import_brep(inputs[m]).wrapped)
                jobs.append((idx[n],idx[name]))
        for m,(l,h)in limits.items():
            if m>n and np.all(np.maximum(a,l)<=np.minimum(b,h)+.01):jobs.append((idx[n],idx[m]))
    print(len(jobs),'wet/dry broad-phase candidates',flush=True)
    records=[]
    with get_context('fork').Pool(5)as pool:
        joins=list(pool.imap(port,edges))
        for r in joins:print(r,flush=True)
        for (i,j),r in zip(jobs,pool.imap(ck.common,jobs)):
            if r:print(names[i],names[j],r,flush=True)
            records.append(dict(pair=[names[i],names[j]],**r))
    dump(W/('field_wet_audit.json' if field else 'wet_audit.json'),dict(kit_sha256=pins,cavities=len(WET),ports=joins,records=records))
    assert all(r.get('valid')and r['solid_count']==1 and r['area_mm2']>1. for r in joins)
    assert all(len(r)==1 for r in records)
if __name__=='__main__':check('--field' in sys.argv)

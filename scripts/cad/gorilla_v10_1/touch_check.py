"""Static OCCT and disassembly witnesses for the retained dorsal hatch."""
from touch import *
from power_service import common,distance,obb,read
import itertools,functools
KIT=H/'parts/touch'
@functools.lru_cache(None)
def solid(n):
    if n in modules:
        path=KIT/(n+'.brep')
        assert hashfile(path)==modules[n]['h1']['brep_sha256']
        return one(bd.import_brep(path))
    return source(n)
idx=read(KIT/'index.json')
modules=idx['modules']
merged={n:r for n,r in REG.items()if n not in idx['removed']};merged.update(modules)
def verify():
    static=[];touch={};collisions=[]
    def shortlist(o,exclude=(),d=.0001):
        a,b=obb(o)
        for n,r in merged.items():
            if n in exclude:continue
            u,v=np.array(r['bbox_mm'])
            if np.max(np.maximum(u-b,a-v))<=d:yield n
    for n in modules:
        a=solid(n)
        assert a.is_valid
        for m in shortlist(a,[n]):
            if m in modules and m<n:continue
            b=solid(m);val=common(a,b);gap=distance(a,b)
            row=dict(a=n,b=m,common_mm3=val,gap_mm=gap)
            static.append(row)
            if abs(val)>.0001:collisions.append(row);print('collision',row,flush=True)
            if gap<.00001:touch.setdefault(n,[]).append(m);touch.setdefault(m,[]).append(n)
    seen=set();wave=[HATCH]
    while wave:
        n=wave.pop()
        if n not in seen:seen.add(n);wave+=touch.get(n,[])
    missing=sorted(set(modules)-seen)
    print('static',len(static),'collisions',len(collisions),'missing',missing,flush=True)
    def gauge(name,o,excluded,metric=False):
        g=world(o);hits=[];close=[]
        for n in shortlist(g,excluded):
            b=solid(n);v=common(g,b)
            if abs(v)>.0001:hits.append(dict(body=n,volume_mm3=v))
            if metric: close.append([n,distance(g,b)])
        print(name,hits,flush=True)
        return dict(case=name,hits=hits,near=close)
    # PCB plus bezel move with the original panel away from the back.
    runs=[]
    fast={n for n in merged if n.startswith('torso_dorsal_hatch_screw_')}
    assert len(fast)==6
    runs.append(gauge('added hardware normal extension 160mm',rect(112,65,-163.,20.30),set(modules)|fast))
    # Connector boot and plug exclusion volume. No operational harness path asserted.
    runs.append(gauge('unplug envelope',box(31,45,11,45,-8.5,8.5,.9,1),{'touch_harness_boot'}))
    for n in sorted(fast):
        o=local(solid(n));c=o.bounding_box().center()
        runs.append(gauge(n+'_tool',cy(-90,-3.4,c.X,c.Z,4),{n}))
    # Original door profile at several free-space normal offsets, exact solids.
    path=[]
    for t in (0.,.5,1.,2.,4.,8.,12.,16.,20.,30.,50.,90.,150.):
        path.append(gauge('door_%s'%t,local(solid(HATCH)).translate((0,-t,0)),set(modules)|fast))
    off=[]
    for n in sorted(modules):
        if '_screw_' not in n:continue
        c=local(solid(n)).bounding_box().center()
        y=local(solid(n)).bounding_box().max.Y
        off.append(gauge(n+'_tool',cy(y,86,c.X,c.Z,2.4),set(merged)-set(modules)|{n}))
    data=dict(kit=hashfile(KIT/'index.json'),neutral=hashfile(C/'manifest.json'),script=hashfile(Path(__file__)),
              total=len(merged),static_pairs=len(static),static=static,collisions=collisions,unconnected=missing,access=runs,sampled_original=path,bench_tool=off,
              statement='HMI branch only. 160 mm rectangular sweep for new parts. Exact parent panel sampled separately. Straight tool gauges only. No captive fastener, termination or flex fatigue release.',
              installation_candidate=not collisions and not missing,
              packaging_only=not any(q['hits']for q in runs+off+path),release=False)
    dump(OUT/'touch_check.json',data)
    assert data['installation_candidate']
if __name__=='__main__':verify()

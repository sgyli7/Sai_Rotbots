"""Station and access witnesses on the sequentially installed touch and touch_fix kits."""
from touch_fix import *
from power_service import common,distance,obb,read
import functools,itertools

def run():
    merged=REG.copy();paths={};sources={};owners={}
    for key in ('touch','touch_fix','air','coolant'):
        base=H/'parts'/key
        if not (base/'index.json').exists():
            assert key=='coolant'
            continue
        ix=read(base/'index.json')
        sources[key]=hashfile(base/'index.json')
        if key=='touch_fix':assert ix['extra']['required_touch']==sources['touch']
        for n in ix['removed']:merged.pop(n)
        for n,r in ix['modules'].items():
            if n in owners:assert n==HATCH and owners[n]=='touch' and key=='touch_fix'
            owners[n]=key;paths[n]=base/(n+'.brep');merged[n]=r
    @functools.lru_cache(None)
    def sh(n):
        if n not in paths:return source(n)
        assert hashfile(paths[n])==merged[n]['h1']['brep_sha256']
        s=one(bd.import_brep(paths[n]));assert s.is_valid
        return s
    def near(shp,exclude):
        a,b=obb(shp)
        for n,r in merged.items():
            if n in exclude:continue
            u,v=np.array(r['bbox_mm'])
            if np.max(np.maximum(u-b,a-v))<=.0001:yield n
    def check(label,shape,exclude):
        hits=[]
        for n in near(shape,exclude):
            v=common(shape,sh(n))
            if abs(v)>.0001:hits.append(dict(other=n,volume_mm3=v))
        if hits:print('blocked',label,hits,flush=True)
        return dict(label=label,hits=hits)
    ids=[n for n in owners if owners[n]=='touch_fix']
    old=set();checks=[]
    for n in ids:
        old.add(n)
        checks.append(check('static_'+n,sh(n),old))
    print('static complete',len(merged),flush=True)
    seats=[];paths_tool=[]
    for row in read(FIX/'index.json')['extra']['pairs']:
        x,_,z=row['position_mm']
        screw=row['screw'];washer=screw.replace('torso_dorsal_hatch_screw_','touch_capture_washer_')
        vals={}
        for a,b in ((screw,SPINE),(screw,washer),(washer,HATCH),(HATCH,SPINE)):
            vals[a+'__'+b]=distance(sh(a),sh(b))
        assert max(vals.values())<.0001
        seats.append(dict(old_cap_gap_mm=distance(source(screw),source(HATCH)),present=vals,screw=screw))
        assert seats[-1]['old_cap_gap_mm']>.99
        for kind,g in [('driver',cy(-109.,-3.4,x,z,4.7)),('cap',cy(-105.,0,x,z,3.5)),('thread',cy(-94.,14.,x,z,2))]:
            paths_tool.append(check(kind+'_'+screw,world(g),{screw}))
        paths_tool.append(check('washer_'+washer,world(cy(-105.,.8,x,z,4.90)),{screw,washer}))
    # The new integrated posts straddle (rather than overlap) the existing
    # module. Include a Y-sweep for each individual rectangular overbound.
    moving={n for n in owners if owners[n]=='touch' or n==HATCH}
    removed={n for n in owners if owners[n]=='touch_fix'}-{HATCH,SPINE}
    assert len(removed)==12
    shell=local(sh(HATCH));travel=[]
    for d in (0.,.5,1.5,2.,2.8,3.,4.,5.,8.,12.,16.,20.,30.,50.,90.,150.):
        travel.append(check('door_'+str(d),world(shell.translate((0,-d,0))),moving|removed))
    for n in sorted(moving-{HATCH}):
        a,b=np.round(obb(local(sh(n))),5)
        g=box(a[0],b[0],a[1]-160.,b[1],a[2],b[2])
        travel.append(check('hmi_'+n,world(g),moving|removed))
    unplug=check('connector_reserve',world(box(31.,45.,11.,45.,-8.5,8.5,.9,1)),{'touch_harness_boot'})
    groups=checks+paths_tool+travel+[unplug]
    report=dict(sources=sources,source_revision_c=hashfile(C/'manifest.json'),script=hashfile(Path(__file__)),
        checks=checks,seat_chain=seats,tools=paths_tool,door=travel,plug=unplug,
        static_only=not any(k['hits']for k in checks),full_geometry_screen=not any(k['hits']for k in groups),
        scope='Original blind caps replaced by headed through screws and integral return arms. Nominal contact chain only. Moving hatch sampled, other component sweeps conservative. No torque, seal pressure, undercut manufacture, electronic or flex release.',release=False)
    dump(OUT/'touch_fix_check.json',report)
    print(report['static_only'],report['full_geometry_screen'],flush=True)
if __name__=='__main__':run()

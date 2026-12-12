"""Full-translation volume witnesses for the removable lower power case, no energized operations.
Only cases defined below. Full rigid groups move together in neutral CAD coordinates.
"""
from parent_cache import *
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from itertools import chain
import argparse
OUT=H/'power_work'

def read(f):return json.loads(f.read_bytes())
def common(a,b):
    calc=BRepAlgoAPI_Common(a.wrapped,b.wrapped)
    assert calc.IsDone() and BRepCheck_Analyzer(calc.Shape()).IsValid()
    props=GProp_GProps()
    BRepGProp.VolumeProperties_s(calc.Shape(),props)
    return props.Mass()
def distance(a,b):
    fn=BRepExtrema_DistShapeShape(a.wrapped,b.wrapped)
    assert fn.IsDone()
    return fn.Value()
def obb(a):
    box=Bnd_Box()
    BRepBndLib.AddOptimal_s(a.wrapped,box,False,True)
    return np.array(box.Get()).reshape(2,3)

def check(keys):
    records=OLDPART.copy(); files={}; bound={}
    for key in keys:
        d=H/'parts'/key
        ix=read(d/'index.json')
        assert ix['source']==hashfile(BASE/'manifest.json')
        bound[key]=hashfile(d/'index.json')
        for n in ix['removed']:records.pop(n)
        for n,r in ix['modules'].items():
            assert n not in files
            files[n]=d/(n+'.brep');records[n]=r
    power=read(H/'parts/power/index.json')
    lower=power['extra']['replacements']['pelvis_avionics_core']
    assert len(lower)==47
    shape={}
    def sh(n):
        if n not in shape:
            s=one(bd.import_brep(files[n]) if n in files else parent(n))
            assert s.is_valid
            assert np.max(abs(obb(s)-np.array(records[n]['bbox_mm'])))<.10,n
            shape[n]=s
        return shape[n]

    def observe(label,move,static,axis,delta):
        bb=np.array([obb(sh(n))for n in move]); lo=bb[:,0].min(axis=0); hi=bb[:,1].max(axis=0)
        low=lo.copy();high=hi.copy()
        low[axis]+=min(delta,0);high[axis]+=max(delta,0)
        # Reuse actual CAD extents. Eliminate only OCCT shape tolerance from the box itself.
        loR=np.round(low,5);hiR=np.round(high,5)
        assert np.max(abs(loR-low))<2.e-6 and np.max(abs(hiR-high))<2.e-6
        solid=box(*list(chain.from_iterable(zip(loR,hiR))))
        entries=[]
        for n in static:
            a,b=np.array(records[n]['bbox_mm'])
            d=max(np.maximum(loR-b,a-hiR))
            if d>2.:continue
            val=common(solid,sh(n));gap=distance(solid,sh(n))
            print(label,n,'common_mm3',val,'min_distance',gap,flush=True)
            entries.append(dict(fixed=n,common_mm3=val,gap_mm=gap))
        return dict(case=label,members=move,active_fixed_count=len(static),axis=axis,delta_mm=delta,
                    swept_mm=[loR,hiR],pairs=entries,
                    overlaps=[s for s in entries if abs(s['common_mm3'])>.0001],
                    near=[s for s in entries if s['gap_mm']<1.])
    stop=['pelvis_lower_return']
    static=sorted(set(records)-set(stop))
    cases=[observe('heel_guard',stop,static,1,-275.)]
    static=sorted(set(static)-set(lower))
    cases.append(observe('drawer',lower,static,1,-380.))
    # Independent negative control: omitting heel guard removal must fail.
    blocked=observe('locked_control',lower,stop,1,-380.)
    actual=common(sh('power_housing').translate((0,-26,0)),sh('pelvis_lower_return'))
    assert actual>0.02 and len(blocked['overlaps'])
    # Nominal sliding contacts have no geometric production margin.
    rail=sh('pelvis_instrument_channel')
    offaxis=[]
    for n,offset in [('power_housing',(.1,0.,0.)),('power_housing',(-.1,0.,0.)),('power_housing',(0.,0.,-.1)),('power_lid',(0.,0.,.1))]:
        translated=sh(n).translate(offset)
        val=common(translated,rail)
        offaxis.append(dict(part=n,offset_mm=offset,common_mm3=val))
        print('fit check',n,offset,val,flush=True)
    # Free-space lid and electronics stack with enclosure outside the vehicle.
    moving=[n for n in lower if n in ['power_lid','power_protection_pcb','power_chopper_bank','power_disconnect_bank','power_isolator_land'] or n.startswith('power_power_mount_')]
    screws=[n for n in lower if n.startswith('power_lid_screw_')]
    rem=sorted(set(lower)-set(moving)-set(screws))
    a=observe('bench_lid',['power_lid'],rem,2,130.)
    # Full bounding box includes the empty pocket under the cover. For each
    # moving component, lift the lowest face above all fixed objects in turn.
    plate=[n for n in moving if n!='power_lid']
    b=observe('bench_electronics',plate,rem,2,130.)
    # Bounding box of lid includes the four posts inboard. Their exact swept
    # cylinders and an oversize rectilinear cap replace the loose-box result.
    volumes=[('lid_above_split',box(-82,82,-126,118,1199.8,1341.7))]
    volumes += [(f'post_{i}_{j}',cz(1175,1336,x,y,4.25)) for i,x in enumerate((-58,58)) for j,y in enumerate((-100,6))]
    narrow=[]
    for scope,obj in volumes:
        lo,hi=obb(obj)
        for n in rem:
            u,v=np.asarray(records[n]['bbox_mm'])
            if np.max(np.maximum(u-hi,lo-v))>.05:continue
            val=common(obj,sh(n));narrow.append(dict(scope=scope,fixed=n,common_mm3=val))
    body=sh('power_housing')
    # Check that all four cover fasteners clear the fixed objects at extraction.
    tools=[]
    for n in screws:
        x,y,z=records[n]['com_mm']
        gauge=cz(1208.1,1320,x,y,3.2)
        tools.append(dict(name=n,tool_clearance_diameter_mm=6.4,collisions=[u for u in moving+rem if common(gauge,sh(u))>.0001]))
    release=not any(c['overlaps']for c in cases) and not b['overlaps'] and not any(abs(v['common_mm3'])>.0001 for v in narrow) and not any(v['collisions']for v in tools)
    report=dict(source=bound,neutral_parent=hashfile(BASE/'manifest.json'),script=hashfile(Path(__file__)),
        scope='Rigid kit translation with harness disconnected. Swept rectangular overbounds, exact Common for nearby native solids. Does not verify flexible harnesses, tool access for rear guard or structural release.',
        cases=cases,omitted_guard_control=blocked,omitted_guard_actual_common_at_26mm=actual,offaxis_sensitivity=offaxis,
        bench_cover_rough_overbound=a,bench_cover_refined_sweep=narrow,bench_board=b,driver_tools=tools,
        nominal_geometric_translation_only=release,production_qualified=False,
        blockers=['Nominal tight guide contact. Manufacturing sliding fit not established.', 'Rear retaining panel fasteners are not included.', 'Thermal and flex routing allowances and live services require further checking.'])
    dump(OUT/'power_service.json',report)
    print('nominal geometric screen',release,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--kits',nargs='+',default=['pelvis','power'])
    check(ap.parse_args().kits)

"""Conservative continuous swept-volume checks. Powered operation is excluded.
Rigid translations in the inverse root frame, parked limbs. Includes external
support and tool envelopes. Stored nominal steel thread lands are allowed to
touch, not penetrate. No cable or connector qualification is inferred.
"""
from pelvis_service import *

TRAVEL=480.
PANEL_STROKE=720.
PARK_RISE=580.
SLACK=1.1
SADDLE='pelvis_bridge_saddle'
TRAY='pelvis_cell_tray'
PANEL=set(index['extra']['removable_group'])
CRADLE={'fixture_pallet_L','fixture_pallet_R'}
RETAIN={f'pelvis_release_{key}_{side}'for key in ['low','high']for side in 'RL'}
PILOT={f'pelvis_release_pilot_{side}'for side in 'RL'}
GUIDE_TERMS=('pack_end_stop_', 'pack_top_runner_','pack_bottom_skid_')
GAGES={}
RESERVES={'R':[[48,111,1300],[100,139,1314]],'L':[[-100,111,1300],[-48,139,1314]]}


def rectangle(bounds):
    return box(*bounds.T.ravel().tolist())


def sweep(bounds,distance):
    b=bounds.copy()
    b[0 if distance<0 else 1,1]+=distance
    return b


def colliders(n,obj,static):
    a=bound(obj)
    hits={}
    for key in sorted(static):
        if np.any(inter(a,bounds[key]) <= tol):continue
        v=common(obj,parts[key])
        hits[key]=float(v)
    problems={k:v for k,v in hits.items() if abs(v)>1e-6}
    return dict(name=n,tests=len(hits),hits=problems,volumes=hits)


def fixture(name,obj):
    assert name not in GAGES
    GAGES[name]=obj
    return obj


def keepouts():
    # These retained voids lie inside the respective removable packs. The
    # enclosing swept prism already covers them in every translated state.
    rows=[]
    for side,limits in RESERVES.items():
        name='reserved_connector_'+side
        volume=np.array(limits,dtype=float)
        frame=bounds['pack_frame_'+side]
        assert np.all(frame[0]<volume[0]) and np.all(frame[1]>volume[1])
        gauge=fixture(name,rectangle(volume))
        rows.append(colliders(name,gauge,parts))
    # Independent lower-drawer service must not require arch removal.
    # Only upper arch interaction is tested here; see power_service for the
    # remainder of that independent path and for the lower-case extraction.
    swept=rectangle(sweep(bounds['pelvis_lower_return'],-275.))
    for side in 'RL':
        name='pelvis_rear_arch_'+side
        test=colliders('lower_stroke_vs_'+name,swept,{name})
        test['distance_mm']=gap(swept,parts[name])
        rows.append(test)
    return rows


def seated():
    rows=[]
    for side in 'RL':
        arch='pelvis_rear_arch_'+side
        upper='pelvis_release_high_'+side
        lower='pelvis_release_low_'+side
        pilot='pelvis_release_pilot_'+side
        latch='pelvis_cell_latch'
        datums=[(arch,SADDLE),(arch,TRAY),(lower,TRAY),(upper,SADDLE),
                (lower,arch),(upper,arch),(pilot,SADDLE),(pilot,arch),
                (latch,arch),('pack_end_stop_0_'+side,latch),
                ('pack_end_stop_1_'+side,TRAY)]
        for i in ('0_','1_'):
            cross='pelvis_release_cross_'+i+side
            datums.extend([('pack_top_runner_'+i+side,SADDLE),
                           ('pack_bottom_skid_'+i+side,TRAY),
                           (cross,latch),(cross,arch)])
        for a,b in datums:
            target=.20 if (a,b)==(pilot,arch) else 0.
            actual=gap(parts[a],parts[b])
            assert abs(actual-target)<tol,(a,b,actual,target)
            rows.append(dict(pair=[a,b],gap_mm=actual,nominal_mm=target))
    return rows


def permits():
    result=[]
    for side,sgn in [('R',1),('L',-1)]:
        def facing(o):return o if sgn>0 else mirror_x(o)
        # Check contact pads and the approach volumes, not a fictional gravity fix.
        for key,x0,x1,y0,y1,z in [('aft',124,142,-194,-174,1199),('fore',129,142,123,142,1216)]:
            label=f'fixture_pad_{key}_{side}'
            stem=facing(box(x0,x1,y0,y1,800,z,2,2))
            fixture(label,stem)
            r=colliders(label,stem,parts)
            r['distance_to_tray']=gap(stem,parts[TRAY])
            assert r['distance_to_tray']<.001
            result.append(r)
            bounds[label]=bound(stem)
            parts[label]=stem
    return result


def attach_pallet():
    # The panel is never free-hanging. These two trolley shoes support its
    # lower flat terminals during screw withdrawal, translation and lift.
    seats=[]
    for side,x in [('R',134.),('L',-134.)]:
        name='fixture_pallet_'+side
        part=fixture(name,box(x-5,x+5,-210,-200,1170,1200,1.2,2))
        xset=colliders(name,box(x-5,x+5,-210,-200,940,1200),parts)
        xset['panel_contact_mm']=gap(part,parts['pelvis_rear_arch_'+side])
        assert xset['panel_contact_mm']<tol
        seats.append(xset)
        parts[name]=part;bounds[name]=bound(part)
    return seats


def tools():
    validation=[]
    for side,sgn in [('R',1),('L',-1)]:
        for i,(x,z) in enumerate(FIXES):
            key=('low','high')[i];n=f'pelvis_release_{key}_{side}'
            b=bounds[n]
            assert abs((b[0]+b[1])[0]*.5-sgn*x)<1e-4
            assert np.allclose(b[:,1],[-211.,-180.],atol=1.e-4)
            assert abs((b[0]+b[1])[2]*.5-z)<1e-4
            # 1039 mm clear rear approach and a straight extension with 10 mm shank OD.
            for tag,probe in (
                ('tool',cy(-1250,-211,sgn*x,z,5.)),
                ('head_path',cy(-1250,-205,sgn*x,z,5.)),
                ('thread_path',cy(-1244,-180,sgn*x,z,3.)),
            ):
                label=tag+'_'+n
                fixture(label,probe)
                rec=colliders(label,probe,set(parts)-{n})
                validation.append(rec)
    return validation


def challenge(n,b):
    # The static shape moves in +Y relative to the cassette. Use a union
    # of fully enclosing, monotone swept stock for non-box mating features.
    if n==SADDLE:
        # Exact stock limits from flush_hip.bearing() + pelvis.assembly().
        return [box(-155,155,-198,870,1321,1326),box(-92,92,-92,764,1326,1363),
                box(109,145,-198,550,1326,1342),box(-145,-109,-198,550,1326,1342)]
    if n in PILOT:
        x,z=PIN
        return [cy(-204,535,x if n.endswith('_R')else -x,z,3.)]
    if n.startswith('pelvis_bus_shoulder_'):
        # Left/right extruded fore-aft fences. Rear contour plus at least
        # 720 mm forward translation; includes entire original fence.
        x0,x1=(94,99)if n.endswith('_R')else(-99,-94)
        f=bd.Face(bd.Wire.make_polygon([(x0,y,z) for y,z in (
            (-198,1326),(-198,1350),(-153,1373),(629,1373),(629,1326))]))
        return [bd.Solid.extrude(f,(x1-x0,0,0))]
    return [rectangle(sweep(b,PANEL_STROKE))]


def panel_scan():
    rows=[];exceptions=[]
    fixed=set(parts)-PANEL-RETAIN-CRADLE
    lift=[]
    for p in sorted(PANEL|CRADLE):
        moving=sweep(bounds[p],-PANEL_STROKE)
        lifted=bounds[p].copy()
        lifted[:,1]-=PANEL_STROKE
        lifted[1,2]+=PARK_RISE
        gauge=rectangle(lifted)
        lift.append(colliders('park_'+p,gauge,fixed))
        if lift[-1]['hits']:exceptions.append(lift[-1])
        for n in sorted(fixed):
            if np.any(inter(moving,bounds[n])<=tol):continue
            av=[common(parts[p],o) for o in challenge(n,bounds[n])]
            v=None
            if max(av)>1.e-6:
                # The conjugate bound can be tighter when the fixed shape
                # contains an opening or an asymmetric edge.
                v=common(rectangle(moving),parts[n])
                if v>1.e-6:
                    print('Unresolved sweep',p,n,av,v,flush=True)
                    exceptions.append([p,n,av,v])
            rows.append(dict(moving=p,fixed=n,static_swept_stock_mm3=av,conjugate_moving_stock_mm3=v,
                             clear=(max(av)<=1.e-6 or v<=1.e-6)))
    return dict(checked_pairs=rows,unresolved=exceptions,stroke_mm=PANEL_STROKE,
                group=sorted(PANEL),retention_screws_removed=sorted(RETAIN),
                cradle=sorted(CRADLE),lift_mm=PARK_RISE,lift_checks=lift,
                method='For each pair one of two conservative translation sweeps must be clear. A positive first stock bound is accepted only with a zero conjugate common volume.')


def stand():
    # Separate gauge inserted from the rear AFTER the transverse member has
    # cleared. Its two top faces on each side match both strip locations.
    records=[]
    for side,sgn in [('R',1),('L',-1)]:
        for i,dx in enumerate([-61,61]):
            label=f'fixture_rail_{i}_{side}'
            x=sgn*74+dx
            rail=box(x-5,x+5,-695,-208,1100,1219.4)
            fixture(label,rail)
            arrival=box(x-5,x+5,-1250,-208,1100,1219.4)
            records.append(colliders(label,arrival,set(parts)-PANEL-RETAIN-CRADLE))
            parts[label]=rail;bounds[label]=bound(rail)
    return records


def pack_names(side):
    return {n for n in parts if n.startswith('pack_') and n.endswith('_'+side)}


def drawers(side):
    movers=pack_names(side); assert len(movers)==99
    fixed=set(parts)-movers-PANEL-RETAIN-CRADLE
    hard=sorted(n for n in movers if not n.startswith(GUIDE_TERMS))
    bb=np.array([bounds[x]for x in hard])
    b=np.array([np.min(bb[:,0],axis=0),np.max(bb[:,1],axis=0)])
    # Inscribed distance bound from a single inflated closed stock containing
    # the whole swept set, including cells, cover screws and connector keep-in.
    core=sweep(b,-TRAVEL)
    clearance=core + np.array([[-SLACK]*3,[SLACK]*3])
    large=fixture('passage_'+side,rectangle(clearance))
    h=colliders('hard_'+side,large,fixed)
    guides=[]
    for n in sorted(movers-set(hard)):
        # Functional sliding geometry is never ignored. A zero-volume
        # contact at a shelf or pad is distinct from positive overlap.
        env=sweep(bounds[n],-TRAVEL)
        g=rectangle(env)
        guides.append(colliders(n,g,fixed))
    # At full withdrawal each strip is completely above the stand rail.
    for i in [0,1]:
        name=f'pack_bottom_skid_{i}_{side}';support=f'fixture_rail_{i}_{side}'
        d=bound(parts[name].translate((0,-TRAVEL,0)))
        assert np.all(d[0,:2]+tol>=bounds[support][0,:2])
        assert np.all(d[1,:2]-tol<=bounds[support][1,:2])
        assert abs(d[0,2]-bounds[support][1,2])<tol
    # Literal counterexamples from prior Frame, with original assembly
    # sequence disallowed: release, support, disconnect, then draw.
    points=[]
    for d,key in [(4.,'end_stop_0'),(4.5,'end_stop_0'),(15.,'frame'),(50.,'frame'),(338.,'lid_fastener_01'),(338.,'lid_fastener_03')]:
        name=f'pack_{key}_{side}'
        probe=parts[name].translate((0,-d,0))
        v=colliders(name,probe,fixed)
        if 'fastener'in key:v['gap_saddle_mm']=gap(probe,parts[SADDLE])
        v['at_mm']=d;points.append(v)
    rev=colliders('forbidden_locked_order_'+side,parts['pack_end_stop_0_'+side].translate((0,-4.5,0)),{'pelvis_rear_arch_'+side})
    return dict(moving_count=len(movers),travel_mm=TRAVEL,hard_components=len(hard),hard_bounds=core,clearance_expansion_mm=SLACK,
        hard_clearance=h,functional_sliding=guides,points=points,negative_control=rev,opposite_drawer_present=len(fixed.intersection(pack_names('R' if side=='L' else 'L'))))


def run(args):
    global parts,bounds
    GAGES.clear()
    parts,bounds,q,r=import_model(args)
    r['script_sha256']=hashfile(Path(__file__))
    r['reader_sha256']=hashfile(Path(__file__).with_name('pelvis_service.py'))
    print('loaded',r['robot_parts'],flush=True)
    r['static']=static(parts,bounds)
    print('static',r['static']['positive'],flush=True)
    dump(args.out,r)
    r['seated_pairs']=seated()
    r['keepouts']=keepouts()
    r['external_support']=permits()
    r['external_support']+=attach_pallet()
    r['tool_and_bolt']=tools()
    r['rear_module']=panel_scan()
    dump(args.out,r)
    print('rear group unresolved',r['rear_module']['unresolved'],flush=True)
    r['rail_approach']=stand()
    r['drawers']={}
    cases=r['external_support']+r['tool_and_bolt']+r['rail_approach']+r['keepouts']
    for side in ['R','L']:
        d=r['drawers'][side]=drawers(side)
        assert d['opposite_drawer_present']==d['moving_count']
        assert d['negative_control']['hits'].get('pelvis_rear_arch_'+side,0)>1.
        assert all(pt.get('gap_saddle_mm',SLACK)>=SLACK for pt in d['points'])
        cases+=[d['hard_clearance'],*d['functional_sliding'],*d['points']]
        dump(args.out,r)
        print(side,d['hard_clearance'],d['points'][-2:],d['negative_control'],flush=True)
    errors={x['name']:x['hits'] for x in cases if x['hits']}
    r['errors']=errors
    r['clearance_method']='Linear Y sweep of the complete hard-drawer bounding prism with 1.10 mm inflation in all axes. Full swept bounds of each preloaded soft strip are checked separately without inflation against the installed guide faces. Insertion reverses the same trajectory.'
    r['checking_tolerance']=dict(bbox_mm=tol,volume_mm3=1.e-6)
    r['kinematic_state']='Parked, all axes locked. Frame pose expressed in clamp fixture coordinates with rails horizontal. Both packs inert and disconnected. Four fixture feet support the fixed tray, a pair of capture shoes support the removable module, independent rails catch each drawer. No real jig or allowable reactions are asserted.'
    r['reserved_connector_volume_mm']=RESERVES
    r['connector_scope']='Internal keep-in only. Closed case, no outside harness or penetration. Exit port, locking, disconnection access and electrical interfaces remain open.'
    r['fixture_sha256']={}
    for filekey,fil in [('support',lambda t:t.startswith('fixture_')),('tools',lambda t:t.startswith('tool_')),('drawer_keepout',lambda t:t.startswith('passage_')),('connector_keepout',lambda t:t.startswith('reserved_connector_'))]:
        pieces=[]
        for tag,obj in GAGES.items():
            if not fil(tag):continue
            obj.label=tag;pieces.append(obj)
        path=args.out.parent/(args.out.stem+'_'+filekey+'.step')
        assert bd.export_step(bd.Compound(label='service_'+filekey,children=pieces),path)
        assert Counter(o.label for o in bd.import_step(path).children)==Counter(o.label for o in pieces)
        r['fixture_sha256'][path.name]=hashfile(path)
    r['static_and_swept_geometry_clear']=bool(not errors and not r['static']['positive'] and not r['rear_module']['unresolved'])
    r['scope']='Parked, unpowered, independent support geometry only. Thread envelopes, tangencies and guide faces at nominal dimensions. Dry-fit geometry only. No conductor, deformation, tolerance stack, flex life or facility qualification.'
    r['approved_for_physical_service']=False
    r['approved_for_power']=False
    dump(args.out,r)
    print('errors',errors,flush=True)
    if not r['static_and_swept_geometry_clear']:return 2
    return 0


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--step',type=Path,default=FRAME)
    ap.add_argument('--manifest',type=Path,default=MANIFEST)
    ap.add_argument('--out',type=Path,default=WORK/'paths.json')
    raise SystemExit(run(ap.parse_args()))

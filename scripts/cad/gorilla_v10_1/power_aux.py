"""Upper-bay service audit and an isolated higher-power alternative gauge.
Retains the existing V10.1 installation. No geometry here is loaded by the assembly.
"""
from power_service import *
from power_specs import REFS
OUT=H/'power_work'/'aux_candidate'
AUX='https://www.meanwell.com/Upload/PDF/RSD-300/RSD-300-SPEC.PDF'

def run():
    OUT.mkdir(exist_ok=True,parents=True)
    records=OLDPART.copy();files={};sources={}
    for key in ('arms','boards','knee','pelvis','power','rotary','sense','upper'):
        root=H/'parts'/key
        ix=read(root/'index.json')
        assert ix['source']==hashfile(BASE/'manifest.json')
        sources[key]=hashfile(root/'index.json')
        for n in ix['removed']:records.pop(n)
        for n,r in ix['modules'].items():
            assert n not in files
            files[n]=root/(n+'.brep');records[n]=r
    from functools import lru_cache
    @lru_cache(None)
    def sh(n):
        o=one(bd.import_brep(files[n]) if n in files else parent(n))
        assert o.is_valid
        if n in files:assert hashfile(files[n])==records[n]['h1']['brep_sha256']
        assert np.max(abs(obb(o)-np.array(records[n]['bbox_mm'])))<.10,n
        return o

    def audit(gauge,exclude=(),near=1.):
        a,b=obb(gauge);hits=[];close=[]
        for n in sorted(set(records)-set(exclude)):
            lo,hi=np.array(records[n]['bbox_mm'])
            d=max(np.maximum(lo-b,a-hi))
            if d>near:continue
            val=common(gauge,sh(n))if d<=1.e-4 else 0.
            if abs(val)>.0001:hits.append(dict(body=n,volume_mm3=val))
            elif near>0:
                gap=distance(gauge,sh(n))
                if gap<near:close.append(dict(body=n,distance_mm=gap))
        return dict(gauge_mm=[a,b],hits=hits,near=close)
    # Supplier limits from pp.1/4. Rectangular overbound ignores any possible
    # clearance gained from cut corners or a recessed terminal cluster.
    omit=sorted(n for n in records if n.startswith(('rack_converter_bolt_','rack_dc_access_','rack_dc_converter')))
    assert len(omit)==7
    d=box(-48.25,48.25,-108.,108.,1631.5,1671.5)
    gp=box(-49.25,49.25,-135.,135.,1631.5,1672.5)
    p=OUT/'rsd300c12_envelope.step'
    bd.export_step(d,p)
    alt=one(bd.import_step(p))
    assert alt.is_valid and abs(alt.volume-96.5*216*40)<.01
    clearance=audit(alt,omit,15.)
    margin=audit(gp,omit,15.)
    test=audit(alt,(),0.)
    assert test['hits'] and all(i['body']in omit for i in test['hits'])
    print('nominal',clearance,'expanded',margin,flush=True)
    # Test the four original logic board screws and four converter bolts.
    # A direct overhead path is checked, not arbitrary tools or all sequences.
    tests={}
    for n,r in records.items():
        if not n.startswith(('rack_logic_stud_','rack_converter_bolt_')):continue
        x,y,_=r['com_mm'];z=r['bbox_mm'][1][2]
        gauge=cz(z,z+136.,x,y,3.2)
        tests[n]=audit(gauge,{n},0.)
        print(n,tests[n]['hits'],flush=True)
    assert len(tests)==8
    # With all four screws absent, bound the whole electronic stack rather
    # than a single daughter board. The in-frame overbound may have false
    # positives, so also supply an exact witness against the real board.
    plate={'rack_interface_board'}
    plates=plate|{n for n in records if n.startswith(('rack_logic_stud_','rack_lv_socket_','power_'))and records[n]['link']=='torso'}
    bb=np.array([records[n]['bbox_mm']for n in plates if not n.startswith('rack_logic_stud_')]); x,y,z=bb[:,0].min(axis=0);X,Y,Z=bb[:,1].max(axis=0)
    headroom=1740.5-Z
    paths={}
    slide=400.
    for sign in (-1,1):
        reach=box(x,X,y+min(sign*slide,0.),Y+max(sign*slide,0.),z,Z)
        res=audit(reach,plates,0.)
        corroborated=[]
        for hit in res['hits']:
            q=hit['body']
            for t in (40,90,150,210,270,330,390):
                vol=common(sh('rack_interface_board').translate((0,sign*t,0)),sh(q))
                if abs(vol)>.0001:
                    corroborated.append(dict(body=q,translation_y_mm=sign*t,common_mm3=vol));break
        paths[str(sign)]=dict(rectilinear_overbound=res,actual_interface_board_witnesses=corroborated)
        print('access',sign,res['hits'],corroborated,flush=True)
    # Hypothetical rear-inserted right-angle access. Verify only the
    # clearance volume. Removal of the complete dorsal module is not implied.
    rear={n for n in records if n.startswith(('torso_dorsal_spine','torso_dorsal_door_seal',
             'torso_dorsal_service_hatch','torso_dorsal_hatch_','torso_dorsal_latch_hinge','torso_dorsal_exhaust_trim'))}
    assert len(rear)==13
    ref=np.array([records[n]['bbox_mm']for n in rear])
    x0,y0,z0=ref[:,0].min(axis=0);x1,y1,z1=ref[:,1].max(axis=0)
    rear_gauge=box(x0,x1,y0-1000.,y1,z0,z1)
    back=audit(rear_gauge,rear,0.)
    spine_actual=[]
    for hit in back['hits']:
        q=hit['body']
        for t in (5,20,45,95,145):
            vol=common(sh('torso_dorsal_spine').translate((0,-t,0)),sh(q))
            if abs(vol)>.0001:
                spine_actual.append(dict(body=q,translation_y_mm=-t,common_mm3=vol));break
    print('rear access',back['hits'],spine_actual,flush=True)
    offsets={}
    for n in tests:
        a,b,tip=records[n]['com_mm'];tip=records[n]['bbox_mm'][1][2]
        # At the logic-board plane retain a 12 mm tall offset head with an
        # 8 mm shaft envelope. The arm is a conservative swept tunnel.
        chip=n.startswith('rack_logic_stud_')
        service_z=1716. if chip else 1686.
        lift=16. if chip else 46.
        depth=records[n]['bbox_mm'][0][2]
        seat=1685. if chip else 1634.
        exclusion={n}|rear if chip else {n}|rear|plates
        leg=cz(tip,service_z+lift,a,b,3.2)
        head=box(a-7.,a+7.,-525.,b+7.,service_z-6.,service_z+6.+lift)
        leg_tunnel=box(a-3.2,a+3.2,-525.,b+3.2,depth+lift,service_z+lift)
        shaft=cz(depth,seat+lift,a,b,1.50)
        cap=cz(seat,tip+lift,a,b,2.625)
        offsets[n]=dict(vertical=audit(leg,exclusion,0.),horizontal=audit(head,exclusion,0.),
                        axial_shank=audit(shaft,exclusion,0.),axial_cap=audit(cap,exclusion,0.),
                        bit_with_screw_return=audit(leg_tunnel,exclusion,0.))
    plate_pull=box(x,X,y-700.,Y,z,Z+1.)
    pcba=audit(plate_pull,plates|rear,0.)
    # Include a 1 mm vertical lift off each seat and a 700 mm translation.
    bigger=box(-49.25,49.25,-835.,135.,1631.5,1673.5)
    trial=audit(bigger,set(omit)|plates|rear,0.)
    retained=audit(box(-38.5,38.5,-814.,114.,1631.5,1668.5),set(omit)|plates|rear,0.)
    open_paths=[n for n,rv in offsets.items()if any(z['hits'] for z in rv.values())]
    ok=not(back['hits'] or pcba['hits'] or retained['hits'] or open_paths)
    branch=dict(hypothetical_removal=sorted(rear),dorsal_box_overbound=back,
        actual_spine_witnesses=spine_actual,tools=offsets,rearward_backplane_700=pcba,
        rearward_trial_converter_700=trial,rearward_retained_converter_700=retained,
        reference_geometry_clear_only=ok,
        method='Cold packaging gauge only. 13-part spine translation by 1000 mm, right angle head 14 x 12 mm from y=-525. Offset extension and screw capture tunnel assume an axial 16 mm release over the backplane or 46 mm release over the original converter, then rear translation. Board and case translation checks include a 1 mm lift. These do not assert physical tool availability.',
        limits='Conditional on clearing dorsal structure. Spine retention interfaces, actual torque tools, screw captivity, cables, seals, fluid and flexible termination release unproven. Alternative 300 W mounting has no hardware selected.')
    print('rear route, no back',pcba['hits'],trial['hits'],retained['hits'],open_paths,flush=True)
    sensitivity=H/'power_work/power_sensitivity.json'
    worst=max(v['concurrent_coil_pickup']['2']['total_aux_out_w'] for v in read(sensitivity)['cases'].values())
    report=dict(scope='Unselected dimensional test for M.W. RSD-300C-12, and service screen of retained RSD-150C-12 and backplane. No energization, hardware release or auxiliary rating change.',
        sources=sources,neutral_sha256=hashfile(BASE/'manifest.json'),script_sha256=hashfile(Path(__file__)),
        active_unit=REFS['aux'],gauge_unit=AUX,power_screen_sha256=hashfile(sensitivity),provisional_replacement=omit,
        size_mm=[96.5,216.,40.],clearance_gauge_step_sha256=hashfile(p),catalog_unit_packing_kg=1.19,
        baseline_body_kg=records['rack_dc_converter']['mass_kg'],module_only_delta_kg=1.19-records['rack_dc_converter']['mass_kg'],
        expanded_gauge_intent='1 mm side/roof allowance and conservative terminal exit area of 27 mm beyond each end. Installed carrier retained. Bolt positions not inherited.',
        nominal_in_place=clearance,expanded_in_place=margin,negative_control_old_mount_intact=test,
        straight_6p4_access=tests,straight_path_block_count=sum(bool(v['hits'])for v in tests.values()),
        hypothetical_translation_after_screws=paths,top_wall_minus_control_board_envelope_mm=headroom,
        conditional_rear_service=branch,
        simultaneous_start_diagnostic_w=worst,nominal_12v_ceiling_w=300.,free_air_70C_ceiling_w=180.,
        nominal_headroom_w=300.-worst,free_air_70C_headroom_w=180.-worst,
        limitations=['Alternative envelope only. No replacement selected. Supplier mounting slots, terminal exit, cooling, routing and service revision required.',
                     'Nominal nameplate and free-air derating are not transient overload ratings. Startup simultaneity and coil hold demand are hypotheses.',
                     'Direct overhead tool obstruction does not rule out side keys, detached subassemblies or revised service architecture.',
                     'Any positive rectangular path intersection is only a potential conflict unless corroborated with the actual board.'],
        release=False)
    dump(OUT/'aux_clearance.json',report)
if __name__=='__main__':run()

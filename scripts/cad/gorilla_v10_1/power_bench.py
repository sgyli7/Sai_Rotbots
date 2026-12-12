"""Bench-only disassembly geometry, explicitly separated from in-vehicle translation.
All tool and part sweeps apply to the unpowered packaging model with cable ends absent.
"""
from power_service import *
from dataclasses import dataclass

@dataclass(frozen=True)
class Screw:
    group:str
    seat:float
    nominal:float
    reach:float
    sign:int=1

def bench():
    location=H/'parts/power'
    data=read(location/'index.json')
    lower=data['extra']['replacements']['pelvis_avionics_core']
    models={n:one(bd.import_brep(location/(n+'.brep')))for n in lower}
    for n in models:
        assert data['modules'][n]['h1']['brep_sha256']==hashfile(location/(n+'.brep'))
    bounds={n:np.round(obb(g),4)for n,g in models.items()}
    def select(*names):return {n for n in lower if n.startswith(tuple('power_'+s for s in names))}
    def check(solid,fixed):
        low,high=obb(solid)
        hits=[]
        for n in sorted(fixed):
            l,h=bounds[n]
            if np.max(np.maximum(l-high,low-h))>1.e-4:continue
            val=common(solid,models[n])
            if abs(val)>.0001:hits.append(dict(body=n,volume_mm3=val))
        return hits
    screw_cases=[]
    def screws(s,static):
        ids=select(s.group)
        assert ids.issubset(static)
        for n in sorted(ids):
            a,b=bounds[n]
            x,y,_=(a+b)*.5
            z0=s.seat-s.sign*s.reach
            zend=s.seat+s.sign*145.
            assert abs(z0-(a if s.sign>0 else b)[2])<.001
            assert np.isclose(b[0]-a[0],s.nominal*1.75)
            tool=s.nominal*2.+(.4 if s.nominal==3. else .0)
            assert tool>b[0]-a[0]
            rod=cz(*sorted([z0,zend]),x,y,s.nominal*.5)
            reach=cz(*sorted([s.seat,zend]),x,y,tool*.5)
            hits=check(rod,static-{n})+check(reach,static-{n})
            screw_cases.append(dict(body=n,direction_z=s.sign,tool_overbound_diameter_mm=tool,
                             seat_mm=s.seat,thread_reservation_mm=s.reach,wall_hits=hits))
        return static-ids
    case=[]
    def move(group,names,static,checks=None,sign=1):
        assert names and names.issubset(static)
        if checks is None:
            bbox=np.array([bounds[n]for n in names])
            x,y,z=bbox[:,0].min(axis=0)
            X,Y,Z=bbox[:,1].max(axis=0)
            if sign==1:Z+=145.
            else:z-=145.
            checks=[box(x,X,y,Y,z,Z)]
        hits=[h for g in checks for h in check(g,static-names)]
        rec=dict(name=group,removed=sorted(names),direction_z=sign,hits=hits)
        case.append(rec)
        return static-names
    all_lower=set(lower)
    cover=select('lid','power_mount','protection_pcb','chopper_bank','disconnect_bank','isolator_land')
    # Negative control: upper sled fastening positions are inaccessible with the lid on.
    locked=check(cz(1148,1293,65,23,3.2),cover)
    assert any(h['body']=='power_lid' for h in locked)
    stay=screws(Screw('lid_screw_',1205.5,3.,12.),all_lower)
    # The joint lift of cover and attached PCB was tested separately in power_service.py.
    detached=cover&stay
    stay-=detached
    detached=screws(Screw('power_mount_',1173.,3.,10.,-1),detached)
    board=detached-{'power_lid'}
    # Board and elevated packages have different outlines. The lid's posts extend
    # to the board face, so a single tall box would generate false collisions.
    checks=[]
    for n in board:
        (x,y,z),(X,Y,Z)=bounds[n];checks.append(box(x,X,y,Y,z-145.,Z))
    move('cover_board_minus_z',board,detached,checks,sign=-1)
    stay=screws(Screw('upper_screw_',1148.,3.,12.),stay)
    stay=move('aux_sled',select('aux_sled','energy_buffer','precharge_','current_module'),stay)
    stay=screws(Screw('coil_tie_screw_',1165.3,3.,10.),stay)
    stay=move('first_strap',select('coil_tie_0'),stay)
    stay=move('second_strap',select('coil_tie_1'),stay)
    for i in range(2):
        stay=move('contactor_'+str(i),select('contactor_'+str(i)),stay)
    witness=[box(-30.15,30.15,22.1,47.9,1109.,1279.8),box(-46.7,46.7,25.25,44.75,1120.1,1268.7)]
    stay=move('link_with_external_lugs_absent',select('main_link'),stay,witness)
    stay=move('link_carrier',select('fuse_carrier'),stay)
    stay=screws(Screw('absorber_retainer_',1120.4,4.,19.),stay)
    for i in range(4):
        stay=move('absorber_'+str(i),select('absorber_'+str(i)),stay)
    assert stay=={'power_housing','power_bulkhead_0','power_bulkhead_1'}
    assert len(screw_cases)==24
    passed=not any(c['wall_hits']for c in screw_cases)and not any(c['hits']for c in case)
    report=dict(passed_unpowered_nominal_sweeps_only=passed,kit_sha256=hashfile(location/'index.json'),
       script_sha256=hashfile(Path(__file__)),negative_control_locked_sled=locked,
       tool_count=len(screw_cases),tool_reach_mm=145.,travel_mm=145.,fasteners=screw_cases,lift_paths=case,
       residual_housing=sorted(stay),release=False,
       limitations=['Case already extracted from the guide, external connections absent. Joint cover and attached board lift tested separately in power_service.py.',
                    'Cylinders and rectangular sweeps are tool/part overbounds only. Tip fit and threads, torque, adhesives, latch and EMI cover not proven.',
                    'Supplier package allowances do not certify component access with terminations, links and insulation installed.',
                    'M4 absorber thread envelope extends only 3.6 mm into the 5 mm floor. Retention and local heat rejection unverified.'])
    dump(OUT/'power_bench.json',report)
    for n in screw_cases:
        if n['wall_hits']:print(n)
    for c in case:
        if c['hits']:print(c)
    print(len(screw_cases),len(case),passed)
if __name__=='__main__':bench()

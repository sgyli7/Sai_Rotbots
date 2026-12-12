"""Cross-check the CPU training bus against the provisional energy and device budgets.
This is a sensitivity calculation only. It never writes the power kit or drive parameters.
"""
from pathlib import Path
import math, json, hashlib
from power_specs import electrical_screen,REFS

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'artifacts/gorilla_v0_2'
HERE=BASE/'v10_1'
OUT=HERE/'power_work'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def point(u,r,p):
    # Positive bus current discharges. Use the high-voltage branch of the Thevenin model.
    e=.5*(u+math.sqrt(u*u-4*r*p))
    i=p/e
    assert math.isclose(e,u-i*r)
    return dict(net_w=p,terminal_v=e,battery_current_a=i,ohmic_loss_w=i*i*r)

def run():
    f=HERE/'parts/power/bus_screen.json'
    arm=HERE/'parts/boards/index.json'
    parent=BASE/'h1_integration/main_review/neutral/manifest.json'
    owner=HERE/'owner/drives.json'
    data=read(f)
    assert data==electrical_screen()
    cells=[p for p in read(parent)['parts'] if p['name'].startswith('pack_p50b_')]
    assert len(cells)==156 and all(sum(p['name'].endswith('_'+s)for p in cells)==78 for s in 'LR')
    assert all(abs(p['mass_kg']-.071)<1e-6 for p in cells)
    drive=read(owner)
    high=read(arm)['extra']['channel_map']
    low=set(drive['motors'])-set(high)
    assert low=={n+'_'+side for side in 'LR' for n in ('hip_pitch','k_medial','k_lateral','ankle_pitch')}
    assert len(high)==22 and len(drive['motors'])==30
    summed={}
    for n,r in drive['motors'].items():
        shaft=r['rated_rad_s']*r['continuous_nm']/r['eta']
        summed[n]=shaft
    rated={'all_30':sum(summed.values()),'legacy_leg_8':sum(summed[n]for n in sorted(low)),
           'added_22':sum(summed[n]for n in sorted(high))}
    assert math.isclose(rated['legacy_leg_8']+rated['added_22'],rated['all_30'])
    sources={k:REFS[k]for k in ('gx14','aux','cell','drive')}
    sources['capacitor']='https://www.wima.de/wp-content/uploads/media/d_WIMA_DC_Link_MKP_4.pdf#page=3'
    report=dict(drives_sha256=sha(owner),screen_sha256=sha(f),board_sha256=sha(arm),neutral_sha256=sha(parent),
       script_sha256=sha(Path(__file__)),references=sources,
       catalog={'nominal_cell_sum_wh':18.*len(cells),'booked_cell_mass_kg':sum(p['mass_kg']for p in cells),
                'cell_mass_basis':'71 g maximum per cell. Nominal energy calculated independently at 18 Wh each, not usable energy.',
                'gx14_b_25C':{'coil_v':12.,'hold_a_per_unit':.23,'pickup_max_a_per_unit':3.9,'pickup_catalog_ms':75},
                'rsd_150c_12':{'rated_w':150.,'rated_a':12.5},
                'DCP4H152507F_dimensional_candidate':{'nominal_F':25.e-6,'casing_mm':[41.5,19.,32.]},
                'leg_driver_catalog_max_v':58.},
       max_concurrency_stress={'shaft_w_at_all_individual_48v_reference_points':rated,
           'interpretation':'Output torque x output speed divided by individual gearbox efficiency. Motor shaft sum only. Simultaneous 48 V points may be unreachable even without heat or inverter loss. Not a gait or peak-power prediction.'},
       assumptions=['Tool compares existing simulation constants. It cannot authorize electrical use.',
            'Equivalent two-drawer load. Additional path resistance and heat factor are hypotheses. No actual current sharing or temperature measurement.',
            'Auxiliary load includes two holding coils. Simultaneous pickup at the two catalogue maxima is a sensitivity, not a measured transient or an assertion of simultaneous energization.',
            'Capacitor energy uses one nominal 25 microfarad body only, excludes all other bus capacitance and tolerance. No shunt absorption or battery headroom is certified.'],
       cases={},production_release=False)
    for key,other in [('nominal','bus'),('hot_low','bus_hot_low'),('regen_rejected','bus_full')]:
        case=data['cases'][key]
        assert drive[other]=={name:case[name] for name in ('discharge_w','regen_w','aux_w')}
        u=case['open_circuit_v'];r=case['lumped_resistance_ohm']
        drain=point(u,r,case['discharge_w']);back=point(u,r,-case['regen_w'])
        assert drain['battery_current_a']<case['screen_discharge_a']
        pickup={}
        for count in (1,2):
            watts=case['aux_12v_out_w']+count*(3.9-.23)*12
            pickup[str(count)]=dict(total_aux_out_w=watts,w_above_nameplate=watts-150.)
        limit=case['discharge_w']-case['aux_w']
        report['cases'][key]=dict(drive_key=other,at_net_discharge_limit=drain,at_net_regen_limit=back,
            available_motion_bus_w=limit,individual_rated_shaft_sum_over_motion_bus=rated['all_30']/limit,
            leg_only_rated_shaft_sum_over_motion_bus=rated['legacy_leg_8']/limit,
            concurrent_coil_pickup=pickup,
            ideal_energy_from_open_to_leg_drive_limit_j=.5*25.e-6*(58.**2-u**2))
    OUT.mkdir(exist_ok=True)
    (OUT/'power_sensitivity.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps(report['cases'],indent=2))
if __name__=='__main__':run()

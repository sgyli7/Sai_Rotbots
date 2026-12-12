"""Non-operational concurrency budgets for the V10.1 auxiliary branch.
No turn-on recipe, connections, sequencing controller or hardware limits are generated.
"""
from pathlib import Path
import math,json,hashlib
from power_specs import electrical_screen,REFS

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'artifacts/gorilla_v0_2'
H=BASE/'v10_1'
OUT=H/'power_work'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def run():
    parent=BASE/'h1_integration/main_review/neutral/manifest.json'
    parts={p['name']:p for p in read(parent)['parts']}
    bound={'neutral':sha(parent)}
    for item in ('arms','boards','knee','pelvis','power','rotary','sense','upper'):
        p=H/'parts'/item/'index.json'
        data=read(p)
        assert data['source']==bound['neutral']
        bound[item]=sha(p)
        for n in data['removed']:parts.pop(n)
        parts.update(data['modules'])
    d=read(H/'parts/boards/index.json')['extra']['channel_map']
    x=read(H/'parts/power/bus_screen.json')
    assert x==electrical_screen()
    specs={
        'active':(REFS['aux'],'MEAN WELL RSD-150C-12 table, 150 W and 60 percent at 70 C free convection. 0.8 kg packing-table reference. Case and installation unverified.'),
        'gauge':('https://www.meanwell.com/Upload/PDF/RSD-300/RSD-300-SPEC.PDF','RSD-300C-12 pp.1/4, 300 W and 60 percent at 70 C free convection. 216 x 96.5 x 40 mm, packing unit 1.19 kg.'),
        'pump':('https://shop.alphacool.com/en/shop/pumpen/ddc/pum-alphacool-es-laing-ddc310-pump-single-black-plastic-bottom','DDC310 size comparator 62 x 62 x 30 mm, technical mass 170 g, rated maximum 8 W. Water to 60 C, ambient to 50 C. No hot hardware qualification or unit selection.'),
        'orion':(REFS['monitor'],'Orion Jr 2 electrical data p.2, 1.1 W active per module. 0.21 kg per BMS excluding external devices.'),
        'gx':(REFS['gx14'],'GX14 p.2 column B at 25 C, 12 V holding 0.23 A and maximum pickup 3.9 A, 75 ms catalogue window. Mass 0.5 kg typical. Rev A dimensions p.3.'),
        'relay':('https://components.omron.com/us-en/datasheet_pdf/J195-E1.pdf','G9EJ-1-E-UVD DC12 p.1, 1.2 W approximate coil demand at 23 C. Unit approx. 45 g.'),
        'agx_mass':('https://forums.developer.nvidia.com/t/jetson-orin-devkit-weight-board-vs-case/311119','Whole kit with enclosure only. User cites 872.5 g and support confirms whole-kit scope. Reference is a forum post, not a weighed production module.'),
        'agx':('https://www.nvidia.com/content/dam/en-zz/Solutions/gtcf21/jetson-orin/nvidia-jetson-agx-orin-technical-brief.pdf#page=16','AGX Orin 64 GB module reference points 15, 30 and 50 W. Up to 60 W pressure case. Carrier and peripherals separate.'),
        'legfan':('https://www.noctua.at/en/products/nf-a6x25-pwm/specifications','NF-A6x25 PWM catalogue maximum input 0.96 W at 12 V, one on each leg.'),
        'gold':('https://www.elmomc.com/elmo-announcement/enhanced-gold-twitter/','Single-source operation is option-dependent. Exact order suffix unconfirmed.'),
        'gold_guide':('https://inelso.ru/upload/specs/MAN-G-TWIIG_160_s.pdf#page=24','Elmo Gold Twitter installation guide historical mirror. EtherCAT control input less than 4 W incl. 5 V 200 mA encoder budget.'),
        'double_guide':('https://www.imajteknik.com.tr/uploads/man-g-double_twitter_ig-1_compressed.pdf#page=35','Elmo Gold Double Twitter historical guide mirror. EtherCAT control input less than 4 W incl. one encoder allowance. Confirm current revision and voltage suffix before selection.'),
        'odrive':(REFS['drive'],'ODrive Pro catalog DC 15 to 58 V. No idle power inferred from the current limit.'),
        'encoder':('https://www.renishaw.com/resourcecentre/download?data=113815&lang=en&userLanguage=en#page=2','AksIM-2: max 150 mA without load. Budget checks first sensor only. Does not imply all encoder SKUs selected.'),
        'fuse':(REFS['evr25']+'#page=12','EVR25-250 selection row 0.125 kg. Interrupt coordination not inferred.'),
        'resistor':(REFS['pf2274'],'PF2270 family column PF2274, body mass 30 g. No dissipation credit.'),
        'cell':(REFS['cell'],'P50B p.1, mass 71 g maximum, energy 18 Wh typical, 12.8 milliohm DC at 50 percent SOC.'),
        'cap':('https://www.wima.de/wp-content/uploads/media/d_WIMA_DC_Link_MKP_4.pdf#page=3','DCP4H152507F family: 25 microfarad example, 19 x 32 x 41.5 mm. Suffix and support mass open.')
    }
    refs={key:dict(url=v[0],basis=v[1]) for key,v in specs.items()}
    mass_rows=[]
    for prefix,count,kg,ref,basis in [
            ('pack_p50b_',156,.071,'cell','maximum'),
            ('power_main_link',1,.125,'fuse','catalogue'),
            ('power_contactor_',2,.5,'gx','typical'),
            ('power_absorber_',4,.03,'resistor','catalogue'),
            ('power_precharge_load',1,.03,'resistor','catalogue'),
            ('power_precharge_relay',1,.045,'relay','approximate'),
            ('rack_monitor_',2,.21,'orion','bare device'),
            ('rack_dc_converter',1,.8,'active','packing-table proxy'),
            ('rack_agx_devkit',1,.8725,'agx_mass','forum quantity, dev kit with case')]:
        names=sorted(n for n in parts if n.startswith(prefix)and 'retainer'not in n)
        assert len(names)==count and all(math.isclose(parts[n]['mass_kg'],kg)for n in names),(prefix,names)
        mass_rows.append(dict(members=names,units=len(names),unit_kg=kg,subtotal_kg=kg*len(names),
                              source_key=ref,basis=basis,measured=False))
    ac=[]
    def add(key,group,source,w,names,basis,units=None):
        assert set(names).issubset(parts),(key,set(names)-set(parts))
        units=len(names)if units is None else units
        ac.append(dict(id=key,group=group,query=source,w_per_unit=w,units=units,w_total=w*units,members=names,basis=basis))
    pair=lambda key:[key+s for s in ('L','R')]
    add('pack_monitors','base','orion',1.1,['rack_monitor_0','rack_monitor_1'],'active')
    add('supervisor','base',None,3,['power_supervisor'],'engineering budget including PMIC, independent I/O and local conversion')
    add('timing','base',None,4,['power_rt_mcu'],'engineering budget including local CAN, PHY and conversion')
    add('protection_logic','base',None,3,['power_protection_pcb'],'engineering budget including current transducer and gate logic')
    add('inertial','base',None,1,['imu_wt901c_ttl_dimensional_model'],'engineering budget including local conversion')
    add('relay_demand','transient','relay',1.2,['power_precharge_relay'],'transient uncertainty included in every concurrency probe')
    add('contactor_hold','hold','gx',.23*12,['power_contactor_0','power_contactor_1'],'two 12 V coil equivalents at 25 C')
    add('auxiliary_optics','peripherals',None,6.5,pair('optics_upper_rgb_')+['optics_lower_thermal_core','optics_lower_tof_core'],'aggregate estimate for two RGB, thermal and ToF modules and local conversion',units=1)
    add('can_adapters','peripherals',None,1.2,['rack_can_0','rack_can_1'],'USB budget including conversion, not measured')
    add('thigh_cooling','peripherals','legfan',.96,pair('legbus_fan_frame_'),'catalogue max each')
    add('body_cooling','peripherals',None,5.,pair('torso_dorsal_exhaust_impeller_'),'fan power allowance each, fan SKU unverified')
    add('coolant_circulation','peripherals','pump',12.,[],'8 W comparator plus 4 W allocation. No dedicated pump body in the current CAD. Do not book as measured.',units=1)
    add('carrier_storage','peripherals',None,10.,['rack_agx_devkit'],'allowance outside AGX module for carrier, storage and conversion')
    add('secondary_position','peripherals',None,.25,[],'per-axis secondary position sensing allowance, no second full AksIM-2 assumed',units=30)
    for k in ('D160','R80','R50'):
        names=sorted(p['part']for p in d.values()if p['family']==k)
        add(k,'new_drives','double_guide' if k=='D160' else 'gold_guide',4.,names,'family reference ceiling, includes first feedback channel')
    add('leg_8','retained_drives',None,4.,[f'legbus_card_{i}_{s}'for s in ('R','L')for i in range(4)],
        'DC-side budget including first encoder. ODrive idle consumption unmeasured, not an upper bound.')
    sums={g:sum(v['w_total']for v in ac if v['group']==g)for g in sorted(set(v['group']for v in ac))}
    assert sums['new_drives']==88. and sums['retained_drives']==32.
    converters={'retained_150_normal':150.,'retained_150_at_70C_free_air':90.,'candidate_300_normal':300.,'candidate_300_at_70C_free_air':180.}
    efficiency=x['provenance']['aux_efficiency_estimate']
    profiles={}
    for name,logic_on_aux in [('local_drive_logic',False),('shared_aux_equivalent',True)]:
        local=sums['retained_drives']+(0 if logic_on_aux else sums['new_drives'])
        onrail=sums['new_drives']if logic_on_aux else 0
        baseline=sums['base']+sums['hold']+sums['peripherals']+onrail
        modes={}
        for mode,agx in [('limited',15.),('nominal',30.),('elevated',50.),('stress',60.)]:
            steady=baseline+agx
            # Load cohorts only. No operation order or control sequence is implied.
            low=sums['base']+sums['transient']
            bins={'essential_only':low,'essential_plus_coil_event':low+46.8+.23*12,
                  'including_peripherals':baseline,'full_running':steady,
                  'full_plus_one_coil_event':steady+sums['transient']+(3.9-.23)*12,
                  'full_plus_two_coil_events':steady+sums['transient']+2*(3.9-.23)*12}
            multiplex=max(bins[k]for k in ('essential_only','essential_plus_coil_event','including_peripherals','full_running'))
            total=steady/efficiency+local
            # Also show a deliberately larger end-sensor allowance for all 30 axes.
            sensor_stress=30*(.75-.25)
            modes[mode]=dict(agx_module_w=agx,cohort_aux_out_w=bins,
                separated_peak_aux_out_w=multiplex,
                separated_margins_w={k:v-multiplex for k,v in converters.items()},
                worst_overlap_margins_w={k:v-max(bins.values())for k,v in converters.items()},
                steady_aux_in_w=steady/efficiency,drive_logic_local_in_w=local,steady_fixed_bus_w=total,
                fixed_bus_ceil10_w=10*math.ceil(total/10),
                additional_if_secondary_sensors_0p75w_each=sensor_stress/efficiency)
        profiles[name]=modes
    report=dict(method='Load concurrency arithmetic only. Cases are unordered cohorts without operational sequencing, timing, switching or terminal instructions.',
       sources=bound,script_sha256=sha(Path(__file__)),references=refs,rechecked_mass=mass_rows,allocations=ac,groups_w=sums,
       hypothetical_efficiency=efficiency,reference_converter_output_w=converters,profiles=profiles,
       scope=['CPU simulation sensitivity only. Existing 150/165 W scalar cases unchanged.',
              'local_drive_logic assumes the 22 Elmo logic channels draw accounted power via local main-bus supplies. Verify order suffix, voltage window and loss.',
              'shared_aux_equivalent charges the full 22-channel reference to the auxiliary budget using equivalent watts. It does not assert 12 V compatibility.',
              'Do not add idle budgets again if telemetry or the drive model already reports total input including quiescent draw.',
              'Free-air derating is an independent heat stress diagnostic. It does not assert the modeled hot battery case is 70 C.',
              'No uncontrolled inrush, timing overlap, dwell, hold-up, thermal contact, cooling flow or independent low-voltage source proven.',
              'No terminal mapping or hardware approval. Rounded ceilings cover the listed planning assumptions only.'],
       release=False)
    (OUT/'power_loads.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(sums)
    for name,modes in profiles.items():
        for key,row in modes.items():
            print(name,key,'separated',row['separated_peak_aux_out_w'],'coincident',row['cohort_aux_out_w']['full_plus_two_coil_events'],'total bus',row['steady_fixed_bus_w'],'rounded',row['fixed_bus_ceil10_w'])
if __name__=='__main__':run()

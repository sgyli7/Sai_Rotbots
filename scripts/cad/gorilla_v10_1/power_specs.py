"""Simulation limits derived from explicitly provisional power-window assumptions.

No output represents a permissible physical operating point or a production rating.
"""
REFS={
    'gx14':'https://www.sensata.com/sites/default/files/a/sensata-gigavac-gx14-series-open-contactors-datasheet.pdf',
    'evr25':'https://www.eaton.com/content/dam/eaton/products/electrical-circuit-protection/fuses/bussmann-electric-vehicles-fuses/catalogs/eaton-ev-fuse-catalogue-emob0062-en-us.pdf',
    'pf2274':'https://www.bourns.com/docs/product-datasheets/pf2270.pdf',
    'g9ej':'https://components.omron.com/eu-en/products/relays/G9EJ-1-E',
    'acs772':'https://www.allegromicro.com/~/media/Files/Datasheets/ACS772-Datasheet.ashx',
    'dc_link':'https://www.wima.de/wp-content/uploads/media/WIMA_Hauptkatalog_2026.pdf#page=107',
    'fet':'https://www.infineon.com/part/IPT015N10N5',
    'driver':'https://www.analog.com/en/products/ltc7001.html',
    'trip':'https://www.ti.com/product/TLV3201-Q1',
    'rt':'https://www.pjrc.com/store/teensy41.html',
    'rt_size':'https://www.adafruit.com/product/4622',
    'mcu':'https://www.ti.com/product/TMS570LS0432',
    'pmic':'https://www.ti.com/product/TPS65381A-Q1',
    'iso1042':'https://www.ti.com/product/ISO1042',
    'cell':'https://www.molicel.com/wp-content/uploads/Product-Data-Sheet-of-INR-21700-P50B-80122.pdf',
    'aux':'https://www.meanwell.com/Upload/PDF/RSD-150/RSD-150-SPEC.PDF',
    'drive':'https://docs.odriverobotics.com/v/latest/hardware/pro-datasheet.html',
    'regen':'https://docs.odriverobotics.com/v/latest/manual/hardware-config.html',
    'monitor':'https://www.orionbms.com/downloads/documents/orionjr2_specifications.pdf',
}
def electrical_screen():
    cases={}
    for name,v0,current,stress,discharge,regen,aux_out in [
            ('nominal',46.8,200.,1.,8000.,1500.,120.),
            ('hot_low',42.9,160.,1.5,6000.,600.,132.),
            ('regen_rejected',54.6,160.,1.5,6000.,0.,132.)]:
        r=13/12*.0128*stress+.008
        e=v0-current*r
        available=e*current
        aux=aux_out/.80
        assert available>discharge>aux and e>33.6 and v0<58.0
        cases[name]=dict(open_circuit_v=v0,screen_discharge_a=current,cell_resistance_multiplier=stress,
                         lumped_resistance_ohm=r,terminal_v_at_screen=e,ceiling_before_rounddown_w=available,
                         i2r_loss_w=current**2*r,discharge_w=discharge,regen_w=regen,
                         aux_12v_out_w=aux_out,aux_w=aux,motion_discharge_w=discharge-aux,
                         headroom_to_drive_input_max_v=58.-v0)
    return dict(schema='v101_dc_window_v1',cases=cases,qualified=False,bench_only=False,
        provenance={'series_voltage_levels_assumed':13,'equivalent_concurrent_cell_paths':12,
                    'cell_dc_ohm_typical_50_soc':.0128,'additional_path_ohm_estimate':.008,
                    'aux_efficiency_estimate':.80,'max_drive_input_v':58.,'aux_reference_continuous_w':150.,
                    'P50B_nameplate_wh':156*18,'cell_data':REFS['cell'],'aux_data':REFS['aux'],'drive_data':REFS['drive']},
        scope='Diagnostic net DC budget only. Pin=sum of signed drive bus powers + aux_w, exactly once. Require -regen_w <= Pin <= discharge_w. Never map bus-current limits to individual motor phase currents.',
        assumptions='Serviceable two-drawer combined 48-V-class equivalent only. Screening discharge currents 200/160 A are engineering assumptions, independent of series label or fuse rating. Regeneration is a provisional charge acceptance allocation at roughly 32/14 A before controller and cable verification. Hot_low combines under-voltage and 1.5x internal resistance stress, not measured thermal behavior.',
        blockers=['No hot/low-SOC endurance, module-level discharge limits, current sharing or dynamic impedance qualification.',
                  'No credit for unqualified shunt, capacitance or regenerative absorption in full/reject state.',
                  'Trip, link minimum interrupt current, reverse contactor switching, independent hold-up and braking are unresolved.',
                  'RSD-150C-12 retained as auxiliary envelope. Concurrent device budget, derating and startup reserve unverified.',
                  'No charge, CAN, EtherCAT, safety or high-current terminations signed. No electrical construction release.'])

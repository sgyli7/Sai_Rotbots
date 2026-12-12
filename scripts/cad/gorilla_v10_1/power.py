"""Frame 10.1 neutral CAD. Unpowered mechanical integration candidates only.
Every reference is an envelope, NOT a wiring or assembly release.
"""
from v101_kit import *
from power_specs import REFS, electrical_screen

WORK=H/'power_work'
DONOR=W/'flush_dev/hip/pelvis_avionics_core.brep'
class Power:
    def __init__(self):
        self.k=Kit('power')
        self.groups={}
        self.replacements={n:[] for n in ('pelvis_avionics_core','rack_io_zone_0','rack_io_zone_1')}
        self.k.drop(*self.replacements)
        self.old='pelvis_avionics_core'
    def add(self,n,obj,mat,tone,role,sku=None,kg=None,source=None,basis=None):
        k=self.k
        name='power_'+n
        src=REFS[source] if source else 'scripts/cad/gorilla_v10_1/power.py'
        group='pelvis_energy' if self.old=='pelvis_avionics_core' else 'torso_h1'
        link='pelvis' if group=='pelvis_energy' else 'torso'
        if basis is None:basis='geometry' if kg is None else 'budget'
        assert (kg is None)==(basis=='geometry')
        kind=dict(geometry='CAD',budget='budget',catalog='size_proxy')[basis]
        k.add(name,obj,group,link,mat,tone,role,kg=kg,basis=kind,ref=src,comment='Mechanical fit only. Electrical, thermal, insulation, terminal and field qualification open.')
        self.replacements[self.old].append(name)
        if sku is None:sku=mat+' / '+self.old
        desc={'geometry':'CAD volume times nominal homogeneous density','budget':'Engineering package estimate, not a supplier mass','catalog':'Catalog body mass with provisional external geometry and effective density'}[basis]
        key=(sku,basis,src)
        g=self.groups.setdefault(key,dict(id=f'power_{len(self.groups):02d}',sku=sku,grade=basis,basis=desc,source=src,members=[]))
        g['members'].append(name)
    def drawer(self):
        # The old part is a hollow aluminium enclosure. Keep its continuous outside profile,
        # including the nominal guide faces and original 2.5/8 mm chamfers.
        parent=bd.import_brep(DONOR)
        assert abs(props(parent)[0]-OLDPART[self.old]['volume_mm3'])<.01
        shell=one(parent.cut(box(-73,73,-113,105,1105,1205)))
        body=one(shell.intersect(box(-110,110,-155,140,1090,1199.8)))
        lid=one(shell.intersect(box(-110,110,-155,140,1199.8,1230)))
        for i,x in enumerate((-43,43)):
            for j,y in enumerate((-118,110)):
                body=one(body.cut(cz(1191,1200,x,y,1.50)))
                lid=one(lid.cut(cz(1199,1213,x,y,1.75),cz(1205.5,1213,x,y,3.45)))
                self.add(f'lid_screw_{i}_{j}',screw_z(x,y,1205.5,3,12),'steel','iron','Recessed M3 service-cover retention, accessed after drawer removal.')
        # Two flush boot allocations use the old lower instrument-channel windows.
        for j,s in enumerate((-1,1)):
            a,b=sorted((s*72,s*83)); lo,hi=sorted((s*73,s*82))
            face=box(a,b,24,51,1168,1185,2,0)
            body=one(body.cut(face))
            self.add(f'bulkhead_{j}',box(lo,hi,24,51,1168,1185,2,0),'gf','gap','Flush cable-gland insert. External connector, strain relief and conductor excluded.')
        # Two independent contactor volume reservations and two distinct service retainers.
        for i,x in enumerate((-32,32)):
            self.add(f'contactor_{i}',box(x-29.9,x+29.9,-102.4,12.4,1105,1162.3,4),
               'GX14','flint','114.8 x 59.8 x 57.3 body incl. terminals. Catalog envelope, final mount and insulation stack pending.',
               'Sensata GIGAVAC GX14BAB',.500,'gx14','catalog')
        for i,y in enumerate((-72,-18)):
            tie=box(-72,72,y-6,y+6,1162.3,1165.3,1.5)
            for j,x in enumerate((-67,67)):
                body=one(body.fuse(cz(1104,1162.3,x,y,4.35)).cut(cz(1154.7,1163,x,y,1.5)))
                tie=one(tie.cut(cz(1162,1166,x,y,1.70)))
                self.add(f'coil_tie_screw_{i}_{j}',screw_z(x,y,1165.3,3,10),'steel','nickel','Captive M3 bridge screw, thread envelope.')
            self.add(f'coil_tie_{i}',tie,'gf','basalt','Composite cross strap at the main housing, OEM foot pattern verification open.')
        # Main fuse package in a distinct cradle. Size accounts for published upper envelope.
        shoe=box(-53,53,18,52,1105,1109,3)
        f=cx(-30.15,30.15,35,1121.9,12.9)
        for i,s in enumerate((-1,1)):
            a,b=sorted((s*25,s*46.7))
            x=s*42.7
            # Maximum length includes the end-slot clearance on the outer edge.
            f=one(f.fuse(box(a,b,25.25,44.75,1120.1,1123.7)).cut(cz(1119,1125,x,35,4.5)))
            shoe=one(shoe.fuse(cz(1108,1120.1,x,35,9.7)))
        self.add('fuse_carrier',shoe,'gf','basalt','Insulated saddle. Retention and bus lugs are outside the supplier envelope.')
        self.add('main_link',f,'EVR25','warm','Cartridge at 93.4 mm maximum length. End blades and slot allowance approximated.',
                 'Eaton EVR25-250',.125,'evr25','catalog')
        # Four absorber bodies share the lower metal land. No credit for heat dissipation.
        for i,x in enumerate((-45,-15,15,45)):
            r=box(x-12.6,x+12.6,60.85,99.15,1105,1120.4,1.2)
            for j,y in enumerate((65,95)):
                r=one(r.cut(cz(1104,1121,x,y,2.1)))
                body=one(body.cut(cz(1101,1106,x,y,2.0)))
                self.add(f'absorber_retainer_{i}_{j}',screw_z(x,y,1120.4,4,19),'steel','nickel','Nominal through-mount fastener. Seating depth and thread retention require redesign.')
            self.add(f'absorber_{i}',r,'PF2274','carbon','Body and mounting holes, terminal height allowance. No dissipation rating inferred.',
                     'Bourns PF2274-10RJ1',.030,'pf2274','catalog')
        # Front upper layer: precharge equipment and current measurement reservations.
        perch=box(-70,70,17,103,1144,1148,3)
        for i,x in enumerate((-65,65)):
            for j,y in enumerate((23,96)):
                body=one(body.fuse(cz(1104,1144,x,y,4.2)).cut(cz(1135,1145,x,y,1.5)))
                perch=one(perch.cut(cz(1143,1149,x,y,1.7)))
                self.add(f'upper_screw_{i}_{j}',screw_z(x,y,1148,3,12),'steel','nickel','Upper sled M3 retention screw, outside all device bounds.')
        self.add('aux_sled',perch,'alu','aluminium','Bracket for isolated cover of filter, sensing and soft-start volumes. Mounting posts integral to base.')
        self.add('precharge_relay',box(-56,-12,65,92,1148,1179,1.5),'G9EJ','ink',
                 '44 x 27 x 31 reference envelope. Terminal/tool path not certified.',
                 'Omron G9EJ-1-E-UVD DC12',.045,'g9ej','catalog')
        self.add('precharge_load',box(12,50.3,65,90.2,1148,1163.4,1.5),'PF2274','carbon',
                 'Precharge resistor mass and clearance only. Pulse duty unknown.',
                 'Bourns PF2274-47RJ1',.030,'pf2274','catalog')
        self.add('current_module',box(-55,-13,23,56,1148,1166,2),'current module','basalt',
                 'Current transducer board envelope including local supports. Fault interruption and local copper unverified.',
                 'Allegro ACS772ECB-250B-PFF-T carrier',.039,'acs772')
        self.add('energy_buffer',box(10,55,22,55,1148,1184,1.5),'film capacitor reference','flint',
                 'Local DC transient storage and supports allowance. Energy capacity not credited to the simulation.',
                 'WIMA DCP4H152507F family + support allowance',.084,'dc_link')
        # Rear upper layer, separate laminated power module. Cable paths deliberately unmodelled.
        board=box(-63,63,-106,12,1173,1175,3.5)
        for i,x in enumerate((-58,58)):
            for j,y in enumerate((-100,6)):
                lid=one(lid.fuse(cz(1175,1206,x,y,4.25)).cut(cz(1174,1184,x,y,1.5)))
                board=one(board.cut(cz(1172,1176,x,y,1.7)))
                self.add(f'power_mount_{i}_{j}',screw_z(x,y,1173,3,10,1),'steel','nickel','M3 standoff screw. Mounted to underside of lid off chassis.')
        self.add('protection_pcb',board,'fr4','pcb','Power-stage substrate. No routed copper or circuit release.')
        self.add('disconnect_bank',box(-50,-2,-90,-22,1175,1189,3),'fast trip','flint',
                 'Mechanical allocation for rapid over-current trip and power switches. SOA and transient envelopes unvalidated.',
                 'IPT015N10N5 + LTC7001 + TLV3201-Q1 protected power stage',.105,'fet')
        self.add('chopper_bank',box(2,50,-90,-22,1175,1189,3),'load control','flint',
                 'Independent absorber power stage, retained as a physical design allowance only.',
                 'IPT015N10N5 regenerative controller',.095,'fet')
        self.add('isolator_land',box(-44,44,-15,8,1175,1188,2),'power telemetry','carbon',
                 'Board-mounted monitoring and isolation interface allocation, including mating cavities. External cables excluded.',
                 'ISO1042 power telemetry module',.039,'iso1042')
        self.add('housing',body,'graphic_obsidian','carbon','Lower equipment holder machined from the original avionics envelope, split below the upper bevel.')
        self.add('lid',lid,'graphic_obsidian','carbon','Recessed service cover, retains the fast protection module.')
    def controls(self):
        for i,y in enumerate((-68,56)):
            self.old='rack_io_zone_'+str(i)
            # Original volume X ±22, Y ±45 about each centre, Z 1685..1708.
            # Stand-offs are bonded lands for mechanical allocation only.
            sled=box(-21.75,21.75,y-44.5,y+44.5,1685,1689,2.5)
            for j,x in enumerate((-18,18)):
                for z,cy0 in enumerate((y-39,y+39)):
                    sled=one(sled.fuse(cz(1688.5,1693,x,cy0,3.25)))
            self.add(f'logic_mount_{i}',sled,'gf','flint','Insulating carrier on original interface board. Integral feet, retention qualification open.')
            self.add(f'logic_substrate_{i}',box(-21,21,y-43,y+43,1693,1694.6,2),'fr4','pcb','42 x 86 mm daughter board with fixed envelope. Routing pending.')
            if i==0:
                self.add('rt_mcu',box(-19,-1,y-31,y+31,1694.6,1701,1),'MCU module','basalt',
                         'PJRC TEENSY41 with Ethernet PHY. 10/100 link does not qualify the EtherCAT master or hard real time.',
                         'PJRC TEENSY41',.008,'rt')
                self.add('rt_lan',box(1,19,y-27,y+4,1694.6,1707.6,1.4),'Ethernet module','iron',
                         'Magnetics and board-link space. Cable gland and external harness excluded.',
                         'TEENSY41 Ethernet magnetics / I/O module',.019,'rt')
                self.add('rt_can',box(1,19,y+10,y+34,1694.6,1701,1),'CAN interface','ink',
                         'Isolated CAN interface and support parts allowance. Existing USB CAN adapters remain supervisory.',
                         'TI ISO1042 isolated CAN interface',.009,'iso1042')
            else:
                self.add('supervisor',box(-17,-1,y-30,y-14,1694.6,1697,0.5),'Hercules','ink',
                         '16 mm LQFP supervisory MCU envelope. No integrity rating inherited.',
                         'TI TMS570LS0432PZ',.002,'mcu')
                self.add('watchdog',box(3,14,y-28,y-19.9,1694.6,1697,.4),'PMIC','flint',
                         'Separate low-voltage supervisor watchdog footprint.',
                         'TI TPS65381A-Q1',.0008,'pmic')
                self.add('interlock_interface',box(-18,18,y-9,y+33,1694.6,1706,2.5),'safety peripherals','basalt',
                         'Independent input isolation, supply and status conditioning allowance only. Retained safety circuit requires external qualification.',
                         'TMS570LS0432PZ safety node peripherals',.036,'mcu')
    def export(self):
        records=[]
        for g in self.groups.values():
            total=sum(self.k.rows[n]['mass_kg']for n in g['members'])
            lo,hi={'catalog':(.93,1.10),'geometry':(.95,1.05),'budget':(.70,1.45)}[g['grade']]
            records.append({**g,'kg':[total*lo,total,total*hi]})
        assert set(n for g in records for n in g['members'])==set(self.k.rows)
        self.k.details.update(reference_sources=REFS,neutral_drawer=hashfile(DONOR),
            purchased_as_supplied='Candidate envelopes, no circuit release. Tolerances are planning sensitivities.',
            exclusions='All off-board harness, external lugs, strain relief, conductor terminations, contactor coil leads and interconnect copper require a separate system allowance. Do not book per-supplier internal geometry twice.',
            retained=['rack_dc_converter','rack_agx_devkit','rack_monitor_0','rack_monitor_1','rack_can_0','rack_can_1','pelvis_hv_bus','pelvis_hv_seat'],
            mass_intent='Keep original calculation, monitoring, upper sensor and service enclosures. Replace two empty I/O zones and the lower hollow case. Excluded passive heating and power provisions receive no actuator credit.',
            bus=electrical_screen(),replacements=self.replacements)
        self.k.done()
        dump(self.k.dir/'selection.json',dict(groups=records,replacements=self.replacements,retired={}))
        dump(self.k.dir/'bus_screen.json',self.k.details['bus'])

if __name__=='__main__':
    p=Power();p.drawer();p.controls();p.export()

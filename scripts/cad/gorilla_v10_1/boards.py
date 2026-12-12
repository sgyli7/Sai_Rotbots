"""Gorilla 10.1 22-axis auxiliary inverter packaging, in neutral CAD mm.

Use .venv/bin/python -B scripts/cad/gorilla_v10_1/boards.py. Static package
geometry and mass proxies only; no PCB layouts, pinouts, energized use or
thermal approval implied. The thigh trays are separate, never duplicated.
"""
from v101_kit import *

WORK = H / 'board_work'
KEY = 'boards'
TW = 'https://www.elmomc.com/product/gold-twitter/'
DT = 'https://www.elmomc.com/product/double-gold-twitter/'
SPECS = {
    # Bare EtherCAT modules. Do not mix the 18.6 g CAN configuration and
    # matching extra headroom with the 22.2 g EtherCAT footprint.
    'D160': dict(sku='Elmo G-TWID D160/80 EtherCAT bare', ref=DT, kg=.036,
                 package_mm=[47.,36.2,18.8], bus_V=[11,75], catalog_Arms=113., amp_A=160.),
    'R80': dict(sku='Elmo G-TWI R80/80 EtherCAT bare', ref=TW, kg=.0222,
                package_mm=[35.,30.,14.4], bus_V=[10,75], catalog_Arms=56.5, amp_A=80.),
    'R50': dict(sku='Elmo G-TWI R50/100 EtherCAT bare', ref=TW, kg=.0222,
                package_mm=[35.,30.,14.4], bus_V=[10,95], catalog_Arms=35.3, amp_A=50.)
}
# One shared inverter PCB on each side of the lower computer cage. Physical
# axes on the card are width along +Y and height along +Z. All conversion
# elements touch the same carrier, with their thermal faces toward the rib.
SLOTS = [('waist','R80'),('hip_yaw','R80'),('hip_roll','D160'),
         ('shoulder_pitch','D160'),('shoulder_roll','R80'),('shoulder_yaw','D160'),
         ('elbow_pitch','D160'),('forearm_roll','R50'),('wrist_pitch','R80')]
ARM = [('wrist_yaw','R50'),('grip','R50')]
AUX = ['body','bumper_top','bumper_bot','latch','charge_bar']
MOUNTS = [(y,z)for y in (-139,112)for z in (1648,1716)]
STUDS = [(y,z)for y in (-111.5,-49.5,19.5,81.5)for z in (1639,1685,1735,1781)]

def screw_x(y,z,xhead,diam,length):
    """From +X (tray service face) into the bank."""
    return bd.Pos(xhead,y,z)*bd.Rot(0,0,90)*screw_y(0,0,0,diam,length)

def place(k,part,shape,mat,tone,role,*,arm=False,side='R',**extra):
    full=part+'_'+side
    group='arm_'+side if arm else 'torso_h1'
    link='upper_arm_'+side if arm else 'torso'
    k.add(full,shape if side=='R' else mirror_x(shape),group,link,mat,tone,role,**extra)
    return full

def module(k,shape,axis,key,side,arm=False):
    spec=SPECS[key]
    name=place(k,'board_'+axis,shape,spec['sku'],'basalt','Solder-down servo module mechanical keepout, EtherCAT version without catalogue sink',side=side,arm=arm,
        basis='size_proxy',kg=spec['kg'],ref=spec['ref'],
        comment='Catalogue dimensions, nominal bare module mass. Connector and pin pattern not represented.')
    drive=axis+'_'+side if axis!='waist' else ('waist_pitch' if side=='R' else 'waist_yaw')
    k.details['channel_map'][drive]={'part':name,'family':key,'host':'upper_arm_'+side if arm else 'torso'}
    return name

def torso(k,side):
    def item(*args,**kw):return place(k,*args,side=side,**kw)
    # The original saddle face X=94 is preserved. Cut 7 mm blind pilots in its
    # rectangular 9 mm post; clamp screws at Z1728 and above stay untouched.
    name='torso_compute_saddle_'+side
    saddle=one(bd.import_brep(W/'flush_neutral/native'/(name+'.brep')))
    assert abs(saddle.volume-OLDPART[name]['volume_mm3'])<.01
    if side=='L':saddle=mirror_x(saddle)
    # Side rails reach the four threaded pilots. All non-attachment points
    # remain X>=96 except the inward thermal fins between the saddle posts.
    plate=box(96,100,-148,121,1631,1789,8,0)
    for y,z in MOUNTS:
        saddle=one(saddle.cut(cx(86.7,95,y,z,2)))
        plate=one(plate.fuse(cx(94,97,y,z,7.2)).cut(cx(93,101,y,z,2.25)))
        item('torso_driver_bolt_%d'%MOUNTS.index((y,z)),screw_x(y,z,100,4,12),'steel','iron',
             'M4x12 transverse tray fastener, nominal 6 mm engagement')
    for y in range(-119,97,13):
        fin=box(87,97,y,y+1.6,1638,1782,1.8,1)
        plate=one(plate.fuse(fin))
    # Parent computer attachment remains the original part, with four new seats.
    k.add(name,saddle if side=='R' else mirror_x(saddle),OLDPART[name]['subassembly'],'torso',
          OLDPART[name]['material'],'flint','Retains computer saddle; four M4 nominal transverse blind holes for inverter bank')
    pcb=box(119.3,121.7,-118,88,1633,1787,5,0)
    for i,(y,z) in enumerate(STUDS):
        plate=one(plate.fuse(cx(99.5,119.3,y,z,3.8)).cut(cx(110.8,120,y,z,1.5)))
        pcb=one(pcb.cut(cx(119,123,y,z,1.7)))
        item('torso_driver_pcb_stud_%02d'%i,screw_x(y,z,121.7,3,10),'steel','iron',
             'M3 nominal keeper for removable solder carrier')
    for i,(axis,key)in enumerate(SLOTS):
        y=(-84,-15,54)[i%3]
        z=(1660,1710,1760)[i//3]
        width,height,depth=SPECS[key]['package_mm']
        x=119.3-depth
        if key!='D160':
            # Different module heights, one unstepped carrier plane.
            plate=one(plate.fuse(box(99,x-.5,y-19,y+19,z-17,z+17,1.4,0)))
        item('torso_driver_pad_%d'%i,box(x-.5,x,y-width/2+.5,y+width/2-.5,z-height/2+.5,z+height/2-.5,1.2,0),
            'elastomer','mineral','0.5 mm sink interface allowance, thermal resistance unmeasured')
        module(k,box(x,119.3,y-width/2,y+width/2,z-height/2,z+height/2),axis,key,side)
        # One combined PCB-side connector mass per channel. External harnesses
        # and mates remain separately allocated to the actual motor endpoints.
        item('torso_drive_port_%d'%i,box(121.7,134.5,y-21,y+21,z-8,z+8,1.4,0),
          'coupler allowance','iron','Right-angle I/O and phase header reservation; excludes cable, plug and strain relief',
          kg=.014,basis='budget',comment='Connector and busbar area allocation on the exposed side of the carrier PCB, not the mating plug.')
    # Openings between rows in the heat spreader cheeks reduce solid mass and
    # keep the two inboard cold fin banks open to the vertical side bay.
    for y in (-131,102):
        for z in (1682,1754):
            plate=one(plate.cut(box(95,102,y-10,y+10,z-19,z+19,6,0)))
    item('torso_driver_backplane',pcb,'fr4','pcb','Nine-channel 2.4 mm carrier dielectric and fastener lands. Copper assignment provisional.')
    item('torso_driver_spreader',plate,'alu','iron','Four transverse mounting bosses integral with the ported vertical-fin heat spreader')

def arm_location():
    """Neutral upper-arm battery datum from the released elbow/shoulder axes."""
    elbow=np.array((640.,-195.,1555.))
    yaw=np.array((545.,-125.,1845.))
    w=yaw-elbow;w/=np.linalg.norm(w)
    u=np.cross([0.,1.,0.],w);u/=np.linalg.norm(u)
    v=np.cross(w,u)
    c=elbow-2*u-80*v+226*w
    ref=one(bd.import_brep(W/'base/humerus_aux_battery_body_R.brep'))
    np.testing.assert_allclose(c,props(ref)[1],atol=1.e-5)
    return bd.Plane(origin=tuple(c),x_dir=tuple(u),z_dir=tuple(w)).location

def arm(k,side):
    # Reuse the former capacitor location. Removing all five former objects
    # prevents double-counting a battery or leaving a floating latch behind.
    name=lambda n:'humerus_aux_battery_'+n+'_'+side
    k.drop(*(name(n)for n in AUX))
    loc=arm_location()
    def item(*args,**kw):return place(k,*args,side=side,arm=True,**kw)
    spreader=box(-23,23,6.4,11.8,-35,35,3,1)
    for x in range(-17,18,6):
        spreader=one(spreader.fuse(box(x-1,x+1,11,15,-32,32,1,0)))
    pcb=box(-22.5,22.5,-10.5,-8.5,-34,34,2,1)
    for sign in (-1,1):
        a,b=sorted((18.*sign,23.*sign))
        spreader=one(spreader.fuse(box(a,b,-8.5,9,-33,33,1.5,1)))
        for s in (-1,1):
            x,z=20.25*sign,28*s
            spreader=one(spreader.cut(cy(-9,0,x,z,1.)))
            pcb=one(pcb.cut(cy(-11,-8,x,z,1.2)))
            item('humerus_ecat_stud_'+('p'if sign>0 else 'n')+('p'if s>0 else 'n'),
               loc*screw_y(x,z,-10.5,2,8),'steel','iron','M2 solder-card retainer on the spreader rail')
    for i,(axis,key) in enumerate(ARM):
        z=(-16,16)[i]
        module(k,loc*box(-17.5,17.5,-8.5,5.9,z-15,z+15),axis,key,side,True)
        item('humerus_ecat_pad_%d'%i,loc*box(-17,17,5.9,6.4,z-14.5,z+14.5,1,1),
            'elastomer','flint','0.5 mm thermal interface allowance')
        item('humerus_ecat_port_%d'%i,loc*box(-15,15,-17,-10.5,z-5,z+5,1,1),'socket allowance','basalt',
             'Recessed right-angle wrist drive connector; cable and plug excluded',kg=.005,basis='budget')
    # A machined bridge meets the verified Z1801 horizontal underside of the
    # new humeral yaw flange, carrying the two-channel driver without a cover.
    lug=box(522,581,-186,-169,1795.5,1801,3)
    neck=box(541,572,-207.5,-180,1795.5,1801,2.5)
    casting=one((loc*spreader).fuse(neck).fuse(lug))
    for j,x in enumerate((529,574)):
        casting=one(casting.cut(cz(1795,1802,x,-176,1.7)))
        item('humerus_ecat_root_%d'%j,screw_z(x,-176,1795.5,3,12,1),'steel','nickel',
             'M3x12 nominal vertical hanger bolt, 6.5 mm flange engagement')
    item('humerus_ecat_cooler',casting,'alu','iron','Two-channel upper-arm heat spreader directly mounted at the humeral shoulder seat')
    item('humerus_ecat_card',loc*pcb,'fr4','pcb','Wrist yaw and hand closure carrier, two independent command and power paths')

def mass_file(k):
    groups=[];retired={};replace={}
    for drive,entry in k.details['channel_map'].items():
        spec=SPECS[entry['family']]
        kg=spec['kg']
        groups.append(dict(id=entry['part'],sku=spec['sku'],members=[entry['part']],kg=[.95*kg,kg,1.05*kg],
            basis='EtherCAT module only, without external sink. ±5% planning spread pending weighing; not a vendor tolerance.',
            grade='catalog',source=spec['ref']))
    for s in ('R','L'):
        old=lambda n:'humerus_aux_battery_'+n+'_'+s
        replace[old('body')]=['humerus_ecat_cooler_'+s,'humerus_ecat_card_'+s,'board_wrist_yaw_'+s,'board_grip_'+s]
        for n in AUX[1:]:retired[old(n)]='Humerus capacitor cartridge removed in its entirety; no auxiliary energy credited.'
    dump(WORK/'mass_inputs.json',dict(groups=groups,replacements=replace,retired=retired))

def build():
    k=Kit(KEY)
    k.details=dict(channel_map={},modules=SPECS,source_scope='Elmo official product pages, physical/electrical specification tables. EtherCAT variants, bare mass, no factory heatsink. Mechanical comparison only. No validated thermal/current, external pins or ordered suffix.',
        sink_scope='Independent finned aluminium seats, 0.5 mm interface allowance and FR4 hosts. Validate heat transfer, mounting faces, insulation, port mating and EtherCAT timing before hardware. Keep D160/80 sink below vendor 85 °C condition for rated current. No verified current headroom on installed hardware.',
        auxiliary_scope='Upper-arm capacitor housings, both bumpers, latch and bar fully retired. No stored-energy credit. Cables and external plug halves are separate reserves.')
    for side in ('R','L'):
        torso(k,side)
        arm(k,side)
    assert len(k.details['channel_map'])==22
    mass_file(k)
    k.done()

if __name__=='__main__':build()

"""Dorsal inspection terminal, dimensioned from the neutral V10.1 Rev C hatch."""
from v101_kit import *
C=H/'revision_c/neutral'
REG={r['name']:r for r in json.loads((C/'manifest.json').read_bytes())['parts']}
OUT=H/'touch_work'
def source(n):
    return one(bd.import_brep(C/'native'/(n+'.brep')))
HATCH='torso_dorsal_service_hatch'
LATCH='torso_dorsal_hatch_latch'
DOOR=source(HATCH).rotate(bd.Axis.X,-15)
SLIDE=source(LATCH).rotate(bd.Axis.X,-15)
O=(0,min(f.center().Y for f in DOOR.faces()if f.area>10000),SLIDE.bounding_box().center().Z)
def local(o):return o.rotate(bd.Axis.X,-15).translate(tuple(-a for a in O))
def world(o):return o.translate(O).rotate(bd.Axis.X,15)
PDF='https://cdn.nextion.tech/wp-content/uploads/2021/07/NX3224F028_011R.pdf'
ITEAD='https://itead.cc/product/nx3224f028-nextion-2-8-discovery-series-hmi-touch-display/'
MASS='https://www.tinytronics.nl/en/displays/embedded/nextion/nextion-discovery-nx3224f028-hmi-display-2.8-inch-320x240-with-touchscreen'
REMOVE=[LATCH,'torso_dorsal_latch_hinge_L','torso_dorsal_latch_hinge_R']
def rect(w,h,a,b,r=0):return box(-w/2,w/2,a,b,-h/2,h/2,r,1)
def build():
    k=Kit('touch')
    k.drop(*REMOVE)
    rows=[]
    def add(n,s,mat,tone,role,kg=None,ref=None):
        k.add(n,world(one(s)),'torso_dorsal_pack','torso',mat,tone,role,kg=kg,
              basis='size_proxy' if kg is not None else 'CAD',ref=ref or '',tol=.041,
              comment='HMI packaging candidate. No electrical commissioning, cable fatigue or weather sealing certification.')
        if ref:rows.append(n)
    # Retain shell, edge seal and all six original access fasteners.
    shell=one(local(source(HATCH)).cut(rect(96,60,-2,7,7),rect(102,64,-2,1.2,9)))
    add(HATCH,shell,'graphic_chalk_white','silver','Original hatch with two-level shouldered display aperture')
    # Facing lip bears on a 0.45 mm perimeter gasket. Two internal clamp strips.
    front=rect(101.3,63.3,-2.20,.75,8.7)
    edges=[e for e in front.edges() if abs(e.center().Y+2.2)<1e-4]
    front=front.fillet(.47,edges)
    casing=one(front.fuse(rect(95.2,59.2,.7,5.,6.9)))
    casing=one(casing.cut(rect(59.8,45.1,-3,6,2.1),rect(86.4,51.2,-1.85,6,2.2)))
    seat=one(rect(100.9,62.9,.75,1.2,8.5).cut(rect(96.3,60.3,.6,1.5,7.3)))
    add('touch_lip_seal',seat,'elastomer','gap','Nominal 0.45 mm perimeter seat between hatch step and bezel')
    for s,side in ((-1,'L'),(1,'R')):
        strip=box(*sorted((s*43.5,s*55)),5,7.2,-17.5,17.5,2,1)
        for i,z in enumerate((-11.5,11.5)):
            x=s*45.4
            strip=one(strip.cut(cy(4,8,x,z,1.4)))
            casing=one(casing.cut(cy(-.4,6,x,z,1.25)))
            add(f'touch_keeper_screw_{i}_{side}',screw_y(x,z,7.2,2.5,7,-1),'steel','iron','M2.5 clamp screw, nominal 4.8 mm into bezel')
        add('touch_keeper_'+side,strip,'alu','iron','Internal keeper clamps bezel to hatch return')
    # Front negative-Y display plane is exactly 57.6 x 43.2. No cover layer
    # obstructs the resistive surface. Separate flat display occurrence is UV-ready.
    gasket=one(rect(67.5,48.2,-1.85,-1.25,2.85).cut(rect(60.6,45.8,-2,-1,2.4)))
    add('touch_glass_seat',gasket,'elastomer','glass','Resistive glass supported outside the active aperture only')
    oh=rect(69.2,49.,-1.25,-1.05,1.4)
    add('touch_digitizer_edge',one(oh.cut(rect(57.6,43.2,-1.3,-1.0))),'touch border','glass','Opaque digitizer border and FPC landing',.0006,PDF)
    add('touch_active',rect(57.6,43.2,-1.25,-1.05),'resistive film','volt','NX3224F028_011R 320 x 240 single-touch front layer. Software replaces touch_ui marks.',.0009,PDF)
    add('touch_glass',rect(69.2,49.,-1.05,-.05,1.4),'LCD glass allowance','glass','Display glass allocation, thickness provisional',.0085,PDF)
    add('touch_lcd',rect(69.2,49.,-.05,2.70,1.4),'backlight','basalt','TFT and backlight envelope, nominal section from product drawing, verify stack tolerances',.009,PDF)
    pcb=rect(85,50,2.7,4.3,1.5)
    for s,side in [(-1,'L'),(1,'R')]:
        for i,z in enumerate((-21.8,21.8)):
            x=s*39.3
            # Fused bosses seat on the solid rim of the bezel.
            casing=one(casing.fuse(cy(-2,2.70,x,z,3.05)).cut(cy(-1.12,3,x,z,1.25)))
            pcb=one(pcb.cut(cy(2,5,x,z,1.60)))
            add(f'touch_pcb_screw_{i}_{side}',screw_y(x,z,4.3,2.5,5,-1),'steel','nickel','M2.5 x 5 retainer through supplier 3.2 mm corner clearance')
    add('touch_bezel',casing,'alu','carbon','Graphite retaining bezel with integral four positioning bosses and 1.2 mm hatch stop')
    add('touch_hmi_board',pcb,'NX3224F028 controller','pcb','85 x 50 mm Nextion board, hole locations by published dimension chain',.013,PDF)
    add('touch_logic',box(-33.8,21,4.30,7.5,-18.,17.,1.4,1),'controller and memory','carbon','Allowance for local HMI processor, storage socket and rear SMD components',.004,PDF)
    add('touch_serial_header',box(34.1,41.9,4.30,10.30,-7.56,7.56,.75,1),'4-pin header','chalk','Approximate four-position data/power header within supplier allowance',.002,PDF)
    add('touch_harness_boot',box(34.4,41.6,10.30,20.3,-7.3,7.3,.8,1),'detachable mating connector','flint','Detachable pigtail termination. 5V supply and serial data harness leave toward +local Y. External conductors excluded.',.0028)
    # Diagnostic face, removable occurrences distinct from the touch surface.
    # Ink mock-up has no credited parts mass in the supplier package.
    def mark(n,o,t='glass'):
        add('touch_ui_'+n,o,'foil',t,'Diagnostic glyph only, replace with UI texture in live viewer')
    def pix(x0,y0,x1,y1,r=0):
        return box((x0-160)*.18,(x1-160)*.18,-1.31,-1.25,(120-y1)*.18,(120-y0)*.18,.18*r,1)
    def poly(pts):
        return prism([((x-160)*.18,(120-y)*.18)for x,y in pts],-1.31,-1.25)
    mark('one',poly([(18,40),(44,20),(64,20),(64,132),(40,132),(40,50),(18,66)]))
    mark('zero',one(pix(74,20,151,132,17).cut(box(-11.1,-5.75,-1.4,-1.2,1.56,14.2,1.12,1))))
    for idx,top in enumerate((30,90)):
        edge=one(pix(177,top,301,top+31,5).cut(box(3.90,24.48,-1.4,-1.2,(120-top-26)*.18,(120-top-5)*.18,.47,1)))
        mark('lane_'+str(idx),edge)
        mark('fill_'+str(idx),pix(185,top+8,(279,247)[idx],top+23,2))
    button=pix(20,160,300,222,10)
    # Diagonal service icon cut through ink so green active plane remains visible.
    trim=poly([(130,188),(144,188),(144,181),(154,191),(144,201),(144,194),(130,194)])
    cut=bd.Solid.extrude(next(f for f in trim.faces()if f.normal_at().Y<-.999).translate((0,-.05,0)),(0,.17,0))
    button=one(button.cut(cut))
    for j in range(3):button=one(button.cut(box(.40+j*2.35,1.8+j*2.35,-1.36,-1.20,-14.5,-11.1,.35,1)))
    mark('service',button)
    point=tuple(world(rect(57.6,43.2,-1.3,-1.20)).center())
    a=math.radians(15)
    k.details.update(source_revision_c=hashfile(C/'manifest.json'),component='Nextion Discovery NX3224F028_011R',
        active_object='touch_active',ui_prefix='touch_ui_',active_mm=[57.6,43.2],resolution_px=[320,240],
        center_mm=point,normal=[0,-math.cos(a),-math.sin(a)],right=[1,0,0],up=[0,-math.sin(a),math.cos(a)],
        button_px=[20,160,300,222],pressure_layer='Resistive single-touch, unoccluded film',
        hardware_refs=[PDF,ITEAD,MASS],connector='4-pin data/power allowance, no wiring release',
        rated_supply_allowance_w=2.5,budget_nominal_kg=.038,alternate_listing_kg=.0638,
        reference_parts=rows,service='Six original front fasteners retained, prior latch and both dummy knuckles removed. No release without rear cable disconnect.',
        limits=['SKU-level dimensions and four clearance holes from Nextion mechanical drawing. Confirm glass stack, edge tolerances, flex exits and exact terminal orientation.',
                'Module 38 g reseller reference, ITEAD listing 63.8 g not used as bare mass. Group mass allocation approximate.',
                'No bend fatigue, power quality, latch/captive retention, fastener torque, shock or seal approval.'])
    assert abs(sum(k.rows[n]['mass_kg']for n in rows)-.038)<1.e-6
    k.done()
    ix=json.loads((k.dir/'index.json').read_text())
    assembly=list(k.rows)
    kt=[n for n in assembly if n not in rows]
    mk=sum(k.rows[n]['mass_kg']for n in kt)
    dump(k.dir/'selection.json',dict(groups=[
        dict(id='touch_hmi',sku='Nextion NX3224F028_011R',grade='budget',basis='38 g distributor reference, 63.8 g alternate listing',members=rows,kg=[.033,.038,.0638],source=MASS),
        dict(id='touch_custom',sku='Revision C HMI shoulder and retention',grade='geometry',basis='Hatch, mount, screws, seals, graphic film and connector allowance',members=kt,kg=[mk*.95,mk,mk*1.10],source='scripts/cad/gorilla_v10_1/touch.py')],
        replacements={HATCH:assembly},retired={n:'Replaced by internally clamped display. Retain all six hatch fasteners.'for n in REMOVE}))
    dump(OUT/'screen.json',k.details)
if __name__=='__main__':build()

"""Frame 10.1 removable twin-arch power cassette and independent rail landing.
Coordinates are neutral millimetres. Nominal thread and head envelopes only.
"""
from v101_kit import *

WORK = H/'pelvis_work'
PARENT = W/'flush_neutral'/'native'
FIXES = [(134.,1208.), (134.,1336.)]
PIN = (117.,1336.)
LATCH_X = 135.
LATCH_Z = (1248.,1298.)
FRAMEFINISH = {r['name']:r['finish'] for r in json.loads((W/'frame_review/complete/manifest.json').read_text())['parts']}

def parent(n):
    f = PARENT/(n+'.brep')
    part = bd.import_brep(f)
    vol,com = props(part)
    assert abs(vol/OLDPART[n]['volume_mm3']-1)<1e-5, n
    assert max(abs(np.asarray(com)-OLDPART[n]['com_mm']))<.03, n
    return part

def cap_screw(x,z):
    # Simplified M6 x 25 stud. Head is recessed behind the original flank.
    head=cy(-211.,-205.,x,z,5.)
    head=head.chamfer(.33,None,head.edges().filter_by(bd.GeomType.CIRCLE))
    socket=[(x+math.sin(j*math.pi/3)*5/math.sqrt(3),
             z+math.cos(j*math.pi/3)*5/math.sqrt(3)) for j in range(6)]
    return one(head.fuse(cy(-206.,-180.,x,z,3.)).cut(prism(socket,-212.,-208.)))

def lid_screw(x,y):
    # Keep blind post and seat unchanged. Low head reserves 1.60 mm to saddle.
    head=cz(1318.,1319.4,x,y,2.7)
    head=head.chamfer(.12,None,head.edges().filter_by(bd.GeomType.CIRCLE))
    radius=2/math.sqrt(3)
    key=bd.Face(bd.Wire.make_polygon([(x+math.cos(math.pi*i/3)*radius,
        y+math.sin(math.pi*i/3)*radius,1318.55) for i in range(6)]))
    return one(head.fuse(cz(1308.,1318.5,x,y,1.5)).cut(bd.Solid.extrude(key,(0,0,1.0))))

def swept_arch(centre=True):
    """Lower return flows into both bolt lands instead of four exposed box ears."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    loft=BRepOffsetAPI_ThruSections(True,True,1.e-6)
    loft.CheckCompatibility(False)
    loft.SetMaxDegree(3)
    # Retain exact upper edge, crown and intake curves of the original architecture.
    for x,tail,roof,hinge,base,y1,y2 in [
        (2,228,1408,151,1218.,215.,224.),
        (38,228,1404,153,1218. if centre else 1215.,215.,224.),
        (91,227,1393,162,1217.5 if centre else 1205.,216.,223.),
        (115,220,1385,162,1205. if centre else 1200.,217.,216.),
        (127,216.8,1375.4,164,1200.,215.,214.4),
        (145,212,1361,167,1200.,212.,212.),
    ]:
        section=[(-198,base),(-210,base),(-y1,base+2),(-y2,1234),
                 (-tail,1290),(-tail+1,1342),(-hinge,roof),(-116,roof+3),(-112,roof-4),
                 (-118,roof-2),(-hinge+1,roof-5),(-tail+6,1340),(-tail+5,1289),
                 (-y2+5,1236),(-y1+5,base+6),(-207,base+5),(-198,base+5)]
        loft.AddWire(bd.Wire.make_polygon([(x,y,z)for y,z in section]).wrapped)
    loft.Build()
    raw=bd.Solid(loft.Shape())
    mouth=prism([(19,1252),(88,1240),(121,1240),(121,1273),(92,1303),(25,1282)],-255,-200,6)
    return one(raw.cut(mouth))


def side_frame(s,flow='swept_c'):
    # One rib transitions from the recessed upper locating land to the lower shoe.
    # Retain the original curved blade and extraction slot. Back of rib forms heel seat.
    arm=swept_arch(centre=(flow=='swept_c')) if flow else parent('pelvis_rear_arch_'+s)
    sign=1 if s=='R' else -1
    if sign<0 and not flow: arm=mirror_x(arm)
    web=box(126,144,-210,-198,1200,1344,4,1)
    shoe=box(124,144,-212,-198,1200,1224,4,1)
    crown=box(110,144,-209,-198,1328,1344,3,1)
    pinboss=cy(-216,-198,*PIN,6.4)
    if flow:
        shoe=box(124,144,-211.5,-198,1200,1224,4,1)
    arch = one(arm.fuse(web,shoe,crown,pinboss))
    for x,z in FIXES:
        arch = one(arch.cut(cy(-235.,-205.,x,z,5.75),cy(-206.,-197.,x,z,3.4)))
    px,pz=PIN
    if s=='R':
        pilot=cy(-205,-197,px,pz,3.20)
    else:
        # Only one round location. Relieve transverse tolerance on the other side.
        pilot=one(cy(-205,-197,px-.8,pz,3.20).fuse(cy(-205,-197,px+.8,pz,3.20),
                   box(px-.8,px+.8,-205,-197,pz-3.20,pz+3.20)))
    arch=one(arch.cut(pilot))
    for z in LATCH_Z:
        arch=one(arch.cut(cy(-208,-197,LATCH_X,z,1.5)))
    return arch if sign==1 else mirror_x(arch)

def assembly(k,flow='swept_c'):
    def replace(name,obj,role):
        p=OLDPART[name]
        k.add(name,obj,p['subassembly'],p['link'],p['material'],FRAMEFINISH[name],role)
    def hardware(tag,side,obj,role,tone='graphite'):
        k.add('pelvis_release_'+tag+'_'+side,obj,'pelvis_energy','pelvis','steel',tone,role)
    k.drop('pelvis_arch_landing_R','pelvis_arch_landing_L')
    tray=parent('pelvis_cell_tray')
    # Slightly recess deck between longitudinal cheeks. Increase compliant skid depth
    # by the same amount, preserving all cell centres and fitted pack outer walls.
    tray=one(tray.cut(box(-145.2,-2.8,-199,145.2,1219.4,1220.75),box(2.8,145.2,-199,145.2,1219.4,1220.75)))
    # Isolate the central septum foot so the deck cut does not split it.
    saddle=parent('pelvis_bridge_saddle')
    latch=one(parent('pelvis_cell_latch').intersect(box(-144,144,-200,-193,1221,1319.5)))
    for side,sign in [('R',1),('L',-1)]:
        def oriented(obj):return obj if sign>0 else mirror_x(obj)
        # Permanent receivers transfer tray reactions regardless of rear-panel position.
        foot=box(121,145,-198,-171,1199,1216,3,2)
        foot=one(foot.cut(cy(-199,-177,*FIXES[0],3.)))
        tray=one(tray.fuse(oriented(foot)))
        shoulder=box(109,145,-198,-171,1326,1342,3,2)
        shoulder=one(shoulder.cut(cy(-199,-177,*FIXES[1],3.),cy(-199,-184,*PIN,3.)))
        saddle=one(saddle.fuse(oriented(shoulder)))
        arch=side_frame(side,flow)
        replace('pelvis_rear_arch_'+side,arch,'Integral removable rear arch and load shoe, M6 shoulder seats and datum receiver')
        for label,(x,z) in zip(('low','high'),FIXES):
            hardware(label,side,oriented(cap_screw(x,z)),'M6 x 25 nominal cap screw, 18 mm engagement into fixed receiver. Axial hex access from rear.')
        pin=cy(-204,-185,*PIN,3.)
        pin=pin.chamfer(.35,None,pin.edges().filter_by(bd.GeomType.CIRCLE))
        hardware('pilot',side,oriented(pin),'Permanent 6 mm locating pin. Round/obround datum system, fitted in the fixed saddle.')
        for j,z in enumerate(LATCH_Z):
            latch=one(latch.cut(cy(-199,-195,sign*LATCH_X,z,1.7),cy(-196,-193,sign*LATCH_X,z,3.0)))
            hardware(f'cross_{j}',side,screw_y(sign*LATCH_X,z,-196,3,10,-1),
                     'M3 x 10 captive in preassembled rear group. Only removed on bench, not for drawer service.')
        cx0=74*sign
        for i,(dx,dy) in enumerate([(i*65,j*162) for i in (-1,1) for j in (-1,1)]):
            replace(f'pack_lid_fastener_{i:02d}_{side}',lid_screw(cx0+dx,-24+dy),
                    'M3 x 10 low-profile hex head envelope for 1.60 mm overhead clearance. Thread depth and fastener strength to be validated.')
        for i,dx in enumerate((-61,61)):
            x=cx0+dx
            skid=box(x-5,x+5,-180,132,1219.4,1221,2)
            replace(f'pack_bottom_skid_{i}_{side}',skid,'1.6 mm installed isolation strip, on fixed low shelf')
    replace('pelvis_cell_tray',tray,'Fixed twin-channel rail bed with two reinforced lower receivers and recessed skid plane')
    replace('pelvis_bridge_saddle',saddle,'Permanent bridge with twin upper receiving lands and asymmetric pilot pin supports')
    replace('pelvis_cell_latch',latch,'Aft heel restraint fastened to each load arch via two inner access screws')
    return k

def main():
    WORK.mkdir(exist_ok=True,parents=True)
    kit=Kit('pelvis')
    trial='swept_c' if '--centre' in sys.argv else 'swept' if '--trial'in sys.argv else None
    if trial:
        kit.dir=WORK/trial
        kit.dir.mkdir(parents=True,exist_ok=True)
    kit=assembly(kit,flow=trial or "swept_c")
    kit.details=dict(
        source='H1 neutral plus Frame-identical flush_neutral/native pelvis parents',
        receiver_y_mm=-198.,fastener_xz_mm=FIXES,pilot_xz_mm=PIN,tool_side='-Y',tool_straight_diameter_mm=10,
        registration={'right':'round','left':'transversely relieved','pin_diameter':6.,'radial_fit_mm':.20},
        fixed_primary=['pelvis_monocoque_core','pelvis_bridge_saddle','pelvis_cell_tray'],
        removable_group=['pelvis_rear_arch_R','pelvis_rear_arch_L','pelvis_cell_latch']+[n for n in kit.rows if n.startswith('pelvis_release_cross_')],
        state='Unpowered service geometry only. Independent external body fixture at the pelvic bridge, drawer supported separately. No robot motion, load carrying or energized operation while released.',
        order=['Support and independently unload the pelvis and both inert drawers. Isolate all energy.','Remove the four externally approached retention screws only.','Extract one rear module including the crossbar toward -Y, perpendicular to both receiver shoulders. Leave the fixed structure and pins in place.','Unplug, secure and park the real harness before withdrawal. The kinematic trial models no harness beyond the reserved exclusion.','Translate one supported inert drawer along the unloaded rails. Reinstall in reverse order.'],
        limits='Nominal geometry. Thread forms, preload, holding strength, insulation, actual connector, external support fixture and fault response not qualified.')
    kit.done()
if __name__=='__main__':main()

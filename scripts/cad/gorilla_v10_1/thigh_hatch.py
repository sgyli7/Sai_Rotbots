"""10.1 C rear thigh access: paired bolt-on curved electronics shields."""
from v101_kit import *
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
SOURCE=H/'revision_c/neutral'
WORK=H/'thigh_hatch_work'
FIXES=[(x,z,-37 if z==929 else -74)for x in (338,442)for z in (929,1136)]
# Rear crest positions sampled on horizontal sections of the approved fork.
# Each profile is a smooth sprung arch, with a folded return on both edges.
STATIONS=[
    (890,314.15,483.93,-43.58,9.),(915,313.96,482.01,-47.03,12.),
    (940,312.60,480.63,-51.18,14.),(975,309.25,478.83,-57.89,17.),
    (1020,304.26,476.54,-66.95,18.),(1060,300.11,474.50,-74.73,18.),
    (1100,296.83,470.71,-81.37,17.),(1136,294.80,465.93,-85.23,14.),
    (1160,294.02,461.98,-85.92,12.),(1175,293.74,459.14,-85.51,10.)]


def skin(interior=False,sweep=0.):
    loft=BRepOffsetAPI_ThruSections(True,False,1.e-6)
    loft.SetMaxDegree(3)
    loft.CheckCompatibility(False)
    for z,left,right,tail,h in STATIONS:
        a,b=left+9.5,right-9.5
        c=(a+b)*.5
        y=tail+4
        def arc(delta):
            return bd.Edge.make_three_point_arc((a,y+delta,z),(c,y-h+delta,z),(b,y+delta,z))
        out,inside=arc(-sweep),arc(3.2)
        if interior:
            edges=[arc(1.25),bd.Edge.make_line((b,y+1.25,z),(b,0,z)),bd.Edge.make_line((b,0,z),(a,0,z)),bd.Edge.make_line((a,0,z),(a,y+1.25,z))]
            loft.AddWire(bd.Wire(edges).wrapped)
            continue
        edges=[out,bd.Edge.make_line((b,y-sweep,z),(b,y+3.2,z)),inside.reversed(),
               bd.Edge.make_line((a,y+3.2,z),(a,y-sweep,z))]
        loft.AddWire(bd.Wire(edges).wrapped)
    loft.Build()
    if interior:return one(bd.Solid(loft.Shape()))
    # Broad shoulder at the top and arrowed heel. Top and heel are left
    # open to the thigh cooling cavity; no rib crosses either side outlet.
    profile=prism([(279,1130),(345,1160),(403,1166),(493,1130),(516,973),
                   (467,916),(400,894),(313,920),(275,978)],-135-sweep,-10,15)
    return one(bd.Solid(loft.Shape()).intersect(profile))


CURVE='--curve' in sys.argv
if CURVE:
    import thigh_hatch_curve as matched
    skin=matched.skin
    STATIONS=matched.STATIONS
    WORK=WORK/'curve'
KEY='hatch_thigh_curve' if CURVE else 'hatch_thigh'

def post(x,z,seat):
    # The old M4x18 thread envelope is preserved. Drive flats near the
    # rear land allow support removal before the electronics tray exits.
    shaft=cy(seat,48,x,z,5.)
    shaft=shaft.cut(box(x+4,x+7,seat+3,seat+14,z-6,z+6),
                    box(x-7,x-4,seat+3,seat+14,z-6,z+6))
    return one(shaft.fuse(cy(47,66,x,z,2.)).cut(cy(seat-1,seat+10,x,z,1.5)))


def make(vented=True):
    WORK.mkdir(exist_ok=True,parents=True)
    kit=Kit(KEY)
    if not vented or "--vented" in sys.argv:
        kit.dir=WORK/("vented" if vented else "plain")
        kit.dir.mkdir(exist_ok=True)
    hatch=skin()
    interior=skin(True)
    print('skin',hatch.volume,hatch.is_valid,flush=True)
    for i,(x,z,seat)in enumerate(FIXES):
        # Boss base locates on the post OD. Pilot diametral relief 0.5 mm.
        base=seat-6.
        boss=one(interior.intersect(cy(-132,seat+1.6,x,z,7.25)))
        # Fill material to the inner face of the arched portion, clipped
        # on the cosmetic side by the through tool relief.

        # Keep the transition entirely behind the outside skin.
        hatch=one(hatch.fuse(boss).cut(cy(-132,base,x,z,4.0),
                  cy(base-1,seat+2,x,z,1.75),cy(seat,seat+2,x,z,5.25)))
        kit.leg('legbus_screw_'+str(i),post(x,z,seat),'alu','graphite',
                'Replacement M4 carrier stud, rear M3 blind socket and 8 mm flats. Thread and torque limits pending.')
        kit.leg('thigh_hatch_cap_'+str(i),screw_y(x,z,base,3,14),'steel','graphite',
                'Rear-access M3x14, 8 mm nominal engagement into support; tool approaches along local +Y.')
        print('boss',i,hatch.volume,hatch.is_valid,flush=True)
    if vented:
        # Down-swept openings aligned above the highest card. The three
        # through cuts leave the centre bridge continuous into the aperture.
        slots=[]
        for i,width in enumerate((41,34,26)):
            z=1139.-i*10.
            for sign in (-1,1):
                shape=[(4.,0.),(width,7.0),(width-2,1.4),(4.,-5.0)]
                slots.append(prism([(388.+sign*u,z+v)for u,v in shape],-130,-45,1.25))
        if CURVE:slots=matched.vents()
        hatch=one(hatch.cut(*slots))
    kit.leg('thigh_hatch',hatch,'gf','chalk',
            'Curved 3.2 mm nominal glass-filled polymer splash shield; hides drive cards and loom; open upper and lower edges.')
    kit.details=dict(
        source_c=hashfile(SOURCE/'manifest.json'), frame_tag='thigh', units='mm',
        mounts_x_z_seat_y_R=FIXES,mirror='X for left', surface_stations_z_left_right_tail_sag=STATIONS,
        intended_sequence='Inert, supported frame. Remove four M3 screws from behind, then take off the single curved shield along local -Y. Keep the four fixed posts holding the electronics tray.',
        radial_pilot_mm=.25,fastener='M3x14',nominal_skin_y_mm=3.2,
        unchanged=['thigh_femoral_fork','thigh_cooling_inlet','legbus_sink','legbus_fan_frame'],
        cooling='Front slots, central blower and both lateral fin outlets unchanged; top and bottom remain open.',
        limits='Geometric fit only. Stud preload, impact rating, cable flex, thermal tests and environmental ingress unresolved.')
    if vented:kit.details["vents"]="Three pairs of swept slots, above upper drive cards, clear central rib."
    if CURVE:
        kit.details["edge"]="Curvature-matched degree-eight terminal curves, G2 joins to cubic side rails, C2 BSpline mother surface, curved paired slots."
    for row in kit.rows.values():row['frame_tag']='thigh'
    kit.done()
if __name__=='__main__':make('--plain' not in sys.argv)

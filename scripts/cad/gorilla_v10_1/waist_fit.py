"""A four-saddle monolithic yaw output with nested pitch housing. Neutral millimetres."""
from waist_base import *
COLLAR='waist_yaw_titanium_collar'
KIT=H/'parts/waist_fit'
def arch():
    # Keep the yaw spindle landing. The outer ring moves with the yaw axis.
    # Do NOT bridge the 1.2 mm radial bearing clearance above the pelvic stator.
    foot=one(cz(1474.2,1481.,0,-30,82.).intersect(box(-84,84,-94.,34.,1472,1483)))
    foot=foot.chamfer(1.,None,foot.edges().filter_by(bd.GeomType.CIRCLE))
    lands=one(cz(1473,1477.,0,-30,81.7,75.2))
    lips=lands.intersect(box(-84,84,-76.,16.,1471.,1479.)).solids()
    floor=one(foot.fuse(*lips))
    # Chamfered oval transitions at three heights, balanced front/rear.
    wires=[]
    for z,w,d,r in [(1476.,98.,121.,18.),(1488.,88.,118.,16.),(1506.,84.,111.,13.),(1521.,79.,101.,10.)]:
        f=bd.Face(bd.Wire.make_polygon([(-w/2,-30-d/2,z),(w/2,-30-d/2,z),(w/2,-30+d/2,z),(-w/2,-30+d/2,z)]))
        wires.append(f.fillet_2d(r,f.vertices()).outer_wire())
    blank=one(floor.fuse(bd.Solid.make_loft(wires)))
    # Centre port divided into four webs by a through scallop.
    cutter=box(-14.,14.,-110.,55.,1490.,1536.,13.5,1)
    blank=one(blank.cut(cutter))
    # Cut the true eight-key barrel profile. Its closed end blanks prevent
    # interior voids from being misclassified as usable material.
    seat=one(solid(PITCH).fuse(cx(-46.5,46.5,-30,1520.,43.)))
    yoke=one(blank.cut(seat))
    return yoke
def build():
    k=Kit('waist_fit')
    k.drop(*OLD_RODS)
    yoke=arch();ring=one(solid(COLLAR).cut(cz(1463.,1464.70,0,-30,90.)))
    def add(n,s,mat,tone,purpose):
        k.add(n,s,'waist_gimbal','waist_intermediate',mat,tone,purpose,
            comment='Yaw output only, no additional joint. Nominal fit. Threads and load rating unqualified.')
    for side,sg in [('L',-1),('R',1)]:
        for i,v in enumerate((-20.,20.)):
            x=sg*math.sqrt(78.5**2-v**2);y=-30.+v
            yoke=one(yoke.cut(cz(1472,1483,x,y,1.8)))
            ring=one(ring.cut(cz(1466.4,1475,x,y,1.5)))
            add(f'waist_yoke_keeper_{i}_{side}',screw_z(x,y,1481.,3,14),'steel','iron',
                 'M3x14 nominal engagement 6.0 mm between yaw output and retaining collar')
    add(YOKE,yoke,ROWS[YOKE]['material'],'flint','Closed yaw-output seat with four integral keys around the transverse pitch motor')
    add(COLLAR,ring,ROWS[COLLAR]['material'],'iron','Retaining ring on rotating side of yaw. Receives four clamps clear of stator.')
    k.details.update(source_c=hashfile(S/'manifest.json'),field=hashfile(F/'manifest.json'),
        moving_body='waist_yaw',pitch_axis=[0,-30,1520],yaw_axis=[0,-30,1455],
        limits=['Rotating collar retained on yaw side, pelvic stator remains separate. Four deleted rods carry no credited spring force.',
                'Nested keyed pitch motor clearance is nominal, no fastening, pressure or manufacturing qualification.'])
    k.done()
    ix=read(KIT/'index.json')
    total=ix['summary']['kg']
    dump(KIT/'selection.json',dict(groups=[dict(id='waist_fit',sku='Integral yaw saddle and retaining hardware',grade='geometry',
        basis='Neutral CAD volumes and material densities',members=list(k.rows),
        kg=[total*.95,total,total*1.05],source='scripts/cad/gorilla_v10_1/waist_fit.py')],
        replacements={YOKE:[n for n in k.rows if n!=COLLAR],COLLAR:[COLLAR]},retired={n:'Free end rod omitted, no passive compliance credited' for n in OLD_RODS}))
if __name__=='__main__':build()

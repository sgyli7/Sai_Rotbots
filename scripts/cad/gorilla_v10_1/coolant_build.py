"""Dorsal liquid bridge. Posed screen options must be combined only after neutral checks."""
from coolant_tools import *
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepTools import BRepTools
from scipy.spatial.transform import Rotation
DDC='https://shop.alphacool.com/en/shop/pumpen/ddc/pum-alphacool-es-laing-ddc310-pump-single-black-plastic-bottom'
Z=1578.5
HOTH=gp((233,-318,1770))
FLOW={}
K=None

def tube(pts,ro=6,ri=4,radius=14):
    a=np.asarray(pts,dtype=float); start=a[0];edges=[]
    for i in range(1,len(a)-1):
        p=a[i]; u=a[i-1]-p;v=a[i+1]-p
        u/=np.linalg.norm(u);v/=np.linalg.norm(v)
        ang=np.arccos(np.clip(u@v,-1,1))/2
        t=radius/np.tan(ang)
        bis=u+v;bis/=np.linalg.norm(bis)
        q=p+t*u;end=p+t*v;mid=p+bis*radius*(1/np.sin(ang)-1.)
        assert np.dot(q-start,-u)>0,(i,q,start)
        edges.extend([bd.Edge.make_line(start,q),bd.Edge.make_three_point_arc(q,mid,end)])
        start=end
    assert (a[-1]-start)@(a[-1]-a[-2])>0
    edges.append(bd.Edge.make_line(start,a[-1]))
    pl=bd.Plane(origin=a[0],z_dir=a[1]-a[0])
    path=bd.Wire(edges)
    water=one(bd.Solid.sweep((pl*bd.Circle(ri)).faces()[0],path))
    wall=one(bd.Solid.sweep((pl*(bd.Circle(ro)-bd.Circle(ri))).faces()[0],path))
    return wall,water

def add(n,shape,role,material='alu',finish='iron',flow=None,pair=False,**kw):
    for suffix in (['_R','_L']if pair else ['']):
        name=n+suffix
        trans=lambda x: mirror_x(x) if suffix=='_L' else x
        if name in P:
            r=P[name]
            K.add(name,trans(shape),r['subassembly'],r['link'],r['material'],r['finish'],role,**kw)
        else:K.add(name,trans(shape),'torso_cooling','torso',material,finish,role,**kw)
        if flow is not None:
            wet=one(trans(flow));assert wet.is_valid
            file=K.dir/(name+'.water.brep')
            bd.export_brep(wet,file)
            FLOW[name]=hashfile(file)
        print(name,round(K.rows[name]['mass_kg'],5),flush=True)

def exchanger():
    # 12 parallel, flat water passages bonded between two integral headers.
    # The open area is measured in the exact tilted coordinates of the shroud.
    headers=[box((x,-328,1841),(x+10,-311,1937))for x in (228,334)]
    bars=[]; bores=[]
    for z in np.arange(1845.,1937.,8.):
        bars.append(box((237,-325,z-1.3),(335,-311,z+1.3)))
        bores.append(box((233,-321,z-.71),(339,-315,z+.71)))
    stock=one(headers[0].fuse(*bars,headers[1]))
    feed=[cyl((x,-318,1841),(x,-318,1935),3.7)for x in (233,339)]
    water=one(feed[0].fuse(*bores,feed[1]))
    core=one(stock.cut(water))
    add('coolant_radiator',swing(core),'Twelve transverse flat channels, 7.4 mm header bores, two mounting shoulders on fan housing',flow=swing(water),pair=True)
    wall,t= tube([(339,-318,1841),(339,-318,1823),(288,-318,1823),
                  (288,-318,1789),(288,-362,1789),(288,-362,1776)],ro=6,ri=3.7,radius=10)
    add('coolant_outlet',swing(wall),'Shroud penetration and low elbow to dorsal cooler ferrule',flow=swing(t),pair=True)
    plane=bd.Plane(origin=(288,-362,1768))
    # Large formed return tube over a smaller brazed exchanger stub.
    cone=bd.Solid.make_cone(11.5,3.7,8,plane)
    sleeve=one(bd.Solid.make_cone(14.,6.,8,plane).cut(cone))
    add('coolant_expander',swing(sleeve),'Outlet flare into stock 23 mm ID dorsal return',flow=swing(cone),pair=True)
    frame=unswing(source(D+'fan_shroud_R'))
    fan=box((239.5,-346.5,1842.5),(332.5,-330.,1935.5))
    through=cyl((288,-352,1789),(288,-322,1789),6.55)
    frame=one(frame.cut(fan,through))
    add(D+'fan_shroud',swing(frame),'Clearance for 92 mm square frame and brazed liquid outlet, retaining two mm seating flange',pair=True)
    wall=unswing(source(D+'side_duct_R'))
    wall=one(wall.cut(cyl((288,-362,1764),(288,-362,1777),14.25),
                      cyl((233,-318,1758),(233,-318,1815),6.65)))
    add(D+'side_duct',swing(wall),'Cooler fitting open through bottom wall, outboard and inboard penetrations',pair=True)

def run(key):
    global K
    K=Kit('coolant');K.dir=W/key;K.dir.mkdir(exist_ok=True,parents=True)
    globals()[key.split('_')[0]]()
    K.details=dict(water=FLOW,parent=hashfile(SRC/'manifest.json'))
    K.done()

def machinery():
    # Collector's original transverse 23 mm passage was never tapped.
    header=source(D+'collector')
    tap=one(cyl((0,-302,1562),(0,-302,Z),4.8).fuse(cyl((0,-302,Z),(0,-269,Z),4.8),
             bd.Solid.make_sphere(4.8,bd.Plane(origin=(0,-302,Z)),angle1=-90,angle2=90)))
    header=one(header.cut(tap))
    horizontal=cyl((-82,-302,1562),(82,-302,1562),11.5)
    add(D+'collector',header,'Rear branch collector, two 23 mm bores join one 9.6 mm suction passage',flow=one(horizontal.fuse(tap)))
    # Connecting pipe through a 5 mm web, preserving the structural carrier.
    main=source('torso_flank_bulkhead_frame')
    main=one(main.cut(cyl((0,-270,Z),(0,-227,Z),7)))
    add('torso_flank_bulkhead_frame',main,'C bearing frame with dedicated 14 mm pocket for the low return line')
    water=cyl((0,-269,Z),(0,-228,Z),4.8)
    add('coolant_suction',one(cyl((0,-269,Z),(0,-228,Z),6.5).cut(water)),
        'Collector to pump axial port','alu','ash',flow=water)
    # DDC310 external package only. Pump head and internal motion envelope are custom.
    motor=box((-31,-212,Z-31),(31,-182,Z+31))
    motor=motor.fillet(6,motor.edges().filter_by(bd.Axis.Y))
    add('coolant_pump_motor',motor,'DDC310 closed 62 x 62 x 30 reference envelope. 12 V, 8 W.',
        'DDC310 drive','ink',kg=.145,basis='size_proxy',ref=DDC,comment='145 g assumed dry stationary share. 25 g rotor added separately. Unit mass only from catalog.')
    housing=box((-31,-228,Z-31),(31,-212,Z+31))
    chamber=cyl((0,-224,Z),(0,-212,Z),22.)
    chamber=one(chamber.fuse(cyl((0,-228,Z),(0,-221,Z),4.8),cyl((-21,-218,Z),(-21,-218,Z+31),4.6)))
    rotor=cyl((0,-215,Z),(0,-212,Z),19)
    for angle in range(0,360,45):
        vane=box((6,-221,Z-1),(18,-214,Z+1)).rotate(bd.Axis((0,-219,Z),(0,1,0)),angle)
        rotor=one(rotor.fuse(vane))
    add('coolant_pump_rotor',rotor,'Swept rotor packaging proxy. Direction from eye to tangential port. No vendor impeller claim.',
        'DDC rotating share','basalt',kg=.025,basis='budget',ref=DDC,comment='Part of 170 g gross motor package.')
    lid=one(housing.cut(chamber))
    add('coolant_pump_head',lid,'Custom pump top with axial inlet and offset tangential delivery port','gf','iron',flow=one(chamber.cut(rotor)))
    stand=box((-30,-225,1516.2),(30,-183,Z-31))
    stand=one(stand.cut(box((-25,-226,1519.2),(25,-182,Z-34))))
    add('coolant_pump_plinth',stand,'Carrier foot bridging floor and pump body. Nominal bond faces.')
    # The upper processing module contacts the sealed plate through a full pad.
    pad=box((-42,-2,2001.65),(42,104,2001.95))
    add('coolant_compute_TIM',pad,'0.30 mm interface pad on rack_agx_devkit upper land','elastomer','mineral')
    plate=box((-42,-2,2001.95),(42,104,2018.05))
    _,passage=tube([(-21,-2,2010),(-21,92,2010),(-7,92,2010),(-7,12,2010),
                    (7,12,2010),(7,92,2010),(21,92,2010),(21,-2,2010)],ro=5.1,ri=4.6,radius=6.6)
    add('coolant_compute_plate',one(plate.cut(passage)),
        'Four-pass processor plate, aluminum bonded channel packaging, on catalog module proxy',flow=passage)
    feed,wet=tube([(-21,-218,Z+31),(-21,-218,2010),(-21,-2,2010)],ro=6.35,ri=4.6,radius=24)
    add('coolant_rising_main',feed,'Pump delivery to cold plate inlet','nylon','carbon',flow=wet)
    # Sealed surge vessel on the highest point of the hot line. A membrane
    # separates liquid from a compressible gas cushion, not a bypass branch.
    tee=box((12,-153,2001),(30,-133,2020))
    u=one(cyl((21,-153,2010),(21,-133,2010),4.6).fuse(cyl((21,-143,2010),(21,-143,2020),3.7)))
    add('coolant_degas_tee',one(tee.cut(u)),'High-point fill/expansion junction','alu','ash',flow=u)
    outlet=cyl((21,-133,2010),(21,-2,2010),4.6)
    add('coolant_hot_takeoff',one(cyl((21,-133,2010),(21,-2,2010),6.35).cut(outlet)),'Plate discharge to high-point tee','nylon','carbon',flow=outlet)
    vessel=cyl((21,-143,2020),(21,-143,2087),21.)
    pocket=cyl((21,-143,2023),(21,-143,2083),18.)
    port=cyl((21,-143,2020),(21,-143,2024),3.7)
    gas=cyl((21,-143,2052),(21,-143,2083),18.)
    bladder=cyl((21,-143,2051),(21,-143,2052),18.)
    liquid=one(pocket.cut(gas,bladder).fuse(port))
    add('coolant_volume_compensator',one(vessel.cut(pocket,port)),'Isolated diaphragm expansion body with nominal 31.6 mL gas void','gf','iron',flow=liquid)
    add('coolant_diaphragm',bladder,'Neutral membrane. Gas precharge and fatigue are unresolved','elastomer','carbon')
    return_line,wet=tube([(21,-153,2010),(21,-237,2010),(21,-237,HOTH[2]+9)],ro=6.35,ri=4.6,radius=22)
    add('coolant_hot_downcomer',return_line,'High point to branch splitter','nylon','carbon',flow=wet)
    splitter=box((-40,-246,HOTH[2]-9),(40,-228,HOTH[2]+9))
    holes=one(cyl((-40,-237,HOTH[2]),(40,-237,HOTH[2]),3.7).fuse(
        cyl((21,-237,HOTH[2]),(21,-237,HOTH[2]+9),4.6)))
    add('coolant_distribution',one(splitter.cut(holes)),'Plate outlet divides into left and right coolers','alu','iron',flow=holes)
    run,wet=tube([(40,-237,HOTH[2]),(108,-237,HOTH[2]),(132,HOTH[1],HOTH[2]),HOTH,
                 gp((233,-318,1841))],ro=5.8,ri=3.7,radius=13)
    add('torso_coolant_manifold',run,'Re-routed hollow hot-side feed to dorsal core. Supersedes the dead solid guide.',flow=wet,pair=True)

if __name__=='__main__':run(sys.argv[1])

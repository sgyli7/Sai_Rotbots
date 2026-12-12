"""Frame 10.1 outer radius casting: the yoke, motor lands, wear surfaces
and raised load spar are generated as the same manifold solid.
"""
import build123d as bd
from core_radius import one, loft, root, axial, tube, diagonal, diaphragm, rib, box, source
from integral_shoulder import patch

def skin():
    # z, inner and outer load edges, Y nose and rear returns, ridge X and wall.
    rows=[
        (1197,646,797,51,-55,-90,705,10),
        (1222,636,798,55,-69,-112,703,10),
        (1258,622,798,57,-112,-150,700,10),
        (1305,601,799,57,-170,-188,695,10),
        (1356,586,801,55,-206,-202,689,10),
        (1404,583,802,48,-233,-214,684,10),
        (1441,586,801,43,-245,-211,681,10),
        (1471,593,801,36,-243,-216,682,10),
        (1500,607,799,27,-231,-218,685,11),
        (1531,611,793,18,-211,-188,688,11),
    ]
    def profile(z,lo,hi,f,b,tail,r,t):
        # The forward high point shifts toward the lateral leading edge
        # of the upper truss. Tangential turns at both returns.
        left=f-b;right=f-tail
        outside=[
          (lo+8,b),(lo,b+14),(lo+1,b+left*.54),
          (lo+5,f-50),(lo+13,f-31),(lo+27,f-19),
          (r-27,f-8),(r-7,f+4),(r,f+8),
          (r+6,f+8),(r+24,f+1),(hi-37,f-5),
          (hi-14,f-14),(hi-3,f-29),(hi-5,f-45),
          (hi-8,tail+.58*right),(hi+5,tail+.44*right),
          (hi+9,tail+.395*right),(hi+9,tail+.355*right),
          (hi+5,tail+.305*right),(hi-9,tail+12),(hi-14,tail),
        ]
        inset=[(t,2),(t,5),(t,2),(t,-2),(.85*t,-.58*t),(.38*t,-.87*t),
           (0,-t),(0,-t),(0,-t),(0,-t),(0,-t),(-.28*t,-t),
           (-.7*t,-.8*t),(-.96*t,-.3*t),(-t,-1),(-t,1),(-t,-2),(-t,0),(-t,1),(-t,3),(-t,5),(-t,5)]
        # A leading return under the humeral forward edge guards the elbow.
        # It rises ahead of the crank, outside the rearward wire channel.
        shift=[0,0,0,0,3,10,23,27,28,30,30,29,25,11,0,0,0,0,0,0,0,0]
        roll=.5 if z==1500 else 1. if z==1531 else 0.
        end=[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,2,6,10,14,17]
        sweep={1197:1,1222:.35}.get(z,0)
        dz=[r*roll+s*sweep for r,s in zip(shift,end)]
        return [[(x,y,z+u) for (x,y),u in zip(outside,dz)],
                [(x+dx,y+dy,z+u) for (x,y),(dx,dy),u in zip(outside,inset,dz)]]
    a,b=zip(*(profile(*row) for row in rows))
    faces=[patch(a),patch(b)]
    for i in [0,-1]:
        faces.append(patch([a[i],b[i]]))
        faces.append(patch([[p[i],q[i]]for p,q in zip(a,b)]))
    return one(bd.Solid(bd.Shell(faces)))

def casting():
    stock=skin()
    def xz(poly):
        return bd.Solid.extrude(bd.Face(bd.Wire.make_polygon([(x,-300,z) for x,z in poly])),(0,480,0))
    cap=xz([(530,1448),(590,1469),(634,1517),(657,1540),(711,1555),
            (744,1559),(814,1533),(890,1600),(530,1600)])
    rake=axial(726,886,-195,1555,60)
    # The posterior cable bridge remains open for service.
    heel=xz([(530,1337),(617,1249),(653,1229),(699,1227),
             (741,1226),(774,1215),(812,1197),(890,1360),(890,1100),(525,1100)])
    return one(stock.cut(cap,heel,rake,box(703,722,-277,-115,1469,1570)))

def core():
    # Rear bridge and lower bridge both cross outside the working tendon
    # corridor. A sloping shelf above the window also ties the leading wall.
    return [
        diaphragm(),
        # Diagonal transverse tie closes the high-energy quarter behind
        # the two elbow drive eyes, fully behind the moving wrist linkage.
        rib([(639,-202,1457,14,9),(669,-204,1457,14,10),
             (701,-207,1454,12,10),(733,-205,1446,11,11),
             (762,-200,1431,11,12),(791,-192,1409,11,13)]),
        axial(699.63086462113,731,-118.7171764418,1450.895880703,26),
        axial(708.46324026299,731,-110.9367524838,1322.430088019,24),
        rib([(715,-170,1393,15,16),(742,-179,1395,13,16),
             (785,-178,1393,11,13),(792,-165,1387,13,16),(800,-147,1381,14,20)]),
        rib([(718,-147,1310,14,17),(739,-170,1320,11,13),
             (766,-174,1337,9,12),(784,-161,1348,10,14),(798,-148,1355,13,17)]),
        rib([(707,-93,1451,15,13),(729,-66,1446,17,12),
             (751,-27,1437,18,10),(769,3,1425,19,10),(785,17,1410,13,12)]),
        rib([(710,12,1250,15,13),(732,32,1255,15,14),
             (752,34,1262,10,12),(765,34,1271,8,12),(771,33,1280,8,13)])
    ]


def build():
    body=one(casting().fuse(root(),tube(1221.5,1244,63)))
    # Cast-in lands on the inner channel for both motor caps, cooling fin
    # base and the two cable ferrules. Mill the seats on the neutral datums.
    for land in [
        diagonal(),
        axial(590,617.83086462113,-118.7171764418,1450.895880703,25),
        axial(604,632.66324026299,-110.9367524838,1322.430088019,23),
        box(597,678,-195,-179,1361,1387),
        box(644,664,16,44,1304,1318),
        # Forward webs outside the collar pilot, transmit torsion into the
        # wrist's Y fork without touching the service passage for the eye.
        rib([(628,-42,1240,7,9),(639,-36,1250,11,16),
             (649,-3,1256,12,14),(668,30,1260,13,16),
             (679,47,1267,8,16)]),
        box(594,644,-40,-18,1430,1445),
    ]:
        body=one(body.fuse(land))
    for i,land in enumerate(core()):
        print('rib',i,len(land.solids()),flush=True)
        body=one(body.fuse(land))
    print('Initial',body.volume,flush=True)
    for tool in [
        axial(699.63086462113,755,-118.7171764418,1450.895880703,15.2),
        axial(708.46324026299,755,-110.9367524838,1322.430088019,14.4),
        axial(739,756,-118.7171764418,1450.895880703,61),
        axial(738,757,-110.9367524838,1322.430088019,53.0),
        axial(733,752,-15,1175,57.0),
        tube(1200,1255,38),axial(585,702,-195,1555,47),
        axial(672.5,710,-173,1485,6.4),
        axial(617.83086462113,699.63086462113,-118.7171764418,1450.895880703,53.35),
        axial(632.66324026299,708.46324026299,-110.9367524838,1322.430088019,48.35),
        source('forearm_inner_trabecular_web'),source('forearm_crate_hug_pad'),
        source('forearm_copper_conduit'),source('forearm_cooling_fin_core'),
    ]:
        body=one(body.cut(tool))
        print('Cut',round(body.volume),flush=True)
    return body

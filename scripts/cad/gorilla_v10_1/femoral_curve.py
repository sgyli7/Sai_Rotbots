"""Fair the posterior femoral cheeks and rebuild the intake around a branched air path."""
from v101_kit import *
import forward_thigh as base
from h1_legbus import BOLTS
from OCP.Geom import Geom_BSplineCurve
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.TColStd import TColStd_Array1OfInteger,TColStd_Array1OfReal
from OCP.gp import gp_Pnt
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
WORK=H/'femoral_work'
STANDARD=base.vent
def oval(pts,x0,x1):
    # Single closed C2 cubic edge, with no filleted polygon seams.
    nv=len(pts)
    p=TColgp_Array1OfPnt(1,nv);k=TColStd_Array1OfReal(1,nv+1);m=TColStd_Array1OfInteger(1,nv+1)
    for i,(y,z) in enumerate(pts,1):p.SetValue(i,gp_Pnt(x0,y,z))
    for i in range(1,nv+2):k.SetValue(i,float(i-1));m.SetValue(i,1)
    curve=Geom_BSplineCurve(p,k,m,3,True)
    edge=bd.Edge(BRepBuilderAPI_MakeEdge(curve).Edge())
    return bd.Solid.extrude(bd.Face(bd.Wire(edge)),(x1-x0,0,0))

def lateral(_,a,b,r):
    return oval([(-49,1128),(-34,1153),(-1,1169),(41,1149),(65,1128),(72,1100),
                 (50,1055),(14,996),(-4,977),(-17,999),(-23,1044)],a,b)

def rear_return(x0,x1,points,limit):
    def p(y,z):return (x0,y,z)
    a=bd.Edge.make_bezier(*[p(y,z)for y,z in points])
    b=bd.Edge.make_line(p(*points[-1]),p(points[-1][0],limit))
    c=bd.Edge.make_line(p(points[-1][0],limit),p(points[0][0],limit))
    d=bd.Edge.make_line(p(points[0][0],limit),p(*points[0]))
    return bd.Solid.extrude(bd.Face(bd.Wire([a,b,c,d])),(x1-x0,0,0))

def fork():
    # Build the same spar and hip/knee bosses, replacing both trim tools.
    def mouth(pts,a,b,r):
        return STANDARD([(347,1163),(367,1193),(421,1199),(445,1164),(442,1095),
                       (420,964),(398,926),(378,959),(352,1094)],a,b,7)
    old=base.lateral
    try:
        base.lateral=lateral;base.vent=mouth
        s=base.fork()
    finally:base.lateral=old;base.vent=STANDARD
    # Roll each free lip into the barrel. No changes inside the shaft seat.
    l=rear_return(191,316,[(-90,1138),(-86,1185),(-74,1197),(-54,1176),(-25,1171)],1250)
    r=rear_return(427,570,[(-89,1181),(-82,1225),(-64,1226),(-48,1226),(-24,1211)],1252)
    s=one(s.cut(l,r))
    for x,z in BOLTS:
        left=x<390;hi=z>1000
        a,b=((254 if hi else 289),347)if left else (433,(512 if hi else 509))
        foot=box(a,b,72,97,z-8,z+8,3,0)
        boss=box(x-8,x+8,55,80,z-8,z+8,3,1)
        s=one(s.fuse(one(foot.fuse(boss))).cut(cy(54,69,x,z,2)))
    return s

def intake(f):
    panel=STANDARD([(334,1218),(425,1218),(457,1156),(455,1065),
                (410,901),(381,925),(335,1078)],137,147,9)
    # Large hexagonal shoulder mouth. Three branch apertures in a single
    # backplate meet a bifurcating central spar. The rear throat is stepped.
    openings=[
       [(359,1160),(371,1183),(416,1189),(434,1163),(396,1123)],
       [(358,1144),(390,1111),(391,1040),(374,1022),(361,1098)],
       [(432,1148),(434,1100),(420,1025),(402,1041),(402,1111)],
       [(377,1009),(397,1030),(417,1011),(410,973),(398,950),(386,971)]]
    bites=[STANDARD(p,125,158,3.8) for p in openings]
    panel=one(panel.cut(*bites))
    edges=[e for e in panel.edges()if abs(e.bounding_box().min.Y-147)<.001 and abs(e.bounding_box().max.Y-147)<.001
       and 352<e.center().X<440 and 947<e.center().Z<1195]
    print('grille edges',len(edges),flush=True)
    if edges:
        trial=panel.chamfer(1.6,None,edges)
        panel=one(trial)
    return one(panel.cut(f))

if __name__=='__main__':
    WORK.mkdir(exist_ok=True)
    k=Kit('femoral_curve')
    f=fork()
    print('fork',f.is_valid,props(f),flush=True)
    k.leg('thigh_femoral_fork',f,'graphic_chalk_white','chalk','Cubic lateral port and rolled cheek ends on the original motor lands',tol=.022)
    g=intake(f)
    print('inlet',g.is_valid,props(g),flush=True)
    k.leg('thigh_cooling_inlet',g,'graphic_dark_graphite','carbon','Recessed split-flow intake with chamfered aperture shoulders',tol=.025)
    k.details=dict(scope='Bare geometry only. Same plate plane, unchanged tray and ports. No measured pressure drop or load qualification.')
    k.done()

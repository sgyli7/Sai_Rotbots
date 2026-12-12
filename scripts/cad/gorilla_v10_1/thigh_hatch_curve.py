"""One C² tensor-product mother surface; two curvature-matched end returns."""
import build123d as bd
import numpy as np
from scipy.interpolate import make_interp_spline
from OCP.Geom import Geom_BSplineCurve,Geom_BSplineSurface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge,BRepBuilderAPI_MakeFace
from OCP.gp import gp_Pnt
from OCP.TColgp import TColgp_Array1OfPnt,TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array1OfInteger,TColStd_Array1OfReal
# z, medial and lateral trailing rails, rim Y, crown sag, inboard turn
STATIONS=[
    (815,306.7,493.5,-37.4,6.,23.),
    (826,308.1,491.9,-38.2,7.,14.),
    (840,310.1,489.9,-39.2,8.,4.),
    (855,312.,487.9,-40.2,8.5,.4),
    (870,313.3,485.9,-41.45,9.,0.),
    (890,314.15,483.93,-43.58,10.,0.),(915,313.96,482.01,-47.03,12.,0.),
    (940,312.60,480.63,-51.18,14.,0.),(975,309.25,478.83,-57.89,17.,0.),
    (1020,304.26,476.54,-66.95,18.,0.),(1060,300.11,474.50,-74.73,18.,0.),
    (1100,296.83,470.71,-81.37,17.,0.),(1136,294.80,465.93,-85.23,14.,0.),
    (1160,294.02,461.98,-85.92,12.,0.),(1175,293.74,459.14,-85.51,10.,.15),
    (1190,293.62,456.01,-84.32,9.,2.8),(1205,293.7,452.6,-82.2,8.,10.),
    (1220,294.1,449.1,-78.,6.,20.)]
TABLE=np.asarray(STATIONS)
Z=TABLE[:,0]
F=make_interp_spline(Z,np.stack([TABLE[:,1]+9.5,TABLE[:,2]-9.5,TABLE[:,3]+4+TABLE[:,5],TABLE[:,4],Z],axis=1))
def vector(seq,integer=False):
    a=(TColStd_Array1OfInteger if integer else TColStd_Array1OfReal)(1,len(seq))
    for j,u in enumerate(seq,1):a.SetValue(j,int(u) if integer else float(u))
    return a
def knots(s):
    k,m=np.unique(s.t,return_counts=True)
    return vector(k),vector(m,True)
def sheet(shift):
    c=F.c
    points=TColgp_Array2OfPnt(1,3,1,len(c))
    for j,(a,b,y,h,z) in enumerate(c,1):
        m=(a+b)*.5;w=(b-a)*.5;r=1.19
        for i,k in enumerate((-1,0,1),1):
            t=y+shift+h*((1 if k else -1)*r*r-1)
            points.SetValue(i,j,gp_Pnt(m+k*w*r,t,z))
    k,m=knots(F)
    surface=Geom_BSplineSurface(points,vector([0.,1.]),k,vector([3,3],True),m,2,3)
    return bd.Face(BRepBuilderAPI_MakeFace(surface,1.e-7).Face())
def outline(y):
    # Rails share the identical longitudinal parameter as the swept skin.
    bottom,top=863.,1160.
    k,m=knots(F)
    def side(index):
        poles=TColgp_Array1OfPnt(1,len(F.c))
        for i,p in enumerate(F.c,1):poles.SetValue(i,gp_Pnt(p[index],y,p[-1]))
        curve=Geom_BSplineCurve(poles,k,m,3)
        return bd.Edge(BRepBuilderAPI_MakeEdge(curve,bottom,top).Edge())
    def end(z,advance,apex):
        # Match x(z), first and second derivatives of both rails using
        # exact endpoint jets of a degree-eight Bezier. No tangent corners.
        def jet(i):
            p=np.array([F(z)[i],y,z]);d=np.array([F(z,1)[i],0,1.]);a=np.array([F(z,2)[i],0,0.])
            return [p,p+advance*d,p+2*advance*d+(8./7.)*advance**2*a]
        L,R=jet(0),jet(1)
        c=(L[0][0]+R[0][0])*.5
        return [*L,(c-47,y,apex-advance*.12),(c,y,apex+advance*.5),(c+47,y,apex-advance*.12),*R[::-1]]
    crown=bd.Edge.make_bezier(*end(top,13.,1208.))
    heel=bd.Edge.make_bezier(*end(bottom,-11.,827.))
    return bd.Face(bd.Wire([side(0),crown,side(1).reversed(),heel.reversed()]))
def skin(interior=False,sweep=0.):
    face=sheet(1.25 if interior else -sweep)
    obj=bd.Solid.extrude(face,(0,120. if interior else 3.2+sweep,0))
    if interior:return obj
    tool=bd.Solid.extrude(outline(-150.-sweep),(0,175.+sweep,0))
    result=obj.intersect(tool)
    if len(result.solids())!=1:raise RuntimeError(result)
    return result.solids()[0]
def vents():
    # Three swept offset slot pairs conform to the hip return, filleted tips.
    out=[]
    for i,w in enumerate((42.,35.,27.)):
        for s in (-1,1):
            z=1158.-11.*i
            def arc(v,a,b):
                return bd.Edge.make_bezier((385+s*a,-125,z+v),(385+s*(a+.58*(b-a)),-125,z+v-.4),(385+s*b,-125,z+v-7.5))
            hi=arc(0,4,w)
            lo=arc(-5.3,4,w-1.6)
            f=bd.Face(bd.Wire([hi,bd.Edge.make_line(hi@1,lo@1),lo.reversed(),bd.Edge.make_line(lo@0,hi@0)]))
            out.append(bd.Solid.extrude(f.fillet_2d(1.35,f.vertices()),(0,93,0)))
    return out


def continuity():
    """Check all four nominal return-to-rail joins before trimming the graph."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.gp import gp_Vec
    surf=BRep_Tool.Surface_s(sheet(0).wrapped)
    assert surf.IsCNu(2) and surf.IsCNv(2)
    joints={}
    for e in outline(-100.).edges():
        c=BRepAdaptor_Curve(e.wrapped)
        for t in (c.FirstParameter(),c.LastParameter()):
            p,d,a=gp_Pnt(),gp_Vec(),gp_Vec()
            c.D2(t,p,d,a)
            pos=np.array(p.Coord())
            v,acc=np.array(d.Coord()),np.array(a.Coord())
            tangent=v/np.linalg.norm(v)
            curvature=(acc-acc.dot(tangent)*tangent)/v.dot(v)
            joints.setdefault(tuple(pos.round(4)),[]).append((pos,tangent,curvature))
    assert len(joints)==4
    stats=[]
    for coords,((a,t,k),(b,u,h))in joints.items():
        stats.append(dict(xz_mm=[coords[0],coords[2]],
                  position_error_mm=np.linalg.norm(a-b),
                  tangent_cross=np.linalg.norm(np.cross(t,u)),
                  curvature_error_per_mm=np.linalg.norm(k-h)))
    assert all(max(v['position_error_mm'],v['tangent_cross'],v['curvature_error_per_mm'])<1e-8 for v in stats)
    return dict(continuity=str(surf.Continuity()),joints=stats,
        scope='C2 mother graph and G2 nominal XZ trim. The common smooth projection to the graph preserves these joins. Screw and vent rims and separate parts are not claimed tangent.')

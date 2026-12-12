"""One continuous cubic roll saddle carried on the original shoulder journals."""
import json
from math import pi,cos,sin
import build123d as bd
from OCP.Geom import Geom_BSplineSurface
from OCP.TColgp import TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array1OfReal, TColStd_Array1OfInteger
from OCP.gp import gp_Pnt
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
import trimesh
from modules import WORK
from sai_agent.gorilla_v02_cad.organic_topo import cylinder_between

OUT=WORK/'forward_dev'/'integral_shoulder'
SRC=WORK/'forward_support_neutral'
NAME='shoulder_roll_arch'


def knots(n):
    degree=min(3,n-1)
    m=n-degree+1
    k=TColStd_Array1OfReal(1,m)
    w=TColStd_Array1OfInteger(1,m)
    for i in range(1,m+1):
        k.SetValue(i,(i-1)/(m-1))
        w.SetValue(i,degree+1 if i in (1,m) else 1)
    return k,w,degree


def patch(rows):
    nu,nv=len(rows),len(rows[0])
    poles=TColgp_Array2OfPnt(1,nu,1,nv)
    for i,row in enumerate(rows):
        for j,point in enumerate(row):
            poles.SetValue(i+1,j+1,gp_Pnt(*point))
    u,mu,p=knots(nu)
    v,mv,q=knots(nv)
    surf=Geom_BSplineSurface(poles,u,v,mu,mv,p,q)
    return bd.Face(BRepBuilderAPI_MakeFace(surf,1.e-7).Face())


def section(x,b,f,base,top,c,rear,front):
    # The leading shoulder rolls into the face carrying the race number.
    # Three closely spaced poles turn its tangent without a crease.
    depth=f-b
    h=top-base
    a=min(49,depth*.13)
    rb=c-b
    rf=f-c
    rear=max(rear,base+min(52,h*.46))
    front=max(front,base+min(52,h*.46))
    points=[
      (b+a,base+8),(b+13,base+13),
      (b+4,base+.46*(rear-base)),(b,rear),
      (b+12,rear+.36*(top-rear)),
      (c-.55*rb,top-.12*h),(c-.25*rb,top),
      (c+.08*rf,top),(c+.30*rf,top-.055*h),
      (c+.74*rf,front+.31*(top-front)),
      (f-.11*rf,front+.14*(top-front)),(f-7,front-1),
      (f,base+.76*(front-base)),(f-5,base+.3*(front-base)),
      (f-12,base+9),(f-a,base)]
    return [(x,y,z) for y,z in points]


def inner_skin(grid,thickness):
    """Fit the wall normal offset in exactly the exterior spline space."""
    import numpy as np
    from scipy.interpolate import BSpline
    def basis(n):
        knots=np.r_[np.zeros(3),np.linspace(0,1,n-2),np.ones(3)]
        function=BSpline(knots,np.eye(n),3)
        samples=np.linspace(0,1,7*n)
        return function(samples),function(samples,1)
    g=np.asarray(grid)
    a,da=basis(len(g))
    b,db=basis(len(g[0]))
    def interpolate(u,v):
        return np.einsum('ij,jkc,lk->ilc',u,g,v,optimize=True)
    normal=np.cross(interpolate(da,b),interpolate(a,db))
    normal/=np.linalg.norm(normal,axis=-1,keepdims=True)
    delta=np.einsum('ij,jkc,lk->ilc',np.linalg.pinv(a),normal,np.linalg.pinv(b),optimize=True)
    return (g-thickness*delta).tolist()


def casting():
    # Pole rows, not polygonal sections. Coordinates remain ordered along X.
    rows=[
      (388,-207,18,2024,2118,-112,2071,2068),
      (399,-232,62,2006,2124,-120,2074,2059),
      (428,-265,122,1913,2138,-130,2063,2045),
      (474,-289,155,1870,2160,-142,2052,2032),
      (517,-298,161,1870,2185,-157,2040,2037),
      (558,-303,159,1867,2198,-163,2030,2045),
      (584,-300,148,1857,2193,-158,2023,2043),
      (617,-294,125,1842,2154,-146,2005,2021),
      (661,-267,84,1845,2065,-125,1970,1977),
      (693,-230,37,1851,1985,-104,1929,1928),
    ]
    a=[section(*r) for r in rows]
    # Roll the same surface around the lateral corner. A monotone fore/aft
    # coordinate avoids folding at the crown ends.
    for x,z,h,width,blend in [(704,1855,103,112,.34),(713,1852,79,106,.50),
                               (717,1849,52,101,.72),(718,1846,24,97,.88),
                               (716,1843,7,92,1.)]:
        strip=[]
        for j in range(16):
            f=j/15
            yy=-100+width*((1-blend)*-cos(pi*f)+blend*(2*f-1))
            strip.append((x,yy,z+h*sin(pi*f)))
        a.append(strip)
    b=inner_skin(a,4.7)
    faces=[patch(a),patch(b)]
    for i in (0,-1):
        faces.append(patch([a[i],b[i]]))
        faces.append(patch([[p[i],q[i]] for p,q in zip(a,b)]))
    body=bd.Solid(bd.Shell(faces))
    if not body.is_valid or body.volume<=0:
        raise ValueError(('invalid saddle',body.volume))
    return body


def arch():
    def sleeve(a,b,r,bore=0,bevel=0):
        return cylinder_between((475,a,1945),(475,b,1945),r,bore_r=bore,chamfer=bevel)
    s=casting().cut(sleeve(-340,190,53.6))
    for sign,ys,ye in [(1,-46.1,161),(-1,-163.9,-295)]:
        wall=sleeve(ys,ye,55,50,.8)
        wall=wall.fuse(sleeve(ys,ys+sign*10,52,17,.8),sleeve(ye-sign*9,ye,52,44,.8))
        s=s.fuse(wall)
    return s


def build(out=OUT):
    out.mkdir(exist_ok=True,parents=True)
    data=json.loads((SRC/'manifest.json').read_text())
    rows={r['name']:r for r in data['parts']}
    s=arch()
    if not s.is_valid or len(s.solids())!=1:
        raise ValueError([(p.volume,p.is_valid) for p in s.solids()])
    rep={}
    for side in ('_R','_L'):
        key=NAME+side
        body=s.solids()[0] if side=='_R' else s.solids()[0].mirror(bd.Plane.YZ)
        props=GProp_GProps()
        BRepGProp.VolumeProperties_s(body.wrapped,props,1.e-8)
        b=body.bounding_box()
        bd.export_brep(body,out/(key+'.brep'))
        bd.export_stl(body,out/(key+'.stl'),tolerance=.014,angular_tolerance=.038)
        m=trimesh.load(out/(key+'.stl'))
        print(key,props.Mass()*2.7e-6,len(m.faces),m.is_volume,body.is_valid,b,flush=True)
        if not body.is_valid or not m.is_volume:raise ValueError(key)
        r=rows[key].copy()
        r.update(role='Single continuous roll saddle with integral spindle seats and swept leading return',
                 mass_kg=props.Mass()*data['materials'][r['material']]['density_kg_m3']*1.e-9,
                 volume_mm3=props.Mass(),com_mm=list(props.CentreOfMass().Coord()),
                 bbox_mm=[list(b.min),list(b.max)])
        rep[key]=r
    (out/'replacements.json').write_text(json.dumps(rep,indent=2))


if __name__=='__main__':build()

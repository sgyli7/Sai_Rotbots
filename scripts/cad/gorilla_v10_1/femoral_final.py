"""Trim the spars before merging the circular bearing seats, then integrate the split inlet."""
from femoral_curve import *
import femoral_curve as first
from OCP.BRepGProp import BRepGProp
import math
from scipy.spatial import cKDTree
def frame():
    loft=base.loft
    def wrapped(sections):
        shell=loft(sections)
        if len(sections)!=7:return shell
        left=rear_return(191,318,[(-90,1138),(-86,1185),(-74,1197),(-54,1176),(-16,1168)],1322)
        right=rear_return(399,570,[(-89,1174),(-82,1209),(-73,1222),(-48,1226),(-14,1216)],1322)
        shell=one(shell.cut(left,right))
        for flank in (True,False):
            edges=[e for e in shell.edges()if (e.center().X<380)==flank and e.center().Y<-45 and 1150<e.center().Z<1240 and e.length<70]
            for r in (3.2,2.,1.4):
                try:
                    test=one(shell.fillet(r,edges))
                    if test.is_valid:
                        print('rolled external rake',flank,len(edges),r,flush=True)
                        shell=test
                        break
                except Exception:continue
        return shell
    def mouth(pts,a,b,r):
        return STANDARD([(347,1163),(367,1193),(421,1199),(445,1164),(442,1095),
                       (420,964),(398,926),(378,959),(352,1094)],a,b,7)
    a,v=base.lateral,base.vent
    try:
        base.loft=wrapped;base.lateral=first.lateral;base.vent=mouth
        s=base.fork()
    finally:base.lateral=a;base.vent=v;base.loft=loft
    for x,z in BOLTS:
        left=x<390;hi=z>1000
        a,b=((254 if hi else 289),347)if left else (433,(512 if hi else 509))
        foot=box(a,b,72,97,z-8,z+8,3,0)
        boss=box(x-8,x+8,55,80,z-8,z+8,3,1)
        s=one(s.fuse(one(foot.fuse(boss))).cut(cy(54,69,x,z,2)))
    return s
def grille(f):
    panel=intake(f)
    # Both blades register in the actual plenum, behind the Y, ahead of the fan.
    for z in [1151,1172]:
        pts=[(x,y,z+dy)for x,y,dy in [(356,125,5),(356,126,8),(356,140,0),(356,140,-3)]]
        fin=bd.Solid.extrude(bd.Face(bd.Wire.make_polygon(pts)),(79,0,0))
        fin=one(fin.fillet(.75,fin.edges().filter_by(bd.Axis.X)))
        panel=one(panel.fuse(fin))
    return one(panel.cut(f))
if __name__=='__main__':
    k=Kit('femoral_final')
    f=frame()
    k.leg('thigh_femoral_fork',f,'graphic_chalk_white','chalk','Rolled posterior cheeks before joining the hip. Periodic cubic ventilation port.',tol=.012)
    g=grille(f)
    k.leg('thigh_cooling_inlet',g,'graphic_dark_graphite','carbon','Chamfered bifurcation with two angled internal air blades on the high aperture',tol=.015)
    k.details=dict(notes='Original actuator datums and tray mounts retained. Aperture function requires thermal confirmation.')
    k.done()

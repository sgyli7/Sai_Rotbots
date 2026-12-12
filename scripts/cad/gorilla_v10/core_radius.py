"""One-piece radius. Native dimensions mm. Neutral +Y forward."""
import sys
import math
import numpy as np
import json
import build123d as bd
import trimesh
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from modules import ROOT, WORK
from idle_arm import loft, one, STAGE

sys.path.insert(0,str(ROOT/'scripts/diagnostics'))


NEUTRAL = WORK/'forward_r2_neutral'
BASE = WORK/'forward_dev/integral_lower'
OUT = WORK/'forward_dev/core_lower'
NAME = 'forearm_outer_cortical_bone'


def source(stem):
    assert stem != NAME
    for folder in (NEUTRAL/'native',WORK/'idle_neutral/native',STAGE):
        path = folder/(stem+'_R.brep')
        if path.exists():
            return bd.import_brep(path)
    raise FileNotFoundError(stem)


def axial(x0,x1,y,z,r):
    return bd.Solid.make_cylinder(r,x1-x0,bd.Plane(origin=(x0,y,z),z_dir=(1,0,0)))


def tube(z0,z1,r):
    return bd.Solid.make_cylinder(r,z1-z0,bd.Plane(origin=(675,-15,z0)))


def casting():
    # The two lips form one open section. There is no separate front cover.
    profiles=[]
    for z,lo,hi,nose,aft,tail,shear in [
        (1202,647,795,52,-55,-76,-8),
        (1222,636,796,56,-69,-93,-6),
        (1258,615,805,59,-112,-115,-3),
        (1305,596,814,65,-170,-157,8),
        (1356,585,815,65,-206,-187,14),
        (1404,584,811,52,-233,-195,12),
        (1441,586,801,26,-245,-174,8),
        (1471,593,787,1,-243,-182,5),
        (1500,607,767,-25,-231,-188,4),
        (1531,611,742,-47,-211,-168,0),
    ]:
        mid=(lo+hi)*.5
        w=(hi-lo)*.5
        def p(x,y):return (x,y,z)
        def cheek(sign):
            x=hi if sign==1 else lo
            back=tail if sign==1 else aft
            span=nose-back
            def at(u,y):return p(mid+w*u*sign+shear*(1-u),y)
            return [at(.12,nose-16),at(.49,nose-14),
                    at(.78,nose-min(29,.23*span)),p(x-13*sign,nose-min(62,.42*span)),
                    p(x-10*sign,back+.44*span),p(x-19*sign,back+14),
                    p(x-15*sign,back+1),p(x-9*sign,back),
                    p(x+2*sign,back+.36*span),p(x+3*sign,back+.69*span),
                    at(.88,nose-min(23,.17*span)),at(.64,nose-7),at(.41,nose+3),
                    at(.15,nose-3)]
        profiles.append(cheek(-1)+cheek(1)[::-1])
    stock=loft(profiles)
    def xz(poly):
        return bd.Solid.extrude(bd.Face(bd.Wire.make_polygon([(x,-300,z) for x,z in poly])),(0,480,0))
    def yz(x0,x1,poly,r):
        face=bd.Face(bd.Wire.make_polygon([(x0,y,z) for y,z in poly]))
        return bd.Solid.extrude(face.fillet_2d(r,face.vertices()),(x1-x0,0,0))
    # Crown drops to clear the elbow fork and rear pin. Inside corners
    # of the asymmetric service port permit inspection between pushrods.
    cap=xz([(530,1448),(590,1469),(634,1503),(657,1513),(711,1524),
            (744,1530),(814,1520),(890,1600),(530,1600)])
    rake=axial(726,886,-195,1555,60)
    # One oblique port between the anterior and lateral chords.
    outline=[(-50,1427),(-32,1417),(-22,1380),(-32,1333),(-51,1286),(-58,1320),(-59,1390)]
    face=bd.Face(bd.Wire.make_polygon([(707+u,-36-u,z) for u,z in outline]))
    port=bd.Solid.extrude(face.fillet_2d(10,face.vertices()),(160,160,0))
    heel=xz([(530,1337),(617,1249),(653,1229),(699,1227),
             (741,1226),(774,1228),(812,1253),(890,1360),(890,1100),(525,1100)])
    return one(stock.cut(cap,port,heel,rake,box(703,722,-277,-115,1469,1570)))


def root():
    # Shoulder of the elbow saddle runs into the inner channel and wraps
    # beneath the drive eye. The forward side is relieved for motor service.
    rows=[]
    for z,x0,x1,y0,y1 in [(1384,590,616,-199,-135),(1428,591,648,-224,-150),
                         (1466,598,670,-242,-145),(1495,608,672,-249,-137),
                         (1524,610,670,-243,-132),(1544,611,669,-236,-137)]:
        rows.append([(x,y,z) for x,y in [(x0+7,y0),(x1-9,y0),(x1,y0+10),
                (x1,y1-9),(x1-8,y1),(x0+5,y1),(x0,y1-8),(x0,y0+12)]])
    neck=loft(rows)
    elbow=axial(607.5,672.5,-195,1555,61.5).cut(bd.Pos(640,-195,1627)*bd.Box(160,220,160))
    boss=axial(659,700,-173,1485,15)
    return one(neck.fuse(elbow,boss))


def box(x0,x1,y0,y1,z0,z1):
    return bd.Solid.make_box(x1-x0,y1-y0,z1-z0,bd.Plane(origin=(x0,y0,z0)))


def diagonal():
    # 12 mm carry/hug/push/twist SIMP field: descend from the crank eye
    # along the outboard high-density branch and end at the rear wrist land.
    # Stay outboard of the cooling core and inboard of the crank planes.
    rows=[(1227,700,-58,16,15),(1250,710,-91,14,20),
          (1290,722,-135,12,22),(1324,727,-153,12,22),
          (1360,723,-172,12,20),(1405,712,-189,12,20),
          (1442,694,-200,13,22),(1473,684,-190,13,20),
          (1490,677,-180,13,17)]
    rim=[(-1,-.38),(-.74,-.83),(-.22,-1),(.72,-.63),(1,.1),
         (.43,.92),(-.36,1),(-1,.52)]
    return loft([[(x+i*w,y+j*d,z) for i,j in rim] for z,x,y,w,d in rows])


def diaphragm():
    # SIMP outer chord at X=718..754. Two bearing collars share a thin
    # internal web. The forward flange steps around the service aperture.
    yz=[(-190,1442),(-170,1468),(-130,1476),(-75,1467),(-38,1445),
        (16,1420),(28,1409),(-31,1386),(-32,1321),(31,1292),
        (46,1258),(26,1239),(-42,1230),(-135,1275),(-175,1363)]
    def section(x):
        return [(x,y,z) for y,z in yz]
    plate=bd.Face(bd.Wire.make_polygon(section(715)))
    plate=bd.Solid.extrude(plate.fillet_2d(8,plate.vertices()),(12,0,0))
    def opening(poly):
        f=bd.Face(bd.Wire.make_polygon([(710,y,z) for y,z in poly]))
        return bd.Solid.extrude(f.fillet_2d(6,f.vertices()),(23,0,0))
    return plate.cut(opening([(-150,1394),(-134,1411),(-63,1421),(-47,1380),
                              (-56,1350),(-120,1361)]),
                     opening([(-63,1285),(-30,1302),(15,1268),(-32,1254)]))


def rib(rows):
    rim=[(-1,-.28),(-.58,-1),(.48,-.96),(1,-.27),(.86,.61),
         (.3,1),(-.62,.83)]
    return loft([[(x,y+j*d,z+k*h) for j,k in rim] for x,y,z,d,h in rows])


def core():
    # Rear bridge and lower bridge both cross outside the working tendon
    # corridor. A sloping shelf above the window also ties the leading wall.
    return [
        diaphragm(),
        axial(699.63086462113,731,-118.7171764418,1450.895880703,26),
        axial(708.46324026299,731,-110.9367524838,1322.430088019,24),
        rib([(715,-170,1393,15,16),(742,-179,1395,13,16),
             (785,-178,1393,11,13),(799,-165,1387,13,16),(808,-147,1381,14,20)]),
        rib([(718,-147,1310,14,17),(739,-170,1320,11,13),
             (766,-174,1337,9,12),(792,-167,1348,10,14),(806,-152,1355,13,17)]),
        rib([(707,-93,1451,15,13),(729,-66,1446,17,12),
             (751,-27,1437,18,10),(769,3,1425,19,10),(785,17,1410,13,12)]),
        rib([(710,12,1250,15,13),(732,32,1255,15,14),
             (752,40,1262,11,12),(774,37,1271,9,12),(788,22,1280,9,16)])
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
        box(644,664,16,53,1304,1318),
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


def drive():
    # Motor bearings stay registered. Move cranks and rods together 20 mm.
    # The lower eyes use the existing pin length with 15 mm inboard rockers.
    out={}
    for tag in ('pitch','grasp'):
        for item in ('amber_crank' if tag=='pitch' else 'crank','pushrod'):
            key=f'forearm_wrist_{tag}_{item}'
            out[key]=source(key).translate((-20,0,0))
        key=f'forearm_wrist_{tag}_shaft'
        out[key]=one(source(key).cut(box(753.5,805,-250,5,1200,1520)))
    for pin,shift in [('wp_top',20),('wy_top',20),('wp_bot',15),('wy_bot',14)]:
        key='forearm_tendon_pin_'+pin
        out[key]=source(key).translate((-shift,0,0))
    key='forearm_wrist_ti_collar'
    out[key]=one(source(key).cut(box(750,775,-58,-29,1203,1225)))
    key='wrist_pitch_output_rocker'
    out[key]=source(key).translate((-15,0,0))
    key='wrist_pitch_spindle'
    shaft=source(key).cut(box(755,790,-48,18,1148,1203),box(731,758,-40,10,1183,1191))
    plane=bd.Plane(origin=(756,-15,1175),x_dir=(0,1,0),z_dir=(-1,0,0))
    out[key]=one(shaft.cut(bd.extrude(plane*bd.RegularPolygon(6,6),amount=5.5)))
    # Open only the displaced keyed-rocker pocket in the moving palm.
    key='hand_dorsal_structural_guard'
    out[key]=one(source(key).cut(box(733.5,750,-4,26,1183,1215)))
    return out


def export(shape):
    OUT.mkdir(exist_ok=True,parents=True)
    rows={r['name']:r for r in json.loads((NEUTRAL/'manifest.json').read_text())['parts']}
    records={}
    for side in ('_R','_L'):
        s=shape if side=='_R' else shape.mirror(bd.Plane.YZ)
        n=NAME+side
        props=GProp_GProps()
        BRepGProp.VolumeProperties_s(s.wrapped,props,1e-8)
        b=s.bounding_box()
        bd.export_brep(s,OUT/(n+'.brep'))
        path=OUT/(n+'.stl')
        from gorilla_v10_chord import triang
        for tol,ang in [(.065,.115),(.055,.095),(.04,.085),(.022,.065)]:
            try:
                mesh=triang(s.wrapped,tol,ang)
                mesh.export(path)
            except ValueError:
                bd.export_stl(s,path,tolerance=tol,angular_tolerance=ang)
            m=trimesh.load(path)
            if m.is_volume:
                break
        assert m.is_volume
        row=rows[n].copy()
        row.update(role='Integral elbow saddle, twin motor diaphragm, wrist register and outboard rib cage',
                   volume_mm3=props.Mass(),mass_kg=props.Mass()*2700e-9,
                   com_mm=list(props.CentreOfMass().Coord()),bbox_mm=[list(b.min),list(b.max)],
                   valid_brep=s.is_valid)
        records[n]=row
        print(n,row['mass_kg'],b,flush=True)
    for stem,right in drive().items():
        for side in ('_R','_L'):
            s=one(right if side=='_R' else right.mirror(bd.Plane.YZ))
            n=stem+side
            data=rows[n].copy()
            props=GProp_GProps()
            BRepGProp.VolumeProperties_s(s.wrapped,props,1e-8)
            b=s.bounding_box()
            bd.export_brep(s,OUT/(n+'.brep'))
            path=OUT/(n+'.stl')
            bd.export_stl(s,path,tolerance=.05,angular_tolerance=.105)
            assert trimesh.load(path).is_volume,n
            density=json.loads((NEUTRAL/'manifest.json').read_text())['materials'][data['material']]['density_kg_m3']
            data.update(volume_mm3=props.Mass(),mass_kg=props.Mass()*density*1e-9,
                        com_mm=list(props.CentreOfMass().Coord()),bbox_mm=[list(b.min),list(b.max)],valid_brep=True)
            records[n]=data
    (OUT/'replacements.json').write_text(json.dumps(records,indent=2))


def audit():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    out=bd.import_brep(OUT/(NAME+'_R.brep'))
    moved_parts=drive()
    def load(stem):
        return moved_parts[stem] if stem in moved_parts else source(stem)
    records=[]
    def test(name,part):
        b=out.bounding_box()
        c=part.bounding_box()
        if any(u<v-1e-6 for u,v in zip([*b.max,*c.max],[*c.min,*b.min])):
            return
        op=BRepAlgoAPI_Common(out.wrapped,part.wrapped)
        if not op.IsDone():
            raise RuntimeError(name)
        volume=sum(abs(s.volume) for s in bd.Compound(op.Shape()).solids())
        print(name,round(volume,6),flush=True)
        records.append([name,volume])
    rows=json.loads((NEUTRAL/'manifest.json').read_text())['parts']
    upper=bd.import_brep(WORK/'forward_dev/core_upper/humerus_outer_cortical_bone_R.brep')
    elbow=bd.Axis((0,-195,1555),(1,0,0))
    for angle in range(-10,11,5):
        test('upper_arm_'+str(angle),upper.rotate(elbow,angle))
    for row in rows:
        n=row['name']
        if not n.endswith('_R') or row['subassembly']!='arm_R':
            continue
        b,c=row['bbox_mm']
        if c[0]<579 or b[2]>1547 or c[2]<1203 or n in (NAME+'_R','humerus_outer_cortical_bone_R'):
            continue
        p=load(n[:-2])
        test(n,p)
        if '--gaps' in sys.argv and n[:-2] in ('forearm_wrist_ti_collar','elbow_knuckle_hub','elbow_bellcrank_forearm_pin',
                       'forearm_wrist_pitch_motor_cap_in','forearm_wrist_grasp_motor_cap_in','forearm_wrist_pitch_motor_cap_out','forearm_wrist_grasp_motor_cap_out',
                       'forearm_copper_conduit','forearm_cooling_fin_core','forearm_inner_trabecular_web',
                       'forearm_crate_hug_pad'):
            print('gap',n,out.distance_to(p),flush=True)
    for n in ('forearm_wrist_pitch','forearm_wrist_grasp'):
        y,z= (-118.72,1450.90) if n.endswith('pitch') else (-110.94,1322.43)
        test(n+'_crank_full_circle',bd.Solid.make_cylinder(60 if n.endswith("pitch") else 52,14,bd.Plane(origin=(740,y,z),z_dir=(1,0,0))))
    wrist=bd.Axis((0,-15,1175),(1,0,0))
    elbow=bd.Axis((0,-195,1555),(1,0,0))
    # Pitch is a planar four-bar. Select the circle intersection nearest
    # the neutral crank. The second tendon has a fixed collar eye.
    pitch_rod=load('forearm_wrist_pitch_pushrod')
    crank_joint=np.array([-118.7171764418,1450.895880703])
    p0=crank_joint+[44,-18]
    q0=np.array([9,1213.25])
    rod_len=np.linalg.norm(p0-q0)
    crank_len=np.linalg.norm(p0-crank_joint)
    for angle in range(-15,21,5):
        a=math.radians(angle)
        centre=np.array([-15.,1175.])
        c,s=math.cos(a),math.sin(a)
        q=centre+np.array([[c,-s],[s,c]])@(q0-centre)
        u=q-crank_joint
        d=np.linalg.norm(u)
        u=u/d
        x=(crank_len**2+d**2-rod_len**2)/(2*d)
        y=math.sqrt(crank_len**2-x**2)
        p=crank_joint+u*x+np.array([-u[1],u[0]])*y
        theta=math.degrees(math.atan2(*(p-q)[::-1])-math.atan2(*(p0-q0)[::-1]))
        moved=pitch_rod.rotate(bd.Axis((0,*q0),(1,0,0)),theta).translate((0,*(q-q0)))
        test('pitch_pushrod_'+str(angle),moved)
        for tag,diff in [('wp_top',p-p0),('wp_bot',q-q0)]:
            test(tag+str(angle),load('forearm_tendon_pin_'+tag).translate((0,*diff)))
        for n in ('hand_dorsal_structural_guard','wrist_pitch_output_rocker'):
            test(n+str(angle),load(n).rotate(wrist,angle))
    assert max(r[1] for r in records)<.001


def local_sweep():
    """Mesh distance diagnostics on the actual relocated four-bar path."""
    import trimesh
    rows={r['name'][:-2]:r for r in json.loads((NEUTRAL/'manifest.json').read_text())['parts']
          if r['subassembly']=='arm_R' and r['name'].endswith('_R')}
    names={r[:-2] for r in json.loads((OUT/'replacements.json').read_text()) if r.endswith('_R')}
    def read(n):
        return trimesh.load(OUT/(n+'_R.stl') if n in names else NEUTRAL/rows[n]['mesh_stl'])
    def transform(c,a):
        return trimesh.transformations.rotation_matrix(a,[1,0,0],[0,*c])
    wrist=np.array([-15.,1175.])
    motor=np.array([-118.7171764418,1450.895880703])
    p0=motor+[44,-18]
    q0=np.array([9.,1213.25])
    r,l=np.linalg.norm(p0-motor),np.linalg.norm(q0-p0)
    fixed=trimesh.collision.CollisionManager()
    fixed.add_object(NAME,read(NAME))
    members=['forearm_wrist_pitch_pushrod','forearm_wrist_pitch_amber_crank',
             'forearm_tendon_pin_wp_top','forearm_tendon_pin_wp_bot',
             'wrist_pitch_output_rocker','hand_dorsal_structural_guard',
             'forearm_wrist_grasp_pushrod','forearm_wrist_grasp_crank']
    models={n:read(n) for n in members}
    checks=[]
    for angle in np.linspace(-15,20,71):
        a=math.radians(angle)
        Q=transform(wrist,a)
        q=(Q@[0,*q0,1])[1:3]
        u=q-motor
        d=np.linalg.norm(u)
        u/=d
        x=(r*r+d*d-l*l)/(2*d)
        p=motor+u*x+np.array([-u[1],u[0]])*math.sqrt(r*r-x*x)
        phi=lambda v:math.atan2(v[1],v[0])
        M=transform(motor,phi(p-motor)-phi(p0-motor))
        rod=transform(q0,phi(p-q)-phi(p0-q0))
        rod[1:3,3]+=q-q0
        err=np.linalg.norm((rod@[0,*p0,1])[1:3]-p)
        pose=[rod,M,M,Q,Q,Q,np.eye(4),np.eye(4)]
        checks.append(dict(angle_deg=float(angle),closure_error_mm=err,
                           gap_mm={k:fixed.min_distance_single(models[k],T) for k,T in zip(members,pose)}))
    print({k:min((c['gap_mm'][k],c['angle_deg']) for c in checks) for k in members},flush=True)
    (OUT/'wrist_sweep.json').write_text(json.dumps(checks,indent=2))


def sections():
    """Cut the actual export triangles at neutral stations, even-odd fill."""
    from PIL import Image, ImageDraw, ImageFont
    sheet=Image.new('RGB',(3100,2250),'#fafafa')
    draw=ImageDraw.Draw(sheet)
    def label(x,y,t,k,color='#202a30'):
        font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',k)
        draw.text((x,y),t,font=font,fill=color)
    label(72,40,'RIGHT FOREARM    /    NEUTRAL CUTS',60)
    views=[(0,721.,(1,2),(-85.,1387.)),(2,1389.,(0,1),(710.,-78.)),(2,1322.,(0,1),(710.,-78.))]
    for j,(axis,q,dims,centre) in enumerate(views):
        label(380+j*900,151,'XYZ'[axis]+f' = {q:g} mm',40)
    for i,folder in enumerate((BASE,OUT)):
        label(44,531+946*i,['PREVIOUS','REVISED'][i],43)
        label(44,605+946*i,['7.766 kg','9.170 kg'][i],40)
        rows=json.loads((NEUTRAL/'manifest.json').read_text())['parts']
        for r in rows:
            n=r['name']
            if r['link']!='forearm_R':
                continue
            f=folder/(n+'.stl')
            m=trimesh.load(f if f.exists() else NEUTRAL/r['mesh_stl'])
            color=('#27363d' if n==NAME+'_R' else '#d08224' if any(k in n for k in ('pitch','pin','shaft','pushrod','grasp')) else '#a7b7bb')
            for j,(axis,q,dims,centre) in enumerate(views):
                normal=np.eye(3)[axis]
                lines=trimesh.intersections.mesh_plane(m,normal,normal*(q+.001))
                if not len(lines):
                    continue
                pts=(lines[:,:,dims]-centre)*[2.48,-2.48]+[790+895*j,680+940*i]
                a,b=pts[:,0,:],pts[:,1,:]
                for y in range(int(pts[:,:,1].min()),int(pts[:,:,1].max())+1):
                    use=(a[:,1]>y)!=(b[:,1]>y)
                    l,u=a[use],b[use]
                    xs=np.sort(l[:,0]+(y-l[:,1])*(u[:,0]-l[:,0])/(u[:,1]-l[:,1]))
                    for x0,x1 in zip(xs[::2],xs[1::2]):
                        draw.line((int(x0),y,int(x1),y),fill=color)
    for j,(text,color) in enumerate([('Casting','#27363d'),('Drive and pins','#d08224'),('Other forearm parts','#a7b7bb')]):
        x=400+820*j
        draw.rectangle((x,2140,x+60,2195),fill=color)
        label(x+86,2140,text,40)
    sheet.resize((1550,1125),Image.Resampling.LANCZOS).save(OUT/'sections.png')


if __name__=='__main__':
    if '--check' in sys.argv:
        audit()
    elif '--motion' in sys.argv:
        local_sweep()
    elif '--sections' in sys.argv:
        sections()
    else:
        export(build())

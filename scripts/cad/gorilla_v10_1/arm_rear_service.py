"""Conservative rear tool and cap-screw extraction envelopes on revision C.
Tests the tool shank clearance and the head envelope, not thread friction or
technician hand access. Tool radius 3.2 and fastener head radius 3.5 mm.
"""
from arm_rear_audit import *
def service(folder):
    src,out,pkg=load(folder)
    rows={r['name']:r for r in json.loads((C/'neutral/manifest.json').read_text())['parts']}
    inputs={n:C/'neutral/native'/(n+'.brep')for n in rows}
    lower=H/'parts'/('hatch_forearm_curve' if folder.startswith('curve/')else 'hatch_forearm')
    for k in (src,lower):
        for n,r in json.loads((k/'index.json').read_text())['modules'].items():
            rows[n]=r;inputs[n]=k/(n+'.brep')
    tests=[]; tools={}
    for side,sign in [('R',1.),('L',-1.)]:
        for i,(x,z,_) in enumerate(MOUNTS):
            n='humerus_rear_screw_'+str(i+1)+'_'+side
            y=rows[n]['bbox_mm'][1][1]-12.
            tool=one(cylinder(x*sign,z,y-165,y,3.5).fuse(cylinder(x*sign,z,y,y+12,2.0)))
            tools[n]=tool
            b=tool.bounding_box()
            for k,r in rows.items():
                if k==n:continue
                a,c=np.asarray(r['bbox_mm'])
                if np.all(np.minimum(list(b.max),c)>=np.maximum(list(b.min),a)-.01):
                    tests.append((n,k))
    names=sorted({n for a,n in tests})
    ck.SHAPES[:]=[t.wrapped for t in tools.values()]+[bd.import_brep(inputs[n]).wrapped for n in names]
    jobs=[(list(tools).index(n),len(tools)+names.index(m))for n,m in tests]
    records=[]
    with get_context('fork').Pool(4)as pool:
        for (n,m),r in zip(tests,pool.imap(ck.common,jobs)):
            records.append(dict(path=n,obstacle=m,**r))
            if r:print(n,m,r,flush=True)
    stats=[]
    for side in ('R','L'):
        bone=bd.import_brep(inputs['humerus_outer_cortical_bone_'+side])
        cover=bd.import_brep(inputs['humerus_rear_closure_'+side])
        gap,a,b=cover.distance_to_with_closest_points(bone)
        print(side,'gap',gap,a,b,flush=True)
        stats.append(dict(side=side,minimum_nominal_skin_to_casting_mm=gap,points=[list(a),list(b)]))
    print(len(tests),'native checks',flush=True)
    doc=dict(fasteners=len(tools),nominal_travel_mm=165.,scope=__doc__,paths=records,skin=stats,
        kit=sha(src/'index.json'),lower=sha(lower/'index.json'),parent=sha(C/'neutral/manifest.json'))
    (out/'service.json').write_text(json.dumps(doc,indent=2))
if __name__=='__main__':service(sys.argv[1])

"""Replay a DG-4F + access hatch overlay on the revision-C fixed-pose set.

Default input: artifacts/gorilla_v0_2/v10_1/dg4f/fit, including manifest.json
and posed individual STL files. No inertia or dynamic claims on the option.
"""
from pathlib import Path
import argparse
from collections import Counter
import hashlib

import numpy as np
from gorilla_v101_motion import (H, ROOT, TRI, Screen, read, save, sha, stem,
                                body_for, fcl, relative, same_transform_key)
import gorilla_v101_motion as baseline

C = H/'revision_c'
DG = H/'dg4f'
KINDS = ('hatch_forearm', 'hatch_upper', 'hatch_thigh')


def cartesian(left, right):
    assert len(left) and len(right)
    return np.repeat(left, len(right)), np.tile(right, len(left))


def unique(a, b):
    return tuple(sorted((int(a), int(b))))


class Overlay:
    obj = Screen.obj
    closest = Screen.closest

    def __init__(self, path):
        screen = C/'motion_work/contact4ms/screen.json'
        reference = C/'posed/manifest.json'
        mapping = ROOT/'scripts/models/gorilla_v10_1/frames.py'
        original = read(screen)
        self.records = original['records']
        assert len(self.records) == 30
        assert original['pins']['manifest'] == sha(reference)
        assert original['pins']['mapper'] == sha(mapping)
        assert original['pins']['screen'] == sha(Path(baseline.__file__))
        assert original['pins']['xml'] == sha(C/'runtime_work/integrated/nominal/robot.xml')
        self.pins = dict(screen=sha(screen), parent=sha(reference), fit=sha(path/'manifest.json'),
                         script=sha(Path(__file__)), mapper=sha(mapping), fcl=fcl.__version__)
        self.source = path
        self.original = {p['name']:p for p in read(reference)['parts']}
        trial = read(path/'manifest.json')
        self.details = dict(trial['metadata']['details'])
        referenced = trial['metadata'].get('adapter_source_sha256',trial['metadata']['source_sha256'])
        if referenced != self.pins['parent']:
            # Some hand studies name the intermediate closure assembly rather
            # than C. Verify that chain and the unmodified host meshes too.
            host=DG/'fit/manifest.json'
            assert referenced==sha(host),('Unknown parent manifest',referenced)
            donor=read(host)
            assert donor['metadata']['source_sha256']==self.pins['parent']
            self.pins['donor']=referenced
            for k,v in donor['metadata']['details'].items():
                if k in KINDS or k=='mount_in_arm_frame':
                    self.details.setdefault(k,v)
            # The custom two-axis wrist explicitly replaces the former pair
            # of face adapters and dust collars.
            has_new_wrist=any(row['name'].startswith('dg_pitch_')for row in trial['parts'])
            replace=('wrist_ivory_spline_collar_','dg_adapter_') if has_new_wrist else ()
            inherited={p['name']:p for p in donor['parts']
                       if (not p['name'].startswith('dg_') or p['name'].startswith('dg_adapter'))
                       and not p['name'].startswith(replace)}
            for p in trial['parts']:
                if p['name']in inherited:
                    prior=inherited.pop(p['name'])
                    assert sha(path/p['mesh_stl'])==sha(host.parent/prior['mesh_stl']),p['name']
            assert not inherited,sorted(inherited)
        self.parts = trial['parts']
        self.names = [p['name'] for p in self.parts]
        assert len(self.names) == len(set(self.names))
        self.deleted = sorted(set(self.original) - set(self.names))
        self.paths = [path/p['mesh_stl'] for p in self.parts]
        self.mesh_sha, self.pts, self.tris = [], [], 0
        self.models, self.solids = {}, {}
        self.body_names = sorted(self.records[0]['body_transforms_mm'])
        kits, kit_part = {}, {}
        self.kit_index = {}
        for tag in KINDS:
            if tag not in self.details: continue
            p = H/'parts'/tag/'index.json'
            kits[tag] = read(p)['modules']
            self.kit_index[tag] = sha(p)
            assert self.details[tag]['sha256']==self.kit_index[tag]
            kit_part.update({n:tag for n in kits[tag]})
        self.kinds, self.bodies, self.reencoded = [], [], []
        bounds = []
        digest = hashlib.sha256()
        for i, (n, p) in enumerate(zip(self.names, self.paths)):
            raw = p.read_bytes()
            key = hashlib.sha256(raw).digest()
            digest.update(key)
            self.mesh_sha.append(key.hex())
            count = int.from_bytes(raw[80:84], 'little')
            if not (count and len(raw)==84+50*count):
                raise ValueError(f'Expected binary STL: {p}')
            self.tris += count
            points = np.frombuffer(raw, TRI, offset=84)['v'].reshape(-1,3)
            assert np.isfinite(points).all()
            self.pts.append(points.copy())
            bounds.append([points.min(0), points.max(0)])
            row = self.parts[i]
            if n.startswith('dg_') and n.endswith(('_R','_L')):
                kind = 'dg'
                body = ('wrist_pitch_' if n.startswith('dg_pitch_') else 'hand_')+n[-1]
            elif n in kit_part:
                kind = kit_part[n]
                body = body_for(kits[kind][n])
            elif n in self.original:
                body = body_for(self.original[n])
                kind = 'retained'
                if key.hex() != original['mesh_sha256'][n]:
                    parent_raw = (C/'posed'/self.original[n]['mesh_stl']).read_bytes()
                    assert hashlib.sha256(parent_raw).hexdigest() == original['mesh_sha256'][n]
                    prev = np.frombuffer(parent_raw, TRI, offset=84)['v'].reshape(-1,3)
                    if np.array_equal(prev, points):
                        self.reencoded.append(n)
                    else:
                        kind = 'modified'
            else:
                kind = 'other_new'
                host = row.get('parent',row.get('host'))
                body = body_for(self.original.get(host,row))
            assert body in self.body_names, (n,body)
            self.bodies.append(body)
            self.kinds.append(kind)
        self.pins['mesh_stream'] = digest.hexdigest()
        self.bounds = np.array(bounds,dtype=float)
        self.center = self.bounds.mean(1)
        self.radius = (self.bounds[:,1]-self.bounds[:,0])*.5
        self.ids = np.array([self.body_names.index(b) for b in self.bodies])
        self.edited = np.flatnonzero(np.array(self.kinds) != 'retained')
        self.edits = set(map(int,self.edited))
        self.panels = [i for i in self.edits if self.kinds[i] in KINDS]
        self.hands = [i for i in self.edits if self.kinds[i]=='dg']
        assert self.edits, 'Overlay did not change any CAD mesh'
        def on(*group):
            return [i for i,b in enumerate(self.bodies) if stem(b) in group]
        self.focus = {}
        if self.hands:
            assigned={self.bodies[i]for i in self.hands}
            assert {'hand_L','hand_R'}<=assigned<= {'hand_L','hand_R','wrist_pitch_L','wrist_pitch_R'}
            self.focus['hand_to_knee'] = cartesian(self.hands,on('thigh','shin'))
            self.focus['hand_to_hip'] = cartesian(self.hands,on('hip_yaw','hip_roll','pelvis'))
            self.focus['hand_to_forearm'] = cartesian(self.hands,on('forearm','elbow','wrist_crank','wrist_rod'))
            if self.panels:
                self.focus['hand_to_hatches'] = cartesian(self.hands,self.panels)
        if self.panels:
            arm_panels = [i for i in self.panels if self.kinds[i] != 'hatch_thigh']
            leg_panels = [i for i in self.panels if self.kinds[i] == 'hatch_thigh']
            if arm_panels:
                self.focus['arm_hatches_to_lower_body'] = cartesian(arm_panels,on('thigh','shin','hip_roll','hip_yaw','pelvis'))
            if leg_panels:
                self.focus['thigh_hatches_to_arms'] = cartesian(leg_panels,on('forearm','upper_arm','elbow','hand','wrist_pitch'))
        self.cache = {}
        self.checked = []

    def classify(self, i, j):
        if self.ids[i] != self.ids[j]:
            return 'moving_pair'
        if self.kinds[i] == self.kinds[j] == 'dg':
            return 'inside_fixed_hand'
        return 'fixed_attachment'

    def pose(self, state):
        tf = np.array([state['body_transforms_mm'][b]for b in self.body_names])
        r = tf[self.ids,:,:3]
        mid = np.einsum('ijk,ik->ij',r,self.center)+tf[self.ids,:,3]
        h = np.einsum('ijk,ik->ij',np.abs(r),self.radius)
        lo,hi = mid-h-.0001,mid+h+.0001
        broad=0
        pair_ids=[]
        for i in self.edited:
            candidates = np.flatnonzero(np.all(lo<=hi[i],axis=1)&np.all(hi>=lo[i],axis=1))
            for j in candidates:
                if j in self.edits and j<=i:continue
                a,b=unique(i,j)
                fixed = self.ids[a]==self.ids[b]
                if fixed and state['label']!='datum':continue
                broad+=1
                rel=relative(tf[self.ids[a]],tf[self.ids[b]]) if not fixed else np.eye(4)[:3]
                key=same_transform_key(a,b,rel)
                if key not in self.cache:
                    p=self.pts[b]@rel[:,:3].T+rel[:,3]
                    low1,high1=self.bounds[a]
                    low2,high2=p.min(0),p.max(0)
                    self.cache[key]=None
                    if np.any(np.minimum(high1,high2)<np.maximum(low1,low2)-.0001): continue
                    u,v=self.obj(a),self.obj(b)
                    u.setTransform(fcl.Transform())
                    v.setTransform(fcl.Transform(rel[:,:3],rel[:,3]))
                    resp=fcl.CollisionResult()
                    hit=bool(fcl.collide(u,v,fcl.CollisionRequest(num_max_contacts=1,enable_contact=True),resp))
                    nested=bool((np.all(low1<=low2+.0001) and np.all(high1>=high2-.0001)) or
                                (np.all(low2<=low1+.0001) and np.all(high2>=high1-.0001)))
                    if hit or nested:
                        self.cache[key]=len(self.checked)
                        self.checked.append(dict(pair=[self.names[a],self.names[b]],indices=[a,b],
                            bodies=[self.bodies[a],self.bodies[b]],classification=self.classify(a,b),
                            transform_B_in_A=rel,event='surface' if hit else 'nested_bounds',
                            contact_in_A_mm=resp.contacts[0].pos if resp.contacts else None))
                if self.cache[key] is not None:
                    pair_ids.append(self.cache[key])
        closest={k:self.closest(pair,tf,mid,h)for k,pair in self.focus.items()}
        moving=[idx for idx in pair_ids if self.checked[idx]['classification']=='moving_pair']
        print(state['label'],'broad',broad,'moving hits',len(moving),
              {k:round(r['gap_mm'],2)for k,r in closest.items()},flush=True)
        return dict(label=state['label'],broad_pairs=broad,queries=pair_ids,moving=moving,nearest=closest,
                    outside_command=state['outside_command'])

    def run(self,out):
        records=[self.pose(r)for r in self.records]
        assert sha(self.source/'manifest.json')==self.pins['fit']
        result=dict(pins=self.pins,kit_index_sha256=self.kit_index,occurrences=len(self.names),
            triangles=self.tris,part_kinds=Counter(self.kinds),deleted=self.deleted,
            unchanged_vertices_reencoded=self.reencoded,
            changes={self.names[i]:dict(kind=self.kinds[i],body=self.bodies[i],mesh_sha256=self.mesh_sha[i])for i in self.edited},
            records=records,queries=self.checked,
            scope='Delta pairs involving any new or changed mesh. Fixed hand type on hand_L/R. Unchanged-to-unchanged pairs covered by the signed C audit, not repeated. Same-body pairs evaluated once. No articulated grasp, flex, continuous motion or physical acceptance.')
        save(out/'screen.json',result)
        return result


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--fit',type=Path,default=DG/'fit')
    cli.add_argument('--out',type=Path,default=DG/'clearance')
    a=cli.parse_args()
    model=Overlay(a.fit)
    print('delta',len(model.edited),'of',len(model.names),Counter(model.kinds),flush=True)
    rep=model.run(a.out)
    print('candidate groups',Counter(r['classification']for r in rep['queries']),flush=True)

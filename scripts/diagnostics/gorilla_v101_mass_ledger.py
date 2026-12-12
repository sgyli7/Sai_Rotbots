"""Frame 10.1 component ledger. Purchase assemblies and design allowances have unique identities."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import numpy as np


def check(ok, text):
    if not ok:
        raise ValueError(text)


def ordered(values, label):
    values=np.asarray(values,dtype=float)
    check(values.shape==(3,) and np.isfinite(values).all() and values[0]>0
          and np.all(np.diff(values)>=0),f'{label}: positive ordered light / nominal / heavy required')
    return values


def member_weights(spec,parts):
    names=spec['members']
    check(type(names) is list and names and len(names)==len(set(names)),
          f"{spec['id']}: empty or repeated assembly members")
    check(all(n in parts for n in names),f"{spec['id']}: missing member {set(names)-parts.keys()}")
    if 'fractions' in spec:
        weights=np.array([spec['fractions'][n]for n in names],float)
        check(set(spec['fractions'])==set(names) and np.isclose(weights.sum(),1.,rtol=0,atol=1e-10),
              f"{spec['id']}: explicit mass split must sum to 1")
        method='explicit_mass_fraction'
    else:
        weights=np.array([parts[n]['mass_kg']for n in names],float)
        method='cad_mass_fraction'
    check(np.isfinite(weights).all() and weights.min()>0,f"{spec['id']}: invalid mass split")
    return weights/weights.sum(),method


def select_groups(inputs,parts):
    selected, group_ids = {},set()
    for spec in inputs:
        key=spec['id']
        check(isinstance(key,str)and key.strip() and key not in group_ids, f"{key}: repeated purchase group")
        group_ids.add(key)
        for field in ('sku','source','basis','grade'):
            check(bool(str(spec.get(field,'')).strip()),f"{key}: incomplete {field}")
        allocation=ordered(spec['kg'],key)
        weights,method=member_weights(spec,parts)
        for n,share in zip(spec['members'],weights):
            check(n not in selected,f"{n}: included in two purchased or budgeted assemblies")
            selected[n]=dict(allocation_id=key,allocation_factor=share,allocation_method=method,
                             grade=spec['grade'],sku=spec['sku'],source=spec['source'],
                             basis=spec['basis'],kg=allocation*share)
        np.testing.assert_allclose(sum(selected[n]['kg'] for n in spec['members']),allocation,rtol=0,atol=1e-10)
    return selected


def make_reserve(spec,parts,assigned,bodies):
    """Treat mass-only items as short oriented boxes in CAD world axes. No collision geometry implied."""
    key=spec['id']
    check(isinstance(key,str) and key.strip() and key not in parts,f'{key}: duplicate or empty allowance')
    if 'anchor' in spec:
        check(spec['anchor'] in parts and 'com_mm' not in spec,f'{key}: ambiguous or missing anchor')
        c=np.asarray(parts[spec['anchor']]['com_mm'])+np.asarray(spec.get('offset_mm',[0.,0.,0.]))
        owner=spec.get('link',assigned[spec['anchor']])
    else:
        check('offset_mm'not in spec, f'{key}: offset without anchor')
        c=np.asarray(spec['com_mm'],float)
        owner=spec.get('link')
    check(owner in bodies, f'{key}: unassigned body {owner}')
    size=np.asarray(spec['size_mm'],float)
    rot=np.asarray(spec.get('rotation',np.eye(3)),float)
    check(c.shape==size.shape==(3,) and np.isfinite(c).all()and np.isfinite(size).all() and size.min()>0,
          f'{key}: expected centre and positive size in mm')
    check(rot.shape==(3,3) and np.linalg.norm(rot.T@rot-np.eye(3))<1e-9 and np.linalg.det(rot)>0,
          f'{key}: expected proper orientation matrix')
    dim2=size**2
    unit=rot@np.diag(dim2.sum()-dim2)@rot.T/12e6
    for field in ('source','basis','grade','sku'):
        check(bool(str(spec.get(field,'')).strip()),f'{key}: allowance needs {field}')
    return dict(name=key,body=owner,kg=ordered(spec['kg'],key),com_mm=c,unit_inertia_m2=unit,
                size_mm=size,rotation=rot,grade=spec['grade'],sku=spec['sku'],basis=spec['basis'],
                source=spec['source'],allocation_id=key,allocation_method='unmeshed_oriented_box',
                allocation_factor=1.,category=spec.get('category','owner_reserve'),status='reserve',
                cad_mass_kg=0.,anchor=spec.get('anchor',''),details=spec.get('details',{}))


def canonical_inputs(files):
    merged={'groups':[],'reserves':[],'retired':{},'replacements':{},'anchors':{},'suppress':{}}
    for path,raw in files:
        if isinstance(raw,list):
            raw={'groups':raw}
        check(isinstance(raw,dict),f"{path}: inputs must be a mapping or group list")
        unknown=set(raw)-set(merged)-{'schema','note','description','version','notes','source_manifest_sha256'}
        check(not unknown,f"{path}: unknown mass input keys {sorted(unknown)}")
        for key in merged:
            if key not in raw:
                continue
            if type(merged[key]) is list:
                check(type(raw[key]) is list,f'{path}: expected list {key}')
                merged[key].extend(raw[key])
            else:
                check(type(raw[key]) is dict,f'{path}: expected mapping {key}')
                check(not merged[key].keys() & raw[key].keys(),f'{path}: conflicting {key} records')
                merged[key].update(raw[key])
    return merged


def reconcile(previous, current, inputs, raw_rows, body_for, bodies):
    """Audit every old occurrence once. New items cannot use the mass of two containing groups."""
    seen=set()
    prev={x['name']:x for x in previous['parts']}
    now={x['name']:x for x in current['parts']}
    check(len(prev)==len(previous['parts'])==1030, "Invalid source identities")
    check(len(now)==len(current['parts'])==len(raw_rows), "Invalid target identities")
    check(set(now)=={r['name']for r in raw_rows},'Target and geometry ledger differ')
    retired=inputs['retired']
    remap=inputs['replacements']
    check(not set(retired)&set(remap),'Part both retired and remapped')
    check(set(prev)-set(now)==set(retired)|set(remap),
          f"All deleted names need exactly one disposition. Missing {set(prev)-set(now)-set(retired)-set(remap)}, invalid {(set(retired)|set(remap))-(set(prev)-set(now))}")
    check(all(isinstance(t,str)and t.strip()for t in retired.values()),'Missing retirement reason')
    for key,refs in remap.items():
        check(type(refs)is list and refs and len(refs)==len(set(refs)) and all(n in now for n in refs),
              f'{key}: missing or unknown absorption targets {refs}')
    selected=select_groups(inputs['groups'],now)
    group_ids={v['allocation_id']for v in selected.values()}
    check(not group_ids & (now.keys()-selected.keys()),'Selection ID clashes with standalone part')
    out=[]; old_actions={}
    for rec in raw_rows:
        n=rec['name']
        check(n not in seen, f"{n}: duplicate physical instance")
        seen.add(n)
        p=now[n]
        r=rec.copy()
        changed=(n in prev and (prev[n]['material']!=p['material'] or prev[n]['link']!=p['link'] or
                 abs(prev[n]['mass_kg']-p['mass_kg'])>1e-8 or abs(prev[n]['volume_mm3']-p['volume_mm3'])>1e-4 or
                 prev[n].get('h1',{}).get('brep_sha256')!=p.get('h1',{}).get('brep_sha256') or
                 prev[n]['role']!=p['role']))
        action=('added' if n not in prev else ('replaced' if changed else 'retained'))
        if n in prev:
            old_actions[n]=dict(action=action,target=[n],reason='same name, revised source' if changed else 'same physical definition')
        h=p.get('h1',{})
        r.update(status=action,category='cad',cad_mass_kg=p['mass_kg'],
                 sku=h.get('physical_material',p['material']),source=h.get('source') or 'posed manifest/'+p['material'],
                 basis=h.get('comment') or p['role'],allocation_id=n,allocation_factor=1.,
                 allocation_method='component_mass',material=p['material'],link=p['link'],
                 subassembly=p['subassembly'],cad_basis=h.get('kind','base_design'))
        if n in selected:
            r.update(selected[n])
        out.append(r)
    old_actions.update({n:dict(action='retired',target=[],reason=reason)for n,reason in retired.items()})
    old_actions.update({n:dict(action='absorbed',target=refs,reason='physical successor(s), no carried-over mass')for n,refs in remap.items()})
    check(set(prev)==set(old_actions),'Unaccounted original part')
    assigned={n:body_for(p)for n,p in now.items()}
    for spec in inputs['reserves']:
        key=spec['id']
        check(key not in seen and key not in group_ids, f'{key}: duplicate allowance ID')
        seen.add(key)
        out.append(make_reserve(spec,now,assigned,bodies))
    return out, old_actions


def validate_ledger(previous,current,rows,actions,scenarios):
    seen={r['name'] for r in rows}
    previous_map={p['name']:p for p in previous['parts']}
    current_map={p['name']:p for p in current['parts']}
    occurrences={r['name']for r in rows if r['category']=='cad'}
    check(len(rows)==len(seen) and occurrences==current_map.keys(), "Duplicate, omitted or additional target part")
    check(previous_map.keys()==actions.keys(),"One or more Frame identities omitted")
    check({n for n,rec in actions.items() if rec['action'] in ('retained','replaced')}==
          previous_map.keys()&current_map.keys(),"Frame action mismatch")
    ratios=defaultdict(float)
    for r in rows:
        ratios[r['allocation_id']]+=r['allocation_factor']
        ordered(r['kg'],r['name'])
        check(bool(r['basis'])and bool(r['source']),f"{r['name']}: unknown mass source")
    for group,f in ratios.items():
        check(abs(f-1.)<1e-9,f'{group}: purchase quantity counted {f} times')
    inherited=sum(p['mass_kg']for p in previous_map.values())
    kept=sum(previous_map[n]['mass_kg']for n in previous_map if n in current_map)
    deleted=inherited-kept
    added=sum(current_map[n]['mass_kg']for n in current_map if n not in previous_map)
    revised=sum(current_map[n]['mass_kg']-previous_map[n]['mass_kg']for n in current_map if n in previous_map)
    sum_cad=inherited-deleted+added+revised
    np.testing.assert_allclose(sum_cad,current['summary']['total_mass_kg'],rtol=0.,atol=1e-7)
    correction=sum((r['kg']-r['cad_mass_kg']for r in rows if r['category']=='cad'),start=np.zeros(3))
    reserves=sum((r['kg']for r in rows if r['category']!='cad'),start=np.zeros(3))
    checked=sum_cad+correction+reserves
    actual=np.array([scenarios[case]['mass_kg'] for case in ('light','nominal','heavy')])
    np.testing.assert_allclose(checked,actual,atol=1e-7,rtol=0.)
    return dict(before_kg=inherited,removed_old_kg=deleted,new_cad_kg=added,
                retained_name_change_kg=revised,source_cad_kg=sum_cad,group_corrections_kg=correction,
                unmeshed_kg=reserves,installed_kg=checked,max_residual_kg=float(max(abs(actual-checked))),
                old_dispositions=dict(Counter(v['action']for v in actions.values())),
                cad_occurrences=len(current_map),all_rows=len(rows),number_allocations=len(ratios))

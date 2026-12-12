"""Frame 10.1 mass, centre-of-mass and tensor accounting from posed millimetre CAD.
The rigid-body moments exclude all separately modelled reflected transmission
inertias. Design envelopes and error budgets are not supplier certifications.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/gorilla_v0_2"
WORK = ART / "v10_1/mass_work"
FRAME = ART / "v10/frame_review/complete"
SCENARIOS = ("light", "nominal", "heavy")
sys.path.insert(0, str(ROOT / "scripts/models/gorilla_v10_1"))
import frames
import gorilla_v101_mass_ledger as ledger
import gorilla_v101_mass_services as wiring
import gorilla_v101_mass_reports as reports
import gorilla_v101_mass_drives as drives


def require(test, reason):
    if not test:
        raise ValueError(reason)


def is_work(path):
    p=Path(path).resolve()
    base=WORK.parent.resolve()
    if not p.is_relative_to(base):
        return False
    names=p.relative_to(base).parts
    return bool(names and (names[0]=='mass_work' or
                           (len(names)>=2 and names[0].startswith('revision_')and names[1]=='mass_work')))


def rel(path):
    return str(Path(path).resolve().relative_to(ROOT))


def sha(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, f"{path}: duplicate JSON key {key}")
            out[key] = value
        return out
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False,
                               default=lambda x: x.tolist()) + "\n", encoding="utf-8")


def arr(value, n=3):
    out = np.asarray(value, float)
    require(out.shape == (n,) and np.all(np.isfinite(out)), "Expected a finite vector")
    return out


def masses(kg):
    v = arr(kg)
    require(v[0] > 0 and np.all(np.diff(v) >= 0), f"Invalid light/nominal/heavy masses: {v}")
    return v


def tensor(I, context):
    mat = np.asarray(I, float)
    require(mat.shape == (3, 3) and np.all(np.isfinite(mat)) and
            np.allclose(mat, mat.T, rtol=0, atol=1e-12), f"{context}: malformed inertia")
    a,b,c = np.linalg.eigvalsh(mat)
    require(a > 0 and c <= (a+b)*(1+1e-8), f"{context}: invalid principal moments {a,b,c}")
    return mat


def rollup(items):
    items = list(items)
    mi = np.array([a for a,_,_ in items])
    require(mi.size and mi.min()>0 and np.isfinite(mi).all(), "Empty or invalid mass group")
    points = np.array([v for _,v,_ in items])
    c = np.average(points, weights=mi, axis=0)
    d = (points-c) * 1e-3
    q = (d.T*mi) @ d
    I = sum(m for _,_,m in items) + np.eye(3)*np.trace(q)-q
    return dict(mass_kg=float(mi.sum()),com_mm=c,inertia_com_kg_m2=tensor(I,'compound'))


def scenarios(rows):
    results = {}
    for index,name in enumerate(SCENARIOS):
        groups = defaultdict(list)
        for record in rows:
            m = record["kg"][index]
            groups[record["body"]].append((m, record["com_mm"], m*record["unit_inertia_m2"]))
        require(set(groups)==set(frames.GROUPS),f"Rigid partition mismatch: {set(groups)^set(frames.GROUPS)}")
        bodies = {key:rollup(groups[key]) for key in frames.GROUPS}
        total = rollup((b["mass_kg"],b["com_mm"],b["inertia_com_kg_m2"]) for b in bodies.values())
        direct = rollup(x for v in groups.values() for x in v)
        for field in total:
            np.testing.assert_allclose(total[field],direct[field],atol=1e-9,rtol=1e-11)
        results[name] = dict(**total,bodies=bodies)
    return results


def mesh_props(src, row):
    file = (src/row["mesh_stl"]).resolve()
    require(file.is_relative_to(src.resolve()),f"{file}: geometry escapes assembly")
    n = row["name"]
    mesh = trimesh.load(file, force="mesh", process=False)
    require(np.max(abs(mesh.bounds-np.array(row["bbox_mm"]))) < .2,f"{n}: STL bounding box mismatch")
    c = arr(row["com_mm"])
    mesh.apply_translation(-c)
    props = mesh.mass_properties
    v = float(props.volume)
    require(v>0.0,f"{n}: signed volume is not positive")
    dv = abs(v/row["volume_mm3"]-1)
    dc = np.linalg.norm(props.center_mass)
    return dict(file=rel(file),digest=sha(file),dv=dv,dc=dc,
                unit=tensor(np.array(props.inertia)*1e-6/v,n))


def default_mass(row):
    """Two-sided design sensitivity. No distribution or measured tolerance implied."""
    h1 = row.get("h1",{})
    basis = h1.get("kind","base_design")
    mat = row["material"]
    name = row["name"]
    if basis=="supplier_max":
        label, bound = "cell_max_only",(.96,1.,1.)
    elif basis=="supplier_step":
        label, bound = "supplier_assembly_split",(.97,1.,1.03)
    elif basis in ("budget","route"):
        label, bound = "design_budget",(.75,1.,1.35)
    elif basis in ("size_proxy","project_dimension"):
        label, bound = "size_proxy",(.92,1.,1.12)
    elif not h1.get('kit') and (mat=="actuator_core" or any(w in name for w in ("motor_housing","aux_battery","avionics_core","_drum_","hip_yaw_drum","_hyd_","_cyl_"))):
        label, bound = "legacy_envelope",(.8,1.,1.4)
    elif mat in ("copper_conduit","loom","rubber_grip_pad","nylon","elastomer","gf","optical_lens_glass","radiator_fin_core","pcb_emerald"):
        label, bound = "flex_composite",(.9,1.,1.15)
    elif mat in ("steel","steel_fastener","chrome_shaft","titanium_satin","bronze_bushing"):
        label, bound = "alloy_hardware",(.98,1.,1.02)
    else:
        label, bound = "formed_structure",(.95,1.,1.05)
    return label,masses(np.asarray(bound)*row["mass_kg"])


def load_cad(src,native_path=None,reference=False):
    src = src.resolve()
    data = read(src/"manifest.json")
    require(data["units"]=="mm" and "stance" in data["metadata"],"Expected posed Frame in mm")
    items = data["parts"]
    require(len(items)==len(set(r['name']for r in items))==data['summary']['part_count'], "Duplicate/missing occurrence")
    native={}
    if native_path is not None:
        record=read(native_path)
        require(record['source_manifest_sha256']==sha(src/'manifest.json'),"Native properties from stale manifest")
        require(record['source_step_sha256']==sha(ROOT/record['source_step']),"Native geometry changed after integration")
        native=record['parts']
        require(set(native)=={p['name']for p in items},"Native inventory mismatch")
    rows = []
    for r in items:
        n=r['name']
        if native and reference:
            shape=dict(file=rel(src/r['mesh_stl']),digest=sha(src/r['mesh_stl']),dv=None,dc=None)
        else:
            shape = mesh_props(src,r)
            require(shape['dv']<.05 and shape['dc']<3.,f"{n}: gross CAD/mesh mismatch")
        if native:
            b=native[n]
            require(np.linalg.norm(arr(b['com_mm'])-arr(r['com_mm']))<.03, f'{n}: native centroid changed')
            require(abs(b['volume_mm3']-r['volume_mm3'])<.005001+1e-5*b['volume_mm3'],f'{n}: native volume changed')
            shape['unit']=tensor(b['unit_inertia_m2'],n)
        cls,kg = default_mass(r)
        rows.append(dict(name=r["name"],body=frames.body_for(r),kg=kg,com_mm=arr(r['com_mm']),
                         unit_inertia_m2=shape['unit'],inertia_source='step' if native else 'stl',grade=cls,mesh=shape['file'],mesh_sha256=shape['digest'],
                         stl_volume_rel_error=shape["dv"],stl_centroid_error_mm=shape["dc"]))
    ledger=scenarios(rows)
    np.testing.assert_allclose(ledger['nominal']['mass_kg'],data['summary']['total_mass_kg'],atol=1e-7,rtol=0.)
    np.testing.assert_allclose(ledger['nominal']['com_mm'],data['summary']['com_mm'],atol=1e-5,rtol=0.)
    return data, rows, ledger


def artifact(src, rows, output, status):
    return dict(schema="gorilla_v101_mci_v1",source_manifest=rel(src/"manifest.json"),
        source_manifest_sha256=sha(src/"manifest.json"),mapper_sha256=sha(frames.__file__),
        source_code_sha256=sha(__file__),status=status,provisional=('draft'in status or 'v10_only'in status),
        axes="X right, Y forward, Z up. Posed CAD world axes. Full tensor at each body's COM.",
        part_body={r['name']:r['body']for r in rows},
        reserve_ids=[r['name']for r in rows if 'mesh'not in r],
        mesh_stl={r['name']:r['mesh']for r in rows if 'mesh'in r},
        mesh_sha256={r['name']:r['mesh_sha256']for r in rows if 'mesh'in r},
        scenarios=output,hardware_release=False,training_release=False)


def native_mode(path):
    if path:
        return dict(path=rel(path),sha256=sha(path),integration='native central volume tensor')
    return dict(integration='triangulated central volume tensor; provisional')


def intake(source,before,inputs):
    # The locating feet were merged into the two arches, rather than retired
    # without trace. Leave their original mass in the delta register only.
    old_names={r['name']for r in before['parts']}
    current={r['name']:r for r in source['parts']}
    for side in ('L','R'):
        old='pelvis_arch_landing_'+side
        new='pelvis_rear_arch_'+side
        if old in old_names-current.keys() and old not in inputs['replacements'] and old not in inputs['retired']:
            require(new in current and current[new].get('h1',{}).get('kit')=='pelvis',
                    f'{old} requires a verified successor')
            inputs['replacements'][old]=[new]
    return inputs


def expected_dates(files,current_sha):
    for path,raw in files:
        if isinstance(raw,dict) and 'source_manifest_sha256' in raw:
            require(raw['source_manifest_sha256']==current_sha,f"{path}: stale source reference")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=FRAME,help="Posed CAD directory")
    parser.add_argument("--out",type=Path,default=WORK/"draft")
    parser.add_argument("--native",type=Path,help="Native STEP tensor receipt")
    parser.add_argument("--baseline-native",type=Path,default=WORK/'frame_native.json')
    parser.add_argument("--input",type=Path,action="append",default=[],help="Assembly selection JSON, repeat for each source")
    parser.add_argument("--drives",type=Path,help="Trace owner drive budgets and reflected rotor inertias")
    parser.add_argument("--knee-inertia",type=Path,default=WORK.parent/'knee_work/inertia.json')
    parser.add_argument("--board-index",type=Path,default=WORK.parent/'parts/boards/index.json')
    parser.add_argument("--power-index",type=Path,default=WORK.parent/'parts/power/index.json')
    parser.add_argument("--rotary",type=Path,default=WORK.parent/'rotary_work/selection.json')
    parser.add_argument("--cad-only",action='store_true',help="Diagnostic baseline, omit allowances")
    parser.add_argument("--draft",action='store_true',help="Exclude this output from release even with native readback")
    args=parser.parse_args()
    args.source=args.source.resolve()
    require(is_work(args.out),"Outputs must be inside mass_work")
    args.out.mkdir(exist_ok=True,parents=True)
    require(args.out.resolve()!=args.source and args.out.resolve()!=FRAME,'Refusing to overwrite CAD')
    require(args.baseline_native.exists(),'Create reference STEP tensor receipt with gorilla_v101_mass_step.py first')
    audit_files=[args.source/'manifest.json',FRAME/'manifest.json',args.baseline_native,
                 Path(frames.__file__),Path(__file__),Path(ledger.__file__),Path(wiring.__file__),Path(reports.__file__),
                 Path(drives.__file__),*args.input]
    device_binding=bool(args.drives and args.source!=FRAME.resolve() and args.input)
    if args.native:audit_files.append(args.native)
    if args.drives:audit_files.extend([args.drives,args.knee_inertia])
    if device_binding:audit_files.extend([args.rotary,args.board_index])
    powered=args.source!=FRAME.resolve() and not args.cad_only
    if powered:audit_files.append(args.power_index)
    inputs_sha={rel(p):sha(p)for p in audit_files}
    current_sha=sha(args.source/'manifest.json')
    raw=[(p,read(p))for p in args.input]
    expected_dates(raw,current_sha)
    data,initial,dry=load_cad(args.source,args.native)
    if args.source==FRAME.resolve() and args.native==args.baseline_native:
        previous,baseline=data,dry["nominal"]
    else:
        previous,_,old=load_cad(FRAME,args.baseline_native,reference=True)
        baseline=old["nominal"]
    require(len(previous['parts'])==1030 and sha(FRAME/'manifest.json')==
            'e1ba8cf74276ba0cb6e903297b6760590c3959d9ee49c1bf7164fbdf218cb14d','Frame source mismatch')
    config=intake(data,previous,ledger.canonical_inputs(raw))
    if device_binding:
        config['groups'].extend(drives.rotary_groups(read(args.rotary)))
    systems={}
    if not args.cad_only:
        extras,systems=wiring.allowances(data,previous,config,read(args.power_index)if powered else None)
        config['reserves'].extend(extras)
    rows,actions=ledger.reconcile(previous,data,config,initial,frames.body_for,frames.GROUPS)
    result=scenarios(rows)
    check=ledger.validate_ledger(previous,data,rows,actions,result)
    integrated=args.source!=FRAME.resolve() and args.native and args.drives and args.input and not args.cad_only and not args.draft
    status='v101_native_component_model_screening_only' if integrated else 'v101_draft_mass_study'
    model=artifact(args.source,rows,result,status)
    model.update(inputs_sha256=inputs_sha,reference_manifest_sha256=sha(FRAME/'manifest.json'),
                 native=native_mode(args.native),reflected_inertia_in_body_tensor=False,
                 scope='Nominal manufactured-body estimate and sensitivity. No ballast, equipment isolation, measured inertia or powered qualification.')
    checks=dict(accounting=check,model_status=status,reference_native=native_mode(args.baseline_native),
                source_native=native_mode(args.native),inputs_sha256=inputs_sha,
                max_stl_centroid_error_mm=max((r['stl_centroid_error_mm'],r['name'])for r in initial),
                max_stl_volume_rel_error=max((r['stl_volume_rel_error'],r['name'])for r in initial),
                body_count=len(frames.GROUPS),caster='posed world axes xyz mm, COM tensor kg m^2',
                disclosure=['The CAD poses and dimensioned hardware are provisional. Physical measurement is missing.',
                'Three correlated design corners do not bound arbitrary mismatches or asymmetric loads.',
                'Runtime armature is a separate approximate relative spin term, with shaft/motor masses retained.'])
    if args.drives:
        motors=read(args.drives)['motors']
        spin=drives.owner_spin(motors,frames,read(args.knee_inertia))
        model.update(drive_file_sha256=sha(args.drives),motor_mass_audit_kg=sum(r['motor_kg']for r in motors.values()),
                     spin_increment_by_command_kg_m2=dict(spin))
        checks['actuators']=dict(owner_commands=len(spin),motor_count=len(motors),armature_kgm2=dict(spin))
        if device_binding:
            bindings=drives.bindings(rows,motors,frames,read(args.board_index)['extra']['channel_map'])
            checks['actuators'].update(bindings=bindings,total_driver_kg=sum(v['board_kg']for v in bindings.values()))
            model['motor_bindings']=bindings
            reports.write_csv(args.out/'drives.csv',['channel',*next(iter(bindings.values()))],
                ([n,*(' | '.join(v)if isinstance(v,list)else v for v in m.values())]for n,m in bindings.items()))
    for f in audit_files:require(sha(f)==inputs_sha[rel(f)],f'{f}: input changed during assembly')
    addons=reports.format_reports(args.out,previous,rows,actions,baseline,check,model,systems)
    checks.update(addons)
    dump(args.out/'parts.json',rows)
    dump(args.out/'services.json',systems)
    dump(args.out/'frame_by_body.json',baseline)
    (args.out/'mass_budget_zh.md').write_text(reports.report_text(model,check,addons,systems,baseline),encoding='utf-8')
    report_names=['components.csv','parent_1030.csv','overlap_review.csv','body_delta.csv','mass_basis.csv','regions.csv',
                  'parts.json','services.json','frame_by_body.json','mass_budget_zh.md']
    if systems:report_names.append('routes.csv')
    if device_binding:report_names.append('drives.csv')
    model['evidence_sha256']={name:sha(args.out/name)for name in report_names}
    tmp=args.out/'mci.json.tmp'
    dump(tmp,model)
    checks['mci_sha256']=sha(tmp)
    dump(args.out/'audit.json',checks)
    tmp.replace(args.out/'mci.json')
    print(status,sha(args.out/'mci.json'),f"source={len(initial)} total={len(rows)}")
    for case,rec in result.items():
        print(case, round(rec['mass_kg'],5),rec['com_mm'].round(4),len(rec['bodies']))
    print('ledger',check['old_dispositions'],'mass error',check['max_residual_kg'])


if __name__=="__main__":
    main()

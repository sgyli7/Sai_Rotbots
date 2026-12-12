"""Section native V10.1 knee occurrences solely for the inspection render.

No parts are transformed or smoothed in the sectioning step. Copies in the
untracked view directory hold the manifold intersections with physical planes.
"""
from v101_kit import *
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepCheck import BRepCheck_Analyzer

KIT=H/'parts/knee'
OUT=H/'knee_work/section'
stage=json.loads((KIT/'index.json').read_text())
assert stage['source']==hashfile(BASE/'manifest.json')
rows={**OLDPART,**stage['modules']}
occs=[n for n in rows if (n.startswith('thigh_knee_') or n.startswith('knee_pitch_axle_')) and n.endswith('_R')]

def occurrence(n,cut=None):
    info=rows[n].get('h1',{})
    p=KIT if n in stage['modules'] else BASE/'native'
    native=p/(n+'.brep')
    digest=hashfile(native)
    if info:assert digest==info['brep_sha256'],n
    else:assert n in {'thigh_knee_medial_plug_R','thigh_knee_lateral_plug_R'}
    if cut is not None:
        dest=OUT/cut
        dest.mkdir(parents=True,exist_ok=True)
        mesh=dest/(n+'.stl')
        body=bd.import_brep(native)
        # Plane at X=315.05 intersects both output pins and last cycloid.
        # Y=40.37 is a slightly offset sagittal section to avoid a split
        # through aligned manufacturing seams. The retained half is +Y.
        keep=bd.Solid.make_box(600,280,300).translate((-284.95,-100,595)) if cut=='profile' else bd.Solid.make_box(600,160,300).translate((100,40.37,595))
        op=BRepAlgoAPI_Common(body.wrapped,keep.wrapped)
        assert op.IsDone() and BRepCheck_Analyzer(op.Shape()).IsValid(),n
        result=bd.Compound(op.Shape())
        if not result.solids():return None
        bd.export_stl(result,mesh,tolerance=.012,angular_tolerance=.08)
    else:
        mesh=(p if n in stage['modules'] else BASE/'meshes')/(n+'.stl')
        assert hashfile(mesh)==info['stl_sha256'],n
    return dict(id=n,brep_sha256=digest,mesh=str(mesh.relative_to(ROOT)),sha256=hashfile(mesh))

def assemble():
    OUT.mkdir(exist_ok=True,parents=True)
    views=dict(profile=[],section=[],disassembly=[])
    # Exploded in real X. The shifts are illustrative, not tool paths.
    groups=[(['park_dogs','park_rotor'],-230),(['ri115_stator','ri115_rotor'],-161),
            (['input_sleeve'],-88),(['fixed_pins'],0),
            ([f'cam_{i}_'+n for i in [0] for n in ('cycloid','race','needle')],101),
            ([f'cam_{i}_'+n for i in [1] for n in ('cycloid','race','needle')],195),
            (['cup_face','rotor'],286)]
    for names,x in groups:
        for stem in names:
            row=occurrence('thigh_knee_medial_'+stem+'_R')
            views['disassembly'].append(dict(row,translation_x_mm=x))
    for n in sorted(occs):
        views['section'].append(occurrence(n,'section'))
        if 'medial' in n or 'spring' in n or n.startswith('knee_pitch_axle'):
            data=occurrence(n,'profile')
            if data is not None:views['profile'].append(data)
    assert all(views['section'])
    print({k:len(v)for k,v in views.items()})
    dump(OUT/'sections.json',dict(kit_sha256=hashfile(KIT/'index.json'),parent_sha256=stage['source'],
     use='Engineering inspection colours, nominal geometry. Sections are exact native OCCT intersections tessellated only for display. Disassembly spread along X is illustrative. No physical service path verified.',
     planes_mm={'profile':'X <= 315.05','section':'Y >= 40.37'},views=views))

if __name__=='__main__':assemble()

"""Rebuild only the two curved lids from the unchanged parent and cutter profile.

Changing the cutter representation avoids OCCT's erroneous cylinder trims on
the return face. All six profiles and the mounting datums are unchanged.
"""
from v101_kit import *
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
import thigh_hatch_curve as matched

WORK=H/'thigh_hatch_work/curve'
OLD=H/'parts/hatch_thigh_curve'
OUT=WORK/'step_check'


def precise(s):
    prop=GProp_GProps()
    err=BRepGProp.VolumePropertiesGK_s(s.wrapped,prop,1.e-8,False,True,True)
    assert 0<=err<1.e-6
    return prop.Mass(),list(prop.CentreOfMass().Coord())


def build():
    k=Kit('hatch_thigh_final')
    previous=json.loads((OLD/'index.json').read_text())
    path=WORK/'plain/thigh_hatch_R.brep'
    parent=one(bd.import_brep(path))
    tools=matched.vents()
    converted=[one(bd.Compound.cast(BRepBuilderAPI_NurbsConvert(t.wrapped,True).Shape()))for t in tools]
    lid=one(parent.cut(*converted))
    max_edge_tol=max(BRep_Tool.Tolerance_s(e.wrapped)for e in lid.edges())
    assert max_edge_tol<.0001
    assert min(e.length for e in lid.edges())>1.
    v,c=precise(lid)
    projected=sum(t.volume for t in tools)/93.
    control=precise(parent)[0]-projected*3.2
    assert abs(control-v)<.002,(v,control)
    k.leg('thigh_hatch',lid,'gf','chalk',previous['modules']['thigh_hatch_R']['role'])
    before=sum(previous['modules'][n]['mass_kg']for n in k.rows)
    for row in k.rows.values():row['frame_tag']='thigh'
    k.details={**previous['extra'], 'replaces_kit':hashfile(OLD/'index.json'),
        'replaces_names':list(k.rows),'parent_sha256':hashfile(path),
        'spline_method':'Six unchanged profiles converted to rational B-splines before cutting. Unchanged unvented shell and mounting bosses.',
        'vent_projected_mm2':projected,'control_volume_mm3':control,'kronrod_volume_mm3':v,
        'kronrod_center_R_mm':c,'max_edge_tolerance_mm':max_edge_tol,
        'mass_delta_from_previous_kg':sum(row['mass_kg']for row in k.rows.values())-before,
        'mass_basis':'Kit mass uses the shared OCCT ledger integrator. Independent per-knot integration is recorded separately.'}
    k.done()
    print(k.details['mass_delta_from_previous_kg'],v,control,max_edge_tol,flush=True)
if __name__=='__main__':build()

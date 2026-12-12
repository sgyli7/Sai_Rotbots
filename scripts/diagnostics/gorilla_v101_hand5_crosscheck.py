"""Cross-check exported service solids against the mass study, independent of the runtime."""
import numpy as np
import build123d as bd
from gorilla_v101_hand5_curve import CURVE,OUT
from gorilla_v101_mass import ROOT,read,sha,rel,dump,require
from gorilla_v101_mass_step import properties


def run():
    export=ROOT/'robots/gorilla_v0_2/cad/exports/v10_1_hands/fitted_service.step'
    fingerprint=sha(export)
    proof=read(OUT/'ledger.json')
    require(proof['source_manifest_sha256']==sha(CURVE/'manifest.json'),'Curve source changed')
    group={r['name']:r for r in proof['structural_updates']+proof['wrist_parts']}
    require(len(group)==82,'Expected named metal and polymer service subset')
    disk=bd.import_step(export)
    require(len(disk.children)==len(group) and {c.label for c in disk.children}==group.keys(),
            'Unexpected solid inventory')
    errors={}
    for c in disk.children:
        parent=group[c.label]
        native=properties(c.wrapped)
        dc=np.linalg.norm(np.subtract(native['com_mm'],parent['com_mm']))
        relative=np.linalg.norm(native['unit_inertia_m2']-parent['unit_inertia_m2'])/np.linalg.norm(parent['unit_inertia_m2'])
        absolute=np.linalg.norm(native['unit_inertia_m2']-parent['unit_inertia_m2'])*parent['mass_kg']
        errors[c.label]=dict(com_error_mm=dc,relative_tensor_error=relative,
                             tensor_error_kgm2=absolute)
    require(sha(export)==fingerprint,'STEP changed while reading')
    maxima={k:max((e[k],n)for n,e in errors.items())for k in next(iter(errors.values()))}
    print(maxima)
    result=dict(source_step=rel(export),source_step_sha256=fingerprint,script_sha256=sha(__file__),
                ledger_sha256=sha(OUT/'ledger.json'),count=len(group),maxima=maxima,errors=errors,
                scope='Named STEP service subset only. No visual mesh hands or incumbent structures included.')
    dump(OUT/'crosscheck.json',result)


if __name__=='__main__':run()

"""Rebuild the V10.1 knee in an isolated folder and compare it with the installed kit.
Example: .venv/bin/python scripts/cad/gorilla_v10_1/knee_stage.py --stage replay_01
This never replaces installed geometry or a previous stage.
"""
import argparse
import json
import re
from pathlib import Path
import knee
import knee_design
import knee_phase
import knee_receipt
import knee_envelope
import v101_kit
import check_kits

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', required=True)
    parser.add_argument('--workers', type=int, default=3)
    args=parser.parse_args()
    if not re.fullmatch('[a-z0-9][a-z0-9_]{0,40}',args.stage) or args.workers < 1:
        parser.error('Choose an unused short stage name and a positive worker count.')
    work=knee_design.P
    installed=v101_kit.H/'parts/knee'
    out=work/args.stage
    out.mkdir(exist_ok=False,parents=True)
    parts=out/'parts/knee'
    # Every writer and lookup in the rebuild points to the isolated stage.
    v101_kit.H=check_kits.H=knee_envelope.H=out
    knee.P=knee_phase.P=knee_envelope.P=knee_receipt.P=out
    knee_receipt.dst=knee_phase.parts=parts
    knee.emit(publish=True)
    probe=out/'probe.json'
    sha=v101_kit.hashfile
    draft=sha(out/'draft_index.json')
    if check_kits.run(['knee'],probe,args.workers,'all'):
        raise SystemExit('Exact neutral collision check failed.')
    doc=json.loads(probe.read_bytes())
    doc['inspected_draft']=draft
    v101_kit.dump(probe,doc)
    knee_receipt.main(['--publish'])
    knee_phase.main()
    knee_envelope.main()
    (out/'variants.json').write_text(json.dumps(knee_design.variants(),indent=2)+'\n')
    names=['mass_groups','inertia','motion','load_screen','variants','cad_parameters','part_info']
    check=[(parts/'index.json',installed/'index.json')]
    check.extend((base.with_suffix('.json'), work/(base.name+'.json')) for base in (out/name for name in names))
    result={}
    for new,old in check:
        recorded=sha(old) if old.is_file() else None
        result[new.name]=dict(replay=sha(new),installed=recorded,
                              byte_identical=(sha(new)==recorded) if recorded else None)
    if (installed/'index.json').is_file():
        for n,r in json.loads((parts/'index.json').read_bytes())['modules'].items():
            for kind in ('brep','stl'):
                path=installed/(n+'.'+kind)
                assert path.is_file() and sha(path)==r['h1'][kind+'_sha256'],path
    v101_kit.dump(out/'comparison.json',result)
    mismatch=[name for name,r in result.items() if r['byte_identical'] is False]
    if mismatch: raise SystemExit(f'Compare changed records at {out}: {mismatch}')
    print(f'Isolated knee stage {out} complete. See comparison.json.')
if __name__=='__main__':main()

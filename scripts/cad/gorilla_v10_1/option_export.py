"""Preserve original CAD authoring files and package an assembly for fit review."""
import sys,json,hashlib,shutil
from pathlib import Path
from gorilla_v10_idle_export import digest, export_glb
from build_gorilla_frame_preview import build
def pack(src,path,light=True):
    path.parent.mkdir(parents=True,exist_ok=True)
    data=json.loads((src/'manifest.json').read_bytes())
    summary=export_glb(src,data,path,src/'ink')
    if summary['problems']:raise ValueError(summary)
    summary.update(source_sha256=digest(src/'manifest.json'),sha256=digest(path),
                   scope='Visual trial only. No mass, procurement, task, or motion certification.')
    path.with_suffix('.json').write_text(json.dumps(summary,indent=2))
    if light:
        # Keep high-curvature skin and screen geometry intact even in the preview.
        keep=[p['name'] for p in data['parts'] if 'display' in p or p['name'].startswith(('forearm_crate_hug_pad_', 'forearm_outer_cortical_bone_', 'torso_front_rad_bezel_', 'torso_dorsal_inlet_ring_', 'touch_ui_','dg_dorsal_','dg_pitch_','dg_cuff_'))]
        build(path,path.with_name(path.stem+'_light.glb'),'v10_1',keep)
if __name__=='__main__':pack(Path(sys.argv[1]),Path(sys.argv[2]),len(sys.argv)<4)

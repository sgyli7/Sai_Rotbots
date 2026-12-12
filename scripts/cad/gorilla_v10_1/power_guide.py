"""Alternate guide clearances for service study, isolated from the installed power kit.
Never replaces the source manifest. Bottom sliding support and fore-stop remain intentional seats.
"""
from power_service import *
import itertools
from OCP.STEPControl import STEPControl_AsIs
from collections import Counter

def build():
    dest=OUT/'guide_candidate'
    dest.mkdir(parents=True,exist_ok=True)
    label='pelvis_instrument_channel'
    source=parent(label)
    orig_vol=props(source)[0]
    assert abs(orig_vol-OLDPART[label]['volume_mm3'])<0.003
    # The original channel is 4 mm per side with an independent 4.3 mm upper web.
    # No material added and the loaded bottom rail and the fore-stop remain.
    side=.8; roof=1.15
    pocket=box(-82.-side,82.+side,-132.,118.,1100.,1211.7+roof)
    alt=one(source.cut(pocket))
    assert alt.is_valid and common(alt,source)>0
    vol,com=props(alt)
    left=vol-common(alt,source)
    assert abs(left)<1.e-3
    path=dest/'pelvis_instrument_channel.step'
    bd.export_step(alt,path)
    r=one(bd.import_step(path));rv,rc=props(r)
    assert r.is_valid and np.isclose(rv,vol,atol=.01,rtol=1.e-6)
    assert np.linalg.norm(np.subtract(rc,com))<.01
    cover=bd.import_brep(H/'parts/power/power_lid.brep')
    lower=bd.import_brep(H/'parts/power/power_housing.brep')
    probes={}
    for x,z in [(0,0),(.1,0),(-.1,0),(0,.1),(0,-.1),(.750,1.),(-.750,1.),(.85,0.),(0,1.2)]:
        key=f'x{x:+.3f}_z{z:+.3f}'
        gauge=box(-82+x,82+x,-506,118,1100+z,1211.7+z)
        v=common(gauge,r)
        each={k:common(obj.translate((x,0,z)),r) for k,obj in [('shell',lower),('cover',cover)]}
        both={k:common(obj.translate((x,0,z)),source) for k,obj in [('shell',lower),('cover',cover)]}
        probes[key]=dict(x_mm=x,z_mm=z,whole_380mm_sweep_common_mm3=v,
                         installed_case_common_mm3=each,original_case_common_mm3=both)
        blocked=abs(x)>.8 or z>1.15 or z<0.
        assert (v>.0001)==blocked
    assert sum(probes['x+0.100_z+0.000']['installed_case_common_mm3'].values())<.0001
    assert probes['x+0.100_z+0.000']['original_case_common_mm3']['shell']>100.
    report=dict(status='unselected subtractive design witness only',existing_kit_hash=hashfile(H/'parts/power/index.json'),
       old_name=label,old_mass_kg=OLDPART[label]['mass_kg'],old_volume_mm3=orig_vol,unselected_mass_kg=vol*OLDPART[label]['mass_kg']/orig_vol,
       candidate_volume_mm3=vol,added_volume_mm3=left,step_sha256=hashfile(path),script=hashfile(Path(__file__)),
       candidate_com_mm=com,cold_reimport_volume_mm3=rv,side_relief_mm=side,roof_relief_mm=roof,minimum_unperforated_side_stock_mm=4-side,
       minimum_unperforated_roof_stock_mm=4.3-roof,probes=probes,
       limitations=['Original front stop and bottom runner remain nominal contact.', 'Side play needs positive retention against chatter. No preload, shock or thermal qualification.', 'New corner radii, machining access around windows and surface finish are unspecified.', 'Do not mix this witness into the signed CAD or mass export.'],
       release=False)
    dump(dest/'relief.json',report)
    print(report['old_mass_kg'],report['unselected_mass_kg'],len(probes))
if __name__=='__main__':build()

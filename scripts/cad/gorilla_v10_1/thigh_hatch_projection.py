"""Measure rear coverage and actual open area on the two alternate STL kits."""
import shapely
from thigh_hatch import *


def projection(path):
    part=trimesh.load(path)
    triangles=part.triangles[:,:,[0,2]]
    polys=shapely.polygons(triangles)
    return shapely.union_all(polys[shapely.area(polys)>1.e-11],grid_size=.0001)


def run():
    base=WORK/'plain'
    alt=H/'parts'/KEY
    neutral=json.loads((SOURCE/'manifest.json').read_text())
    rows={r['name']:r for r in neutral['parts']}
    report=dict(
        neutral_sha256=hashfile(SOURCE/'manifest.json'),
        closed_sha256=hashfile(base/'index.json'),
        vented_sha256=hashfile(alt/'index.json'),
        method='Union of all posed-neutral STL triangle footprints along local +Y. Compare the projected open area with the identical unvented rear panel. Exact footprint of board outer bounding rectangles. No flow rate or thermal validation.',
        sides={})
    for side in 'RL':
        file=f'thigh_hatch_{side}.stl'
        solid=projection(base/file)
        perforated=projection(alt/file)
        b=np.array([rows[f'legbus_card_{i}_{side}']['bbox_mm']for i in range(4)])
        targets=shapely.union_all([shapely.box(x[0,0],x[0,2],x[1,0],x[1,2])for x in b])
        assert trimesh.load(alt/file).bounds[1,1]<b[:,0,1].min()
        holes=solid.difference(perforated,grid_size=.0001)
        vents=[p for p in shapely.get_parts(holes)if p.area>1.]
        assert len(vents)==6,len(vents)
        area=sum(p.area for p in vents)
        remainder=targets.difference(perforated).area
        print(side,'open',area,'unprotected',remainder,'of',targets.area,flush=True)
        report['sides'][side]=dict(apertures=[p.area for p in vents],rear_slots_projected_area_mm2=area,
                                    board_bbox_area_mm2=targets.area,
                                    unshielded_bbox_area_mm2=remainder,
                                    lower_edge_of_slots_mm=min(p.bounds[1]for p in vents),
                                    highest_card_mm=b[:,1,2].max())
        assert remainder<.001
    dump(WORK/'projection.json',report)
if __name__=='__main__':run()

"""Re-use a pelvis view only if every displayed source, finish and pose agrees."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
from shutil import copyfile


def digest(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def compare(prior, target):
    old_dir = prior / 'pelvis_work/placed'
    dest = target / 'pelvis_work/placed'
    assert old_dir.resolve() != dest.resolve()
    receipt = json.loads((old_dir / 'views.json').read_bytes())
    assert receipt['posed_sha256'] == digest(prior / 'posed/manifest.json')
    names = set(receipt['posed_meshes'])
    assert names == set().union(*(v['visible'] for v in receipt['views'].values()))
    assert set(receipt['views']) == {'closed', 'release', 'drawer', 'top', 'cutaway'}

    def sources(folder):
        manifest = folder / 'posed/manifest.json'
        doc = json.loads(manifest.read_bytes())
        meta = doc['metadata']
        assert meta['hardware']['pelvis']['source'] == receipt['module_sha256']
        subset = {r['name']: r for r in doc['parts']
                  if r['subassembly'] in ('pelvis_energy', 'pelvic_energy', 'pelvis_monocoque')}
        assert set(subset) == names
        for n, row in subset.items():
            assert digest(manifest.parent / row['mesh_stl']) == receipt['posed_meshes'][n], n
        return subset, meta['stance']['world_transforms_mm']['root']

    assert sources(prior) == sources(target)
    dest.mkdir(exist_ok=True, parents=True)
    for label, item in receipt['views'].items():
        src, dst = old_dir / (label + '.png'), dest / (label + '.png')
        assert digest(src) == item['sha256']
        copyfile(src, dst)
        assert digest(dst) == item['sha256']
    receipt['verification'] = dict(
        rendered_manifest_sha256=receipt['posed_sha256'],
        rendered_views_sha256=digest(old_dir / 'views.json'),
        identical_meshes=len(names), identical_part_records=True, identical_root_pose=True,
        scope='Original renders reused after checking every selected mesh byte, manifest row, root transform and image. No full-body comparison.')
    receipt['posed_sha256'] = digest(target / 'posed/manifest.json')
    path = dest / 'views.json'
    path.write_text(json.dumps(receipt, indent=2, allow_nan=False) + '\n')
    print(len(names), 'identical records and posed STLs,', len(receipt['views']), 'verified views', digest(path))


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('prior', type=Path)
    parser.add_argument('target', type=Path)
    args = parser.parse_args()
    compare(args.prior, args.target)

"""Render selected scenes from gorilla_frame.blend. Run through Blender 4.0.2 or newer.

blender --background --disable-autoexec robots/gorilla_v0_2/cad/source/v10_frame/gorilla_frame.blend \
  --python-exit-code 1 --python scripts/models/render_gorilla_frame.py -- --scenes 1 2 3
"""
import argparse
from pathlib import Path
import sys

import bpy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--out", type=Path, default=Path("artifacts/gorilla_v0_2/frame_renders"))
    parser.add_argument("--samples", type=int, default=36)
    parser.add_argument("--percent", type=int, default=100)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if args.samples < 1 or not 1 <= args.percent <= 200:
        parser.error("Use positive sample count and a render percentage of 1 to 200.")
    scenes = {int(s.name[:2]): s for s in bpy.data.scenes if "view_id" in s}
    if set(scenes) != set(range(1, 12)) or not set(args.scenes) <= scenes.keys():
        parser.error("Load the V10 Frame file first and select scene numbers 1 to 11.")
    args.out.mkdir(exist_ok=True, parents=True)
    for index in args.scenes:
        scene = scenes[index]
        if scene.use_nodes and any(n.scene != scene for n in scene.node_tree.nodes if n.type == "R_LAYERS"):
            raise ValueError(f"{scene.name} refers to another scene in the compositor")
        scene.render.resolution_percentage = args.percent
        scene.cycles.samples = args.samples
        dest = args.out / f"{index:02d}_{scene['view_id']}.png"
        scene.render.filepath = str(dest.resolve())
        scene.render.use_stamp_filename = False
        bpy.ops.render.render(write_still=True, scene=scene.name)


if __name__ == "__main__":
    main()

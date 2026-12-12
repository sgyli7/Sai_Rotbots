"""Cycles studio for Gorilla V10 idle, in the CAD world frame (+Y forward).

blender.sh -b --factory-startup --python-exit-code 1 \
    --python scripts/models/render_gorilla_v10_idle.py -- \
    --cad-dir <assembly> --graphics <ink> --out <images> \
    --views side,hero,rear,front,dorsal,shoulder --samples 48 --cpu-only

For a fixed-scale side pair add --compare <old-assembly> --views compare.
Left is the earlier pose, right is the current pose. Use --compare-graphics
for marks registered to the earlier mesh. No CAD or marking files are edited.
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import _cycles
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_gorilla_v10 as base

STANDARD = ("side", "hero", "rear", "front", "dorsal", "shoulder")
DETAILS = {
    # Locked framing in the forward stance for a true before / after.
    'hip': ((0,.0,1.235),(.82,6.20,.95),.71),
    'chain': ((.625,-.073,1.537),(2.5,6.15,.85),1.49),
    'ankle': ((.400,.077,.211),(3.8,1.58,1.25),.498),
    'outer': ((.400,.106,.443),(3.75,1.24,.85),1.04),
    'arm': ((.673,-.071,1.400),(3.45,2.24,.80),.960),
    'crank': ((.4,.046,.179),(3.6,-1.34,.66),.390),
}
VIEWS = set(DETAILS) | set(base.VIEWS) | set(STANDARD) | {"compare"}
FINISH = {
    **base.FINISH,
    "graphic_chalk_white": (0.04, 0.30, 0.28),
    "graphic_dark_graphite": (0.37, 0.35, 0.11),
    "graphic_obsidian": (0.16, 0.38, 0.1),
}


def read(folder):
    data = json.loads((folder / "manifest.json").read_text())
    if data["units"] != "mm":
        raise ValueError(f"{folder} is not in world millimetres")
    return data


def load(folder, graphics, palette=None):
    data = read(folder)
    hosts = {p["name"]: p for p in data["parts"]}
    if len(hosts) != data["summary"]["part_count"]:
        raise ValueError("Incomplete CAD manifest")
    layers = [(folder, data["parts"], False)]
    if graphics:
        marks = read(graphics)["parts"]
        for mark in marks:
            if "host" in mark:
                path = folder / hosts[mark["host"]]["mesh_stl"]
                if (
                    mark.get("host_sha256")
                    and hashlib.sha256(path.read_bytes()).hexdigest()
                    != mark["host_sha256"]
                ):
                    raise ValueError(f"Incorrect ink pose on {mark['host']}")
        layers.append((graphics, marks, True))
    objects, mats, vertices = {}, {}, []
    for root, parts, is_ink in layers:
        for part in parts:
            path = root / part["mesh_stl"]
            if not path.is_file():
                raise FileNotFoundError(path)
            bpy.ops.wm.stl_import(filepath=str(path), global_scale=0.001)
            obj = bpy.context.active_object
            name = part["name"]
            obj.name = name
            mesh = obj.data
            if not is_ink:
                mesh.polygons.foreach_set(
                    "use_smooth", np.ones(len(mesh.polygons), dtype=bool)
                )
                if hasattr(mesh, "set_sharp_from_angle"):
                    mesh.set_sharp_from_angle(angle=math.radians(24))
                else:
                    mesh.use_auto_smooth = True
                    mesh.auto_smooth_angle = math.radians(24)
                xyz = np.empty(3 * len(mesh.vertices), dtype=np.float32)
                mesh.vertices.foreach_get("co", xyz)
                m = np.asarray(obj.matrix_world, dtype=np.float32)
                vertices.append(xyz.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
            else:
                obj.visible_shadow = False
            # Reuse the new part's actual swatch on its namesake in the old pose.
            entry = palette.get(name, part) if palette and not is_ink else part
            key, swatch = entry["material"], tuple(entry["rgba"][:3])
            if (key, swatch) not in mats:
                rgb = [
                    v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                    for v in swatch
                ]
                finish = (
                    (0, 0.39, 0.03) if is_ink else FINISH.get(key, (0.13, 0.32, 0.20))
                )
                radius = (
                    0
                    if is_ink
                    else (0.00028 if finish[0] > 0.7 or finish[1] < 0.1 else 0.00065)
                )
                mats[key, swatch] = base.material(key, rgb, finish, radius)
            mesh.materials.append(mats[key, swatch])
            objects[name] = (obj, part)
    points = np.concatenate(vertices)
    for limit, fn in (("min", np.min), ("max", np.max)):
        error = np.abs(fn(points, axis=0) * 1000 - data["summary"][f"bbox_{limit}_mm"])
        if error.max() > 2:
            raise ValueError(f"CAD bounds disagree: {error}")
    print(
        "Imported",
        folder,
        len(hosts),
        "parts and",
        len(objects) - len(hosts),
        "markings",
        flush=True,
    )
    return objects, points, hosts


def light_stage(scene, floor):
    # Keep the original sweep geometry. A wide neutral silk and two narrow
    # edge lights maintain separation between porcelain and dark metal.
    rig = base.studio(scene, floor)
    stage = bpy.data.objects["sweep"]
    stage.data.materials[0] = base.material(
        "seamless", (0.135, 0.148, 0.166), (0, 0.86, 0), 0
    )
    for name, energy, color in [
        ("key", 390, (1, 0.983, 0.95)),
        ("fill", 128, (0.97, 0.985, 1)),
        ("strip", 310, (0.90, 0.95, 1)),
        ("edge", 136, (1, 0.98, 0.95)),
        ("top", 130, (1, 1, 1)),
        ("wash", 91, (0.96, 0.98, 1)),
    ]:
        light = bpy.data.objects[name].data
        light.energy = energy
        light.color = color
    return rig


def camera_for(scene, points, view, percent, hosts):
    if view in DETAILS:
        pos,offset,scale=DETAILS[view]
        cam=scene.camera
        cam.data.type="ORTHO"
        cam.data.ortho_scale=scale
        cam.data.shift_x=cam.data.shift_y=0
        cam.location=Vector(pos)+Vector(offset)
        cam.rotation_euler=(Vector(pos)-cam.location).to_track_quat("-Z","Y").to_euler()
        scene.render.resolution_y=round(1520*percent/100)
        scene.render.resolution_x=round((1860 if view in ('ankle','crank') else 1150)*percent/100)
        scene.render.resolution_percentage=100
        return -math.atan2(offset[0],offset[1])
    if view in ("pack","cells"):
        cam=scene.camera
        lens=cam.data
        lens.type="ORTHO"
        lens.ortho_scale=.745
        lens.shift_x=lens.shift_y=0
        target=Vector((0,-.05,1.077))
        offset=(4.6,-4.95,2.1) if view=="pack" else (5.8,-2.5,2.15)
        cam.location=target+Vector(offset)
        cam.rotation_euler=(target-cam.location).to_track_quat("-Z","Y").to_euler()
        scene.render.resolution_x=round(1600*percent/100)
        scene.render.resolution_y=round(1250*percent/100)
        scene.render.resolution_percentage=100
        return -math.atan2(offset[0],offset[1])
    if view not in STANDARD + ("profile", "compare"):
        return base.compose(scene, points, view, percent)
    cam = scene.camera
    lens = cam.data
    lens.shift_x = lens.shift_y = 0
    low, high = map(Vector, (points.min(axis=0), points.max(axis=0)))
    target = (low + high) * 0.5
    lens.type = "ORTHO"
    width, height = 1660, 1920
    if view in ("side", "profile", "compare"):
        # Looking along +X. Camera right is world -Y and the nose faces left.
        offset = (-7, 0, 0.21)
        width = 1220
    elif view == "front":
        offset = (0, 7, 0.21)
    elif view == "dorsal":
        offset = (0, -7, 0.21)
    else:
        lens.type = "PERSP"
        width = 1610
        if view == "hero":
            offset = (4.25, 6.35, 1.18)
        elif view == "rear":
            lens.type = "ORTHO"
            offset = (5.86, -4.03, 0.31)
        else:
            width, height = 1880, 1330
            bounds = np.array(hosts["shoulder_roll_arch_R"]["bbox_mm"])
            target = Vector(bounds.mean(axis=0) * 0.001) + Vector(
                (-0.078, 0.025, -0.03)
            )
            offset = (1.69, 1.60, 0.63)
            lens.lens = 110
    cam.location = target + Vector(offset)
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    if view != "shoulder":
        rotation = np.asarray(cam.rotation_euler.to_matrix(), dtype=np.float32)
        coords = (points - np.array(cam.location, dtype=np.float32)) @ rotation
        uv = coords[:, :2]
        if lens.type == "PERSP":
            uv = uv / -coords[:, 2:]
        a, b = uv.min(axis=0), uv.max(axis=0)
        span = max((b[0] - a[0]) * height / width, b[1] - a[1]) / 0.90
        if lens.type == "PERSP":
            lens.lens = lens.sensor_height / span
        else:
            lens.ortho_scale = span
        lens.shift_x, lens.shift_y = (a + b) / 2 / span
    scene.render.resolution_x = round(width * percent / 100)
    scene.render.resolution_y = round(height * percent / 100)
    scene.render.resolution_percentage = 100
    return -math.atan2(offset[0], offset[1])


def render(scene, rig, points, hosts, view, args, suffix=""):
    rig.rotation_euler.z = camera_for(scene, points, view, args.percent, hosts)
    path = args.out.resolve() / f"{view}{suffix}.png"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return path


def compare(scene, rig, current, args):
    from PIL import Image

    new, points, hosts = current
    old, prior, _ = load(args.compare.resolve(), args.compare_graphics, hosts)
    union = np.concatenate([points, prior])
    images = []
    for is_new, label in ((False, "_old"), (True, "_idle")):
        for obj, _ in new.values():
            obj.hide_render = not is_new
        for obj, _ in old.values():
            obj.hide_render = is_new
        path = render(scene, rig, union, hosts, "compare", args, label)
        images.append(Image.open(path).convert("RGB"))
    w, h = images[0].size
    pair = Image.new("RGB", (2 * w, h))
    pair.paste(images[0])
    pair.paste(images[1], (w, 0))
    pair.save(args.out / "compare.png")
    camera = scene.camera
    (args.out / "compare.json").write_text(
        json.dumps(
            {
                "left": str(args.compare.resolve()),
                "right": str(args.cad_dir.resolve()),
                "common_swatch_parts": len(set(hosts).intersection(old)),
                "camera_m": list(camera.location),
                "ortho_height_m": camera.data.ortho_scale,
                "mm_per_pixel": camera.data.ortho_scale * 1000 / h,
                "old_floor_mm": float(prior[:, 2].min()) * 1000,
                "new_floor_mm": float(points[:, 2].min()) * 1000,
            },
            indent=2,
        )
        + "\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cad-dir", "out", "graphics", "compare", "compare-graphics"):
        parser.add_argument("--" + name, type=Path, required=name in ("cad-dir", "out"))
    parser.add_argument("--views", default=",".join(STANDARD))
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--percent", type=int, default=100)
    parser.add_argument(
        "--cpu-only", action="store_true", help="Cycles always runs on CPU"
    )
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    views = args.views.split(",")
    if set(views) - VIEWS or args.samples < 1 or args.percent < 1:
        parser.error(
            f"Choose from {sorted(VIEWS)} and use positive samples and percent"
        )
    if "compare" in views and not args.compare:
        parser.error("compare requires --compare <earlier CAD directory>")
    args.out.mkdir(exist_ok=True, parents=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.012
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.sample_clamp_indirect = 1.6
    scene.cycles.sample_clamp_direct = 12
    scene.cycles.use_denoising = _cycles.with_openimagedenoise
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.87
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.world = bpy.data.worlds.new("neutral")
    scene.world.color = (0.125, 0.13, 0.14)
    if not scene.cycles.use_denoising:
        base.edge_denoise(scene)
    current = load(args.cad_dir.resolve(), args.graphics)
    objects, points, hosts = current
    rig = light_stage(scene, float(points[:, 2].min()))
    lens = bpy.data.cameras.new("camera")
    lens.sensor_fit = "VERTICAL"
    lens.sensor_height = 36
    scene.camera = bpy.data.objects.new("camera", lens)
    scene.collection.objects.link(scene.camera)
    for view in views:
        if view == "compare":
            continue
        for name, (obj, part) in objects.items():
            obj.hide_render = False
            if view in ("cells", "pack"):
                obj.hide_render = not name.startswith(("pelvis_", "hip_yaw_drum_")) or (
                    view == "cells"
                    and name.startswith(
                        (
                            "pelvis_sacral_casting",
                            "pelvis_sacral_vent",
                            "pelvis_sacral_skid",
                            "pelvis_sacral_canopy",
                            "pelvis_sacral_release",
                            "pelvis_sacral_roll_guard",
                            "pelvis_sacral_retainer",
                            "pelvis_compute_crown",
                            "pelvis_compute_carrier_R",
                            "pelvis_compute_bezel",
                            "pelvis_compute_screen",
                            "pelvis_avionics_chin",
                            "pelvis_avionics_web_R",
                            "pelvis_sacral_keel_R",
                            "pelvis_compute_intake",
                            "pelvis_rear_compute_shroud",
                        )
                    )
                )
            elif view == "interior":
                obj.hide_render = name.startswith("ink_") or part["subassembly"].startswith(
                    "arm_"
                ) or name.startswith(
                    (
                        "torso_crown",
                        "torso_hatch_land",
                        "torso_avionics_sidewall_R",
                        "torso_sternum",
                        "torso_thermal_bulkhead",
                        "torso_prow_return",
                        "torso_intake_longeron_R",
                    )
                )
        render(scene, rig, points, hosts, view, args)
    if "compare" in views:
        compare(scene, rig, current, args)


if __name__ == "__main__":
    main()

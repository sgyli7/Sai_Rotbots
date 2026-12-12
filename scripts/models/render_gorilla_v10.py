"""Render Gorilla CAD with Cycles on CPU. +Y forward, Z up, STL in mm.

blender.sh -b --factory-startup --python-exit-code 1 \
    --python scripts/models/render_gorilla_v10.py -- \
    --cad-dir <assembly> --out <images> --views hero,chest,leg,rear --samples 48 --cpu-only
"""

import argparse
import json
import math
import sys
from pathlib import Path

import _cycles
import bpy
import numpy as np
from mathutils import Matrix, Vector

# Metallic, roughness, coat. Colour comes from the assembly's own sRGB swatches.
FINISH = {
    "graphic_chalk_white": (0.06, 0.28, 0.32),
    "graphic_slate_grey": (0.41, 0.31, 0.18),
    "graphic_dark_graphite": (0.64, 0.31, 0.10),
    "graphic_obsidian": (0.20, 0.33, 0.14),
    "gorilla_amber_accent": (0.3, 0.23, 0.28),
    "titanium_satin": (0.88, 0.28, 0.04),
    "chrome_shaft": (0.98, 0.115, 0.03),
    "steel_fastener": (0.92, 0.22, 0.04),
    "bronze_bushing": (0.9, 0.27, 0.05),
    "copper_conduit": (0.8, 0.26, 0.1),
    "actuator_core": (0.74, 0.3, 0.06),
    "gunmetal_frame": (0.76, 0.29, 0.05),
    "radiator_fin_core": (0.79, 0.36, 0),
    "rubber_grip_pad": (0, 0.75, 0),
    "optical_lens_glass": (0.04, 0.045, 0.92),
}
VIEWS = (
    "hero",
    "chest",
    "leg",
    "rear",
    "interior",
    "front",
    "profile",
    "dorsal",
    "wrist",
    "side",
    "pelvis",
    "cells",
    "pack",
)


def material(name, rgb, finish, bevel):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    for channel, value in zip(("Metallic", "Roughness", "Coat Weight"), finish):
        bsdf.inputs[channel].default_value = value
    bsdf.inputs["Coat Roughness"].default_value = max(0.04, finish[1] * 0.55)
    if bevel:
        # Normal-only edge glint. No geometry modifiers or added robot parts.
        edge = tree.nodes.new("ShaderNodeBevel")
        edge.samples = 3
        edge.inputs["Radius"].default_value = bevel
        tree.links.new(edge.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def import_cad(folder):
    data = json.loads((folder / "manifest.json").read_text())
    if data["units"] != "mm" or len(data["parts"]) != data["summary"]["part_count"]:
        raise ValueError("Expected complete millimetre assembly")
    materials, vertices = {}, []
    for part in data["parts"]:
        path = folder / part["mesh_stl"]
        if not path.is_file():
            raise FileNotFoundError(path)
        bpy.ops.wm.stl_import(filepath=str(path), global_scale=0.001)
        obj = bpy.context.active_object
        obj.name = part["name"]
        mesh = obj.data
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
        if hasattr(mesh, "set_sharp_from_angle"):
            mesh.set_sharp_from_angle(angle=math.radians(24))
        else:
            mesh.use_auto_smooth = True
            mesh.auto_smooth_angle = math.radians(24)
        key = part["material"]
        swatch = tuple(part["rgba"][:3])
        if (key, swatch) not in materials:
            rgb = [
                v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                for v in swatch
            ]
            finish = FINISH.get(key, (0.12, 0.27, 0.22))
            bevel = 0.00032 if finish[0] > 0.7 or finish[1] < 0.1 else 0.00075
            materials[key, swatch] = material(key, rgb, finish, bevel)
        mesh.materials.append(materials[key, swatch])
        xyz = np.empty(3 * len(mesh.vertices), dtype=np.float32)
        mesh.vertices.foreach_get("co", xyz)
        matrix = np.asarray(obj.matrix_world, dtype=np.float32)
        vertices.append(xyz.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3])
    points = np.concatenate(vertices)
    for limit, fn in (("min", np.min), ("max", np.max)):
        error = np.abs(fn(points, axis=0) * 1000 - data["summary"][f"bbox_{limit}_mm"])
        if error.max() > 2:
            raise ValueError(f"STL and assembly bounds disagree in mm: {error}")
    print(f"Imported {len(vertices)} parts from {folder}", flush=True)
    return points


def studio(scene, floor):
    # The entire seamless sweep and all light shapers rotate with the camera.
    rig = bpy.data.objects.new("studio", None)
    scene.collection.objects.link(rig)
    rig.location.z = floor - 0.0001
    profile = [(10, 0), (-1.9, 0)]
    for angle in np.linspace(0, math.pi / 2, 49)[1:]:
        profile.append((-1.9 - 2 * math.sin(angle), 2 * (1 - math.cos(angle))))
    profile.append((-3.9, 10))
    sweep = bpy.data.meshes.new("cyclorama")
    sweep.from_pydata(
        [(x, y, z) for y, z in profile for x in (-12, 12)],
        [],
        [(i, i + 2, i + 3, i + 1) for i in range(0, len(profile) * 2 - 2, 2)],
    )
    sweep.polygons.foreach_set("use_smooth", [True] * len(sweep.polygons))
    sweep.materials.append(material("charcoal", (0.021, 0.024, 0.027), (0, 0.75, 0), 0))
    background = bpy.data.objects.new("sweep", sweep)
    background.parent = rig
    scene.collection.objects.link(background)

    def softbox(name, pos, target, power, width, height, color=(1, 1, 1)):
        light = bpy.data.lights.new(name, "AREA")
        light.shape = "RECTANGLE"
        light.size, light.size_y = width, height
        light.energy, light.color = power, color
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.parent = rig
        obj.location = pos
        obj.rotation_euler = (
            (Vector(target) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
        )

    softbox("key", (2.75, 2.05, 4.1), (0, 0, 1.3), 335, 2.1, 3.2, (1, 0.968, 0.925))
    softbox("top", (0, -0.45, 4.0), (0, 0, 1), 125, 3.2, 0.65)
    softbox("fill", (-2.4, 2.9, 1.65), (0, 0, 1.2), 95, 1.5, 3.2)
    softbox("strip", (-1.85, -1.6, 2.15), (0, 0, 1.45), 250, 0.5, 3.2, (0.92, 0.966, 1))
    softbox("edge", (2.3, -1.1, 1.35), (0, 0, 1.15), 105, 0.38, 2.65)
    softbox("wash", (0.95, -1.7, 1.85), (0.95, -3.9, 1.55), 190, 2.5, 1.8)
    return rig


def compose(scene, points, view, percent):
    camera = scene.camera
    lens = camera.data
    low, high = map(Vector, (points.min(axis=0), points.max(axis=0)))
    center = (low + high) / 2
    scale = (high.z - low.z) / 2.2644
    lens.shift_x = lens.shift_y = 0
    lens.type = "PERSP"
    if view in ("profile", "dorsal", "front"):
        width, height = (1230, 1860) if view == "profile" else (1600, 1860)
        lens.type = "ORTHO"
        lens.ortho_scale = (high.z - low.z) * 1.10
        offset = (
            (6, 0, 0) if view == "profile" else (0, 6 if view == "front" else -6, 0)
        )
        camera.location = center + Vector(offset)
        camera.rotation_euler = (
            (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        )
    elif view in ("hero", "rear"):
        width, height = 1440, 1800
        offset = (3.38, 6.70, 1.34) if view == "hero" else (-4.2, -2.46, 1.19)
        camera.location = center + Vector(offset) * scale
        camera.rotation_euler = (
            (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        )
        # Fit actual projected vertices, including near foot and far shoulder.
        rotation = np.asarray(camera.rotation_euler.to_matrix(), dtype=np.float32)
        local = (points - np.array(camera.location, dtype=np.float32)) @ rotation
        uv = local[:, :2] / -local[:, 2:]
        a, b = uv.min(axis=0), uv.max(axis=0)
        factor = 0.91 / max((b[0] - a[0]) * height / width, b[1] - a[1])
        lens.lens = lens.sensor_height * factor
        lens.shift_x, lens.shift_y = (a + b) * (0.5 * factor)
    else:
        width, height = 1800, 1260
        if view == "interior":
            aim, offset, focal, roll = (0.045, 0.05, 0.710), (1.21, 1.49, 1.95), 90, 0
        elif view == "side":
            aim, offset, focal, roll = (0.02, -0.02, 0.724), (3.15, 0.0, 0.03), 103, 0
        elif view == "wrist":
            aim, offset, focal, roll = (0.70, 0.17, 0.036), (1.75, 0.86, 0.32), 83, 0
        elif view in ("cells", "pack"):
            aim, offset, focal, roll = (
                (-0.03, -0.19, 0.084),
                (1.11, -1.69, 0.485),
                132,
                0,
            )
        elif view == "pelvis":
            aim, offset, focal, roll = (0, -0.17, 0.085), (1.32, -1.92, 0.4), 91, 0
        elif view == "chest":
            aim, offset, focal, roll = (0.0, 0.095, 0.680), (1.50, 2.65, 1.27), 82, 0
        else:
            aim, offset, focal, roll = (0.415, -0.10, -0.5), (1.55, -0.87, -0.28), 83, 9
        target = center + Vector(aim) * scale
        camera.location = target + Vector(offset) * scale
        direction = (target - camera.location).to_track_quat("-Z", "Y").to_matrix()
        camera.rotation_euler = (
            direction @ Matrix.Rotation(math.radians(roll), 3, "Z")
        ).to_euler()
        lens.lens = focal
    scene.render.resolution_x = round(width * percent / 100)
    scene.render.resolution_y = round(height * percent / 100)
    scene.render.resolution_percentage = 100
    return -math.atan2(offset[0], offset[1])


def edge_denoise(scene):
    # The local ARM Blender has no OIDN. Filter only across similar surfaces,
    # using the (noise-free) material and normal passes to preserve part edges.
    scene.use_nodes = True
    layer = scene.view_layers[0]
    layer.use_pass_normal = True
    layer.use_pass_diffuse_color = True
    layer.use_pass_glossy_color = True
    tree = scene.node_tree
    source = tree.nodes["Render Layers"].outputs

    def add(a, b, weight):
        node = tree.nodes.new("CompositorNodeMixRGB")
        node.blend_type = "ADD"
        node.inputs[0].default_value = weight
        tree.links.new(a, node.inputs[1])
        tree.links.new(b, node.inputs[2])
        return node.outputs[0]

    base = add(source["DiffCol"], source["GlossCol"], 1)
    guide = add(base, source["Normal"], 0.5)
    blur = tree.nodes.new("CompositorNodeBilateralblur")
    blur.iterations = 1
    blur.sigma_color = 0.16
    blur.sigma_space = 2.5
    tree.links.new(source["Image"], blur.inputs[0])
    tree.links.new(guide, blur.inputs[1])
    tree.links.new(blur.outputs[0], tree.nodes["Composite"].inputs["Image"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cad-dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--views", default=",".join(VIEWS))
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--percent", type=int, default=100)
    parser.add_argument("--cpu-only", action="store_true", help="CPU is always used")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    views = args.views.split(",")
    if set(views) - set(VIEWS) or args.samples < 1 or args.percent < 1:
        parser.error("Use hero,chest,leg,rear and positive samples and percent")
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
    scene.cycles.sample_clamp_direct = 12.0
    scene.cycles.use_denoising = _cycles.with_openimagedenoise
    scene.view_settings.exposure = -0.8
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.world = bpy.data.worlds.new("neutral")
    scene.world.color = (0.14, 0.14, 0.14)
    if not scene.cycles.use_denoising:
        edge_denoise(scene)
    points = import_cad(args.cad_dir.resolve())
    rig = studio(scene, float(points[:, 2].min()))
    lens = bpy.data.cameras.new("camera")
    lens.sensor_fit = "VERTICAL"
    lens.sensor_height = 36
    scene.camera = bpy.data.objects.new("camera", lens)
    scene.collection.objects.link(scene.camera)
    # Remove the accessible panels in the service view, leaving both side
    # air passages in place and the original optics in their exact locations.
    opened = {
        p["name"]
        for p in json.loads((args.cad_dir / "manifest.json").read_text())["parts"]
        if p["name"].startswith(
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
        or p["subassembly"].startswith("arm_")
    }
    robot_names = {
        p["name"]
        for p in json.loads((args.cad_dir / "manifest.json").read_text())["parts"]
    }
    for view in views:
        for obj in bpy.context.scene.objects:
            if obj.name not in robot_names:
                continue
            obj.hide_render = False
            if view in ("cells", "pack"):
                obj.hide_render = not obj.name.startswith(("pelvis_", "hip_yaw_drum_"))
                if view == "cells" and obj.name.startswith(
                    (
                        "pelvis_sacral_casting",
                        "pelvis_sacral_vent",
                        "pelvis_sacral_skid",
                        "pelvis_sacral_canopy",
                        "pelvis_sacral_release",
                        "pelvis_sacral_roll_guard",
                        "pelvis_sacral_retainer",
                    )
                ):
                    obj.hide_render = True
            elif obj.name in opened:
                obj.hide_render = view == "interior" or (
                    view == "side" and not obj.name.startswith("torso_")
                )
        if view in ("cells", "pack"):
            (args.out / (view + "_shown.json")).write_text(
                json.dumps(
                    sorted(
                        ob.name
                        for ob in scene.objects
                        if ob.name in robot_names and not ob.hide_render
                    ),
                    indent=2,
                )
            )
        if view == "interior":
            (args.out / "removed_for_access.json").write_text(
                json.dumps(sorted(opened), indent=2)
            )
        rig.rotation_euler.z = compose(scene, points, view, args.percent)
        scene.render.filepath = str(args.out.resolve() / f"{view}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()

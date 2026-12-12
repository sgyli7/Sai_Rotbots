"""Render three two-tone finishes on registered R3 geometry using Blender 4.0.

Run in background with --python-exit-code 2 and --out <path> --rsvg <rsvg-convert>.
Paint uses original CAD coordinates. No additional mesh or
camera-dependent projection is used. Cream is inherited by the publisher.
"""

import argparse
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "artifacts/goose_v0_2/v03_r3_280_form_func_001/closeout"
CONFIG = ROOT / "robots/goose_v0_2/configs/goose_v03r3_graphic_finishes.json"
STUDIO = BASE / "appearance/render_studio.py"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def label(x, y, size, content, fill, tracking=0):
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-family="DejaVu Sans" '
        f'font-size="{size}" letter-spacing="{tracking}" font-weight="bold">{content}</text>'
    )


def wing(x, y, s, color):
    # Three swept feathers repeat the angle of the beak.
    return (
        f'<g transform="translate({x} {y}) scale({s})" fill="{color}">'
        '<path d="M-12 -8H13L9 -4H-7ZM-6 -2H8L4 2H-1ZM0 4H3L1.5 6Z"/></g>'
    )


def artwork(t):
    base, top, under, line, mark, ink = [
        t[k] for k in ("shell", "crown", "heel", "stripe", "key", "ink")
    ]
    # Local x spans a full turn at the equator. The rear wrap seam sits at +/- pi.
    body = [
        f'<rect width="760" height="230" fill="{base}"/>',
        f'<path d="M0 0H760V62H565L539 72H221L195 62H0Z" fill="{top}"/>',
        f'<path d="M0 55H194L221 64H539L566 55H760V64H567L540 73H220L193 64H0Z" fill="{under}"/>',
        f'<path d="M0 59H194L220 68H540L566 59H760" fill="none" stroke="{line}" stroke-width="2.8"/>',
        f'<path d="M0 95H78L106 118H185L260 179H500L575 118H654L682 95H760V230H0Z" fill="{under}"/>',
        f'<path d="M0 98H75L104 122H184L252 178H508L576 122H656L685 98H760" stroke="{line}" fill="none" stroke-width="1.2"/>',
    ]
    for sign in (-1, 1):
        # A small shoulder signature, just behind each hip. The front stays unmarked.
        # Set the entire mark back from the vertical shell split, compensating
        # for the wider angular projection close to the tail.
        center = 380 + sign * 289
        body.append(f'<g transform="translate({center} 0) scale(.80 1)">')
        body.extend(
            [
                label(-43, 87, 13, "SAI", ink, 1.15),
                label(-10, 86.5, 6.6, "ROBOTICS", ink, 0.26),
                f'<path d="M-43 92h75" stroke="{ink}" stroke-width="1"/>',
                f'<path d="M-43 96h26v5h-26Z" fill="{mark}"/>',
            ]
        )
        for j in range(3):
            body.append(f'<path d="M{38 + 7 * j} 78h4l-6 14h-4Z" fill="{line}"/>')
        body.append("</g>")
        for j in range(9):
            b = 380 + sign * (108 + 4 * j)
            body.append(
                f'<rect x="{b}" y="{54 if j % 4 else 50}" width="1.45" height="{6 if j % 4 else 10}" fill="{under}"/>'
            )
    # Artwork on paired cap faces is expressed in each side's reading direction.
    cap = [
        f'<rect width="80" height="80" fill="{base}"/>',
        f'<circle cx="40" cy="40" r="31.5" stroke="{under}" stroke-width="2" fill="none"/>',
        f'<path d="M9 34A31.5 31.5 0 0 1 61 16" stroke="{line}" stroke-width="4" fill="none"/>',
        f'<path d="M63 18L67 23" stroke="{mark}" stroke-width="4"/>',
        wing(40, 40, 1.04, ink),
    ]
    shoe = [
        f'<rect width="190" height="80" fill="{t["foot"]}"/>',
        f'<path d="M0 0H69L28 61H0Z M0 61H190V80H0Z" fill="{t["heel"]}"/>',
        f'<path d="M67 0h8L37 56h-8Z" fill="{mark}"/>',
        f'<path d="M0 55H190V58H0Z" fill="{line}"/>',
        f'<path d="M95 37h30l-5 7H90ZM129 37h6l-5 7h-6Z" fill="{line}"/>',
    ]
    return {
        "body": (760, 230, body),
        "cap": (80, 80, cap),
        "shoe": (190, 80, shoe),
    }


def maps(theme, dest, converter):
    dest.mkdir(exist_ok=True, parents=True)
    files = {}
    for role, (w, h, items) in artwork(theme).items():
        scale = 6 if role == "body" else 10
        f = dest / (role + ".svg")
        f.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * scale}" height="{h * scale}" '
            f'viewBox="0 0 {w} {h}">' + "".join(items) + "</svg>"
        )
        files[role] = f.with_suffix(".png")
        subprocess.run([converter, "-o", str(files[role]), str(f)], check=True)
    return files


def print_surface(material, image, kind, owner):
    # Object coordinates are CAD metres. Invert only the reading direction
    # on the mirrored cap, never the glyph texture itself.
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    xyz = nodes.new("ShaderNodeSeparateXYZ")
    links.new(nodes.new("ShaderNodeTexCoord").outputs["Object"], xyz.inputs[0])
    x, y, z = xyz.outputs

    def connect(v, dest):
        if isinstance(v, (float, int)):
            dest.default_value = v
        else:
            links.new(v, dest)

    def mathnode(op, *values):
        n = nodes.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate(values):
            connect(v, n.inputs[i])
        return n.outputs[0]

    def scale(u, factor, constant):
        return mathnode("MULTIPLY_ADD", u, factor, constant)

    if kind == "body":
        angle = mathnode("ARCTAN2", y, scale(x, 1, 0.030))
        u, v = scale(angle, 0.5 / math.pi, 0.5), scale(z, 1000 / 230, -235 / 230)
    elif kind == "cap":
        sign = -1 if owner.startswith("left") else 1
        u, v = (
            scale(x, sign / 0.080, 0.5 + sign * 17.175 / 80),
            scale(z, 1 / 0.080, 0.5 - 216.325 / 80),
        )
    elif kind == "shoe":
        u, v = scale(x, 1 / 0.190, 45 / 190), scale(z, 1 / 0.080, 11 / 80)
    else:
        raise ValueError(kind)
    uv = nodes.new("ShaderNodeCombineXYZ")
    connect(u, uv.inputs[0])
    connect(v, uv.inputs[1])
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(image), check_existing=True)
    tex.extension = "EXTEND"
    links.new(uv.outputs[0], tex.inputs[0])
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])


def load_plan():
    config = read(CONFIG)
    if digest(STUDIO) != config["studio_sha256"]:
        raise ValueError("Unexpected studio renderer")
    studio = module("studio", STUDIO)
    orig = BASE / "b_release/appearance/final_render_plan.json"
    plan = module(
        "cmf", ROOT / "scripts/models/prepare_goose_v03r3_showcase.py"
    ).prepare(orig)
    frozen = read(ROOT / config["base_receipt"])
    bindings = plan["sources"]
    for k in ("step", "register", "mci"):
        if bindings[k]["sha256"] != frozen["frozen_cad"][k + "_sha256"]:
            raise ValueError("CAD and showcase refer to different revisions")
    serial = (json.dumps(plan, ensure_ascii=False, indent=2) + "\n").encode()
    if (
        hashlib.sha256(serial).hexdigest() != config["registered_plan_sha256"]
        or plan["meshes"]["sha256"] != config["geometry_sha256"]
        or plan["palette"]["sha256"] != config["palette_005_sha256"]
    ):
        raise ValueError("Review mesh or paint-role plan changed")
    return config, plan, studio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rsvg", default="rsvg-convert")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--theme", action="append")
    parser.add_argument("--view", action="append")
    parser.add_argument("--pose", action="append")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    out = args.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    config, plan, studio = load_plan()
    shader = studio.factory_shader(plan)
    palette = read(studio.checked(plan["palette"]))
    stock = palette["common_materials"] | next(
        s["materials"] for s in palette["schemes"] if s["id"] == "cream"
    )
    scene, cam, ground, _, device = studio.scene_setup(
        args.width, args.samples, "CPU", 10, "EEVEE"
    )
    ground.data.materials.append(
        studio.make_material(
            "Studio",
            {"linear_rgb": [0.63, 0.65, 0.69], "roughness": 0.65, "metallic": 0},
            shader,
        )
    )
    objects = []
    with np.load(studio.checked(plan["meshes"]), allow_pickle=False) as arrays:
        for i in plan["objects"]:
            key = i["mesh"]
            mesh = bpy.data.meshes.new(key)
            mesh.from_pydata(
                arrays[key + "_vertices"].tolist(),
                [],
                arrays[key + "_triangles"].tolist(),
            )
            mesh.polygons.foreach_set(
                "use_smooth", np.ones(len(mesh.polygons), dtype=bool)
            )
            mesh.update()
            obj = bpy.data.objects.new(key, mesh)
            scene.collection.objects.link(obj)
            objects.append((obj, i))
    report = {
        "config_sha256": digest(CONFIG),
        "script_sha256": digest(__file__),
        "plan_sha256": config["registered_plan_sha256"],
        "mesh_sha256": plan["meshes"]["sha256"],
        "sources": read(ROOT / config["base_receipt"])["frozen_cad"],
        "engine": device,
        "blender": bpy.app.version_string,
        "width": args.width,
        "samples": args.samples,
        "themes": {},
        "images": [],
    }
    for t in config["schemes"]:
        if t["id"] == "cream" or (args.theme and t["id"] not in args.theme):
            continue
        binding = {}
        graphics = maps(t, out / "graphics" / t["id"], args.rsvg)
        for obj, i in objects:
            r, owner = i["role"], i["owner"]
            zone = {
                "shell": "shell",
                "torso_shell": "shell",
                "accent": "bill",
                "eye_ring": "ring",
                "charcoal_shin": "shin",
                "sole_accent": "sole",
            }.get(r)
            texture = None
            if r == "torso_shell":
                texture = "body"
            elif r == "shell" and owner == "head_roll":
                zone = "head"
            elif r == "shell" and owner.endswith("knee_pitch"):
                texture = "cap"
            elif r == "accent" and owner.endswith("ankle_roll"):
                texture, zone = "shoe", "foot"
            elif r == "shell" and owner in ("neck_pitch", "neck_yaw"):
                zone = "crown"
            if zone:
                painted = zone in ("shell", "crown", "head")
                spec = {
                    "srgb_hex": t[zone],
                    "metallic": t["metallic"] if painted else 0.025,
                    "roughness": t["roughness"] if painted else 0.36,
                }
            else:
                spec = stock[r]
            mat = studio.make_material(t["id"] + " " + obj.name, spec, shader)
            if texture:
                print_surface(mat, graphics[texture], texture, owner)
            obj.data.materials.clear()
            obj.data.materials.append(mat)
            binding[i["mesh"]] = {
                "owner": owner,
                "role": r,
                "texture": texture,
                "zone": zone,
                "paint": spec.get("srgb_hex"),
            }
        report["themes"][t["id"]] = {
            "bindings": binding,
            "vector_maps": {
                role: {"png": digest(file), "svg": digest(file.with_suffix(".svg"))}
                for role, file in graphics.items()
            },
        }
        for pose, state in plan["poses"].items():
            if args.pose and pose not in args.pose:
                continue
            for obj, i in objects:
                obj.matrix_world = Matrix(state["owner_transforms_m"][i["owner"]])
            for view, (position, target, lens) in plan["cameras"].items():
                if args.view and view not in args.view:
                    continue
                ground.hide_render = view.startswith("underside")
                cam.location = position
                studio.aim(cam, target)
                cam.data.lens = lens
                dst = out / f"{t['id']}__{pose}__{view}.png"
                scene.render.filepath = str(dst)
                bpy.ops.render.render(write_still=True)
                report["images"].append({"name": dst.name, "sha256": digest(dst)})
                (out / "render.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()

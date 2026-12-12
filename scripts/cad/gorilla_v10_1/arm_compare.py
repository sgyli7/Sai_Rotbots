"""Reproject the two actual posed right-arm assemblies, including registered ink.

Run once via Blender 4's --python, then via the project Python to lay out the
unchanged rendered panels. Only the diagnostic folder receives any writes.
"""
from pathlib import Path
import math
import os
import sys
import json
import hashlib

BASE = Path(__file__).resolve().parents[3]
STORE = BASE / "artifacts/gorilla_v0_2"
REVISION = os.environ.get("GORILLA_ARM_REVISION", "")
DEST = STORE / "v10_1/arm_work" / ("paired_"+REVISION if REVISION else "paired")
SOURCE = {"frame": STORE / "v10/frame_review/complete",
          "current": STORE / "v10_1" / REVISION / "posed"}
EYES = {"f34": [4, 6, .45], "side": [7, 0, .1]}
AIM = [.612, .02, 1.451]
HEIGHT = 1.43
PIXELS = (528, 1152)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(source):
    assembly = json.loads((source / "manifest.json").read_text())
    marks = json.loads((source / "ink/manifest.json").read_text())
    assert assembly["units"] == marks["units"] == "mm"
    assert assembly["summary"]["part_count"] == len(assembly["parts"])
    rows = {r["name"]: r for r in assembly["parts"] if r["subassembly"] == "arm_R"}
    inks = {r["name"]: r for r in marks["parts"] if r["subassembly"] == "arm_R"}
    records = {n: (r, source / r["mesh_stl"]) for n,r in rows.items()}
    for n,r in inks.items():
        assert r["host_sha256"] == sha(records[r["host"]][1])
        records[n] = (r, source / "ink" / r["mesh_stl"])
    if source == SOURCE["current"]:
        kits = assembly["metadata"]["hardware"]
        arm_keys = ("arms_yaw", "shoulder") if REVISION else ("arms_final",)
        for key in (*arm_keys, "upper", "boards", "sense"):
            assert kits[key]["source"] == sha(STORE / "v10_1/parts" / key / "index.json")
    proof = dict(manifest=sha(source / "manifest.json"), ink=sha(source / "ink/manifest.json"),
                 assembly=str(source.relative_to(BASE)), count=len(rows), marks=len(inks),
                 pose=assembly["metadata"]["stance"]["world_transforms_mm"]["arm"],
                 meshes={n: sha(path) for n,(r,path) in records.items()})
    return proof, records


def render():
    import bpy
    import numpy as np
    from mathutils import Vector
    sys.path.insert(0, str(BASE / "scripts/models"))
    import render_gorilla_v10_flush as studio

    DEST.mkdir(parents=True, exist_ok=True)
    metadata = dict(eyes=EYES, target_m=AIM, span_m=HEIGHT, pixels=PIXELS, sources={})
    for name, folder in SOURCE.items():
        proof, records = collect(folder)
        metadata["sources"][name] = proof
        assert proof["pose"] == metadata["sources"]["frame"]["pose"]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        s = bpy.context.scene
        camera = bpy.data.cameras.new("Matched")
        cam = bpy.data.objects.new("Camera", camera)
        s.collection.objects.link(cam)
        s.camera = cam
        camera.type = "ORTHO"
        camera.sensor_fit = "VERTICAL"
        camera.ortho_scale = HEIGHT
        s.render.engine = "BLENDER_EEVEE"
        s.eevee.taa_render_samples = 64
        s.eevee.use_gtao = True
        s.eevee.gtao_distance = .15
        s.eevee.gtao_factor = 1.3
        s.view_settings.view_transform = "AgX"
        s.view_settings.look = "AgX - Medium High Contrast"
        s.view_settings.exposure = -.08
        s.render.image_settings.file_format = "PNG"
        s.render.image_settings.color_mode = "RGB"
        s.render.resolution_percentage = 100
        s.render.resolution_x, s.render.resolution_y = PIXELS
        s.world = bpy.data.worlds.new("Neutral")
        s.world.color = (.125, .13, .14)
        rig = studio.light_stage(s, 0)
        rig.rotation_euler.z = -math.atan2(4.15, 7.1)
        bpy.data.objects["sweep"].hide_render = True
        materials = {}
        for n,(row, path) in records.items():
            bpy.ops.wm.stl_import(filepath=str(path), global_scale=.001)
            obj = bpy.context.active_object
            obj.name = n
            mesh = obj.data
            ink = "host" in row
            if ink:
                obj.visible_shadow = False
            else:
                mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
                if hasattr(mesh, "set_sharp_from_angle"):
                    mesh.set_sharp_from_angle(angle=math.radians(24))
                else:
                    mesh.use_auto_smooth = True
                    mesh.auto_smooth_angle = math.radians(24)
            key, swatch = row["material"], tuple(row["rgba"][:3])
            if (key,swatch) not in materials:
                rgb = [v / 12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in swatch]
                finish = (0,.39,.03) if ink else studio.FINISH.get(key, (.13,.32,.20))
                materials[key,swatch] = studio.base.material(key, rgb, finish, 0)
            mesh.materials.append(materials[key,swatch])
        bpy.context.view_layer.update()
        for angle, eye in EYES.items():
            cam.location = Vector(AIM) + Vector(eye)
            cam.rotation_euler = (-Vector(eye)).to_track_quat("-Z","Y").to_euler()
            file = DEST / f"{angle}_{name}.png"
            s.render.filepath = str(file)
            bpy.ops.render.render(write_still=True)
            proof[angle] = sha(file)
    (DEST / "sources.json").write_text(json.dumps(metadata, indent=2))


def compose():
    from PIL import Image, ImageDraw, ImageFont
    history = json.loads((DEST / "sources.json").read_text())
    for name, folder in SOURCE.items():
        proof = collect(folder)[0]
        assert all(history["sources"][name][k] == v for k,v in proof.items())
    w,h = PIXELS
    width = 4*w+86
    plate = Image.new("RGB", (width,h+242), "#191D20")
    pen = ImageDraw.Draw(plate)
    lime, text, grey = "#C7ED39", "#F6F6F2", "#B6BEC2"

    def note(x,y,string,size,color=text,align="lm"):
        face = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",size,index=2)
        pen.text((x,y),string,color,font=face,anchor=align)

    note(24,41,"GORILLA",37,lime)
    note(219,42,"右臂外骨骼     /     V10   →   V10.1",30)
    note(width-24,42,"肩至腕     ·     同姿态     ·     同尺度     ·     CAD 正交投影",23,grey,"rm")
    for j,(angle,caption) in enumerate([("f34","前斜视"),("side","外侧视")]):
        for i,k in enumerate(("frame","current")):
            x = 20 + j*(2*w+38) + i*(w+8)
            src = DEST / f"{angle}_{k}.png"
            assert history["sources"][k][angle] == sha(src)
            img = Image.open(src)
            assert img.size == PIXELS
            note(x+4,101, "V10    FRAME" if not i else "V10.1",26, text if not i else lime)
            note(x+w-4,101,caption,23,grey,"rm")
            pen.rectangle((x,130,x+w-1,133), fill=grey if not i else lime)
            plate.paste(img, (x,134))
    note(24,h+174,"主线",23,lime)
    note(111,h+174,"上臂外缘沿肘轴收束。前臂后缘随双连杆向腕部回收。",24)
    note(24,h+213,"待细化",22,grey)
    note(111,h+213,"肘前仍有一段横向断口。腕口需结合连杆全行程与装配公差复核。",22,grey)
    plate.save(DEST / "arm_comparison.png")


if __name__ == "__main__":
    if "bpy" in sys.modules:
        render()
    else:
        compose()

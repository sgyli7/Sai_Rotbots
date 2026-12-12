"""Generate and inspect a source-matched, dynamically equivalent visual MJCF.

The simulation XML is copied, preserving explicit inertias, loops and collision
proxies. STL triangles are translated to their moving rigid frames (no scaling
or shape changes except the mm to m conversion). CAD occurrences of equal
finish on the same body share one display mesh. Group 2 displays CAD and
group 3 displays contact primitives. Ink follows the marked rigid host.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np

from frames import body_for
from model import E, OUTPUT, V10, fmt, read, save, sha


# Packed binary STL with little-endian 50-byte records.
TRI = np.dtype([("n", "<f4", (3,)), ("v", "<f4", (3, 3)), ("a", "<u2")])


def chunks(batches):
    """MuJoCo's binary STL decoder accepts up to 200,000 triangles per file."""
    for key, files in sorted(batches.items()):
        group, size = [], 0
        for mesh, name in files:
            count = (mesh.stat().st_size - 84) // 50
            for start in range(0, count, 199999):
                length = min(199999, count - start)
                if size + length > 199999:
                    yield key, group
                    group, size = [], 0
                group.append((mesh, name, start, length))
                size += length
        if group:
            yield key, group


def display_mesh(target, files, origin):
    count = 0
    bounds = np.array([[np.inf] * 3, [-np.inf] * 3])
    with target.open("wb") as stream:
        stream.write(bytes(84))
        for mesh, _, start, length in files:
            data = bytearray(mesh.read_bytes())
            n = struct.unpack_from("<I", data, 80)[0]
            if not n or len(data) != 84 + 50 * n:
                raise ValueError(f"{mesh}: expected binary triangle mesh")
            triangles = np.frombuffer(data, dtype=TRI, offset=84 + start*50, count=length)
            v = triangles["v"]
            v[:] = v.astype(float) - origin
            bounds[0] = np.minimum(bounds[0], v.min((0, 1)))
            bounds[1] = np.maximum(bounds[1], v.max((0, 1)))
            stream.write(triangles)
            count += length
        stream.seek(80)
        stream.write(struct.pack("<I", count))
    return count, bounds


def build(src, folder, out):
    manifest = src / "manifest.json"
    contract = read(folder / "contract.json")
    robot = folder / "robot.xml"
    if contract["cad_manifest_sha256"] != sha(manifest) or contract["model_sha256"] != sha(robot):
        raise ValueError("Visual and dynamics sources do not match")
    model = mj.MjModel.from_xml_path(str(robot))
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    xml = ET.parse(robot).getroot()
    world = xml.find("worldbody")
    for geom in world.iter("geom"):
        if geom.get("name") != "ground":
            geom.set("group", "3")
    meshdir = out / "meshes"
    meshdir.mkdir(exist_ok=True, parents=True)
    asset = E(xml, "asset")
    E(asset, "texture", type="skybox", builtin="gradient", width="512", height="512",
      rgb1=".49 .52 .57", rgb2=".22 .24 .27")
    visual = E(xml, "visual")
    E(visual, "global", offwidth="1440", offheight="1520")
    E(visual, "headlight", ambient=".38 .38 .39", diffuse=".46 .46 .45", specular=".08 .08 .08")
    E(visual, "quality", shadowsize="4096", offsamples="4")
    E(visual, "map", znear=".01", zfar="12", shadowscale="1.25", haze=".55")
    E(visual, "rgba", haze=".26 .28 .31 1", fog=".27 .29 .32 1")
    E(world, "light", pos="3 2 4.8", dir="-.6 -.5 -.75", diffuse=".40 .39 .38",
      specular=".15 .15 .15", castshadow="true", cutoff="36")
    E(world, "light", pos="-2 -2.5 4", dir=".5 .65 -.8", diffuse=".30 .30 .36",
      specular=".12 .12 .15", castshadow="false", cutoff="42")
    world.find("geom[@name='ground']").set("rgba", ".32 .34 .37 1")
    world.find("geom[@name='ground']").set("size", "0 0 .05")
    batches = defaultdict(list)
    parts = {p["name"]: p for p in read(manifest)["parts"]}
    ink = src / "ink" / "manifest.json"
    marks = read(ink)["parts"] if ink.is_file() else []
    for p in list(parts.values()) + marks:
        if "host" in p:
            host, base = parts[p["host"]], ink.parent
            if sha(src / host["mesh_stl"]) != p["host_sha256"]:
                raise ValueError("Ink binding lost: " + p["name"])
        else:
            host, base = p, src
        batches[body_for(host), tuple(p["rgba"])].append((base / p["mesh_stl"], p["name"]))
    entries = {}
    for i, ((body, rgba), files) in enumerate(chunks(batches)):
        origin = data.body(body).xpos * 1000
        np.testing.assert_allclose(data.body(body).xmat, np.eye(3).ravel(), atol=1e-10)
        name = f"skin_{body}_{i:03d}"
        target = meshdir / (name + ".stl")
        count, bounds = display_mesh(target, files, origin)
        # inertia="shell" accommodates non-closed silk screen meshes; these
        # display geoms have zero mass and never enter the contact solver.
        E(asset, "mesh", name=name, file=f"meshes/{target.name}", inertia="shell",
          scale=".001 .001 .001", maxhullvert="64")
        E(world.find(f".//body[@name='{body}']"), "geom", mesh=name, name=name,
          type="mesh", rgba=fmt(rgba), group="2", contype="0", conaffinity="0", mass="0")
        entries[name] = dict(body=body, sources=[(n, start, length) for _, n, start, length in files], triangles=count,
                             sha256=sha(target), bounds_local_mm=bounds)
    ET.indent(xml)
    destination = out / "visual.xml"
    destination.write_text(ET.tostring(xml, encoding="unicode") + "\n")
    print("display", len(parts), len(marks), len(entries), flush=True)
    return dict(model_sha256=sha(robot), cad_manifest_sha256=sha(manifest), visual_sha256=sha(destination),
                ink_sha256=sha(ink) if marks else None, cad_occurrences=len(parts), ink_occurrences=len(marks),
                meshes=entries, triangle_count=sum(e["triangles"] for e in entries.values()))


def compare(folder, out, record):
    c = read(folder / "contract.json")
    if record["model_sha256"] != sha(folder / "robot.xml") or record["visual_sha256"] != sha(out / "visual.xml"):
        raise ValueError("Unbound XML")
    m = mj.MjModel.from_xml_path(str(folder / "robot.xml"))
    mv = mj.MjModel.from_xml_path(str(out / "visual.xml"))
    mesh_error = 0.
    dv = mj.MjData(mv)
    mj.mj_forward(mv, dv)
    for name, cfg in record["meshes"].items():
        if sha(out / "meshes" / (name + ".stl")) != cfg["sha256"]:
            raise ValueError(f"{name} visual file mismatch")
        idx = mv.geom(name).id
        if mv.geom_contype[idx] or mv.geom_conaffinity[idx] or mv.geom_bodyid[idx] != mv.body(cfg["body"]).id:
            raise ValueError(f"{name}: visual contact or motion mismatch")
        j = mv.geom_dataid[idx]
        start = mv.mesh_vertadr[j]
        vertices = mv.mesh_vert[start:start + mv.mesh_vertnum[j]]
        local = vertices @ dv.geom_xmat[idx].reshape(3, 3).T + dv.geom_xpos[idx] - dv.body(cfg["body"]).xpos
        bounds = np.array([local.min(0), local.max(0)]) * 1000
        mesh_error = max(mesh_error, np.abs(bounds - cfg["bounds_local_mm"]).max())
    if mesh_error > .005:
        raise ValueError(f"Geometry registration error: {mesh_error:g} mm")
    for field in ("body_mass", "body_inertia", "body_iquat", "body_ipos", "jnt_pos", "jnt_axis",
                  "dof_armature", "jnt_stiffness", "jnt_range", "actuator_ctrlrange", "eq_data", "qpos0"):
        np.testing.assert_allclose(getattr(m, field), getattr(mv, field), atol=1.e-12, rtol=0.)
    d = mj.MjData(m)
    d.qpos[:] = dv.qpos[:] = c["start"]
    q, v = c["qpos_indices"], c["dof_indices"]
    peak = 0.
    for _ in range(round(1 / m.opt.timestep)):
        for robot, state in ((m, d), (mv, dv)):
            state.ctrl[:] = np.clip(c["ff"] + c["kp"] * (c["qref"] - state.qpos[q])
                                    - c["kd"] * state.qvel[v], -np.asarray(c["limit"]), c["limit"])
            mj.mj_step(robot, state)
        peak = max(peak, np.max(np.abs(d.qpos - dv.qpos)))
    if peak > 1e-7:
        raise ValueError(f"Visual XML changed dynamics: {peak:g}")
    record.update(mujoco=mj.mj_versionString(), max_mesh_bounds_error_mm=mesh_error, replay_s=d.time,
                  comparison_max_qpos_error=peak, semantics="CAD group 2. Simulation contact proxies group 3. Ground group 0.")
    save(out / "visual.json", record)
    print("verified", record["triangle_count"], "triangles; mesh bounds error mm", mesh_error,
          "qpos divergence", peak, flush=True)
    return mv, dv


def render(m, d, out):
    from PIL import Image

    views = [("front_quarter", -119., -10., 4.4, 1.05, False),
             ("rear_quarter", 59., -9., 4.4, 1.05, False),
             ("side", 180., -2., 4.4, 1.05, False),
             ("contact", -119., -10., 4.4, 1.05, True)]
    m.vis.global_.fovy = 34
    m.vis.rgba.fog[:] = [.19, .21, .24, 1]
    with mj.Renderer(m, height=1520, width=1440) as renderer:
        camera = mj.MjvCamera()
        option = mj.MjvOption()
        for name, az, el, distance, z, proxy in views:
            camera.lookat[:] = [0, .03, z]
            camera.distance, camera.azimuth, camera.elevation = distance, az, el
            option.geomgroup[:] = [1, 0, not proxy, proxy, 0, 0]
            renderer.update_scene(d, camera=camera, scene_option=option)
            Image.fromarray(renderer.render()).save(out / (name + ".png"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, default=V10 / "posed")
    ap.add_argument("--model", type=Path, default=OUTPUT / "integrated" / "nominal")
    ap.add_argument("--out", type=Path, default=OUTPUT / "visual")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--render", action="store_true")
    args = ap.parse_args()
    evidence = read(args.out / "visual.json") if args.check_only else build(args.src, args.model, args.out)
    model, state = compare(args.model, args.out, evidence)
    if args.render:
        render(model, state, args.out)

"""Common module boundaries and reproducible V9 STEP lookup for Gorilla V10."""

import json
from pathlib import Path
import build123d as bd
from sai_agent.cad_craft import CraftAssembly
from cache_parent import BASE, CACHE, ROOT

WORK = CACHE.parent
SECTIONS = {
    "torso": range(92),
    "pelvis": range(92, 110),
    "proximal": [*range(110, 179), *range(258, 327)],
    "distal": [*range(179, 258), *range(327, 406)],
    "arms": range(406, 608),
}


def load(section):
    assembly = CraftAssembly("gorilla_v10_" + section)
    rows = json.loads((BASE / "manifest.json").read_text())["parts"]
    for i in SECTIONS[section]:
        p = rows[i]
        shape = bd.import_brep(CACHE / (p["name"] + ".brep"))
        assembly.add(
            p["name"], shape, p["material"], p["link"], p["subassembly"], p["role"]
        )
    return assembly


def drop(a, name):
    item = next(p for p in a.parts if p.name == name)
    a.parts.remove(item)
    a._names.remove(name)
    return item


def replace(a, name, shape, *, material=None, role=None):
    old = drop(a, name)
    return a.add(
        name,
        shape,
        material or old.material,
        old.link,
        old.subassembly,
        role or old.role,
    )

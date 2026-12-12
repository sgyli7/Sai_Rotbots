"""Reopen the original V9 STEP and cache the named native parts for V10."""

import hashlib
import json
from pathlib import Path
import build123d as bd

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "artifacts/gorilla_v0_2/phase1_architecture/cand_b"
CACHE = ROOT / "artifacts/gorilla_v0_2/v10/base"


def prepare():
    source = BASE / "gorilla_v02_arch_cand_b.step"
    manifest = BASE / "manifest.json"
    fingerprint = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (source, manifest)
    }
    CACHE.mkdir(parents=True, exist_ok=True)
    identity = CACHE / "identity.json"
    parts = json.loads(manifest.read_text())["parts"]
    if (
        identity.exists()
        and json.loads(identity.read_text()) == fingerprint
        and all((CACHE / (p["name"] + ".brep")).is_file() for p in parts)
    ):
        return
    assembly = bd.import_step(source)
    solids = {part.label: part for part in assembly.children}
    print("imported", len(solids), list(solids)[:4], flush=True)
    assert set(solids) == {row["name"] for row in parts}
    for name, part in solids.items():
        bd.export_brep(part, CACHE / (name + ".brep"))
    identity.write_text(json.dumps(fingerprint, indent=2))


if __name__ == "__main__":
    prepare()

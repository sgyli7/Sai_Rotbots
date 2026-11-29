"""Prepare a CMF-only R3 showcase plan from a verified frozen studio plan."""

import argparse
from pathlib import Path
import hashlib
import json


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify(ref: dict) -> Path:
    path = Path(ref["path"])
    if sha256(path) != ref["sha256"]:
        raise ValueError(f"Source hash changed for {path}")
    return path


def prepare(input_plan: Path) -> dict:
    plan = json.loads(input_plan.read_text())
    if plan.get("stage") != "registered_closeout":
        raise ValueError("Use the source-bound R3 studio plan")
    for ref in plan["sources"].values():
        verify(ref)
    palette = json.loads(verify(plan["palette"]).read_text())
    verify(plan["meshes"])
    verify(plan["studio_shader"])
    verify(plan["review_gate"])
    expected = {"sky", "graphite", "cream", "lavender"}
    if {row["id"] for row in palette["schemes"]} != expected:
        raise ValueError("Use the published 005 four-colorway palette")
    if any("shell" not in theme["materials"] for theme in palette["schemes"]):
        raise ValueError("Each published theme needs a shell finish")
    affected = []
    for obj in plan["objects"]:
        if obj["role"] == "warm_white_thigh":
            affected.append((obj["owner"], obj["mesh"]))
            obj["role"] = "shell"
    if not affected:
        raise ValueError("Expected the fixed warm-white lower-body finish in the R3 input")
    plan["showcase_finish"] = {
        "scope": "Appearance only, exact frozen R3 geometry and solve poses",
        "base_plan_sha256": sha256(input_plan),
        "roles": {"warm_white_thigh": "shell"},
        "affected_meshes": [{"owner": owner, "mesh": mesh} for owner, mesh in affected],
        "theme_hex": {theme["id"]: theme["materials"]["shell"]["srgb_hex"] for theme in palette["schemes"]},
    }
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.plan.resolve() == args.output.resolve():
        parser.error("Write a separate showcase plan")
    plan = prepare(args.plan)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    print(f"Theme bind applied to {len(plan['showcase_finish']['affected_meshes'])} native mesh groups")


if __name__ == "__main__":
    main()

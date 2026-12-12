# Third-party material

Sai_Agent_001's original code, shell, brackets and independent dimensional
envelopes are provided under Apache-2.0. Upstream material retains its provenance
and license; this file does not grant rights to omitted vendor CAD.

## SO101

Source: [TheRobotStudio/SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100/tree/eecbe3e0a9ebb23e25ad7b2759b03884c6660903),
commit `eecbe3e0a9ebb23e25ad7b2759b03884c6660903`.
The source `STEP/SO101/SO101 Assembly.step` has SHA256
`f754be35708382b05ce65768ae33c612f91dca11ad19d14807dc637eb944ba3d`.
License: [Apache-2.0](licenses/SO101-Apache-2.0.txt), as supplied by that upstream
repository. Changes: split into physical links, placed at the audited arm pose,
recolored, tessellated, contact-decomposed and combined with original mounts.
This basis does not assert separately obtained permissions from every supplier
whose parts may appear in the upstream assembly, or imply supplier endorsement.

## Raspberry Pi 5 mechanical model

Source: [Raspberry Pi official product resources](https://pip.raspberrypi.com/categories/892-raspberry-pi-5).
Copyright Raspberry Pi Ltd 2026. The downloaded model includes an explicit MIT
license and third-party redistribution statement, reproduced in full in
[RaspberryPi5-MIT.txt](licenses/RaspberryPi5-MIT.txt), including its disclaimer.
Changes: split, tessellated and positioned in the chassis.

## Vendor hardware represented by independent envelopes

Original detailed CAD for CubeMars actuators, goBILDA wheels/drive parts,
Waveshare boards, Pololu boards and Phidgets sensors is not redistributed here.
Public display models use independently generated cylinders or boxes at the
audited mounting frames and dimensional bounds. A vendor label is omitted.
These envelopes are installation/display approximations, not manufacturing
models or a claim of vendor authorization. The original collision model,
actuator frames and provisional inertia estimates are preserved separately.

The part-by-part record is [asset_provenance.json](robots/Sai_Agent_001/models/asset_provenance.json).

## Runtime and training dependencies

MuJoCo, MuJoCo Warp, Warp, PyTorch, rsl_rl, NumPy, trimesh and ONNX Runtime are
external dependencies, not relicensed by this project. Python packages are
installed from their distributions with their own license material. Any future
binary bundle must carry the licenses of the components it actually contains.

## Goose and MicroDuck references

Goose packages combine project-authored geometry, independent dimensional
envelopes, and retained third-party CAD. Project-authored code, enclosures and
custom fixtures follow the repository license; that license does not relicense
the retained supplier geometry. Per-part provenance identifies the representation.

The 056 M3x12 button-head screw, M3 hex nut and M3 flat washer come from
[earthtojake/step.parts](https://github.com/earthtojake/step.parts/tree/c6113328a5695b976a010a203a90fe86191769bf),
commit `c6113328a5695b976a010a203a90fe86191769bf`. Their catalogue records and
[MIT notice](robots/goose_v0_2/cad/source/enclosure_refinement_056/ankle_receiver_setback_056/STEP_PARTS_LICENSE.txt)
are included with the pinned inputs. This notice applies to those catalogue
assets, not to every purchased component in the assembly.

The 056 maintenance-reset assembly retains three actual IDEC AB6M family CAD
solids from `AB6M-M-AB6M-A.STEP`, split into native BReps and rigidly positioned;
the lock ring is positioned separately for the receiver. They are supplier CAD,
not project-authored proxies, and no MIT or Apache license is asserted for them.
IDEC retains the relevant intellectual-property rights. Its
[Japanese website terms](https://www.idec.com/ja-jp/content/terms-conditions),
sections 1-2 and 1-3, give individual download conditions priority and restrict
other copying or transmission without prior consent. Source identities, the
official product page and the bounded terms review are recorded in
[the AB6M provenance record](robots/goose_v0_2/cad/source/enclosure_refinement_056/service_inputs/ab6m_oem_source_terms.json).
This attribution does not grant permission for external redistribution.

The user-supplied handoff images, documents and procurement sheets remain
reference material and do not establish manufacturing or performance claims.

[Pollen Robotics MicroDuck](https://github.com/pollen-robotics/microduck) and
[MicroDuck RL](https://github.com/pollen-robotics/microduck_rl) are engineering
references. Upstream repositories are not bundled in this milestone. Sources and
pinned comparison revisions are recorded in Goose's design documents. Any later
copied source or hardware asset must retain its own upstream license and notices;
this reference does not relicense material not present in this repository.

## Goose Rapier contact receiver

`third_party/rapier3d_goose_contact` preserves the Apache-2.0 license and exact
published Rapier 0.35.3 baseline provenance. It derives from the existing Sai_Lab
fork and adds an explicitly enabled frictional normal-spring path and free-root
quaternion normalization. Inherited changes and this variant's scope are listed
in `LOCAL_CHANGES.md` and `GOOSE_CONTACT_CHANGES.md`. The standalone receiver's
Goose tree, SI conversion and actuator boundary derive from the project's existing
Sai_Lab/Bevy_Sim2Sim Goose implementation; existing production modules are untouched.

## Gorilla V0.2 · V10 Frame

The knee packaging study incorporates two principal solids of the CubeMars
[RI115-PH KV40 connector model](https://www.cubemars.com/product/ri115-ph-kv40-potting-frameless-torque-motor.html)
at each of four mounts. The input STEP has SHA-256
`eb707e5e75dc8e4396dfeba39804f20f1015753d055cf0f273f1b131e5ce308e`.
Each placement is rigid, omitting separate tiny print bodies. The visual
versions tessellate the solids and the smaller preview also simplifies them.
The original download archive is excluded. CubeMars retains its rights to
the supplier geometry. This project's license grants no rights in that material,
and no endorsement or independent redistribution permission is claimed.

The [component register](robots/gorilla_v0_2/evidence/v10_frame/parts.csv)
identifies the eight entries as `supplier_step`. Other purchased items shown
as nominal envelopes represent space allocations. The five dimensional IMU
and mounting references come from the project's Goose R3 fit study.

## Gorilla V0.2 · V10.1

The C and Amber assemblies carry forward the same eight CubeMars knee
placements listed above. Other catalog-based parts use project-authored
envelopes, and the supplier download archive remains outside the repository.

The V10.1 Amber Blender and GLB files use adapted DG-5F-M short-wrist palm and
finger meshes from [Tesollo's model repository](https://github.com/tesollodelto/tesollo_model/tree/2ce9aca00945af09bb1ad038f3f509824167119e/dg5f).
The mesh scale is 1.37. The moving pose, wrist mounts and external covers are
project study geometry. [Tesollo's BSD 3-Clause notice](robots/gorilla_v0_2/cad/exports/v10_1_service/LICENSE.Tesollo)
accompanies the published derivatives. The native STEP has no palm or finger
mesh bodies. Tesollo's rated specifications do not describe the adaptation.

The [Shadow DEX-EE comparison image](robots/gorilla_v0_2/images/v10_1_hands/dexee.png)
uses the [MuJoCo Menagerie model](https://github.com/google-deepmind/mujoco_menagerie/tree/526cc497b73413ecd990200b926be9357c6e6b26/shadow_dexee)
and carries its [Apache 2.0 license](robots/gorilla_v0_2/images/v10_1_hands/LICENSE.Shadow).

"""Frame 10.1 rigid-group bindings for the monocoque CAD.

The display is the assembly datum (degrees relative to the original neutral
axes, millimetres, X right/Y forward/Z up). Resolve moving parts by named
load path rather than assuming a CAD subassembly is a rigid body. Unknown
link categories are errors so a new subsystem cannot vanish into the base.
"""
from __future__ import annotations

SIDES = ("L", "R")
LIMB_GROUPS = (
    "hip_yaw", "hip_roll", "thigh", "shin", "forward_drive", "forward_tendon",
    "ankle_carrier", "foot", "forefoot", "heel", "forefoot_wishbone", "heel_wishbone",
    "shoulder_pitch", "shoulder_roll", "upper_arm", "elbow", "forearm",
    "wrist_pitch", "hand", "grip", "elbow_crank", "elbow_rod", "wrist_crank", "wrist_rod",
)
GROUPS = ("pelvis", "waist_yaw", "torso") + tuple(
    name + "_" + side for side in SIDES for name in LIMB_GROUPS
)


def body_for(part: dict) -> str:
    """Map a CAD occurrence to one mass owner, before aggregating inertias."""
    link, n = part["link"], part["name"]
    if n.startswith(("arm_roll_","arm_yaw_")):
        if n[-2:] not in ("_L","_R"):raise ValueError(n)
        return ("shoulder_pitch" if n.startswith("arm_roll_") else "shoulder_roll")+n[-2:]
    if link in ("pelvis", "torso"):
        return link
    if link == "waist_intermediate":
        # Stator is on the pelvis, the pitch drum is carried by the yoke.
        return "pelvis" if n == "waist_yaw_stator_drum" else "waist_yaw"
    stem, sep, side = link.rpartition("_")
    if side not in SIDES or not sep:
        raise ValueError(f"{n}: unassigned CAD link {link!r}")
    key = n.removesuffix("_" + side)
    if stem == "ankle_roll":
        stem = "ankle_carrier"
    elif stem == "foot":
        # The suspension arms turn about their own pins on the arch.
        # The lower damper seat and strain gauges follow the rocker.
        for pad in ("forefoot", "heel"):
            if key.startswith("foot_r12_susp_arm_" + pad):
                stem = pad + "_wishbone"
            elif key.startswith(("foot_" + pad + "_chassis",
                               "foot_" + pad + "_damper_rod", "foot_" + pad + "_truss_arch",
                               "foot_" + pad + "_gauge_", "foot_" + pad + "_rubber_sole")):
                stem = pad
    elif stem == "shoulder_pitch":
        return "torso"  # shell-side bearing, collar and stator
    elif stem == "shoulder_roll":
        if key in {"shoulder_pitch_bronze_washer", "shoulder_pitch_spline_axle",
                   "shoulder_roll_drum", "shoulder_roll_carrier", "shoulder_roll_drive_hub"}:
            stem = "shoulder_pitch"
    elif stem == "upper_arm":
        if key in {"humerus_elbow_motor_shaft", "humerus_elbow_motor_crank",
                   "elbow_pushrod_pin_top"}:
            stem = "elbow_crank"
        elif key in {"shoulder_yaw_drum", "shoulder_yaw_lock_ring"}:
            stem = "shoulder_roll"
    elif stem == "forearm":
        if key in {"forearm_wrist_pitch_shaft", "forearm_wrist_pitch_amber_crank",
                   "forearm_tendon_pin_wp_top"}:
            stem = "wrist_crank"
        elif key in {"forearm_wrist_pitch_pushrod", "forearm_tendon_pin_wp_bot"}:
            stem = "wrist_rod"
        elif key in {"humerus_elbow_pushrod", "elbow_pushrod_pin_bot"}:
            stem = "elbow_rod"
        elif key.startswith("elbow_"):
            stem = "elbow"
    elif stem == "hand":
        if key.startswith(("hand_index_", "hand_middle_", "hand_ring_", "hand_pinky_")):
            stem = "grip"
        elif key in {"wrist_pitch_spindle", "wrist_pitch_output_rocker", "wrist_gimbal_drum"}:
            stem = "wrist_pitch"
    b = stem + "_" + side
    if b not in GROUPS:
        raise ValueError(f"{n}: unresolved body {b!r}")
    return b


AXES = (
    "hip_yaw", "hip_roll", "hip_pitch", "knee_pitch", "ankle_pitch",
    "shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow_pitch",
    "forearm_roll", "wrist_pitch", "wrist_yaw", "grip",
)
JOINTS = ("waist_yaw", "waist_pitch") + tuple(
    name + "_" + side for side in SIDES for name in AXES
)
POLICY = tuple(name for name in JOINTS if not name.startswith("grip_"))
MOTORS = tuple(
    channel
    for joint in JOINTS
    for channel in (
        ("k_medial_" + joint[-1], "k_lateral_" + joint[-1])
        if joint.startswith("knee_pitch") else (joint,)
    )
)


def motor_joint(name: str) -> str:
    if name.startswith(("k_medial_", "k_lateral_")):
        return "knee_pitch_" + name[-1]
    if name not in JOINTS:
        raise ValueError(f"Unknown motor channel {name}")
    return name

"""Planar inverse-kinematic seed for the 3D periodic reference optimizer.

Only the joints and reference vectors from the compiled posed robot are used.
The seed is not a satisfying trajectory or a dynamic model.
"""

from pathlib import Path
import hashlib
import json
import math
import numpy as np
import mujoco as mj

BASE = Path(__file__).resolve().parents[2]
OUT = BASE / "artifacts/gorilla_v0_2/v10_1/run_work"
G = 9.80665
SIDES = ["R", "L"]
NQ = 11
ORDER = [0, 1, 2, 7, 8, 9, 10, 3, 4, 5, 6]
POSE = np.deg2rad([0.0, 0.0, -8.0, 30.2, -44.0, 21.8, -2.0, 30.2, -44.0, 21.8, -2.0])
POSE[:2] = [0.015332479429365947, 1.202492345566072]
FOOT = (-0.248, 0.298)  # y from ankle axis to supported sole tips, metres


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, indent=2, allow_nan=False, default=lambda a: a.tolist()) + "\n")
    tmp.replace(path)


def rnp(a):
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, -s], [s, c]])


def load_model(path):
    model = mj.MjModel.from_xml_path(str(path))
    data = mj.MjData(model)
    mj.mj_forward(model, data)

    def anchor(name):
        return data.xanchor[model.joint(name).id][1:].copy()

    top = {
        s: dict(hip=anchor("hip_pitch_" + s), knee=anchor("knee_pitch_" + s), out=anchor("ankle_output_" + s))
        for s in SIDES
    }
    return dict(top=top, sha=digest(path))


def estimate_pose(src, hrel, z, theta, pitch):
    D = src["top"]["R"]
    l1 = D["knee"] - D["hip"]
    l2 = D["out"] - D["knee"]
    u = np.array([hrel, z])
    co = (u @ u - l1 @ l1 - l2 @ l2) / (2 * np.linalg.norm(l1) * np.linalg.norm(l2))
    inc = -np.arccos(np.clip(co, -0.998, 0.998))
    old = np.arctan2(l1[0] * l2[1] - l1[1] * l2[0], l1 @ l2)
    phi = (
        np.arctan2(u[1], u[0])
        - np.arctan2(np.linalg.norm(l2) * np.sin(inc), np.linalg.norm(l1) + np.linalg.norm(l2) * np.cos(inc))
        - np.arctan2(l1[1], l1[0])
    )
    knee = POSE[4] + inc - old
    hip = POSE[3] + phi - (theta - POSE[2])
    return hip, knee, pitch - theta - hip - knee


def split(x, n):
    return int(np.floor(x / n)), x % n


def seed(source, speed, N, S, heel, toe, T):
    q = np.zeros((N, NQ))
    f = np.zeros((N, 6))
    c1, c2 = FOOT
    swing = 2 * N - S
    h0 = 1.145 if speed < 2 else 1.116
    for i in range(N):
        q[i, :3] = [(i - S / 2) * speed * T / N, h0 - 0.021 * np.cos(2 * np.pi * (i - S / 2) / N), -0.105]
        for j in range(2):
            h = i + N * j
            if h <= S:
                y = j * -speed * T
                z = 0.0
                ang = 0.0
                if heel and h < heel:
                    ang = 0.095 * (1.0 - h / heel) ** 2
                if toe and h > S - toe:
                    ang = -0.17 * ((h - S + toe) / toe) ** 2
                amp = max(0.0, np.sin(h / S * np.pi)) * np.pi * 0.5 * N / S
                f[i, j * 3 : j * 3 + 3] = [0.08 * (2 * h / S - 1) * amp, amp, 0.18 * (2 * h / S - 1) * amp]
            else:
                x = (h - S) / swing
                y = (2 * speed * T) * (x - np.sin(2 * np.pi * x) / (2 * np.pi)) - j * speed * T
                z = 0.116 * np.sin(np.pi * x) ** 2
                ang = -0.12 * np.sin(2 * np.pi * x)
            center = c2 if ang < 0 else c1
            u = np.array([y + center, z]) + rnp(ang) @ np.array([-center, 0.155])
            p = estimate_pose(source, *(u - q[i, :2]), q[i, 2], ang)
            q[i, 3 + j * 4 : 6 + j * 4] = p
            q[i, 6 + j * 4] = -0.11 * np.cos(np.pi * (h - S / 2) / N)

    def sym(i):
        wrap, index = split(i, N)
        val = q[index][ORDER if wrap % 2 else slice(None)].copy()
        val[0] += speed * wrap * T
        return val

    v = np.array([(sym(i + 1) - sym(i - 1)) * (N * 0.5 / T) for i in range(N)])
    a = np.array([(sym(i + 1) + sym(i - 1) - 2 * q[i]) * (N / T) ** 2 for i in range(N)])
    return dict(q=q, v=v, a=a, f=f, T=T)

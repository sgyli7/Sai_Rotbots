"""Generate a data chart of the first airborne witness and independent free-control tests."""

from pathlib import Path
import argparse
import json
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def plot(folder):
    ratio = 2
    W, H = 1740, 1000
    img = Image.new("RGB", (W * ratio, H * ratio), "#f4f4ef")
    d = ImageDraw.Draw(img)
    ink = "#172126"
    dark = "#233139"
    soft = "#627377"
    line = "#d6dcd8"
    accent = "#bee820"
    orange = "#c44727"
    teal = "#087974"
    blue = "#375a98"

    def scale(p):
        return tuple(round(float(c) * ratio) for c in p)

    def rect(p, color):
        d.rectangle(scale(p), fill=color)

    def font(n, b=False, nums=False):
        if nums:
            return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", n * ratio)
        path = Path("/usr/share/fonts/opentype/noto") / (
            "NotoSansCJK-" + ("Bold" if b else "Regular") + ".ttc"
        )
        return ImageFont.truetype(str(path), n * ratio, index=2)

    def text(x, y, t, size, color=ink, b=False, anchor="lm", nums=False):
        d.text(scale((x, y)), str(t), fill=color, font=font(size, b, nums), anchor=anchor)

    def curve(points, c, w=1):
        d.line([scale(p) for p in points], fill=c, width=round(w * ratio), joint="curve")

    def dot(x, y, c, r=5):
        d.ellipse(scale((x - r, y - r, x + r, y + r)), fill=c)

    def read(name):
        return json.loads((folder / (name + ".json")).read_text())

    summary = read("summary")
    a = read("a_5")
    sig = np.load(folder / "a_5_signals.npz")
    t = sig["time_s"]
    per = a["T"]
    sample = next(item for item in summary["airborne"] if item["stem"] == "a_5")
    i = int(np.argmin(abs(t - sample["time_s"])))
    slot = list(sig["motor_names"]).index(sample["axis"])
    assert sample["axis"] == "hip_pitch_L"
    n = len(t) // 2
    stride = n // a["N"]
    rect((0, 0, W, 145), ink)
    rect((0, 0, 15, 145), accent)
    text(56, 42, "GORILLA    /    V10.1     +     C", 24, accent, True)
    text(56, 96, "空载 5 m/s     动力学筛查", 41, "white", True)
    text(1680, 43, "MUJOCO   /   51 BODIES   /   30 MOTORS", 19, "#c9d4d7", anchor="rm", nums=True)
    text(1680, 99, "三种方案均在首个步态周期内失稳", 29, "white", True, "rm")
    text(58, 207, "01   腾空区间的左髋俯仰力矩", 29, ink, True)
    text(58, 251, "A 方案首步逆动力学  ·  仅连接原始求解节点", 21, soft)
    text(917, 207, "02   无外力回放中的骨盆高度", 29, ink, True)
    text(917, 251, "从各自的运动状态启动  ·  50 Hz 位置跟踪  ·  物理步长 1 ms", 21, soft)
    curve([(874, 195), (874, 877)], line)

    def axes(left, right, top, bottom, xmax, ylo, yhi, xticks, yticks, unit):
        X = lambda x: left + (right - left) * x / xmax
        Y = lambda y: bottom - (bottom - top) * (y - ylo) / (yhi - ylo)
        text(left, 306, unit, 19, soft, True)
        for value in yticks:
            y = Y(value)
            curve([(left, y), (right, y)], line)
            text(left - 15, y, ("%g" % value), 18, soft, anchor="rm", nums=True)
        for value in xticks:
            x = X(value)
            curve([(x, bottom), (x, bottom + 7)], soft)
            text(x, bottom + 31, ("%g" % value), 18, soft, anchor="mm", nums=True)
        text(right, bottom + 61, "时间  /  ms", 18, soft, anchor="rm")
        return X, Y

    left, right = 140, 817
    rect((left + (right - left) * a["support"] / a["N"], 345, right, 655), "#e4ead5")
    X, Y = axes(
        left,
        right,
        345,
        655,
        per * 1000,
        -1000,
        1000,
        [0, 100, 200, 300, round(per * 1000)],
        [-1000, -500, 0, 500, 1000],
        "输出力矩  /  N·m",
    )
    indices = np.arange(0, n + 1, stride)
    cap = sig["bus_cap_nm"][:, slot]
    band = [scale((X(t[k] * 1000), Y(cap[k]))) for k in indices]
    band.extend(scale((X(t[k] * 1000), Y(-cap[k]))) for k in reversed(indices))
    d.polygon(band, fill="#9ecdc6")
    curve([(X(t[k] * 1000), Y(sig["torque_nm"][k, slot])) for k in indices], orange, 3)
    for k in indices:
        dot(X(t[k] * 1000), Y(sig["torque_nm"][k, slot]), orange, 3.8)
    x = X(t[i] * 1000)
    y = Y(sig["torque_nm"][i, slot])
    dot(x, y, "white", 10)
    dot(x, y, ink, 6)
    curve([(x, y - 9), (x, y - 55), (x + 18, y - 55)], ink, 2)
    text(x + 24, y - 55, "A", 19, ink, True)
    text(right - 16, 378, "离地", 21, teal, True, "rm")
    text(151, 764, "需求", 19, orange, True)
    text(227, 764, f"{sample['demand_nm']:+.1f} N·m", 27, orange, True, nums=True)
    text(490, 764, "同拍连续上限", 19, teal, True)
    text(641, 764, f"±{sample['available_nm']:.1f} N·m", 24, teal, True)
    text(
        140,
        818,
        f"标记点 {sample['time_s'] * 1000:.1f} ms   /   轴速 {sample['demand_rad_s']:.2f} rad/s   /   足底反力为零",
        20,
        ink,
    )
    text(140, 860, "浅绿带为按轴速计算的连续力矩范围。", 18, soft)
    X, Y = axes(
        994,
        1678,
        345,
        655,
        470,
        0.68,
        1.2,
        [0, 100, 200, 300, 400],
        [0.72, 0.8, 0.9, 1.0, 1.1, 1.2],
        "骨盆高度   /  m",
    )
    y = Y(0.72)
    for x in range(994, 1675, 14):
        curve([(x, y), (x + 7, y)], orange, 2)
    text(1004, y - 22, "退出阈值 0.72 m", 18, orange, True)
    for j, (code, color, label) in enumerate(
        [("a", ink, "A  低比双机"), ("b", blue, "B  高速双机"), ("c", teal, "C  近端传动")]
    ):
        stem = code + "_5_free_bus_motion"
        data = np.load(folder / (stem + ".npz"))
        info = read(stem)
        assert info["stop"] == "pelvis_below_0p72m"
        pts = [(X(t * 1000), Y(z)) for t, z in zip(data["time_s"], data["qpos"][:, 2])]
        curve(pts, color, 4)
        dot(*pts[-1], color, 5)
        x = 998 + 230 * j
        rect((x, 752, x + 20, 772), color)
        text(x + 33, 762, label, 21, color, True)
        text(x, 824, f"{info['elapsed_s']:.3f} s", 29, color, True, nums=True)
    text(996, 870, "试验上限 10 s。到达任一失稳阈值即停止。", 18, soft)
    rect((0, 916, W, H), dark)
    text(
        58, 957, "仅评估当前轨迹与跟踪器。逆动力学按刚性足垫估算，自由回放启用实际铰接足和限幅。", 20, "white"
    )
    text(1682, 957, "SOURCE   " + a["source_sha"][:12].upper(), 18, accent, anchor="rm", nums=True)
    img.resize((W, H), Image.Resampling.LANCZOS).save(folder / "run_screen.png")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, required=True)
    plot(p.parse_args().folder)

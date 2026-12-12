"""Generate the self-contained review UI using the packaged Gorilla 10.1 C data.
No build-time or runtime network requests. Run with Python 3.11 or later.
"""

from pathlib import Path
import csv
import hashlib
import json
import math
import re
import struct
from html.parser import HTMLParser

ROBOT = Path(__file__).resolve().parents[2] / "robots/gorilla_v0_2"
TARGET = ROBOT / "design/v10_1/index.html"
CAD = "cad/exports/v10_1/"
MODEL = "models/full/gorilla_v10_1/"
HW = "hardware/v10_1/"
EV = "evidence/v10_1/"
IMG = "images/v10_1/"
PIN = "83d3bd1a24bad69f2cc0a87e081d9ed53a99022a6d4b53fd7a5180c50dd35cb5"
# Bind the 82 percent Blender plates and supplementary inspection views to the approved C package.
PLATES = {
    "01_rear_full": "b7162dda2641df89318d11689ad51a3e63d4f0b1fe6a52a0c04197d820339f5f",
    "02_full_front": "aa1c811a71a39afad4455967d0d47ef06e8dbf0b6892f63539b4032b42d08b82",
    "03_rear_straight": "25fd2edea8910f343e84084e9a140921dc6d0a7eb76e43c26123155f9222a724",
    "04_back": "97fd3084d3172b19d3807570ad35aa6c0d94ace12883481d2ca1b63902e481f2",
    "05_front": "b3a3d59f6bc38aadd6c63e9af87119b55ec6cc715739b2f2577d6bba0867a2dc",
    "06_side": "04e68ee92b173963a6e055da27a67347a4dbdf3032bcaf755b0515b01751e045",
    "07_cabinet": "1f821556ec098c4cba84253b52fb2aac5464aa83786de88281d15583c99b4c8c",
    "08_leg_bay": "ddb4605620a760878a775f69beb8b360284047693436bb3bd41a284bdaf413bc",
    "09_pack_pair": "1a9f78f67663452ec90d4481d8709ca755c5ee8ea76a88496ed415514a854258",
    "10_arm": "83dafdb1d7bcb2fb0f59559cba3e19eb18114c46c5dc7c59187e05a0dc908e05",
    "11_arm_inside": "05f8c72d3c1c631d0ff99d8a0fe027b67a6865995bc662018d2d1e6500df6be3",
    "12_knee": "f5eae1694c9f02a2927dad6b3713634a71b74a99b3eace9652b91157b7277507",
    "13_top": "1e895f8e5a629df5cbe8a5ae551df9fd39135ad7d8719c4c30ce1ff76b5dca02",
    "14_left": "be5b5e0291820db070dca73c761864f04dd7a8e8db9dac8434b9e930a43791c1",
    "15_bottom": "38ef7c4aaf1411bf244ff0329f1b2dbdcd35d5948c1e1766f78eec5214b7dfc4",
    "16_profile": "52174e528041b9c95e5066edb6186424ca141a12a7960742e9a4edc6d845ba38",
    "run_screen": "7fa42ad086ddd06f20b27a9a1f484ec94d49d12bd1d051ff732f0166c3199a20",
    "drawer": "33d4d0fc1d59adf5d884725a16b15b68158cbda18824c26af00ad3fc0cd475de",
    "knee_section": "d50bf2fef7e95a03237364da3e4259e10e068192a6f0921b74f1bd312f492b5a",
}
REGIONS = {
    "torso": "躯干",
    "pelvis": "骨盆",
    "waist_yaw": "腰部转架",
    "leg_L": "左腿",
    "leg_R": "右腿",
    "arm_L": "左臂",
    "arm_R": "右臂",
}
CASES = ["light", "nominal", "heavy"]


def read(path):
    return json.loads((ROBOT / path).read_bytes())


def sha(path):
    with (ROBOT / path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def region(body):
    if body in REGIONS:
        return body
    stem, side = body.rsplit("_", 1)
    assert side in ("L", "R")
    leg = stem.startswith(("hip_", "thigh", "shin", "ankle_", "foot", "forefoot", "heel", "forward_"))
    return ("leg_" if leg else "arm_") + side


def inputs():
    assert sha(CAD + "manifest.json") == PIN
    scene = read(EV + "scene.json")
    assert scene["source_manifest_sha256"] == PIN
    for name, expected in PLATES.items():
        path = IMG + name + ".png"
        assert sha(path) == expected, name
        if name[0].isdigit():
            key = next(x for x in scene if x.startswith(name[:2] + " "))
            with (ROBOT / path).open("rb") as f:
                assert all(
                    abs(px - scene[key][dim] * 0.82) < 1
                    for px, dim in zip(struct.unpack(">II", f.read(24)[16:24]), ("width", "height"))
                )
    exp = read(EV + "export.json")
    assert exp["target_manifest_sha256"] == PIN and exp["passed"]
    for suffix in ("step", "glb"):
        assert exp["sha256"]["gorilla_v10." + suffix] == sha(CAD + "gorilla_v10_1." + suffix)
    preview = read(MODEL + "preview.json")
    assert preview["preview_sha256"] == sha(MODEL + "preview.glb")
    assert preview["source_sha256"] == exp["sha256"]["gorilla_v10.glb"]
    service = read(EV + "assembled_service.json")
    assert service["manifest_sha256"] == PIN and service["static_and_swept_geometry_clear"]
    assert read(EV + "pelvis_views.json")["posed_sha256"] == PIN
    mci = read(HW + "mci.json")
    assert mci["source_manifest_sha256"] == PIN
    audit = read(HW + "audit.json")
    pins = read(EV + "contact/pins.json")
    receipt = read(EV + "contact/receipt.json")
    assert receipt["pin"] == sha(EV + "contact/pins.json")
    for file, h in pins["files"].items():
        path = EV + "contact/catalog.json" if file == "catalog.json" else MODEL + file
        assert sha(path) == h, file
    records = receipt["screen"]
    assert len(records) == 54 and sum(x["pass_screen"] for x in records) == 50
    assert sum(x["recommended_start"] for x in records) == 36
    assert all(x["pass_screen"] for x in records if x["recommended_start"])
    assert receipt["touchdown_saturated"] and not receipt["ppo_started"]
    run = read(EV + "run/summary.json")
    assert run["free_trials"] == 32 and run["all_free_10s_completed"] == 0
    assert (
        next(
            x for x in run["free"] if x["stem"] == "a_0p1" and x["mode"] == "bus" and x["start"] == "motion"
        )["elapsed_s"]
        == 2.638
    )
    assert "a_0p1" in run["envelope_only_no_overrun"]
    assert not run["verified_speed_mps"] and not run["target_5mps_10s"]
    opts = []
    for case in CASES:
        contract = read(MODEL + case + "/contract.json")
        assert contract["cad_manifest_sha256"] == PIN and contract["ledger_sha256"] == sha(HW + "mci.json")
        assert (
            contract["model_sha256"]
            == run["model_bindings"][case]["source_sha"]
            == pins["files"][case + "/robot.xml"]
        )
        assert contract["contact_tread_s"] == 0.004
        assert run["model_bindings"][case]["contract_sha256"] == sha(MODEL + case + "/contract.json")
        s = mci["scenarios"][case]
        assert math.isclose(s["mass_kg"], receipt["masses_kg"][case], abs_tol=1e-7)
        opts.append([s["mass_kg"], *s["com_mm"]])
    with (ROBOT / HW / "components.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1972 and sum(x["category"] == "cad" for x in rows) == 1555
    parts = []
    for row in rows:
        masses = [float(row[c + "_kg"]) for c in CASES]
        parts.append(
            [
                row["name"],
                region(row["mass_owner"]),
                row["mass_owner"],
                row["category"],
                row["mass_grade"],
                row["sku_or_proxy"],
                row["material"],
                row["basis"],
                *[float(row["com_" + a + "_mm"]) for a in "xyz"],
                *masses,
            ]
        )
    for i, c in enumerate(CASES):
        for area in REGIONS:
            kg = math.fsum(x[11 + i] for x in parts if x[1] == area)
            assert math.isclose(kg, audit["regions"][c][area]["mass_kg"], abs_tol=1e-7), (c, area, kg)
        assert math.isclose(math.fsum(x[11 + i] for x in parts), opts[i][0], abs_tol=1e-7)
    trials = []
    for stem in ("a_0p1", "a_0p2", "a_0p3", "a_0p5", "a_1", "a_2", "a_3p5", "a_5", "b_5", "c_5"):
        ref = next(x for x in run["all_trajectories"] if x["stem"] == stem)
        free = next(
            x
            for x in run["free"]
            if x["stem"] == stem and x["dt"] == 0.001 and x["start"] == "motion" and x["mode"] == "bus"
        )
        assert free["elapsed_s"] < 10
        trials.append(
            [stem[0].upper(), ref["speed_mps"], ref["knot_gauge"], ref["dense_gauge"], free["elapsed_s"]]
        )
    assert [x[-1] for x in trials[-3:]] == [0.433, 0.355, 0.436]
    assert read(EV + "run/sha256.json")["run_screen.png"] == sha(IMG + "run_screen.png")
    return dict(
        parts=parts,
        areas=REGIONS,
        options=opts,
        trials=trials,
        manifest=PIN,
        model=sha(MODEL + "nominal/robot.xml"),
    )


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' file: data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
<title>GORILLA 10.1 — Revision C 工程评审</title>
<style>
:root{--ink:#131516;--sheet:#f4f4ef;--acid:#c8fa27;--line:#c6c8c0;--muted:#656861;--g:clamp(20px,5.3vw,106px);--mono:'SFMono-Regular',Consolas,'Liberation Mono',monospace}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:14px}
body{margin:0;color:var(--ink);background:var(--ink);font:16px/1.6 Arial,'Noto Sans CJK SC','PingFang SC','Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}
a,button,input,select{font:inherit;color:inherit}a{text-decoration:none}button{border:none;background:none;cursor:pointer;padding:0}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #78a1fa;outline-offset:3px}
h1,h2,h3,p,figure{margin:0}img{display:block;width:100%;height:auto}button img{pointer-events:none}
.wrap{max-width:2100px;margin:auto;background:var(--sheet)}
.mono,.num,nav,.kicker,small{font:600 12px/1.4 var(--mono);letter-spacing:.065em}
.flex{display:flex;align-items:center;justify-content:space-between;gap:16px}
.dark{color:var(--sheet);background:var(--ink)}
nav{height:68px;padding:0 var(--g);border-bottom:1px solid #444743}
.mark{display:inline-flex;align-items:center;gap:10px;font:900 19px/1 Arial,sans-serif;letter-spacing:-.05em;white-space:nowrap}
.mark svg{display:block;width:35px;height:26px}
nav .links{display:flex;gap:clamp(15px,3vw,52px);font:500 14px/1.2 Arial,'Noto Sans CJK SC',sans-serif;letter-spacing:.03em}
nav a:hover,.dark .link:hover{color:var(--acid)}.acid{color:var(--acid)}
.hero{display:grid;grid-template-columns:52% 48%;border-bottom:3px solid var(--acid)}
.hero-copy{display:flex;flex-direction:column;justify-content:space-between;padding:clamp(38px,4.4vw,86px) 4vw clamp(36px,3.8vw,72px) var(--g)}
.kicker{display:flex;gap:12px;align-items:center;letter-spacing:.09em}
.kicker::before{content:'';width:28px;height:2px;background:currentColor}
h1{font:950 clamp(54px,8.52vw,176px)/.95 'Arial Black',Arial,sans-serif;letter-spacing:.002em;margin:26px 0 15px}
.hero .cap{max-width:540px;font-size:clamp(17px,1.52vw,26px);font-weight:500;letter-spacing:.035em}
.hero-space{margin:clamp(34px,4vw,84px) 0}
.stamp{display:flex;flex-wrap:wrap;gap:20px;align-items:center;font-size:clamp(16px,1.3vw,21px);font-weight:bold}
.stamp b{display:inline-block;width:10px;height:10px;margin-right:10px;background:var(--acid)}
.stamp span+span b{background:none;border:1px solid #aeb1aa}
.hero-copy p{color:#b0b3ac;font-size:14px;margin-top:12px;max-width:490px}
.controls{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.action{display:inline-flex;gap:30px;justify-content:space-between;align-items:center;line-height:1;height:52px;padding:0 20px;font-weight:650;font-size:14px;border:1px solid #626560}
.action.primary,.action:hover{background:var(--acid);color:var(--ink);border-color:var(--acid)}
.action.primary:hover{background:#e2ff85}
.action i{font-style:normal;font-size:20px}
.hero-photo{position:relative;background:#878e95;aspect-ratio:1485/1688;overflow:hidden}
.hero-photo button.zoom{height:100%;width:100%;cursor:zoom-in}
.hero-photo img{width:100%;height:100%;object-fit:contain}
.switch{position:absolute;bottom:22px;right:24px;display:flex;gap:1px;box-shadow:0 3px 12px #1112}
.switch button{padding:10px 15px;font-size:13px;font-weight:600;background:#171918;color:white}
.switch button[aria-pressed=true]{background:var(--acid);color:var(--ink)}
.hero-frame{position:absolute;left:22px;top:24px;font:700 12px var(--mono);letter-spacing:.03em;color:#151717;pointer-events:none}
.statstrip{display:grid;grid-template-columns:1.5fr 1fr 1fr 1fr;padding:32px var(--g) 34px;border-bottom:1px solid var(--line);gap:24px}
.statstrip div:not(:first-child){border-left:1px solid var(--line);padding-left:clamp(18px,3vw,64px)}
.statstrip label{display:block;color:var(--muted);font-size:14px}
.statstrip strong{display:block;font:700 clamp(38px,4.15vw,80px)/1.13 Arial,sans-serif;letter-spacing:-.039em}
.statstrip small{padding-left:8px;letter-spacing:0;font-size:15px}
section{padding:clamp(64px,6.6vw,120px) var(--g)}
.section-head{align-items:flex-end;margin-bottom:32px}
.num{margin-bottom:13px;letter-spacing:.1em;display:flex;align-items:center;gap:12px}
.num:after{content:'';width:48px;height:2px;background:#a1c600}.dark .num:after{background:var(--acid)}
h2{font-size:clamp(32px,3.25vw,62px);font-weight:760;line-height:1.2;letter-spacing:-.045em}
h3{font-size:clamp(22px,1.9vw,33px);line-height:1.35;letter-spacing:-.03em}
.fine{font-size:14px;color:var(--muted)}.dark .fine{color:#b3b7b2}
.link{display:inline-flex;align-items:center;gap:7px;line-height:1.8;font-weight:500;font-size:14px;border-bottom:1px solid currentColor}
.link:after{content:'↗';font-size:16px}.link:hover{color:#557000}
.plates{display:grid;grid-template-columns:1.37fr 1fr 1.37fr 1fr;gap:12px}
.plate{display:block;position:relative;cursor:zoom-in;overflow:hidden;background:#93999e}
.plate img{height:100%;object-fit:cover;transition:transform .32s ease}
.plates .plate:nth-child(-n+4){aspect-ratio:.63}
.plates .plate:nth-child(odd):nth-child(-n+4){aspect-ratio:.865}
.plates .plate{overflow:visible;margin-bottom:34px}.plates .plate span{top:calc(100% + 5px);left:0;background:none;color:var(--ink);padding:3px 0}
.plates .plate:hover img{transform:none;outline:2px solid #89a508}
.plates .plate:hover span{background:var(--acid)}
.plates .plate:nth-child(n+5){grid-column:span 2;aspect-ratio:1.83}
.plate span{position:absolute;top:12px;left:12px;color:#121412;font:700 12px var(--mono);background:#f4f4eff0;padding:4px 8px;letter-spacing:.04em}
.plate:hover img{transform:scale(1.025)}.plate:hover span{background:var(--acid)}
.parts{display:grid;grid-template-columns:34% 1fr;gap:5%;align-items:start}
.parts button.pick{display:flex;gap:15px;align-items:center;text-align:left;width:100%;border-top:1px solid #484b48;padding:18px 0;font-weight:600;font-size:17px}
.pick .id{color:#aaa;font:13px var(--mono)}
.pick:after{content:'↗';margin-left:auto;font-size:17px}
.pick[aria-pressed=true],.pick[aria-pressed=true] .id,.pick:hover{color:var(--acid)}
.pick[aria-pressed=true]:after{content:'→'}
.parts .plate{width:100%;height:clamp(380px,37vw,700px);background:#242729}
.parts .plate img{object-fit:contain}
.caption{margin-top:20px;display:flex;align-items:start;gap:24px;justify-content:space-between}
.caption p{max-width:78%;font-size:15px;color:#d4d7cf}
.caption .link{flex-shrink:0}
.metrics{display:grid;grid-template-columns:1fr 1fr;gap:40px;padding:26px 0 32px;border-top:1px solid var(--ink)}
.segment{display:flex;gap:1px}
.segment button{padding:10px 22px;background:#e4e6de;color:#484c44;font-weight:600;font-size:14px}
.segment button[aria-pressed=true]{background:var(--ink);color:var(--acid)}
.segment button:hover{box-shadow:inset 0 -3px #84a300}
.big{font:bold clamp(48px,5.2vw,102px)/1.23 Arial;letter-spacing:-.065em;margin-top:20px}
.big small{font-size:22px;letter-spacing:0}
.bar{display:grid;align-items:center;grid-template-columns:74px 1fr 82px;gap:12px;width:100%;font-size:14px;padding:3px 0;text-align:left}
.bar div{background:#e3e5dc;height:9px}.bar i{display:block;height:100%;background:#464b48}.bar span:last-child{text-align:right;font:14px var(--mono)}
.bar[aria-pressed=true] i,.bar:hover i{background:#8caa00}
.bar[aria-pressed=true]{font-weight:bold}
.filters{display:grid;grid-template-columns:2fr 1fr 1fr auto;gap:8px}
.filters input,.filters select,.filters button{min-width:0;width:100%;height:46px;background:#fff;border:1px solid #c1c5ba;padding:0 14px;border-radius:0;font-size:14px}
.filters button{background:transparent}
.filters button:hover{background:#e8e9df}.result{padding:15px 0;font-size:14px}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:14px;text-align:left}
td,th{padding:12px 12px;line-height:1.45;overflow-wrap:anywhere}
th{background:#222624;color:var(--sheet);font-weight:500}
td{border-bottom:1px solid var(--line)}
#ledger th:first-child{width:45%}#ledger th:nth-child(2){width:18%}#ledger th:nth-child(3){width:20%}
td:last-child,th:last-child{text-align:right}
#ledger td:last-child{font-family:var(--mono)}
#ledger td:first-child button{cursor:pointer;display:flex;gap:10px;overflow-wrap:anywhere;align-items:start;text-align:left}
#ledger td:first-child button:before{content:'+';font:bold 16px var(--mono);padding-top:2px}
#ledger tbody tr:hover{background:#e8eadf}
.pager{display:flex;align-items:center;gap:12px;justify-content:flex-end;margin-top:18px}
.pager button{border:1px solid #bbbeb6;min-width:40px;height:40px}
.pager button:disabled{opacity:.3;cursor:default}
.pager button:enabled:hover{background:var(--acid)}
.tests{display:grid;grid-template-columns:1fr 1fr;gap:6%}
.test{border-top:1px solid #5b615b;padding-top:26px}
.test .figure{font:700 clamp(54px,5vw,89px)/1.2 Arial;letter-spacing:-.06em;margin-bottom:14px}
.test .figure span{font-size:.53em;letter-spacing:0}
.test p{color:#c6ccc3;margin:14px 0 22px;max-width:560px}
.test .link{margin:0 15px 10px 0}
.plot{margin:40px 0 25px;cursor:zoom-in;display:block;width:100%}
details summary{cursor:pointer;padding:15px 0;border-top:1px solid #565b55}
details table{margin-bottom:12px}.dark td{border-color:#404341}
.modelgroup{display:grid;grid-template-columns:1fr 1fr;gap:6%}
.files a{display:flex;gap:12px;align-items:center;border-top:1px solid var(--line);padding:17px 0}
.files a:hover{background:#e6eadb}
.files a span{margin-left:auto;font:14px var(--mono);color:#545955}
.files a:after{content:'↗'}
.hash{margin-top:45px;padding-top:20px;border-top:1px solid var(--line);overflow-wrap:anywhere}
.hash code{font-size:12px}
footer{padding:24px var(--g);border-top:3px solid var(--acid)}
dialog{background:var(--ink);color:white;border:1px solid #616762;padding:0;max-height:92dvh;max-width:94vw;overscroll-behavior:contain}
dialog::backdrop{background:#090c0eea}
dialog .flex{padding:14px 20px;font-size:15px}
dialog img{max-height:78dvh;max-width:91vw;width:auto}
body:has(dialog[open]){overflow:hidden}
dialog button{width:39px;height:36px;border:1px solid #788078;font-size:21px}
dialog button:hover{color:var(--acid)}
#info{background:var(--sheet);color:var(--ink);width:640px;padding:22px 26px}
#info .flex{padding:0 0 20px}
#info dl{display:grid;grid-template-columns:105px 1fr;gap:12px;font-size:14px}
#info dt{color:#666d62}#info dd{margin:0;overflow-wrap:anywhere}
#info h3{overflow-wrap:anywhere}
@media(min-width:1650px){.hero-copy{padding-right:7%}}
@media(max-width:1060px) and (min-width:761px){
:root{--g:32px}.hero-copy{padding-right:20px}.hero-copy p{font-size:13px}.hero-space{margin:20px 0}
.hero-photo{align-self:stretch;aspect-ratio:auto}
.hero-photo img{object-fit:cover}
.action{height:46px;gap:10px;padding:0 13px}.caption{flex-wrap:wrap;gap:8px}.caption p{max-width:100%}
}
@media(max-width:760px){
:root{--g:20px}
nav{height:58px}.mark{font-size:16px}.mark svg{width:26px}
nav .links{font-size:13px;gap:14px}nav .links a:nth-child(2),nav .mono{display:none}
.hero{display:flex;flex-direction:column;position:relative}.hero-copy{display:contents}
.hero-name{order:1;padding:26px var(--g) 20px}
h1{font-size:17.2vw;line-height:1;margin:13px 0 6px}
.hero .cap{font-size:16px}.hero-space{order:2;margin:0;padding:0 var(--g) 22px}
.stamp{font-size:15px;gap:17px}.hero-space p{font-size:13px;margin-top:8px}
.hero-photo{order:3;aspect-ratio:1218/1384;max-height:640px}
.switch{right:12px;bottom:12px}.switch button{padding:9px 13px;font-size:12px}.hero-frame{left:12px;top:14px}
.hero .controls{order:4;display:grid;grid-template-columns:1fr 1fr;padding:18px var(--g);gap:9px}
.action{height:46px;gap:10px;padding:0 13px;font-size:13px}
.statstrip{grid-template-columns:1fr 1fr;gap:18px 16px;padding:22px var(--g)}
.statstrip div:nth-child(3){border:none;padding:0}
.statstrip strong{font-size:35px}.statstrip label{font-size:13px}
.section-head{align-items:flex-start;flex-direction:column;margin-bottom:24px;gap:12px}
.plates{grid-template-columns:1.37fr 1fr;gap:8px}.plate span{top:7px;left:7px;font-size:11px}
.parts,.metrics,.tests,.modelgroup{display:block}
.parts .plate{height:clamp(265px,80vw,460px)}
.parts .choices{display:grid;grid-template-columns:repeat(3,1fr);gap:0 6px;margin-bottom:18px}
.parts button.pick{width:100%;padding:10px 0;font-size:13px;border-top:1px solid #444;gap:4px}
.pick .id{font-size:10px}.pick:after,.pick[aria-pressed=true]:after{display:none}
.caption{display:block;margin-top:14px}.caption p{max-width:100%;margin-bottom:10px}
.metrics{padding:20px 0}.segment button{flex:1;padding:10px 8px}#bars{margin-top:16px}
.filters{grid-template-columns:1fr 1fr 60px}.filters input{grid-column:1/-1}.filters select{padding:0 6px}
.filters button{padding:0}.result{flex-wrap:wrap;gap:4px;font-size:13px}
td,th{font-size:12px;padding:10px 6px}#ledger th:first-child{width:50%}#ledger th:nth-child(2){width:18%}
#ledger td:nth-child(3),#ledger th:nth-child(3){display:none}
#ledger td:first-child button{gap:5px;font-size:12px}
.pager{gap:8px}.pager button{min-width:35px}.tests .test+.test{margin-top:30px}
.files a{font-size:14px}.files a span{font-size:12px}#info{padding:16px}#info dl{grid-template-columns:80px 1fr}
footer .mono{font-size:10px}dialog .flex{padding:10px 12px}dialog button{flex-shrink:0}
}
@media(max-width:1060px){.switch{right:10px;top:44%;bottom:auto;flex-direction:column}.switch button{padding:10px;font-size:12px}}
@media(max-width:375px){nav .links{gap:9px;font-size:12px}nav .links a{white-space:nowrap}nav .mark{gap:4px;font-size:14px}.action{font-size:12px;padding:0 10px}.switch{right:6px}.switch button{padding:9px 7px}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important}}
</style></head>
<body>
<div class="wrap" id="top">
<nav class="flex dark" aria-label="页面导航">
<a class="mark" href="#top"><svg viewBox="0 0 42 30" aria-hidden="true"><path fill="#c8fa27" d="M1 22 13 1h9L10 22zm13 0L26 1h9L23 22zm13 0 8-14 6 14zM1 26h40v3H1z"/></svg>SAI ROBOTS</a>
<div class="links"><a href="#views">整机</a><a href="#inspect">检修</a><a href="#mass">质量</a><a href="#tests">仿真</a><a href="#files">模型</a></div>
<span class="mono">ENGINEERING &nbsp;/&nbsp; <span class="acid">REV C</span></span>
</nav>
<main>
<header class="hero dark">
<div class="hero-copy">
<div class="hero-name"><span class="kicker acid">V10.1 &nbsp; / &nbsp; REVISION C</span><h1>GORILLA</h1><div class="cap">双足机器人 &nbsp; / &nbsp; 整机工程评审</div></div>
<div class="hero-space">
<div class="stamp"><span><b></b>站立可重放</span><span><b></b>走跑未验证</span></div>
<p>指定起姿通过 2 秒仿真筛查。硬件仍在选型，尚未实测。</p>
</div>
<div class="controls"><a class="action primary" href="../../models/full/gorilla_v10_1/preview.glb" download>预览模型 · GLB <i>↓</i></a><a class="action" href="#files">完整模型与数据 <i>↘</i></a></div>
</div>
<div class="hero-photo">
<button class="zoom" aria-label="放大整机图" id="heroOpen"><img id="heroImg" src="../../images/v10_1/02_full_front.png" alt="Gorilla 整机前侧" fetchpriority="high"></button>
<span class="hero-frame" id="frame">01 / 02</span>
<div class="switch" aria-label="整机视角"><button aria-pressed="true" data-hero="0">前侧</button><button aria-pressed="false" data-hero="1">后侧</button></div>
</div>
</header>
<div class="statstrip">
<div><strong>452.52<small>kg</small></strong><label>名义装机质量估算</label></div>
<div><strong>1,555</strong><label>装配件实例</label></div>
<div><strong>51</strong><label>运动刚体</label></div>
<div><strong>30</strong><label>电机通道</label></div>
</div>
<section id="views">
<div class="flex section-head"><div><div class="num">01 &nbsp; / &nbsp; ASSEMBLY</div><h2>整机六视图</h2></div><p class="fine">选择视图放大，使用方向键切换。</p></div>
<div id="plates" class="plates"></div>
</section>
<section class="dark" id="inspect">
<div class="flex section-head"><div><div class="num">02 &nbsp; / &nbsp; INSPECTION</div><h2>从外骨骼到传动</h2></div><a class="link" href="../../evidence/v10_1/assembled_service.json">停机检修几何记录</a></div>
<div class="parts"><div class="choices" id="picks"></div>
<figure><button class="plate" id="inspectOpen" aria-label="查看检修大图"><img id="partImg" loading="lazy" alt="检修图"><span>＋</span></button>
<figcaption class="caption"><p id="partText" aria-live="polite"></p><a id="inspectLink" class="link">查看依据</a></figcaption></figure>
</div>
</section>
<section id="mass">
<div class="flex section-head"><div><div class="num">03 &nbsp; / &nbsp; MASS PROPERTIES</div><h2>质量与重心</h2></div><a class="link" href="../../hardware/v10_1/components.csv" download>逐件质量表 · CSV</a></div>
<div class="metrics">
<div><div class="segment" id="cases"><button data-case="0" aria-pressed="false">轻估</button><button data-case="1" aria-pressed="true">名义</button><button data-case="2" aria-pressed="false">重估</button></div>
<div class="big"><span id="kg"></span> <small>kg</small></div>
<p id="com"></p><p class="fine">整机质心坐标，X 向右、Y 向前、Z 向上。三档均为估算。</p></div>
<div><div id="bars"></div><p class="fine">各分区质量 · kg　选择横条筛选明细</p></div>
</div>
<div class="filters">
<input id="search" type="search" aria-label="搜索质量表" placeholder="查找部件、型号、材料或运动体" autocomplete="off">
<select id="area" aria-label="运动分区"><option value="">全部分区</option></select>
<select id="kind" aria-label="质量类型"><option value="">全部类型</option><option value="cad">装配件</option><option value="budget">装机预留</option></select>
<button id="reset">清除</button>
</div>
<div class="flex result" aria-live="polite"><span id="count"></span><span id="total"></span></div>
<table id="ledger"><thead><tr><th>组件标识</th><th>分区</th><th>质量依据</th><th><button id="sort">质量 kg ↓</button></th></tr></thead><tbody id="rows"></tbody></table>
<div class="pager"><button data-page="first" aria-label="首页">«</button><button data-page="prev" aria-label="上一页">‹</button><span id="page" class="mono"></span><button data-page="next" aria-label="下一页">›</button><button data-page="last" aria-label="末页">»</button></div>
<p class="fine">1,555 个装配件实例与 417 条装机预留。选择组件查看质量档、归属刚体和位置。</p>
</section>
<section class="dark" id="tests">
<div class="flex section-head"><div><div class="num">04 &nbsp; / &nbsp; DYNAMICS</div><h2>仿真边界</h2></div><span class="fine">物理步长 1 ms　·　控制频率 50 Hz　·　未启动 PPO</span></div>
<div class="tests">
<div class="test"><div class="figure acid">36 <span>/ 36</span></div><h3>推荐起姿的 CPU / GPU 对照</h3>
<p>常温屈膝 44°，热降额时改用 39°。三档质量的 2 秒定足测试均通过约定误差范围。热态保持 44° 的另外 18 组中有 4 组未通过，触地压力测试也出现驱动饱和。</p>
<a class="link" href="../../evidence/v10_1/contact/receipt.json">接收端验收记录</a><a class="link" href="../../evidence/v10_1/contact/stress.json">接触压力测试</a></div>
<div class="test"><div class="figure">0 <span>/ 32</span></div><h3>自由回放均未持续到 10 秒</h3>
<p>0.1 m/s 参考动作满足驱动和功率预算，仍在 2.638 秒失稳。5 m/s 下三种膝驱方案均在首个步态周期内失稳。结论限于当前轨迹与跟踪器。</p>
<a class="link" href="../../evidence/v10_1/run/free_trials.csv">自由回放数据</a><a class="link" href="../../evidence/v10_1/run/airborne.csv">腾空节点</a></div>
</div>
<button class="plot" id="chart" aria-label="放大动力学筛查图"><img loading="lazy" src="../../images/v10_1/run_screen.png" alt="空载 5 m/s 左髋俯仰力矩与骨盆高度"></button>
<details><summary>展开速度样本与失稳时刻</summary>
<p class="fine">标称质量、在轨起步。力速倍数大于 1 即超出连续包络。A 低比双机，B 高速双机，C 近端传动。</p>
<table><thead><tr><th>方案</th><th>目标 m/s</th><th>节点倍数</th><th>加密倍数</th><th>失稳 s</th></tr></thead><tbody id="speeds"></tbody></table>
<a class="link" href="../../evidence/v10_1/run/review_zh.md">完整筛查说明</a></details>
</section>
<section id="files">
<div class="flex section-head"><div><div class="num">05 &nbsp; / &nbsp; SOURCE FILES</div><h2>候选模型与依据</h2></div><p class="fine">研究用工程候选，尚未通过制造或实机验收。</p></div>
<div class="modelgroup"><div class="files">
<a href="../../models/full/gorilla_v10_1/preview.glb" download>轻量外观预览 <span>GLB · 47.4 MiB</span></a>
<a href="../../cad/exports/v10_1/gorilla_v10_1.glb" download>完整装配网格 <span>GLB · 178.5 MiB</span></a>
<a href="../../cad/exports/v10_1/gorilla_v10_1.step" download>工程装配模型 <span>STEP · 247.1 MiB</span></a>
<a href="../../hardware/v10_1/mci.json">逐体质量与惯量 <span>JSON</span></a>
<a href="../../hardware/v10_1/mass_budget_zh.md">质量分配说明 <span>MD</span></a>
<a href="../../hardware/v10_1/drives.csv">电机与传动映射 <span>CSV</span></a>
</div><div class="files">
<a href="../../models/full/gorilla_v10_1/light/robot.xml">轻估物理模型 <span>MJCF</span></a>
<a href="../../models/full/gorilla_v10_1/nominal/robot.xml">名义物理模型 <span>MJCF</span></a>
<a href="../../models/full/gorilla_v10_1/heavy/robot.xml">重估物理模型 <span>MJCF</span></a>
<a href="../../models/full/gorilla_v10_1/nominal/contract.json">名义控制接口 <span>JSON</span></a>
<a href="../../evidence/v10_1/contact/catalog.json">接收端模型清单 <span>JSON</span></a>
<a href="../../evidence/v10_1/contact/pins.json">接收端文件校验 <span>SHA-256</span></a>
</div></div>
<div class="hash fine"><p>整机清单 &nbsp; <code id="cadHash"></code></p><p>名义模型 &nbsp; <code id="simHash"></code></p></div>
</section></main>
<footer class="dark flex"><span class="mono">GORILLA &nbsp;/&nbsp; V10.1 &nbsp; C</span><a class="link" href="#top">回到顶部</a></footer>
</div>
<dialog id="light"><div class="flex"><div><button id="previous" aria-label="上一张">←</button><button id="next" aria-label="下一张">→</button></div><span id="lightName"></span><button id="close" aria-label="关闭">×</button></div><img id="large" alt="放大视图"></dialog>
<dialog id="info"><div class="flex"><span class="mono">COMPONENT / <span id="code"></span></span><button id="dismiss" aria-label="关闭">×</button></div><h3 id="component"></h3><dl id="values"></dl></dialog>
<script id="data" type="application/json">__DATA__</script>
<script>
'use strict';
const $=id=>document.getElementById(id);
const db=JSON.parse($('data').textContent);
const imgRoot='../../images/v10_1/';
const file=key=>imgRoot+key+'.png';
const hero=[['02_full_front','前侧'],['01_rear_full','后侧']];
const views=[['05_front','正面'],['06_side','右侧'],['03_rear_straight','背面'],['14_left','左侧'],['13_top','俯视'],['15_bottom','仰视']];
const detail=[
 ['07_cabinet','主机箱','从背部撤去外层面板，检查内部电子设备与支承位置。此处仅展示空间布置，尚无实机温升数据。','hardware/v10_1/services.json'],
 ['04_back','背部接口','对照检修前的完整背板、两侧风道和中央维护区域。','evidence/v10_1/assembled_service.json'],
 ['08_leg_bay','大腿内舱','局部剖开大腿外骨骼，检查内部器件与承托结构之间的空间。','hardware/v10_1/routes.csv'],
 ['09_pack_pair','电芯托盘','左右电芯位置与托盘占位。质量账计入 156 个电芯位置，电池与配电安全仍需验证。','evidence/v10_1/power_loads.json'],
 ['drawer','骨盆抽屉','检视独立支承时抽屉抽出所需的空间。只检查停机状态下的几何路径。','evidence/v10_1/assembled_service.json'],
 ['10_arm','手臂外骨骼','从肩部到腕部，查看外骨骼轮廓、关节开口与覆盖范围。','evidence/v10_1/motion/shoulder_roll.json'],
 ['11_arm_inside','手臂传动','对照同一侧手臂的内部传动与关节布局。独立关节限位不能保证所有组合姿态无干涉。','evidence/v10_1/motion/shoulder_yaw.json'],
 ['12_knee','双驱膝轴','每膝两路电机共轴驱动。选用 32∶1 传动比，并联扭簧按 310 N·m/rad 建模。','evidence/v10_1/inertia.json'],
 ['knee_section','膝部剖面','查看减速器内部剖面。弹簧直段有限元仅覆盖纯扭转，尚未验证端部疲劳。','evidence/v10_1/spring_fe.json']];
function el(tag,txt){const n=document.createElement(tag);if(txt!=null)n.textContent=txt;return n}
let gallery=hero,current=0,heroIndex=0,partIndex=0;
function showPic(offset=0){
 current=(current+offset+gallery.length)%gallery.length;
 const [src,title]=gallery[current];
 $('large').src=file(src);$('large').alt=title;$('lightName').textContent=title;
 $('previous').parentElement.hidden=gallery.length===1;
}
function zoom(arr,i){gallery=arr;current=i;showPic();$('light').showModal()}
$('close').onclick=()=>$('light').close();
$('previous').onclick=()=>showPic(-1);$('next').onclick=()=>showPic(1);
$('light').onkeydown=ev=>{if(ev.key==='ArrowRight')showPic(1);if(ev.key==='ArrowLeft')showPic(-1)};
for(const item of document.querySelectorAll('dialog'))item.addEventListener('click',ev=>{if(ev.target===item)item.close()});
function pressed(sel,i){document.querySelectorAll(sel).forEach((n,j)=>n.setAttribute('aria-pressed',j===i))}
document.querySelectorAll('[data-hero]').forEach((b,i)=>b.onclick=()=>{
 heroIndex=i;pressed('[data-hero]',i);$('heroImg').src=file(hero[i][0]);$('heroImg').alt='整机'+hero[i][1];$('frame').textContent='0'+(i+1)+' / 02';
});
$('heroOpen').onclick=()=>zoom(hero,heroIndex);
views.forEach(([key,title],i)=>{
 const btn=el('button'),im=el('img');btn.className='plate';im.alt=title;im.loading='lazy';im.src=file(key);
 btn.append(im,el('span',title));btn.onclick=()=>zoom(views,i);$('plates').append(btn);
});
function inspect(i){partIndex=i;pressed('.pick',i);const [key,label,desc,href]=detail[i];$('partImg').src=file(key);$('partImg').alt=label;$('partText').textContent=desc;$('inspectLink').href='../../'+href}
detail.forEach((v,i)=>{const b=el('button'),id=el('span','0'+(i+1));id.className='id';b.className='pick';b.append(id,v[1]);b.onclick=()=>inspect(i);$('picks').append(b)});
inspect(0);$('inspectOpen').onclick=()=>zoom(detail,partIndex);$('chart').onclick=()=>zoom([['run_screen','5 m/s 动力学筛查']],0);
const grades={budget:'预算估计',alloy_hardware:'合金五金',formed_structure:'成形结构',cell_max_only:'电芯上限',design_budget:'设计预算',flex_composite:'柔性复材',geometry:'几何推算',catalog:'供应商规格',size_proxy:'尺寸估算'};
let scenario=1,order=-1,page=0,last=0;
const partMass=r=>r[11+scenario];
function info(row){
 $('component').textContent=row[0];$('code').textContent=String(db.parts.indexOf(row)+1).padStart(4,'0');
 $('values').replaceChildren();
 const fields=[['分区',db.areas[row[1]]+' · '+row[2]],['类型',row[3]==='cad'?'装配件':'装机预留'],['质量依据',grades[row[4]]],['型号或估算',row[5]],['材料',row[6]],['三档质量',row.slice(11).map(x=>x.toFixed(5)).join(' / ')+' kg'],['质心位置',row.slice(8,11).map(x=>x.toFixed(2)).join(' / ')+' mm'],['估算说明',row[7]]];
 for(const [k,v]of fields)if(v)$('values').append(el('dt',k),el('dd',v));
 $('info').showModal();
}
$('dismiss').onclick=()=>$('info').close();
const searchIndex=new Map(db.parts.map(r=>[r,[...r.slice(0,8),db.areas[r[1]],grades[r[4]]].join(' ').toLowerCase()]));
function render(reset=true){
 if(reset)page=0;
 const area=$('area').value,kind=$('kind').value,terms=$('search').value.toLowerCase().trim().split(/\s+/);
 const data=db.parts.filter(r=>(!area||area===r[1])&&(!kind||((kind==='cad')===(r[3]==='cad')))&&terms.every(w=>searchIndex.get(r).includes(w)));
 data.sort((a,b)=>order*(partMass(a)-partMass(b)));
 const size=12;last=Math.max(0,Math.ceil(data.length/size)-1);page=Math.min(last,Math.max(page,0));
 $('rows').replaceChildren();
 for(const row of data.slice(page*size,(page+1)*size)){
  const tr=el('tr'),td=el('td'),b=el('button',row[0]);b.onclick=()=>info(row);td.append(b);tr.append(td,el('td',db.areas[row[1]]),el('td',grades[row[4]]),el('td',partMass(row).toFixed(5)));$('rows').append(tr);
 }
 if(!data.length){const td=el('td','未找到匹配部件。请修改搜索词或清除筛选。');td.colSpan=4;const tr=el('tr');tr.append(td);$('rows').append(tr)}
 $('count').textContent=data.length.toLocaleString('en-US')+' / 1,972 条';$('total').textContent='筛选合计 '+data.reduce((z,r)=>z+partMass(r),0).toFixed(4)+' kg';
 $('page').textContent=(page+1)+' / '+(last+1);$('sort').textContent='质量 kg '+(order===-1?'↓':'↑');
 document.querySelectorAll('[data-page]').forEach((b,i)=>b.disabled=i<2?page===0:page===last);
 document.querySelectorAll('.bar').forEach(b=>b.setAttribute('aria-pressed',b.dataset.value===area));
}
const areas=Object.entries(db.areas);for(const [k,v]of areas)$('area').add(new Option(v,k));
function setScenario(i){
 scenario=i;pressed('[data-case]',i);const [mass,...com]=db.options[i];
 $('kg').textContent=mass.toFixed(4);$('com').textContent=com.map(x=>x.toFixed(3)).join('　/　')+' mm';
 const kg=areas.map(([k])=>db.parts.reduce((z,r)=>z+(r[1]===k?partMass(r):0),0));
 $('bars').replaceChildren();
 areas.forEach(([k,label],j)=>{const b=el('button'),g=el('div'),line=el('i');b.className='bar';b.dataset.value=k;line.style.width=(100*kg[j]/Math.max(...kg))+'%';g.append(line);b.append(el('span',label),g,el('span',kg[j].toFixed(3)));b.onclick=()=>{$('area').value=$('area').value===k?'':k;render()};$('bars').append(b)});
 render();
}
document.querySelectorAll('[data-case]').forEach((b,i)=>b.onclick=()=>setScenario(i));
document.querySelectorAll('[data-page]').forEach((b,i)=>b.onclick=()=>{page=[0,page-1,page+1,last][i];render(false)});
for(const id of ['search','area','kind'])$(id).oninput=()=>render();
$('reset').onclick=()=>{$('area').value=$('kind').value=$('search').value='';order=-1;render()};
$('sort').onclick=()=>{order*=-1;render()};
setScenario(1);
for(const [route,v,u,peak,s]of db.trials){const tr=el('tr');for(const col of [route,v.toFixed(1),u.toFixed(2),peak.toFixed(2),s.toFixed(3)])tr.append(el('td',col));$('speeds').append(tr)}
$('cadHash').textContent=db.manifest;$('simHash').textContent=db.model;
</script></body></html>"""


class Check(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = set()
        self.ids = set()
        self.anchors = set()

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "id":
                assert v not in self.ids
                self.ids.add(v)
            if k in ("src", "href") and v:
                if v.startswith("#"):
                    self.anchors.add(v[1:])
                else:
                    self.files.add(v)


def build():
    data = inputs()
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    page = TEMPLATE.replace("__DATA__", raw)
    check = Check()
    check.feed(page)
    assert check.anchors <= check.ids
    files = (
        check.files
        | {"../../" + IMG + key + ".png" for key in PLATES}
        | {"../../" + IMG + n + ".png" for n in ("drawer", "knee_section")}
    )
    files.update("../../" + x for x in re.findall(r"'((?:hardware|evidence)/v10_1/[\w./]+)'", TEMPLATE))
    for src in files:
        p = (TARGET.parent / src).resolve()
        assert p.is_relative_to(ROBOT) and p.is_file(), src
    TARGET.write_text(page, encoding="utf-8")
    print(
        f"{len(files)} source files present. {len(data['parts'])} components. {TARGET.stat().st_size} bytes."
    )


if __name__ == "__main__":
    build()

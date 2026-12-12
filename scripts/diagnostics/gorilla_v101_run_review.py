"""Summarize same-sample trajectory and free-replay results, checking all artifact bindings."""

import argparse
import csv
import json
from pathlib import Path
import numpy as np
import mujoco as mj
import casadi as ca
from gorilla_v101_run_spatial import digest, write, OUT


def read(path):
    return json.loads(path.read_text())


def export(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def static_margins(sim):
    # At the same pose and GRF, changing only a parallel joint spring shifts
    # the actuator's gravity-compensation torque by (k_new - k_old) * theta.
    # No modified closed-loop stability or spring fatigue claim follows.
    result = []
    owner = read(sim / "drives.json")
    for scenario in ("nominal", "heavy", "light"):
        c = read(sim / scenario / "contract.json")
        idx = [i for i, n in enumerate(c["actuator_order"]) if n.startswith("k_")]
        assert len(idx) == 4
        for posture, state in [("idle", c), ("shallow", c["hot_start"])]:
            angle = np.asarray(state["start"])[np.asarray(c["qpos_indices"])[idx]]
            base = np.asarray(state["ff"])[idx]
            full = np.asarray(c["limit"])[idx]
            hot = full * c["hot_factor"]
            for spring in (0.0, 250.0, 282.0, 282.75, 284.51, 308.019, 310.0, 334.31, 336.4, 337.0):
                effort = base + 0.5 * (spring - owner["knee_spring_nm_per_rad"]) * angle
                j = int(np.argmax(abs(effort)))
                result.append(
                    dict(
                        mass=scenario,
                        posture=posture,
                        knee_angle_deg=np.rad2deg(angle[j]),
                        k_nm_per_rad=spring,
                        motor=c["actuator_order"][idx[j]],
                        required_nm=effort[j],
                        nominal_nm=full[j],
                        hot_nm=hot[j],
                        hot_margin_nm=hot[j] - abs(effort[j]),
                        hot_limit_min_spring_nm_rad=owner["knee_spring_nm_per_rad"]
                        + 2 * (hot[j] - base[j]) / angle[j],
                        line_energy_j=0.5 * spring * angle[j] ** 2,
                    )
                )
    return result


def review(root, out=None):
    root = root.resolve()
    folder = out.resolve() if out else root / "run_work/delivery"
    sim = root / "runtime_work/integrated"
    comparison = []
    axes = []
    free = []
    aux = []
    ratios = []
    air = []
    source = {}
    for path in sorted(folder.glob("*_evaluation.json")):
        stem = path.name.removesuffix("_evaluation.json")
        d = read(path)
        signal = folder / (stem + "_signals.npz")
        nominal = folder / (stem + ".json")
        r = read(nominal)
        mass = r["mass_case"]
        current = sim / mass
        assert d["signals_sha256"] == digest(signal)
        assert d["trajectory_sha256"] == digest(nominal)
        assert d["mjcf_sha256"] == r["source_sha"] == digest(current / "robot.xml")
        assert r["mci_sha256"] == digest(current / "mci.json")
        assert r["nominal_drive_sha256"] == digest(sim / "drives.json")
        assert r["contract_sha256"] == digest(current / "contract.json")
        assert r["initialization"]["sha256"] == digest(folder / r["initialization"]["path"])
        if "source_components_sha256" in r["drive"]:
            assert r["drive"]["source_components_sha256"] == digest(root / "mass_work/final/components.csv")
        source[mass] = {
            k: r[k] for k in ("source_sha", "mci_sha256", "nominal_drive_sha256", "contract_sha256")
        }
        checks = d["checks"]["both_steps_dense"]
        assert checks["symbolic_error"] < 1e-6 and checks["arm_projection_error_nm"] < 1e-6
        assert d["min_rank"] == 16
        data = np.load(signal, allow_pickle=False)
        assert data["torque_nm"].shape == (d["dense_samples"], 30)
        assert np.isfinite(data["qpos"]).all()
        mode = "bus_hot_low" if r["hot"] else "bus"
        envelope = d["cases"][mode]
        initial = envelope["first_overload"]
        gauges = data[mode + "_normalized_inequality"]
        names = list(data["motor_names"])
        knee = [i for i, n in enumerate(names) if n.startswith("k_")]
        assert len(knee) == 4
        max_k = np.unravel_index(abs(data["torque_nm"][:, knee]).argmax(), (d["dense_samples"], 4))
        ki, kj = max_k[0], knee[max_k[1]]
        clock = data["time_s"]
        assert np.max(abs(data[mode + "_mechanical_w"] - data["torque_nm"] * data["motor_rad_s"])) < 1e-8
        grf = data["force_N"]
        if r["success"] and r["support"] + 1 < r["N"]:
            # Exclude touchdown, takeoff, mirrored samples and all interpolation.
            knots = np.arange(r["support"] + 1, r["N"]) * d["samplings_per_interval"]
            assert np.max(abs(grf[knots])) < 0.01
            assert np.max(data["base_force_error_N"][knots]) < 0.1
            assert np.max(data["base_moment_error_Nm"][knots]) < 0.1
            at, i_motor = np.unravel_index(gauges[knots].argmax(), gauges[knots].shape)
            fi = knots[at]
            peak = data["unqualified_peak_envelope"][knots]
            p_at, p_motor = np.unravel_index(peak.argmax(), peak.shape)
            pi = knots[p_at]
            assert peak[p_at, p_motor] > 0.0
            air.append(
                dict(
                    stem=stem,
                    scenario=mass,
                    speed_mps=r["speed"],
                    interior_knots=len(knots),
                    time_s=clock[fi],
                    axis=names[i_motor],
                    demand_nm=data["torque_nm"][fi, i_motor],
                    demand_rad_s=data["motor_rad_s"][fi, i_motor],
                    available_nm=data[mode + "_cap_nm"][fi, i_motor],
                    gauge=gauges[fi, i_motor],
                    base_force_residual_n=data["base_force_error_N"][fi],
                    base_moment_residual_nm=data["base_moment_error_Nm"][fi],
                    corner_force_max_n=abs(grf[fi]).max(),
                    worst_peak_gauge=peak[p_at, p_motor],
                    peak_axis=names[p_motor],
                    peak_time_s=clock[pi],
                    peak_same_nm=data["torque_nm"][pi, p_motor],
                    peak_same_rad_s=data["motor_rad_s"][pi, p_motor],
                    peak_max_demand_w=data[mode + "_dc_w"][knots].max(),
                    peak_max_regen_w=data[mode + "_regen_w"][knots].max(),
                    max_pure_speed_over_no_load=data[mode + "_speed_use"][knots].max(),
                )
            )

        impulse = grf.sum(axis=0) * d["dt_s"]
        assert np.allclose(impulse.reshape(3, 4, 2).sum(axis=-1).T, d["pad_impulse_ns_Rheel_Rtoe_Lheel_Ltoe"])

        row = dict(
            stem=stem,
            case=r["case"],
            scenario=mass,
            speed_mps=r["speed"],
            status=d["collocation_status"],
            knots=r["N"],
            stance_nodes=r["support"],
            heel_only_nodes=r["heel"],
            toe_only_nodes=r["toe"],
            period_s=d["period_s"],
            step_length_m=d["step_length_m"],
            flight_s=d["flight_s_each"],
            lowest_hip_m=d["hip_height_m"][0],
            highest_hip_m=d["hip_height_m"][1],
            arm_min_deg=d["arm_pitch_degrees"][0],
            arm_max_deg=d["arm_pitch_degrees"][1],
            pad_pitch_min_deg=d["foot_pitch_degrees"][0],
            pad_pitch_max_deg=d["foot_pitch_degrees"][1],
            mass_kg=d["mass_kg"],
            knot_gauge=envelope["peak_knot_load_gauge"],
            dense_gauge=envelope["largest_motor_inequality"],
            most_loaded_motor=envelope["axis"],
            time_s=envelope["time_s"],
            same_nm=envelope["Nm"],
            same_rad_s=envelope["omega_rad_s"],
            same_allowed_nm=envelope["permitted_nm"],
            peak_assumption_gauge=d["peak_gauge_unqualified"],
            rms_continuous_ratio=d["rms_limit_ratio"],
            peak_dc_w=envelope["peak_dc_w"],
            peak_regen_w=envelope["peak_regen_w"],
            avg_thermal_proxy_w=envelope["mean_loss_w"],
            positive_work_j=envelope["gross_positive_work_j_per_stride"],
            negative_work_j=envelope["gross_negative_work_j_per_stride"],
            peak_bw=d["peak_grf_bw"],
            right_impulse_z_Ns=impulse[2, :4].sum(),
            left_impulse_z_Ns=impulse[2, 4:].sum(),
            impulse_y_error_ns=d["impulse_residual_Ns"][1],
            impulse_z_error_ns=d["impulse_residual_Ns"][2],
            interpolated_force_residual_n=checks["base_force_error_N"],
            interpolated_moment_residual_nm=checks["base_moment_error_Nm"],
            hinge_hold_residual_nm=checks["passive_shoe_error_nm"],
            contact_slip_mps=checks["ground_speed"],
            linearized_hinge_overrun_deg=np.rad2deg(checks["shoe_eq_excess_rad"]),
            pd_target_overrun_deg=np.rad2deg(checks["pd_motion_excess_rad"]),
            overlap_samples=d["self_overlap_samples"],
            first_electric_overload_s=initial["time_s"] if initial else None,
            first_reason=" ".join(initial["failures"]) if initial else "",
            knee_gauge=gauges[:, knee].max(),
            t_peak_knee_s=clock[ki],
            one_motor_nm=data["torque_nm"][ki, kj],
            knee_speed_rad_s=data["motor_rad_s"][ki, kj],
        )
        comparison.append(row)
        for motor in d["required"]:
            axes.append(dict(stem=stem, **motor))
        for mode, case in d["cases"].items():
            for tag, stats in case["auxiliary_sensitivity"].items():
                aux.append(
                    dict(
                        stem=stem,
                        mode=mode,
                        aux_w=tag,
                        original_aux_w=case["original_aux_w"],
                        original_dc_w=case["peak_dc_w"],
                        gross_regen_w=case["peak_regen_w"],
                        **stats,
                    )
                )
        if stem.startswith("paired_") or stem == "a_5":
            motor = r["drive"]["motors"]["k_medial_R"]
            ratios.append(
                dict(
                    route=r["case"],
                    kg=d["mass_kg"],
                    motor=motor["sku"],
                    ratio=motor["ratio"],
                    eta=motor["eta"],
                    spring_nm_rad=r["drive"]["knee_spring_nm_per_rad"],
                    knee_total_J_kgm2=2 * motor["armature_kgm2"],
                    knee_continuous_nm=2 * motor["continuous_nm"],
                    no_load_rad_s=motor["no_load_rad_s"],
                    peak_knee_gauge=row["knee_gauge"],
                    peak_one_motor_nm=row["one_motor_nm"],
                    same_speed=row["knee_speed_rad_s"],
                    peak_dc_w=row["peak_dc_w"],
                    peak_regen_w=row["peak_regen_w"],
                    max_force_residual_n=checks["base_force_error_N"],
                )
            )
        data.close()
    for path in sorted(folder.glob("*_free_*.json")):
        d = read(path)
        tag = path.stem
        stem = tag.split("_free_")[0]
        assert d["signal_sha256"] == digest(path.with_suffix(".npz"))
        assert d["motion_digest"] == digest(folder / (stem + "_signals.npz"))
        assert d["source_mjcf_sha256"] == read(folder / (stem + ".json"))["source_sha"]
        columns = (
            "mode",
            "start",
            "dt",
            "stop",
            "elapsed_s",
            "actual_pelvis_mean_mps",
            "actual_displacement_m",
            "min_height_m",
            "max_tilt_rad",
            "peak_discharge_w",
            "peak_regen_w",
            "energy_wh",
            "peak_vertical_grf_bw",
        )
        events = d["first_events"]
        free.append(
            dict(
                stem=stem,
                **{k: d[k] for k in columns},
                effort_clip_s=events.get("effort_clipped", {}).get("time_s"),
                regen_clip_s=events.get("regen_limited", {}).get("time_s"),
                dc_clip_s=events.get("input_limited", {}).get("time_s"),
                self_overlap_s=events.get("self_overlap", {}).get("time_s"),
            )
        )
    static = static_margins(sim)
    export(folder / "static_knee.csv", static)
    export(folder / "candidates.csv", comparison)
    export(folder / "airborne.csv", air)
    export(folder / "motors.csv", axes)
    export(folder / "power_sensitivity.csv", aux)
    export(folder / "paired_knee.csv", ratios)
    export(folder / "free_trials.csv", free)
    table = {r["stem"]: r for r in comparison}
    run = {
        r["stem"]: r for r in free if r["dt"] == 0.001 and r["mode"] != "bus_full" and r["start"] == "motion"
    }
    task = [r for r in comparison if r["speed_mps"] == 5.0 and not r["stem"].startswith("paired_")]
    nlp = [r for r in comparison if not r["stem"].startswith("paired_")]
    candidates_5 = [k for k in run if k in [r["stem"] for r in task]]
    controls = [r for r in free if r["stem"] in candidates_5]
    assert len(run) >= 1
    signed = []
    proxy_may_fit = [
        r["stem"]
        for r in nlp
        if not r["first_reason"] and r["status"] in ["Solve_Succeeded", "Solved_To_Acceptable_Level"]
    ]
    summary = dict(
        version="v10_1_run_screen_3",
        model_bindings=source,
        python_modules=dict(mujoco=mj.__version__, casadi=ca.__version__, numpy=np.__version__),
        scripts_sha256={
            f.name: digest(f) for f in sorted(Path(__file__).parent.glob("gorilla_v101_run*.py"))
        },
        optimized_count=len(nlp),
        converged_count=sum(r["status"] in ["Solve_Succeeded", "Solved_To_Acceptable_Level"] for r in nlp),
        same_trajectory_count=len(ratios) - 1,
        free_trials=len(free),
        target_trials=len(controls),
        target_free_duration_s=[r["elapsed_s"] for r in controls],
        envelope_only_no_overrun=proxy_may_fit,
        all_free_10s_completed=sum(r["stop"] == "duration" for r in free),
        verified_speed_mps=signed,
        target_5mps_10s=False,
        ppo=False,
        physical_release=False,
        findings="No verified speed from this controller and trajectory family. Other control, geometry and contact choices remain open.",
        airborne=air,
        static_knee=static,
        route={k: table[k] for k in ("a_5", "b_5", "c_5")},
        all_trajectories=comparison,
        free=free,
    )
    write(folder / "summary.json", summary)
    best_tested = min((k for k in ratios if k["route"].startswith("A")), key=lambda k: k["peak_knee_gauge"])
    times = [
        x["elapsed_s"]
        for x in controls
        if x["stem"] == "a_5" and x["mode"] == "bus" and x["start"] == "motion"
    ]
    md = [
        "# Gorilla V10.1 速度筛查",
        "",
        f"空载 5 m/s 持续 10 s 未通过。本轮共 {len(nlp)} 组轨迹求解、{len(ratios) - 1} 组同轨迹替换及 {len(free)} 次自由根回放。没有可签收的步行或奔跑速度。该结论只适用于当前动作族与跟踪器。",
        "",
        "## 选型建议",
        "",
        f"保留 A 作为站立和低速控制研究基线。高温重质量工况优先复核 −39° 浅屈姿势，先做扰动恢复和低速重心转移。B、C 没有消除髋俯仰与回馈瓶颈。固定 A 的 5 m/s 轨迹，所扫减速比中最小膝力速倍数为 {best_tested['peak_knee_gauge']:.2f}（{int(best_tested['ratio'])}∶1），单换膝部速比无法满足这条轨迹。应联合降低摆动链远端惯量、重算髋和全腿功率，并用铰接足和限幅控制器共同求解下一条动态轨迹。",
        "",
        f"A 在 1、0.5、0.25 ms 时步下均在 {min(times):.4f}–{max(times):.4f} s 触发退出。0.1 m/s 参考未超出连续力速与原始功率预算，依然在自由回放中失稳。0.2 m/s 的插值时刻出现过载。下表功率是按参考动作反推的需求，不能用于硬件定额。先查看下方零接触采样点，再对照限幅后的回放。",
        "",
        "## 同一几何约束下的 5 m/s 三路线",
        "",
        "| 方案 | 质量 kg | 步长 m | 逐步腾空 ms | 力速倍数，节点 / 加密 | 峰值放电 / 回馈 kW | 无辅助失稳 s |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for stem, label in [
        ("a_5", "A 双 RI115 · 32∶1"),
        ("b_5", "B 双 RI85 · 64∶1"),
        ("c_5", "C 近端双 RI115 · 32∶1"),
    ]:
        h = table[stem]
        ending = f"{run[stem]['elapsed_s']:.3f}" if stem in run else "未收敛"
        md.append(
            f"| {label} | {h['mass_kg']:.2f} | {h['step_length_m']:.3f} | {1000 * h['flight_s']:.1f} | {h['knot_gauge']:.2f} / {h['dense_gauge']:.2f} | {h['peak_dc_w'] / 1000:.2f} / {h['peak_regen_w'] / 1000:.2f} | {ending} |"
        )
    md.extend(
        [
            "",
            "A 沿用当前质量账和供方几何。B 替换电机、按原位置修正质量与惯量，保留原减速器输入惯量假设。C 把每个电机沿大腿移至距髋约 20% 处，保留原膝端减速器，每路计入钢管、端部质量、极惯量与附加效率 0.92。B、C 的空间、耐久和发热尚未验证。三线分别重优化。另见 paired_knee.csv，它固定 A 的运动和各角点牛顿力，换质量后不能假定自由根仍平衡。",
            "",
            "## 速度样本",
            "",
            "| 目标 m/s | 力速倍数，节点 / 加密 | 等效峰值放电 / 回馈 kW | 失稳 s |",
            "|---:|---:|---:|---:|",
        ]
    )
    for h in sorted((r for r in nlp if r["stem"].startswith("a_")), key=lambda r: r["speed_mps"]):
        ending = f"{run[h['stem']]['elapsed_s']:.3f}" if h["stem"] in run else "未收敛"
        md.append(
            f"| {h['speed_mps']:.1f} | {h['knot_gauge']:.2f} / {h['dense_gauge']:.2f} | {h['peak_dc_w'] / 1000:.2f} / {h['peak_regen_w'] / 1000:.2f} | {ending} |"
        )
    md.extend(
        [
            "",
            "## 腾空内部的反例",
            "",
            "下表只取优化首步中已经离地、尚未着地的原始节点。脚下所有角点反力为零。这里的超限与地面反力分配、触地尖峰或样条节点间误差无关。它仍以给定全身轨迹与刚性足垫近似为前提。末列独立寻找未许可峰值档的最坏节点，时刻可能与连续档不同。",
            "",
            "| 路线 | 时刻 s | 轴 | 需求 N·m | 同拍 rad/s | 同拍连续上限 N·m | 根净力残差 N | 峰值档最坏倍数 |",
            "|---|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for item in air:
        if item["stem"] not in ("a_5", "b_5", "c_5", "mid_5", "peak_5", "heavy_5"):
            continue
        md.append(
            f"| {item['stem']} | {item['time_s']:.4f} | {item['axis']} | {item['demand_nm']:.1f} | {item['demand_rad_s']:.2f} | {item['available_nm']:.1f} | {item['base_force_residual_n']:.2g} | {item['worst_peak_gauge']:.2f} |"
        )
    md.extend(
        [
            "",
            "## 低姿静持的弹簧敏感度",
            "",
            "保持质量、姿态、足底反力与左右电机分担方式不变，只更换并联弹簧刚度。下表给重质量、热降额后的单电机静持余量。动态稳定和回差仍需单独验证。",
            "",
            "| 膝角 | 刚度 N·m/rad | 每台所需 N·m | 热态余量 N·m |",
            "|---:|---:|---:|---:|",
        ]
    )
    for z in static:
        if z["mass"] == "heavy" and z["k_nm_per_rad"] in (0.0, 282.75, 308.019, 310.0):
            md.append(
                f"| {z['knee_angle_deg']:.0f}° | {z['k_nm_per_rad']:.3f} | {z['required_nm']:.2f} | {z['hot_margin_nm']:.2f} |"
            )
    md.extend(
        [
            "",
            "## 如何读这些数据",
            "",
            "1. 每组优化一步，再左右镜像。0.5 m/s 及以下在求解中加入电源与目标角检查，更快的样本先放宽这两项求机械需求，再独立复核。三次样条保持位姿、速度、加速度连续，步时、髋高、步宽、摆臂、足滚和有限摩擦角点力共同求解。不同触地、离地、步频和摆足净空列于 candidates.csv。逐体惯量、闭环杆和重力均来自同一场景。密集检查按节点间 6 等分，力线性插值。节点外的自由根残差和被动铰链力矩必须同时查看。",
            "2. 逆动力学限制内的足底先按刚性支承估算，姿态固定在铰链零角。保持该角所需的反力矩单独报告，除以刚度得到线性等效转角，不能当作实测行程。真实铰接足连同被动从动杆在独立回放中释放。关节逆动力用 MuJoCo 全质量矩阵及约束 Jacobian 再算，肩下锁定轴仍计保持力矩。",
            "3. 力速倍数取所有电机、所有采样中 max(|τ|/额定，|ω|/空载 + (1−额定转速/空载)×|τ|/额定) 的最大值。超过 1 表示超出同拍包络。峰值档仅为拒绝对照。电功率按正功除以效率，加辅助负载和平方损耗预留。负功按同拍毛回馈独立累计。热量是预算代理，未标定绕组温升，夸张超载点的功率只代表需求外推。power_sensitivity.csv 保留原辅助功率，并分别重评常温 250/270 W 和热低压 270/300 W。",
            "4. 独立回放以 50 Hz 采样参考位置目标，子步按 PD、连续力速、毛回馈再到放电限幅。禁用峰值和外力。在轨启动仅在初始时写入轨迹状态，站姿启动是直接切换测试。失稳退出条件为非足垫触地、骨盆低于 0.72 m、骨盆倾斜超过 0.88 rad 或引擎警告。提前退出时的均速含跌倒位移，不能当作达速。冲击峰值受时步影响，不能作为实物设计载荷。",
            "5. 每个 `*_evaluation.json` 含首个超限与逐轴峰值，`*_signals.npz` 保存同拍关节状态、要求角点力、杆件反力、电机力矩、速度、功率和热预算。`*_free_*.npz` 对应限幅后的独立自由回放，pad_grf_N 为接触解算反力。各足垫次序是右后、右前、左后、左前，坐标系 +X 右、+Y 前、+Z 上。summary.json 记录源文件哈希。",
            "",
            "## 复查",
            "",
            "使用 MuJoCo、NumPy、SciPy 和 CasADi 3.7.2。ROOT 指向同时包含 runtime_work/integrated、mass_work/final 和 run_work/delivery 的对应版本目录。复查会重写派生报告，请在副本上运行。",
            "",
            "```bash",
            'python scripts/diagnostics/gorilla_v101_run_batch.py --root "$ROOT" --recheck',
            'python scripts/diagnostics/gorilla_v101_run_review.py --root "$ROOT"',
            "```",
            "",
        ]
    )
    doc = "\n".join(md)
    if folder.name == "final4ms":
        doc = doc.replace("run_work/delivery", "run_work/final4ms").replace(
            '--root "$ROOT"', '--root "$ROOT" --out "$ROOT/run_work/final4ms"'
        )
        doc = doc.replace(
            "## 复查",
            "## 版本核验\n\n正式回放的地面和八处足垫接触时间常数为 4 ms，物理时步是 1 ms，另对照 0.5 和 0.25 ms。逐个模型验证旧版与当前版的完整 XML 只有九个接触时间常数变化。所有原始轨迹节点的显式反力逆解逐项复核，差值留在 reference_transfer 中。回放使用正式版重新计算地面接触。\n\n## 复查",
        )
    (folder / "review_zh.md").write_text(doc)
    index = {
        str(f.relative_to(folder)): digest(f)
        for f in sorted(folder.rglob("*"))
        if f.is_file() and f.name != "sha256.json"
    }
    write(folder / "sha256.json", index)
    print(
        {
            k: v
            for k, v in summary.items()
            if k
            in (
                "optimized_count",
                "converged_count",
                "free_trials",
                "target_trials",
                "all_free_10s_completed",
                "envelope_only_no_overrun",
            )
        }
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=OUT.parent)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    review(a.root, a.out)

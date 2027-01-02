"""作者核算工具。旧队列仅作回溯，不控制个体排期。"""

from math import ceil, isclose
from pathlib import Path

import yaml


def estimate(constants):
    pop = constants["population"]
    base = pop["opening"]
    cohort = pop["reference_cohort"]
    production = pop["production"]
    scale = constants["physics"]["sim_to_real_time_ratio"]
    entrants = cohort["entrants_per_citizen_year"] / scale
    passed, size = cohort["entry_pass"]
    first = entrants * passed / size
    survived, group = cohort["phase1_survival"]
    reviewed = first * (survived / group) ** cohort["phase1_trials"]
    second = reviewed * cohort["review_pass"]
    remaining = second
    early = losses = 0
    for i in range(cohort["real_missions"]):
        loss = remaining * cohort["real_loss_rate"]
        remaining -= loss
        losses += loss
        if i + 1 < cohort["real_missions"]:
            transfer = remaining * cohort["sim_transfer_rate"]
            remaining -= transfer
            early += transfer
    terminal = pop["terminal"]
    seats = terminal["seats"] * 52 / scale / terminal["interval_citizen_weeks"]
    mix = production["risk_mix"]
    if not isclose(sum(weight for weight, _ in mix), 1):
        raise ValueError("外勤人次权重之和应为 1")
    risk = sum(weight * rate for weight, rate in mix)
    trips = (base["outpost_workers"] - base["support_roles_fte"]) * production["trips_per_fte_real_year"]
    kg = trips * production["mean_delivery_kg"]
    return {
        "每公民周入门场次估计": ceil(entrants * scale / 52 / size),
        "入门回归": entrants - first,
        "一阶段主线死亡": first - reviewed,
        "复核未过": reviewed - second,
        "二阶段晋级流入": second,
        "二阶段真实死亡": losses,
        "提前转任": early,
        "旧模型终期需求": remaining,
        "现排期终期席位": seats,
        "现排期满额加旧提前转任估计": seats + early,
        "三阶段外勤人次": trips,
        "交付标准千克": kg,
        "折合净功率GW": kg * constants["energy"]["crystal_net_tj_per_kg"] * 1000 / (365 * 86400),
        "生产死亡": trips * risk,
    }


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[2] / "canon/constants.yaml"
    print("除标注外按真实年计。旧流量与现排期仅作对照。")
    for key, value in estimate(yaml.safe_load(path.read_text(encoding="utf8"))).items():
        print(f"{key}  {value:,.3f}")

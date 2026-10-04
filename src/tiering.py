# -*- coding: utf-8 -*-
"""分档报价：标配 / 推荐 / 高性能。

对应岗位说明书第一条职责中的「**配置报价**」与互联网客户的特点。

## 为什么要分三档

新华三直销模式毛利率只有 **7.37%**（紫光股份 2025 年报）。
客户必然压价 —— 所以报价不能只有「一个方案」：

| 只报一档 | 报三档 |
|---|---|
| 客户只能接受或拒绝 | 客户有选择，**更容易谈成** |
| 降档会丢单（客户觉得贵） | 降档是**主动给出的选项**，不是被逼降价 |
| 毛利被压到阈值以下 | 三档都能守住毛利底线 |

## 硬约束：三档都必须满足场景最低要求

**降档不能降出合规性。** 如果标配档都不满足客户的需求，
说明场景参数本身有问题，应该先澄清需求而不是降配。

每档必须写清：
- **降档损失什么**（互联网客户要的是「架构讲得清」）
- **升档多买的是什么**（不能只说「更快更��」，要说清买到了什么）
"""
from __future__ import annotations

from .catalog import load_scenario
from .sizer import HA_MIN_NODES, suggest

# ---- C-01 三档定义 ----
TIERS = [
    ("standard", "标配", "满足场景最低要求，不做冗余优化"),
    ("recommended", "推荐", "满足要求 + 关键路径冗余"),
    ("high_perf", "高性能", "满足要求 + 峰值余量 2 倍"),
]
# ---- C-02 分档跨度告警 ----
MAX_TIER_RATIO = 3.0

# 核心档位在行业内的相对倍率（对应「标配：刚好够用」的判断）
TIER_FACTOR = {"standard": 1.0, "recommended": 1.35, "high_perf": 1.8}
# 高可用场景的标配也须冗余（可用性目标决定了不能省）
HA_MIN_FACTOR = 1.35


class TieringError(Exception):
    pass


def _apply_factor(config: dict, factor: float, ha: bool) -> dict:
    """按倍率调整配置数量。

    高可用场景下**数量下限由 HA 决定，不由倍率决定** ——
    早期实现纯粹按倍率缩放，导致标配档把 2 台压成 1 台，
    反而让最便宜的档位最不满足要求。降价不能降掉冗余。
    """
    items = []
    for it in config["items"]:
        qty = max(1, int(round(it["qty"] * factor)))
        if ha and it.get("ha_critical"):
            qty = max(qty, HA_MIN_NODES)   # 关键设备保留高可用下限
        items.append(dict(it, qty=qty,
                          cost_index=round(it["cost_index"] * qty, 3)))
    return dict(config, items=items,
                total_cost_index=round(sum(i["cost_index"] for i in items), 3))


def _checks(items: list[dict], scenario: dict) -> list[dict]:
    """校验分档配置是否仍满足场景要求。"""
    out = []
    req = scenario["requirements"]
    ha = bool(scenario["constraints"].get("must_high_availability"))
    # 按目录键判定，不用中文标签 —— 标签里「智慧计算」与「云与智能」都含「计算」会误判
    has_compute = any(i["line"] == "compute" for i in items)
    has_network = any(i["line"] == "networking" for i in items)
    if not has_compute:
        out.append({"ok": False, "item": "智慧计算", "reason": "配置缺计算产品线"})
    if not has_network:
        out.append({"ok": False, "item": "智能联接", "reason": "配置缺联接产品线"})
    if ha:
        compute_items = [i for i in items if i["line"] == "compute"]
        for i in compute_items:
            if i["qty"] < 2:
                out.append({"ok": False, "item": i["model"],
                            "reason": "场景要求可用性 %s（高可用），计算须 ≥2 台，当前 %d 台"
                                      % (req.get("availability"), i["qty"])})
    return out


def _loss_and_gain(tier: str, ha: bool) -> tuple[str, str]:
    """每档的「降档损失」与「升档多买」。"""
    loss, gain = {
        "standard": (
            "**冗余最小化**：单机故障需业务侧容错，"
            + ("但场景要求高可用，标配档仍保留 2 台冗余" if ha
               else "高可用场景下这是主要风险点"),
            "相对推荐档，**省下的钱**用于其他业务线"),
        "recommended": (
            "**峰值余量被压缩**：超出预估峰值后需要排队等待",
            "**多买的是关键路径冗余与容量余量** —— 不是单纯加机器，"
            "而是把单点故障与业务高峰都覆盖掉"),
        "high_perf": (
            "**基本无短板**，唯一代价是采购预算更高",
            "相对推荐档，**多买的是 2 倍峰值余量** —— "
            "应对大促/活动等可预见的流量高峰，避免临时扩容来不及"),
    }[tier]
    return loss, gain


def tier(scenario: dict) -> dict:
    """生成三档配置。"""
    base = suggest(scenario)
    ha = bool(scenario["constraints"].get("must_high_availability"))
    tiers = []
    for key, label, desc in TIERS:
        factor = TIER_FACTOR[key]
        if key == "standard" and ha:
            factor = HA_MIN_FACTOR   # 高可用场景标配也须冗余
        cfg = _apply_factor(base, factor, ha)
        checks = _checks(cfg["items"], scenario)
        loss, gain = _loss_and_gain(key, ha)
        tiers.append({
            "tier": key, "label": label, "description": desc,
            "items": cfg["items"],
            "total_cost_index": cfg["total_cost_index"],
            "meets_requirements": all(c["ok"] for c in checks),
            "checks": checks,
            "downgrade_loss": loss,
            "upgrade_gain": gain,
        })

    # C-02 分档跨度检查
    indices = [t["total_cost_index"] for t in tiers]
    warnings = []
    for i in range(len(indices) - 1):
        if indices[i] > 0 and indices[i + 1] / indices[i] > MAX_TIER_RATIO:
            warnings.append(
                "档位跨度异常：%s → %s 成本指数比 %.2f，超过阈值 %.1f —— "
                "客户跨档的心理落差过大，建议插入中间档或调整配置"
                % (tiers[i]["label"], tiers[i + 1]["label"],
                   indices[i + 1] / indices[i], MAX_TIER_RATIO))

    all_ok = all(t["meets_requirements"] for t in tiers)

    # 高可用场景下标配与推荐可能同价 —— 必须显式说明，否则客户会问「两档一样为何分两档」
    notes = []
    ha_scenario = bool(scenario["constraints"].get("must_high_availability"))
    if ha_scenario and tiers[0]["total_cost_index"] == tiers[1]["total_cost_index"]:
        notes.append(
            "**高可用场景下标配与推荐同价**：场景要求可用性 %s，"
            "关键设备（%s）无论哪个档位都必须 ≥%d 台，"
            "倍率调整只作用在非关键设备上。这不是分档失效 —— "
            "**降档在冗余上省不出钱，只能在余量与次要设备上省**。"
            % (scenario["requirements"].get("availability"),
               "、".join(sorted({i["line_label"] for i in tiers[0]["items"]
                                  if i.get("ha_critical")})),
               HA_MIN_NODES))

    return {
        "tier_notes": notes,
        "scenario_id": scenario["scenario_id"],
        "scenario_name": scenario.get("name", ""),
        "base": base,
        "tiers": tiers,
        "tier_warnings": warnings,
        "all_tiers_valid": all_ok,
        "verdict_reason": (
            "三档均满足场景最低要求" if all_ok
            else "**存在不满足要求的档位 —— 须先澄清需求，不能靠降配交付**"),
        "hard_constraint": "**三档都必须满足场景最低要求。** "
                           "降档只能降冗余度与余量，不能降合规性",
        "assumption_refs": ["A-01", "C-01", "C-02", "B-03"],
    }


def cheapest_valid(result: dict) -> dict:
    """返回最便宜的合格档。全部不合格时抛错而不是硬给。"""
    valid = [t for t in result["tiers"] if t["meets_requirements"]]
    if not valid:
        raise TieringError(
            "场景 %s 无任何档位满足最低要求 —— "
            "应先澄清需求参数，不能靠降配交付" % result["scenario_id"])
    return min(valid, key=lambda t: t["total_cost_index"])

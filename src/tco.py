#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""三年 TCO：电费单列，采购价列为「须现场询价」。

对应需求「配置报价」中的成本部分。

## ★ 为什么 TCO 里没有采购价

企业级 ICT 设备价格**不公开**（电商价与项目价差 3–5 倍，渠道价不公开）。
本项目因此：

| 成本项 | 处理 |
|---|---|
| **采购价** | **不输出数值**，列为「须现场询价」 |
| 电费 | ✅ 输出（功率来自公开规格） |
| 运维人力 | ✅ 按采购价百分比估算（与采购价联动，故也标为待报价后确定） |
| 三年 TCO 合计 | **标为「不完整」** |

**编一个价格算出的 TCO 在客户面前一问就穿帮**；
给出「配置 + 成本结构 + 哪些项待报价」的诚实说明，
这才是真实售前的做法 —— 企业级报价本来就是「配置出来、价格谈出来」。
"""
from __future__ import annotations

# ---- A-02 登记的 TCO 参数 ----
POWER_PRICE = 0.8          # 元/度（默认值，待按实测校准）
PUE = 1.3
HOURS_PER_YEAR = 8760
DEFAULT_UTIL = 0.6
YEARS = 3
# 采购价到位后才能算的成本占比
OPS_RATIO_PER_YEAR = 0.08  # 运维人力占采购价比例（默认值，待按实测校准）
AMORT_YEARS = 3

# 设备 TDP 缺省值（目录未登记的按机箱估）
CHASSIS_POWER = 150


class TcoError(Exception):
    pass


def compute(tier: dict, util: float = DEFAULT_UTIL,
            power_price: float = POWER_PRICE, pue: float = PUE,
            hardware_price_total: float | None = None) -> dict:
    """三年 TCO。硬件价未给出时标为不完整。"""
    if util is not None and not 0 < util <= 1:
        raise TcoError("利用率须在 0 与 1 之间，实际为 %r" % util)
    if power_price <= 0 or pue <= 0:
        raise TcoError("电价与 PUE 必须为正数")

    items = tier["items"]
    # 功耗：优先用目录 TDP，缺失按机箱估
    power_w = 0
    power_missing = []
    for it in items:
        tdp = it.get("tdp_w")
        if tdp:
            power_w += float(tdp) * it["qty"]
        else:
            power_w += CHASSIS_POWER * it["qty"]
            power_missing.append(it["model"])
    power_w *= (1 + 0.10)      # 10% 机箱与散热开销

    effective_hours = HOURS_PER_YEAR * (util or 1.0)
    annual_kwh = power_w * effective_hours / 1000
    annual_power = annual_kwh * power_price
    annual_pue = annual_power * (pue - 1)

    lines = [
        {"item": "整机功耗", "value": "%.0f W" % power_w, "note":
         "含 %.0f%% 机箱与散热开销" % 10 if not power_missing
         else "**以下型号目录未登记 TDP，按机箱 %d W 估算：%s**"
              % (CHASSIS_POWER, "、".join(power_missing))},
        {"item": "年运行小时", "value": "%.0f h" % effective_hours,
         "note": "%.0f h × 利用率 %.2f" % (HOURS_PER_YEAR, util or 1.0)},
        {"item": "年电费（IT 功耗）", "value": "%.2f 元" % annual_power,
         "note": "%.1f kWh × %.2f 元/度" % (annual_kwh, power_price)},
        {"item": "年电费（PUE 附加）", "value": "%.2f 元" % annual_pue,
         "note": "IT 电费 × (PUE %.1f − 1)" % pue},
    ]
    annual_known = annual_power + annual_pue

    unpriced = []
    if hardware_price_total is None:
        unpriced.append({
            "item": "设备采购价（%d 台设备合计）" % sum(i["qty"] for i in items),
            "reason": "企业级 ICT 设备价格不公开，电商价与项目价差 3–5 倍",
            "action": "取得正式报价后传入 hardware_price_total",
        })
        unpriced.append({
            "item": "运维人力",
            "reason": "按采购价 %.0f%%/年 估算，**依赖采购价故无法计算**"
                      % (OPS_RATIO_PER_YEAR * 100),
            "action": "采购价确定后自动折算",
        })
    else:
        lines.append({
            "item": "设备采购（%d 台）" % sum(i["qty"] for i in items),
            "value": "%.2f 元" % hardware_price_total,
            "note": "由正式报价给出",
        })
        lines.append({
            "item": "三年摊销", "value": "%.2f 元/年" % (hardware_price_total / AMORT_YEARS),
            "note": "%.0f 万元 ÷ %d 年" % (hardware_price_total / 10000, AMORT_YEARS),
        })
        lines.append({
            "item": "运维人力",
            "value": "%.2f 元/年" % (hardware_price_total * OPS_RATIO_PER_YEAR),
            "note": "采购价 × %.0f%%/年（默认值，待按实测校准）" % (OPS_RATIO_PER_YEAR * 100),
        })
        annual_known = annual_known + hardware_price_total / AMORT_YEARS \
            + hardware_price_total * OPS_RATIO_PER_YEAR

    return {
        "tier": tier["tier"],
        "tier_label": tier["label"],
        "system_power_w": round(power_w, 0),
        "utilization": util,
        "pue": pue,
        "power_price": power_price,
        "years": YEARS,
        "lines": lines,
        "unpriced_items": unpriced,
        "annual_known_cny": round(annual_known, 2),
        "three_year_known_cny": round(annual_known * YEARS, 2),
        "power_share_of_known": round((annual_power + annual_pue) / annual_known, 4)
        if annual_known else None,
        "completeness_note": (
            "**合计不完整**：采购价与运维未计入。对客户报 TCO 时必须补齐，"
            "否则这个数字没有决策价值。"
            if hardware_price_total is None else
            "已含采购价、三年摊销与运维；**不含机房建设、网络布线与实施人力**"),
        "advice": (
            "互联网客户看三年 TCO 时，电费常被低估。"
            "**这台设备三年要跑 %s 小时，电费是持续支出而非一次性成本** —— "
            "采购价只占决策的一部分。"
            % format(HOURS_PER_YEAR * YEARS, ",")),
        "assumption_refs": ["A-02"],
    }

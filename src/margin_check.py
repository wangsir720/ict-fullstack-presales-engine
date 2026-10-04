#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""报价合理性校验（对照直销毛利率 7.37%）。

对应岗位说明书职责「配置报价」与任职要求第 2 条「较强的学习和知识呈现能力」。

## 这个模块为什么存在

新华三**直销模式毛利率只有 7.37%**（紫光股份 2025 年报，同比 −5.31 pct）。
这意味着：**报价低 1 个百分点，就吃掉七分之一的毛利。**

所以报价单必须在**报出去之前**就发现「这个价报出去公司不赚钱」。

## 五条校验规则

| 规则 | 检查 | 严重度 | 依据 |
|---|---|---|---|
| M-01 | 毛利率低于 7.37% | P0 | 公开披露值 |
| M-02 | 毛利率严重偏低（<5%） | P0 | 行业惯例，基本是亏本单 |
| M-03 | 配置与场景要求不匹配 | P0 | 本项目其他模块的判定 |
| M-04 | 分档跨度异常（>3 倍） | P1 | C-02 |
| M-05 | 未覆盖全栈广度（<3 条产品线） | P1 | 岗位说明书「全栈」要求 |

> **参照系说明**：本模块的校验思路与 YANG 验证器同构 ——
> 都是「给定配置，检查是否符合规范，不符合就报错」。
> 售前报价的正确性校验和配置规范的正确性校验是同一类问题。
"""
from __future__ import annotations

# ---- A-03 登记的毛利阈值（公开披露值）----
DIRECT_MARGIN = 0.0737          # 直销模式毛利率，紫光股份 2025 年报
CRITICAL_MARGIN = 0.05          # 严重偏低（行业惯例）
ICT_MARGIN = 0.1651             # ICT 业务毛利率（对照上限）
MIN_LINES = 3                   # 全栈广度下限
MAX_TIER_RATIO = 3.0

VALIDATION_RULES = [
    {"id": "M-01", "name": "毛利率低于直销基线", "severity": "P0",
     "why": "直销毛利仅 7.37%，低于此线即亏本",
     "fix": "核对配置是否超配，或与销售协商让利空间"},
    {"id": "M-02", "name": "毛利率严重偏低", "severity": "P0",
     "why": "低于 5% 基本是亏本单，长周期项目风险更大",
     "fix": "重算配置，或把该单列为战略单单独审批"},
    {"id": "M-03", "name": "配置与场景不匹配", "severity": "P0",
     "why": "配置不满足场景要求，交付即返工",
     "fix": "回到场景参数重新推导配置"},
    {"id": "M-04", "name": "分档跨度异常", "severity": "P1",
     "why": "相邻档成本差过大，客户跨档心理落差过高",
     "fix": "插入中间档或调整各档配置"},
    {"id": "M-05", "name": "全栈广度不足", "severity": "P1",
     "why": "岗位说明书要求全栈产品技术支持，少于 3 条产品线覆盖不足",
     "fix": "补充缺失的产品线配置"},
]


class MarginError(Exception):
    pass


def check(tiering: dict, margin: float | None = None) -> dict:
    """报价合理性校验。margin 为 None 时跳过毛利检查（因采购价未知）。"""
    issues = []

    # M-01 / M-02 毛利率
    if margin is None:
        margin_note = ("**毛利率未校验** —— 采购价未给出，无法计算。"
                       "取得报价后重跑本模块即可。")
    else:
        margin_note = "毛利率 %.2f%%（直销基线 %.2f%%）" % (margin * 100, DIRECT_MARGIN * 100)
        if margin < CRITICAL_MARGIN:
            issues.append(_issue("M-02",
                                 "毛利率 %.2f%% 低于严重偏低线 %.0f%% —— 基本是亏本单"
                                 % (margin * 100, CRITICAL_MARGIN * 100)))
        elif margin < DIRECT_MARGIN:
            issues.append(_issue("M-01",
                                 "毛利率 %.2f%% 低于直销基线 %.2f%%，"
                                 "此单每让 1 个百分点就吃掉七分之一毛利"
                                 % (margin * 100, DIRECT_MARGIN * 100)))
        if margin > ICT_MARGIN:
            issues.append({
                "rule": "INFO", "name": "毛利率高于 ICT 业务均值", "severity": "INFO",
                "detail": "毛利率 %.2f%% 高于 ICT 业务 %.2f%% —— 报价偏保守，"
                          "可考虑让利换取长期合作" % (margin * 100, ICT_MARGIN * 100),
                "why": "让利换长期单在互联网客户中常见",
                "fix": "与销售确认是否有让利空间",
            })

    # M-03 配置与场景匹配
    for t in tiering["tiers"]:
        for c in t["checks"]:
            if not c["ok"]:
                issues.append(_issue(
                    "M-03", "档位「%s」不满足要求：%s —— %s"
                    % (t["label"], c["item"], c["reason"])))

    # M-04 分档跨度
    indices = [t["total_cost_index"] for t in tiering["tiers"]]
    for i in range(len(indices) - 1):
        if indices[i] > 0 and indices[i + 1] / indices[i] > MAX_TIER_RATIO:
            issues.append(_issue(
                "M-04", "%s → %s 成本指数比 %.2f，超过 %.1f"
                % (tiering["tiers"][i]["label"],
                   tiering["tiers"][i + 1]["label"],
                   indices[i + 1] / indices[i], MAX_TIER_RATIO)))

    # M-05 全栈广度
    for t in tiering["tiers"]:
        lines = {i["line"] for i in t["items"]}
        if len(lines) < MIN_LINES:
            issues.append(_issue(
                "M-05", "档位「%s」仅覆盖 %d 条产品线，低于全栈广度下限 %d"
                % (t["label"], len(lines), MIN_LINES)))

    p0 = sum(1 for i in issues if i["severity"] == "P0")
    return {
        "scenario_id": tiering["scenario_id"],
        "margin_note": margin_note,
        "margin_checked": margin is not None,
        "issues": issues,
        "issue_count": len(issues),
        "p0_count": p0,
        "verdict": "ok" if not issues else ("has_p0" if p0 else "has_warnings"),
        "verdict_reason": (
            "报价合理性校验通过" if not issues else
            "发现 %d 处问题（其中 P0 级 %d 处），**P0 必须在报价前处理**"
            % (len(issues), p0)),
        "baseline": {
            "direct_margin": DIRECT_MARGIN,
            "critical_margin": CRITICAL_MARGIN,
            "ict_margin": ICT_MARGIN,
            "source": "紫光股份 2025 年报（公开披露）",
        },
        "rules_checked": len(VALIDATION_RULES),
    }


def _issue(rule_id: str, detail: str) -> dict:
    r = next(x for x in VALIDATION_RULES if x["id"] == rule_id)
    return {"rule": rule_id, "name": r["name"], "severity": r["severity"],
            "detail": detail, "why": r["why"], "fix": r["fix"]}

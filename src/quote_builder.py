#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""报价单装配：配置报价单 + 三年 TCO + 投标打法 + 校验报告。

对应岗位说明书三条职责：配置报价、项目协调、渠道与品牌落地。

## 报价单七要素（对应 docs/quote_rules.md）

| # | 要素 | 为什么必须有 |
|---|---|---|
| 1 | 客户场景与约束 | 没有场景就无法判断配置是否够用 |
| 2 | 选型型号与数量 | 报价的实物内容 |
| 3 | 选型理由（推导链） | **客户会问「为什么是这个配置」** |
| 4 | 分档对比 | 客户比价激烈，单一报价只能接受或拒绝 |
| 5 | 三年 TCO | 采购价只是决策的一部分 |
| 6 | 降档损失 / 升档增益 | 互联网客户「架构要讲得清」 |
| 7 | 报价有效期与价格说明 | **企业级价格须现场谈** —— 写明这一点是专业而非失职 |
"""
from __future__ import annotations

import csv
import json
import os

from .bid_builder import build as build_bid
from .margin_check import check as margin_check
from .tco import compute as tco_compute
from .tiering import tier as build_tiers


def _table(headers, rows) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join("" if c is None else str(c) for c in r) + " |")
    return "\n".join(out)


def render_quote(scenario: dict, tiering: dict, tco: dict,
                 check: dict, bid: dict) -> str:
    """配置报价单。"""
    L = ["# 全栈配置报价单 · %s" % scenario.get("name", ""), ""]
    L.append("> 由 `src/quote_builder.py` 自动装配。"
             "**客户场景为自拟、非真实业务数据；成本为相对指数，"
             "设备价格未公开、须现场询价。**")
    L.append("")

    L.append("## 1. 客户场景与约束")
    req, con = scenario["requirements"], scenario["constraints"]
    L.append(_table(["项", "值"], [
        ["行业", scenario.get("industry", "-")],
        ["并发用户", "{:,}".format(req["concurrent_users"]) if req.get("concurrent_users") else "-"],
        ["峰值 TPS", "{:,}".format(req["peak_tps"]) if req.get("peak_tps") else "-"],
        ["数据量", "%s TB" % req.get("data_tb", 0)],
        ["带宽需求", "%s Gbps" % req.get("bandwidth_gbps", 0)],
        ["时延要求", "%s ms" % req.get("latency_ms", 0)],
        ["可用性目标", req.get("availability", "-")],
        ["预算", "%s 元" % format(con.get("budget_cny", 0), ",")],
        ["功耗预算", "%s kW" % con.get("power_budget_kw", 0)],
        ["是否高可用要求", "是" if con.get("must_high_availability") else "否"],
    ]))
    L.append("")

    L.append("## 2. 三档配置报价")
    L.append("")
    for t in tiering["tiers"]:
        L.append("### %s（成本指数 %.1f）" % (t["label"], t["total_cost_index"]))
        L.append("")
        L.append("> %s" % t["description"])
        L.append("")
        L.append(_table(["产品线", "型号", "规格", "数量", "成本指数", "来源"],
                        [[i["line_label"], i["model"], i["spec"], i["qty"],
                          i["cost_index"], i["cite"]] for i in t["items"]]))
        L.append("")
        L.append("**选型理由（推导链）**：")
        L.append("")
        for i in t["items"]:
            L.append("- **%s %s × %d**：%s" % (i["line_label"], i["model"],
                                                i["qty"], i["why"]))
        L.append("")
        L.append("**降档损失**：%s" % t["downgrade_loss"])
        L.append("")
        L.append("**升档多买的是**：%s" % t["upgrade_gain"])
        L.append("")
        L.append("**价格**：%s" % t["items"][0]["price_note"])
        L.append("")

    if tiering.get("tier_notes"):
        L.append("### 分档说明")
        L.append("")
        for n in tiering["tier_notes"]:
            L.append("- %s" % n)
        L.append("")

    if tiering["tier_warnings"]:
        L.append("### 档位告警")
        L.append("")
        for w in tiering["tier_warnings"]:
            L.append("- %s" % w)
        L.append("")

    L.append("## 3. 三年 TCO（以推荐档为例）")
    L.append("")
    L.append(_table(["项", "值", "说明"],
                    [[l["item"], l["value"], l.get("note", "")] for l in tco["lines"]]))
    L.append("")
    if tco["unpriced_items"]:
        L.append("**未计入项（不猜数）**：")
        for u in tco["unpriced_items"]:
            L.append("- **%s** —— %s；补齐方式：%s" % (u["item"], u["reason"], u["action"]))
        L.append("")
    L.append("> %s" % tco["completeness_note"])
    L.append("")
    L.append("> **降本建议**：%s" % tco["advice"])
    L.append("")

    L.append("## 4. 报价合理性校验")
    L.append("")
    L.append(_table(["项", "值"], [
        ["校验结论", check["verdict_reason"]],
        ["校验规则数", check["rules_checked"]],
        ["发现问题数", check["issue_count"]],
        ["其中 P0", check["p0_count"]],
        ["毛利率", check["margin_note"]],
    ]))
    L.append("")
    if check["issues"]:
        L.append(_table(["规则", "名称", "级别", "问题", "为什么", "怎么改"],
                        [[i["rule"], i["name"], i["severity"], i["detail"],
                          i["why"], i["fix"]] for i in check["issues"]]))
        L.append("")
    b0 = check["baseline"]
    L.append("**毛利基线（公开披露值）**：直销模式 %.2f%% ｜ ICT 业务 %.2f%% ｜ 严重偏低线 %.2f%%"
             % (b0["direct_margin"] * 100, b0["ict_margin"] * 100,
                b0["critical_margin"] * 100))
    L.append("")
    L.append("> 来源：%s。**直销毛利只有 7.37%% —— 报价低 1 个百分点就吃掉七分之一的毛利**，"
             "所以配置超配与低价单都要在报价阶段就拦住。" % b0["source"])
    L.append("")

    L.append("## 5. 投标打法")
    L.append("")
    L.append("**技术要求应答覆盖率 %.0f%%（%d/%d），强制项 %.0f%%（%d/%d）**"
             % (bid["coverage"]["rate"] * 100, bid["coverage"]["covered"],
                bid["coverage"]["total"], bid["coverage"]["mandatory_rate"] * 100,
                bid["coverage"]["mandatory_covered"], bid["coverage"]["mandatory_total"]))
    L.append("")
    L.append(_table(["编号", "类别", "技术要求", "强制", "应答", "依据"],
                    [[r["id"], r["category"], r["text"][:40],
                      "是" if r["mandatory"] else "否",
                      r["answer"], r["reason"]] for r in bid["response_table"]]))
    L.append("")
    L.append("**打法策略（不只是应答）**：")
    L.append("")
    L.append("> **定位**：%s" % bid["playbook"]["positioning"])
    L.append("")
    for lv in bid["playbook"]["leverage"]:
        L.append("- 差异化抓手：%s" % lv)
    L.append("")
    L.append("> **风险应对**：%s" % bid["playbook"]["risk"])
    L.append("")
    L.append("通用打法：")
    for p in bid["common_playbook"]:
        L.append("- %s" % p)
    L.append("")

    L.append("## 6. 报价边界声明")
    for line in [
        "**价格为公开渠道不可得**：企业级 ICT 设备成交价不公开，"
        "电商价与项目价差 3–5 倍。本报价单**只给配置与成本结构，不给单价**。",
        "**成本指数是相对关系不是价格**：各型号指数以本产品线最低档为 1.0，"
        "表达配置之间的相对高低。接入正式价格库后即得正式报价。",
        "**毛利率未校验**：采购价未知，无法计算。取得报价后重跑校验模块。",
        "**场景为自拟**：不影射任何真实客户项目。",
        "**投标样本为公开条目结构**：不接触任何真实在投标文件。",
    ]:
        L.append("- %s" % line)
    L.append("")
    L.append("---")
    L.append("生成命令：`python -m src.cli`")
    L.append("")
    return "\n".join(L)


def build_package(scenario: dict, util: float = 0.6,
                  margin: float | None = None) -> dict:
    """生成完整报价包所需的全部数据。"""
    tiering = build_tiers(scenario)
    use_tier = tiering["tiers"][1] if len(tiering["tiers"]) > 1 else tiering["tiers"][0]
    tco = tco_compute(use_tier, util)
    check = margin_check(tiering, margin)
    bid = build_bid(scenario, tiering)
    return {"scenario": scenario, "tiering": tiering, "tco": tco,
            "check": check, "bid": bid}


def save(text: str, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def save_csv(rows, header, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def save_json(obj, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)
    return path

#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""投标打法文档：应答表 + 打法策略。

对应岗位说明书第一条职责中的「**投标目标**」。

## ★ 应标与打法的区别（本项目的关键设计）

| 概念 | 含义 | 产出 |
|---|---|---|
| **应标** | 逐条响应招标文件技术要求 | 应答表 + 覆盖率 |
| **打法**（岗位说明书原文「投标**目标**」） | **围绕中标做策略** | 差异化定位 + 竞争对标 + 风险应对 |

岗位说明书写的是「投标**目标**」而不是「投标应标」—— 说明这个岗位要的是**策略能力**，
不只是应答能力。所以本模块在应答表之外额外输出打法策略。

## 合规边界

招标文件**只用政府采购网公开历史招标公告的技术要求条目结构**，
**不接触任何真实在投标文件**。本模块的样本是条目结构，内容为通用 ICT 采购需求。
"""
from __future__ import annotations

from .catalog import load_bid_sample

# 打法策略模板：按客户类型给出差异化方向
PLAYBOOK = {
    "互联网/电商": {
        "positioning": "**弹性优先于单机性能** —— 互联网客户的成本波动大，"
                       "要能在大促时扩、平时缩，而不是为峰值常年付费。",
        "leverage": [
            "混合云/多云纳管能力：客户已有 IDC 资产，不必全量替换，**先纳管再优化**",
            "分布式存储的 EC 纠删码：同等容量下存储成本低于传统 RAID 阵列",
            "确定性网络（5G+TSN）：客户若有多地边缘节点，这是差异点",
        ],
        "risk": "互联网客户决策快、变价快 —— **报价要给分档，给三档而不是一个价**，"
                "留出谈判空间也留出客户的心理选择",
    },
    "互联网/内容": {
        "positioning": "**带宽与存储容量是主战场**，计算相对次要 —— "
                       "内容平台的成本压力主要在出口带宽与素材存储。",
        "leverage": [
            "大带宽交换机的端口密度优势：同样机柜数提供更多 10G/100G 端口",
            "分布式存储的横向扩展：素材库线性增长时不必整机更换",
        ],
        "risk": "带宽类设备价格随光模块方案波动大 —— **报价须明确光模块是否含在内**",
    },
    "互联网/AI": {
        "positioning": "**算力密度与互联带宽共同决定推理效率** —— "
                       "客户看的是每卡 token 产出，不是峰值算力。",
        "leverage": [
            "超节点形态的片间互联：避免跨机柜带宽成为瓶颈",
            "云与智能的算力调度：多业务共享 GPU 池，提升整体利用率",
        ],
        "risk": "AI 客户对算力指标敏感 —— **只给公开可核的规格，不承诺无法验证的性能数字**",
    },
}

# 通用打法
COMMON_PLAYBOOK = [
    "**以 TCO 而非采购价作为报价主线**：把三年电费与运维摊到月度，"
    "让客户看到「买贵一点但三年更便宜」是可能的 —— 这也是我们毛利率能守住的原因",
    "**主动暴露不擅长的项**：方案里写明哪些需求我们不满足、建议如何补，"
    "比被客户测出来更有说服力",
    "**交付节奏前置承诺**：互联网客户最怕的不是买贵，是买完用不上",
]


class BidError(Exception):
    pass


def _match_requirements(bid: dict, config: dict) -> list[dict]:
    """把招标技术要求逐条对照配置做应答。"""
    from .catalog import load_line
    models = {i["model"] for i in config["items"]}
    lines = {i["line"] for i in config["items"]}
    # 目录里全部型号，用于判断某条要求是否在能力范围内
    all_models = set()
    for ln in ("networking", "compute", "storage", "cloud_security"):
        all_models |= {i.model for i in load_line(ln)}

    CAT_LINE = {
        "网络": "networking", "计算": "compute", "存储": "storage",
        "安全": "cloud_security", "高可用": None, "服务": None, "交付": None,
    }
    out = []
    for r in bid["requirements"]:
        cat = r.get("category", "")
        need_line = CAT_LINE.get(cat)
        if need_line:
            hit = need_line in lines
            ans = ("覆盖" if hit else "**未覆盖**")
            reason = ("配置含 %s 产品线" % need_line if hit
                      else "当前配置缺 %s 产品线" % need_line)
        else:
            hit = True
            ans = "需专项承诺"
            reason = ("%s 类要求不通过配置体现，须以服务承诺或协议条款响应" % cat)
        out.append({
            "id": r["id"], "category": cat, "text": r["text"],
            "mandatory": bool(r.get("mandatory")),
            "covered": hit, "answer": ans, "reason": reason,
            "models": sorted(models) if hit else [],
        })
    return out


def build(scenario: dict, tier: dict) -> dict:
    """生成投标打法文档。"""
    bid = load_bid_sample()
    use_tier = tier["tiers"][1] if len(tier["tiers"]) > 1 else tier["tiers"][0]
    rows = _match_requirements(bid, use_tier)
    mandatory = [r for r in rows if r["mandatory"]]
    covered_m = [r for r in mandatory if r["covered"]]
    uncovered_m = [r for r in mandatory if not r["covered"]]

    industry = scenario.get("industry", "")
    playbook = None
    for key, val in PLAYBOOK.items():
        if key.split("/")[-1] in industry or key in industry:
            playbook = val
            break
    if playbook is None:
        playbook = {
            "positioning": "**以业务连续性为主线** —— 客户的痛点通常是"
                           "「出问题了没人管」，而不是设备不够快。",
            "leverage": ["原厂质保与服务响应能力", "多产品线一次交付，减少集成风险"],
            "risk": "客户若同时在评估多家，需突出差异化而非全面对比",
        }

    return {
        "scenario_id": scenario["scenario_id"],
        "tier_used": use_tier["label"],
        "bid_sample": {
            "id": bid["sample_id"], "source": bid["source"],
            "credibility": bid["credibility"],
            "note": bid["sample_note"],
        },
        "compliance": [
            "**只用公开招标公告的技术要求条目结构**，不接触任何真实在投标文件",
            "样本内容为通用 ICT 采购需求，**非任何真实项目的招标文件**",
        ],
        "response_table": rows,
        "coverage": {
            "total": len(rows),
            "covered": sum(1 for r in rows if r["covered"]),
            "rate": round(sum(1 for r in rows if r["covered"]) / len(rows), 4)
            if rows else 0.0,
            "mandatory_total": len(mandatory),
            "mandatory_covered": len(covered_m),
            "mandatory_rate": round(len(covered_m) / len(mandatory), 4)
            if mandatory else 0.0,
            "uncovered_mandatory": [r["id"] for r in uncovered_m],
        },
        "playbook": playbook,
        "common_playbook": COMMON_PLAYBOOK,
        "difference_note": (
            "岗位说明书写的是「投标**目标**」而非「投标应标」—— "
            "应标是逐条应答（必需但不够），**目标是围绕中标做策略**。"
            "本模块在应答表之外输出打法策略，这是与纯应答工具的根本区别。"),
        "assumption_refs": ["D-01", "D-02"],
    }

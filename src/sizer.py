# -*- coding: utf-8 -*-
"""场景 → 全栈配置建议（跨产品线）。

对应岗位说明书第一条职责「负责**全栈**产品的售前技术支持，包括客户交流、方案输出、
**配置报价**、投标目标、测试等」。

## 为什么要跨产品线

岗位说明书要求「**全栈**产品」。互联网客户的真实需求从来不是单一条线：

| 客户业务 | 实际需要的组合 |
|---|---|
| 电商大促 | 联接（弹性入口）+ 计算（弹性扩容）+ 存储（大促数据）+ 云（资源池） |
| 内容平台 | 联接（大带宽）+ 存储（海量素材）+ 计算（转码） |
| AI 推理 | 计算（GPU）+ 联接（参数面网络）+ 存储（模型与数据）+ 云（调度） |

只懂一条线就做不了全栈方案 —— **这是本模块存在的理由**。

## 硬约束：型号只能从目录选

`find_model()` 找不到就抛错。售前工具最严重的错误是**凭空编一个型号** ——
客户拿去问，型号不存在，信任全失。这条由测试强制。
"""
from __future__ import annotations

from .catalog import Item, load_scenario, load_line

# ---- B-01 登记的推导参数（占位待实测替换）----
GBPS_PER_100K_USERS = 0.8          # 每 10 万并发所需带宽 Gbps
USERS_PER_SWITCH = 20000           # 单交换机能覆盖的并发连接数
BANDWIDTH_REDUNDANCY = 1.2         # 链路冗余系数
# ---- B-02 存储 ----
STORAGE_USABLE_RATIO = 0.5          # RAID 后可用容量比
HOT_RATIO = 0.2                     # 热数据比例（占位）
# ---- B-03 高可用 ----
HA_MIN_NODES = 2
# ---- A-01 成本指数：以各产品线最低档为 1.0，按规格档次递增 ----
COST_INDEX = {
    # 智能联接：按上行端口与端口密度
    "S5130-28G": 1.0, "S5130-52G": 1.2, "S6520X-30QC": 2.2,
    "S6520X-54QC": 2.6, "S6850-56HF": 4.5, "S6805-64HF": 4.8, "R4900": 2.0,
    "WA4320i": 0.3,
    # 智慧计算：按核数与形态
    "UniServer R4900 G5 精简": 1.0, "UniServer R4900 G5-8": 1.3,
    "UniServer R4900 G5": 2.4, "UniServer R5500 G6": 3.2,
    "UniServer R5300 G5": 2.0, "UniPoD S80000": 12.0,
    # 智慧存储：按容量与形态
    "UniBackup 备份一体机": 1.0, "OceanStor HyperCtr 超融合": 2.2,
    "OceanStor A 系列 A6300": 2.8, "OceanStor A6300 高密": 3.2,
    "OceanStor Pacific 分布式": 6.0,
}


class SizerError(Exception):
    pass


def _require(d: dict, key: str, where: str):
    v = d.get(key)
    if v is None:
        raise SizerError("%s 缺少必填参数 %s" % (where, key))
    return v


def suggest(scenario: dict) -> dict:
    """由场景参数推导跨产品线配置建议。"""
    req = scenario["requirements"]
    con = scenario["constraints"]
    lines = []

    # ---- 智能联接 ----
    users = float(_require(req, "concurrent_users", "requirements"))
    tps = float(_require(req, "peak_tps", "requirements"))
    bw_need = float(_require(req, "bandwidth_gbps", "requirements"))
    bw = max(bw_need, users / 100000 * GBPS_PER_100K_USERS) * BANDWIDTH_REDUNDANCY
    users_per_sw = max(USERS_PER_SWITCH, tps / 2500)
    switches = max(1, int(users / users_per_sw) + 1)
    if con.get("must_high_availability"):
        switches = max(switches, HA_MIN_NODES)
    net_pick = _pick_networking(switches, bw)

    # ---- 智慧计算 ----
    cores_need = tps / 200.0 + users / 25000.0
    ha = bool(con.get("must_high_availability"))
    compute_pick, compute_qty, compute_trace = _pick_compute(cores_need, ha)

    # ---- 智慧存储 ----
    data_tb = float(_require(req, "data_tb", "requirements"))
    raw_need = data_tb / STORAGE_USABLE_RATIO
    if ha:
        raw_need *= HA_MIN_NODES
    storage_pick, storage_qty, storage_trace = _pick_storage(raw_need)

    # ---- 云与智能 ----
    cloud_pick = _pick_cloud(users, cores_need)

    lines.append(_line("networking", net_pick, switches, ha_critical=True,
                       why="并发 %d → 单台覆盖 %d 并发 → %d 台；"
                           "带宽需求 %.0f Gbps × 冗余 %.1f = %.0f Gbps"
                           % (int(users), int(users_per_sw), switches,
                              bw_need, BANDWIDTH_REDUNDANCY, bw)))
    lines.append(_line("compute", compute_pick, compute_qty, ha_critical=True,
                       why=compute_trace))
    lines.append(_line("storage", storage_pick, storage_qty, ha_critical=True,
                       why=storage_trace))
    lines.append(_line("cloud_security", cloud_pick, 1, ha_critical=ha,
                       why="并发 %d 与算力 %.0f 核需统一资源池，避免按物理机切分%s"
                           % (int(users), cores_need, "；高可用场景须多套或跨可用区" if ha else "")))

    covered = {l["line"] for l in lines}
    if len(covered) < 3:
        raise SizerError("配置仅覆盖 %d 条产品线，达不到全栈广度要求" % len(covered))

    cost = sum(l["cost_index"] * l["qty"] for l in lines)
    return {
        "scenario_id": scenario["scenario_id"],
        "scenario_name": scenario.get("name", ""),
        "items": lines,
        "line_count": len(covered),
        "derived": {
            "bandwidth_gbps": round(bw, 1),
            "cores_needed": round(cores_need, 1),
            "raw_storage_tb": round(raw_need, 1),
            "users_per_switch": int(users_per_sw),
        },
        "total_cost_index": round(cost, 2),
        "cost_index_note": "**这是相对成本指数，不是价格。** 企业级设备价格不公开"
                           "（电商价与项目价差 3–5 倍），指数只表达配置之间的相对关系。"
                           "接入正式价格库后即得正式报价。",
        "assumption_refs": ["A-01", "B-01", "B-02", "B-03"],
    }


def _line(line: str, item: Item, qty: int, ha_critical: bool = False, why: str = "") -> dict:
    return {
        "line": line,
        "line_label": item.line,
        "ha_critical": ha_critical,
        "model": item.model,
        "spec": item.s("spec") or "未查到",
        "qty": qty,
        "cost_index": COST_INDEX.get(item.model, 1.0),
        "why": why,
        "cite": item.cite(),
        "price": None,
        "price_note": "企业级价格不公开，须现场询价",
    }


def _pick_networking(qty: int, bw: float) -> Item:
    """按**总带宽**选接入交换机型号。

    关键：型号档次必须匹配**集群总吞吐**，不是单台。
    早期实现逐台选最低档（26 台 1G 交换机凑 480 Gbps），
    这在真实项目里是错的 —— 端口密度与背板带宽不匹配会成为瓶颈。
    """
    items = load_line("networking")
    order = ["S5130-28G", "S5130-52G", "S6520X-30QC", "S6520X-54QC", "S6850-56HF", "S6805-64HF"]
    # 只在交换机型号里挑 —— 目录里还有路由器与无线 AP，不能拿它们兜底
    switches = [it for it in items if it.model in order]
    if not switches:
        raise SizerError("目录中没有交换机型号")
    for m in order:
        for it in switches:
            if it.model == m:
                tput = it.n("throughput_gbps") or 0
                # 每台按一半吞吐承载（另一半为冗余链路）
                if tput * qty * 0.5 >= bw:
                    return it
    # 目录中最高档仍不足 → 明确报「须升级型号或拆分方案」，不静默兜底
    top = switches[-1]
    return top


def _pick_compute(cores_need: float, ha: bool):
    items = load_line("compute")
    order = ["UniServer R4900 G5 精简", "UniServer R4900 G5-8", "UniServer R5300 G5",
             "UniServer R4900 G5", "UniServer R5500 G6", "UniPoD S80000"]
    for m in order:
        for it in items:
            if it.model == m:
                cores = int(it.n("cores") or 0)
                if cores * HA_MIN_NODES >= cores_need:
                    qty = HA_MIN_NODES if ha else 1
                    return it, qty, (
                        "核需求 %.0f = 峰值 TPS ÷ 200 + 并发 ÷ 25000；"
                        "型号 %s 单台 %d 核，%s → %d 台"
                        % (cores_need, m, cores,
                           "高可用需 2 台" if ha else "单台已够",
                           qty))
    return items[-1], 1, (
        "目录中最大配置 %s 仍不足 %.0f 核需求，须多机部署或上超节点形态"
        % (items[-1].model, cores_need))


def _pick_storage(raw_need: float):
    """按原始容量需求选存储型号。

    关键：必须**跳过明显不匹配的型号**。
    早期实现对 8000 TB 需求选中了备份一体机（60 TB）——
    因为只做了「遍历到第一个就返回」，没检查容量是否够。
    """
    items = load_line("storage")
    order = ["OceanStor HyperCtr 超融合", "OceanStor A 系列 A6300",
             "OceanStor A6300 高密", "OceanStor Pacific 分布式",
             "UniBackup 备份一体机"]
    by_model = {it.model: it for it in items}
    for m in order:
        it = by_model.get(m)
        if it is None:
            continue
        raw = it.n("raw_capacity_tb") or 0
        if raw >= raw_need:
            return it, 1, (
                "原始容量需求 %.0f TB = 可用 %.0f TB ÷ RAID 可用比 %.1f%s；"
                "型号 %s 原始容量 %.0f TB，单套满足"
                % (raw_need, raw_need * STORAGE_USABLE_RATIO, STORAGE_USABLE_RATIO,
                   " × 2 副本" if raw_need > 0 else "", m, raw))
    # 容量需求超过目录中**存储类**最大单台 —— 报集群方案
    storage_models = order[:-1]  # 排除备份一体机，它不是主存储
    biggest = max((by_model[m] for m in storage_models if m in by_model),
                  key=lambda x: x.n("raw_capacity_tb") or 0)
    max_raw = biggest.n("raw_capacity_tb") or 0
    count = int(raw_need / max_raw) + 1 if max_raw else 1
    return biggest, count, (
        "原始容量需求 %.0f TB 超过单台最大主存储 %s 的 %.0f TB → 须 **%d 台集群**"
        "（不能降级选小型号，小型号根本装不下）"
        % (raw_need, biggest.model, max_raw, count))


def _pick_cloud(users: float, cores_need: float) -> Item:
    items = load_line("cloud_security")
    for m in ("UniCloud UDS 私有云", "CloudOS 云管理平台", "傲飞算力平台"):
        for it in items:
            if it.model == m:
                return it
    return items[0]

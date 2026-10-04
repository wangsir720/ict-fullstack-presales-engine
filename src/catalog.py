# -*- coding: utf-8 -*-
"""产品目录加载：全栈产品线（联接/计算/存储/云与智能/安全/确定性网络）。

三条纪律与本项目其他部分一致：

1. **缺列、缺 source_id、未知 credibility 直接抛错**。
2. **空字段归一为 None**，绝不返回 0 顶替。
3. **型号只能从目录选** —— 售前工具最严重的错误是凭空编一个型号，
   `sizer.py` 严格从本目录取，不接受外部传入的型号名。
"""
from __future__ import annotations

import csv
import json
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
PRODUCT_DIR = os.path.join(DATA_DIR, "products")
SCENARIO_DIR = os.path.join(DATA_DIR, "scenarios")
BID_DIR = os.path.join(DATA_DIR, "bids")

CREDIBILITY_ORDER = {"unverified": 0, "secondary": 1, "official": 2}

# 11 条产品线中本项目覆盖的（本工具聚焦互联网客户需求最集中的几条）
PRODUCT_FILES = {
    "networking": "networking.csv",
    "compute": "compute.csv",
    "storage": "storage.csv",
    "cloud_security": "cloud_security.csv",
}

LINE_LABEL = {
    "networking": "智能联接",
    "compute": "智慧计算",
    "storage": "智慧存储",
    "cloud_security": "云与智能 / 主动安全 / 确定性网络",
}

# 目录里价格字段是占位标记 —— 企业级价格不公开
PRICE_PLACEHOLDER = "L1"
NOT_FOUND = "未查到"


class CatalogError(Exception):
    """目录数据缺失或格式错误。"""


class Item:
    """目录条目。"""

    def __init__(self, data: dict, default_line: str):
        self.data = data
        # 同一文件里可能有多条产品线（cloud_security.csv 覆盖云/安全/确定性网络）
        self.line = (data.get("line") or default_line).strip() or default_line

    @property
    def model(self) -> str:
        return (self.data.get("model") or "").strip()

    @property
    def source_id(self) -> str:
        return (self.data.get("source_id") or "").strip()

    @property
    def credibility(self) -> str:
        return (self.data.get("credibility") or "").strip()

    def s(self, field: str):
        v = (self.data.get(field) or "").strip()
        return v if v and v not in ("-",) else None

    def n(self, field: str):
        v = self.s(field)
        if v is None:
            return None
        try:
            return float(v)
        except ValueError:
            return None

    @property
    def has_real_price(self) -> bool:
        """目录里是否有真实价格。本项目恒为 False —— 企业级价格不公开。"""
        p = self.s("price_cny")
        return bool(p) and p != PRICE_PLACEHOLDER

    def cite(self) -> str:
        return "%s %s（来源 %s，可信度 %s）" % (
            LINE_LABEL.get(self.line, self.line), self.model,
            self.source_id, self.credibility)


def _read(path: str, line: str) -> list[Item]:
    if not os.path.isfile(path):
        raise CatalogError("数据文件不存在：%s" % path)
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise CatalogError("数据文件为空：%s" % path)
    out = []
    for r in rows:
        for req in ("model", "source_id", "credibility"):
            if not (r.get(req) or "").strip():
                raise CatalogError("数据行缺少 %s：%s" % (req, path))
        if r["credibility"].strip() not in CREDIBILITY_ORDER:
            raise CatalogError("未知 credibility %r" % r["credibility"].strip())
        out.append(Item(r, line))
    return out


def load_line(line: str) -> list[Item]:
    if line not in PRODUCT_FILES:
        raise CatalogError("未收录产品线 %r；可用：%s" % (line, list(PRODUCT_FILES)))
    return _read(os.path.join(PRODUCT_DIR, PRODUCT_FILES[line]), line)


def load_all() -> dict[str, list[Item]]:
    return {line: load_line(line) for line in PRODUCT_FILES}


def find_model(model: str) -> Item:
    """按型号查找。**找不到就抛错** —— 售前工具绝不允许凭空编型号。"""
    for items in load_all().values():
        for it in items:
            if it.model == model:
                return it
    raise CatalogError("型号 %r 未收录于产品目录 —— 报价单不允许出现目录外的型号" % model)


def list_scenarios() -> list[str]:
    if not os.path.isdir(SCENARIO_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(SCENARIO_DIR) if f.endswith(".json"))


def load_scenario(sid: str) -> dict:
    path = os.path.join(SCENARIO_DIR, "%s.json" % sid)
    if not os.path.isfile(path):
        raise CatalogError("场景 %r 不存在；可用：%s" % (sid, ", ".join(list_scenarios())))
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    for req in ("scenario_id", "requirements", "constraints"):
        if req not in data:
            raise CatalogError("场景缺少字段 %s：%s" % (req, sid))
    return data


def load_bid_sample(sid: str = "sample_bid_requirements") -> dict:
    path = os.path.join(BID_DIR, "%s.json" % sid)
    if not os.path.isfile(path):
        raise CatalogError("招标文件样本不存在：%s" % path)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

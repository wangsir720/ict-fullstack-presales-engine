#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""命令行入口：客户场景 -> 配置报价单 + 三年 TCO + 投标打法 + 校验报告。

    python -m src.cli                    # 全部场景
    python -m src.cli --scenario ecommerce_platform
    python -m src.cli --margin 0.06      # 传入实际毛利率以启用毛利校验
"""
from __future__ import annotations

import argparse
import os
import sys

from .catalog import list_scenarios, load_scenario
from .quote_builder import build_package, render_quote, save, save_csv, save_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(ROOT, "output")
DEFAULT_UTIL = 0.6

ARTIFACTS = ["quote_package.md", "tco_table.csv", "result.json"]

def run(sid: str, util: float = DEFAULT_UTIL, margin: float | None = None) -> dict:
    scenario = load_scenario(sid)
    pkg = build_package(scenario, util, margin)
    base = os.path.join(OUTPUT_DIR, sid)
    save(render_quote(scenario, pkg["tiering"], pkg["tco"],
                      pkg["check"], pkg["bid"]),
         os.path.join(base, "quote_package.md"))
    rows = []
    for t in pkg["tiering"]["tiers"]:
        for i in t["items"]:
            rows.append([t["label"], i["line_label"], i["model"], i["spec"],
                         i["qty"], i["cost_index"], i["price"] or "须现场询价",
                         i["cite"]])
    save_csv(rows, ["档位", "产品线", "型号", "规格", "数量", "成本指数",
                     "价格", "来源"], os.path.join(base, "tco_table.csv"))
    save_json(pkg, os.path.join(base, "result.json"))
    return pkg

def _summary(pkg: dict) -> None:
    s = pkg["scenario"]; t = pkg["tiering"]; c = pkg["check"]; b = pkg["bid"]
    print("场景 %s（%s）" % (s["scenario_id"], s.get("industry", "-")))
    for x in t["tiers"]:
        print("  %-6s 成本指数 %6.1f ｜ 满足要求 %s ｜ %d 台"
              % (x["label"], x["total_cost_index"],
                 "是" if x["meets_requirements"] else "否",
                 sum(i["qty"] for i in x["items"])))
    note = c["margin_note"]
    margin = "未校验（采购价未给出）" if "未校验" in note else note
    print("  三年 TCO（已计入部分）%.0f 元 ｜ 毛利 %s"
          % (pkg["tco"]["three_year_known_cny"], margin))
    print("  校验 %s ｜ 应答覆盖率 %.0f%%（强制项 %.0f%%）"
          % (c["verdict"], b["coverage"]["rate"] * 100,
             b["coverage"]["mandatory_rate"] * 100))
    print("  已生成：output/%s/{%s}" % (s["scenario_id"], ", ".join(ARTIFACTS)))

def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(prog="src.cli",
                                 description="ICT 全栈配置报价与投标打法引擎")
    ap.add_argument("--scenario")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--util", type=float, default=DEFAULT_UTIL)
    ap.add_argument("--margin", type=float, default=None,
                    help="实际毛利率（如 0.06）；不传则跳过毛利校验")
    args = ap.parse_args(argv)

    if args.list or not (args.scenario or args.all):
        print("可用场景：%s" % "、".join(list_scenarios()))
        return 0
    try:
        for sid in (list_scenarios() if args.all else [args.scenario]):
            _summary(run(sid, args.util, args.margin))
    except Exception as e:
        print("执行失败：%s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())

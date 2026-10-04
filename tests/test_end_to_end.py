# -*- coding: utf-8 -*-
"""端到端测试：产物完整性、声明、无贬低表述、敏感信息。"""
import json
import os

from src import cli

ARTIFACTS = ["quote_package.md", "tco_table.csv", "result.json"]


def _doc(name, sid="ecommerce_platform"):
    with open(os.path.join(cli.OUTPUT_DIR, sid, name), encoding="utf-8") as f:
        return f.read()


def test_all_artifacts_generated():
    assert cli.main(["--all"]) == 0
    for sid in cli.list_scenarios():
        for name in ARTIFACTS:
            p = os.path.join(cli.OUTPUT_DIR, sid, name)
            assert os.path.isfile(p), "缺少产物 %s/%s" % (sid, name)
            assert os.path.getsize(p) > 0, "产物为空 %s/%s" % (sid, name)


def test_quote_has_seven_elements():
    """报价单七要素 —— 每项都有判定标准。"""
    assert cli.main(["--all"]) == 0
    doc = _doc("quote_package.md")
    for h in ("## 1. 客户场景与约束", "## 2. 三档配置报价",
              "## 3. 三年 TCO", "## 4. 报价合理性校验",
              "## 5. 投标打法", "## 6. 报价边界声明"):
        assert h in doc, "报价单缺少章节：%s" % h


def test_quote_shows_three_tiers_with_derivation():
    doc = _doc("quote_package.md")
    for t in ("标配", "推荐", "高性能"):
        assert t in doc, "缺少档位：%s" % t
    assert "选型理由（推导链）" in doc
    assert "降档损失" in doc
    assert "升档多买" in doc


def test_quote_declares_price_not_available():
    doc = _doc("quote_package.md")
    assert "须现场询价" in doc
    assert "非真实业务数据" in doc
    assert "成本指数是相对关系不是价格" in doc


def test_quote_shows_tco_and_unpriced():
    doc = _doc("quote_package.md")
    assert "未计入项（不猜数）" in doc
    assert "合计不完整" in doc
    assert "年电费" in doc


def test_quote_shows_margin_baseline():
    doc = _doc("quote_package.md")
    assert "7.37" in doc, "必须显示直销毛利基线（公开披露值）"
    assert "紫光股份 2025 年报" in doc


def test_quote_has_playbook():
    doc = _doc("quote_package.md")
    assert "打法策略" in doc
    assert "定位" in doc and "风险应对" in doc
    assert "应答覆盖率" in doc


def test_quote_cites_every_item():
    doc = _doc("quote_package.md")
    assert "来源" in doc
    assert "可信度" in doc


def test_no_demotion_toward_vendors():
    doc = _doc("quote_package.md")
    for banned in ("优于", "吊打", "远超", "不如", "落后于"):
        assert banned not in doc, "出现贬低性表述：%s" % banned


def test_list_mode():
    assert cli.main(["--list"]) == 0


def test_margin_param_enables_check():
    assert cli.main(["--scenario", "ecommerce_platform", "--margin", "0.05"]) == 0
    with open(os.path.join(cli.OUTPUT_DIR, "ecommerce_platform", "result.json"),
              encoding="utf-8") as f:
        r = json.load(f)
    assert r["check"]["margin_checked"] is True
    assert r["check"]["p0_count"] > 0, "5% 毛利应触发 P0"


def test_no_sensitive_fields():
    assert cli.main(["--all"]) == 0
    banned = ["合同金额", "客户名称", "内部报价", "账号密码", "有限公司"]
    for sid in cli.list_scenarios():
        doc = _doc("quote_package.md", sid)
        for b in banned:
            assert b not in doc, "%s 出现 %s" % (sid, b)


def test_generation_is_reproducible():
    cli.main(["--scenario", "ecommerce_platform"])
    with open(os.path.join(cli.OUTPUT_DIR, "ecommerce_platform", "result.json"),
              encoding="utf-8") as f:
        a = json.load(f)
    cli.main(["--scenario", "ecommerce_platform"])
    with open(os.path.join(cli.OUTPUT_DIR, "ecommerce_platform", "result.json"),
              encoding="utf-8") as f:
        b = json.load(f)
    assert a["tiering"] == b["tiering"]
    assert a["check"] == b["check"]
    assert a["bid"] == b["bid"]


def test_csv_has_source_column():
    import csv
    assert cli.main(["--all"]) == 0
    with open(os.path.join(cli.OUTPUT_DIR, "ecommerce_platform", "tco_table.csv"),
              encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows
    for r in rows:
        assert "来源" in r["来源"], "产品 %s 缺来源" % r["型号"]
        assert r["价格"] == "须现场询价"

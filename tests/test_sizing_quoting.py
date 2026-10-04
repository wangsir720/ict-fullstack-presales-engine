# -*- coding: utf-8 -*-
"""sizer / tiering / margin_check / bid_builder 测试。

核心验证点：**型号只能来自目录**、**三档都必须满足场景要求**、
**不编价格**、**毛利校验对照 7.37% 基线**、**投标须输出打法而非仅应答**。
"""
import pytest

from src.bid_builder import build as build_bid
from src.catalog import (CatalogError, find_model, list_scenarios, load_line,
                         load_scenario)
from src.margin_check import (CRITICAL_MARGIN, DIRECT_MARGIN, ICT_MARGIN,
                              VALIDATION_RULES, check as margin_check)
from src.sizer import SizerError, suggest
from src.tco import TcoError, compute as tco_compute
from src.tiering import TieringError, cheapest_valid, tier


def _sc(sid="ecommerce_platform", **over):
    s = load_scenario(sid)
    s["constraints"].update(over)
    return s


# ---------------- 型号纪律 ----------------

def test_models_only_from_catalog():
    """售前最严重的错误是凭空编型号 —— 目录外一律抛错。"""
    with pytest.raises(CatalogError) as e:
        find_model("DEMO-S99999-不存在的型号")
    assert "不允许出现目录外的型号" in str(e.value)


def test_unknown_line_raises():
    with pytest.raises(CatalogError):
        load_line("no_such_line")


def test_prices_are_never_real():
    """企业级价格不公开 —— 目录里不得有真实价格。"""
    for line in ("networking", "compute", "storage", "cloud_security"):
        for it in load_line(line):
            assert it.has_real_price is False, \
                "%s 出现了具体价格 —— 企业级价格不公开，本项目只用成本指数" % it.model


# ---------------- 配置推导 ----------------

def test_config_covers_at_least_three_lines():
    for sid in list_scenarios():
        r = suggest(load_scenario(sid))
        assert r["line_count"] >= 3, "%s 仅覆盖 %d 条产品线，达不到全栈广度" % (sid, r["line_count"])


def test_every_item_has_derivation():
    for sid in list_scenarios():
        for it in suggest(load_scenario(sid))["items"]:
            assert it["why"], "%s 的 %s 缺推导依据" % (sid, it["model"])


def test_every_item_has_citation():
    for sid in list_scenarios():
        for it in suggest(load_scenario(sid))["items"]:
            assert "来源" in it["cite"] and "可信度" in it["cite"]


def test_price_is_never_a_number():
    for sid in list_scenarios():
        for it in suggest(load_scenario(sid))["items"]:
            assert it["price"] is None
            assert "不公开" in it["price_note"]


def test_ai_scenario_does_not_pick_wifi_ap():
    """网络选型不得用无线 AP 兜底 —— 早期实现踩过这个坑。"""
    r = suggest(load_scenario("ai_inference_platform"))
    net = [i for i in r["items"] if i["line"] == "networking"][0]
    assert "企业级 Wi-Fi 6E 吸顶 AP" not in net["model"], "网络线不得选无线 AP"
    assert net["qty"] >= 1


def test_storage_picks_something_that_fits():
    """存储选型必须校验容量，不得降级选装不下的小型号。"""
    for sid in list_scenarios():
        r = suggest(load_scenario(sid))
        st = [i for i in r["items"] if i["line"] == "storage"][0]
        need = r["derived"]["raw_storage_tb"]
        cap = next(x.n("raw_capacity_tb") or 0 for x in load_line("storage")
                   if x.model == st["model"])
        assert cap * st["qty"] >= need * 0.9, \
            "%s 存储容量不足：%s × %d = %.0f TB < 需求 %.0f TB" % (
                sid, st["model"], st["qty"], cap * st["qty"], need)


def test_missing_requirement_raises():
    s = _sc()
    del s["requirements"]["bandwidth_gbps"]
    with pytest.raises(SizerError):
        suggest(s)


# ---------------- 三档（核心） ----------------

def test_three_tiers_always_produced():
    r = tier(_sc())
    assert len(r["tiers"]) == 3
    assert [t["label"] for t in r["tiers"]] == ["标配", "推荐", "高性能"]


def test_all_tiers_meet_minimum_requirements():
    """硬约束：三档都必须满足场景最低要求。降档不能降出合规性。"""
    for sid in list_scenarios():
        r = tier(load_scenario(sid))
        assert r["all_tiers_valid"], "%s 存在不满足要求的档位：%s" % (
            sid, [t["label"] for t in r["tiers"] if not t["meets_requirements"]])


def test_high_perf_costs_more_than_standard():
    for sid in list_scenarios():
        r = tier(load_scenario(sid))
        assert r["tiers"][2]["total_cost_index"] >= r["tiers"][0]["total_cost_index"]


def test_every_tier_states_loss_and_gain():
    r = tier(_sc())
    for t in r["tiers"]:
        assert t["downgrade_loss"], "%s 缺「降档损失什么」" % t["label"]
        assert t["upgrade_gain"], "%s 缺「升档多买什么」" % t["label"]


def test_ha_scenario_explains_same_price_tiers():
    """高可用场景下标配=推荐同价时，必须显式说明原因。"""
    s = _sc("ecommerce_platform", must_high_availability=True)
    r = tier(s)
    if r["tiers"][0]["total_cost_index"] == r["tiers"][1]["total_cost_index"]:
        assert r["tier_notes"], "标配与推荐同价时必须给出说明"
        assert "降档在冗余上省不出钱" in r["tier_notes"][0]


def test_cheapest_valid_raises_when_none():
    r = tier(_sc())
    r["tiers"] = [dict(t, meets_requirements=False) for t in r["tiers"]]
    with pytest.raises(TieringError) as e:
        cheapest_valid(r)
    assert "澄清需求" in str(e.value)


# ---------------- TCO ----------------

def test_tco_never_includes_purchase_price_without_quote():
    t = tco_compute(tier(_sc())["tiers"][1])
    assert t["unpriced_items"], "采购价未知时必须列为未计入项"
    assert "合计不完整" in t["completeness_note"]
    joined = "".join(l["value"] for l in t["lines"])
    assert "设备采购" not in joined, "采购价未知时不得出现采购金额"


def test_tco_with_quote_includes_it():
    t = tco_compute(tier(_sc())["tiers"][1], hardware_price_total=5_000_000)
    assert not t["unpriced_items"], "给了报价就不该再列未计入"
    assert any("设备采购" in l["item"] for l in t["lines"])


def test_power_and_price_invalid_raise():
    t = tier(_sc())["tiers"][1]
    for kw in ({"util": 2.0}, {"util": 0}, {"power_price": 0}, {"pue": 0}):
        with pytest.raises(TcoError):
            tco_compute(t, **kw)


def test_higher_util_raises_power_cost():
    t = tier(_sc())["tiers"][1]
    low = tco_compute(t, util=0.3)
    high = tco_compute(t, util=0.9)
    assert high["annual_known_cny"] > low["annual_known_cny"]


# ---------------- 毛利校验（核心） ----------------

def test_margin_baseline_is_public_disclosure():
    """7.37% 是ICT 行业公开年报公开披露值 —— 这个数是硬的。"""
    assert DIRECT_MARGIN == 0.0737
    assert CRITICAL_MARGIN < DIRECT_MARGIN < ICT_MARGIN


def test_low_margin_triggers_p0():
    r = margin_check(tier(_sc()), margin=0.05)
    p0 = [i for i in r["issues"] if i["severity"] == "P0"]
    assert p0, "毛利率 5% 必须触发 P0"
    assert any("M-01" in i["rule"] or "M-02" in i["rule"] for i in p0)


def test_healthy_margin_passes():
    r = margin_check(tier(_sc()), margin=0.12)
    assert r["verdict"] in ("ok", "has_warnings"), "12% 毛利不应触发 P0"


def test_margin_not_checked_without_quote():
    r = margin_check(tier(_sc()))
    assert r["margin_checked"] is False
    assert "毛利率未校验" in r["margin_note"]


def test_every_rule_has_why_and_fix():
    for r in VALIDATION_RULES:
        assert r["why"] and r["fix"] and r["name"]


# ---------------- 投标打法（核心） ----------------

def test_bid_outputs_playbook_not_only_response():
    """需求写的是「投标目标」而非「投标应标」—— 必须输出打法策略。"""
    b = build_bid(_sc(), tier(_sc()))
    assert b["playbook"]["positioning"], "缺打法定位"
    assert b["playbook"]["leverage"], "缺差异化抓手"
    assert b["playbook"]["risk"], "缺风险应对"
    assert "不只是应答" in b["difference_note"] or "应标" in b["difference_note"]


def test_bid_computes_coverage():
    b = build_bid(_sc(), tier(_sc()))
    cov = b["coverage"]
    assert cov["total"] > 0
    assert 0 <= cov["rate"] <= 1
    assert 0 <= cov["mandatory_rate"] <= 1


def test_bid_sample_is_public_structure_only():
    b = build_bid(_sc(), tier(_sc()))
    assert "公开" in b["bid_sample"]["note"]
    for c in b["compliance"]:
        assert any(k in c for k in ("公开", "不接触", "非任何真实")), \
            "合规声明须说明样本性质：%s" % c


def test_playbook_matches_industry():
    for sid, kw in (("ecommerce_platform", "弹性"), ("content_platform", "带宽")):
        b = build_bid(_sc(sid), tier(_sc(sid)))
        assert kw in b["playbook"]["positioning"], \
            "%s 的打法未体现行业特征" % sid

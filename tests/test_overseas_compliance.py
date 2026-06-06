"""海外合规过滤器测试"""
from __future__ import annotations

import pytest

from app.overseas.compliance import ComplianceFilter, ComplianceResult, ComplianceViolation


def test_unknown_market_reject_by_default():
    cf = ComplianceFilter(fail_closed=True)
    content = {"title": "test"}
    result = cf.check(content, market="unknown_region")
    assert result.compliant is False
    assert result.violations[0].rule == "unknown_market"
    assert "未知市场" in result.violations[0].message


def test_unknown_market_pass_when_fail_open():
    cf = ComplianceFilter(fail_closed=False)
    content = {"title": "test"}
    result = cf.check(content, market="unknown_region")
    assert result.compliant is True
    assert len(result.violations) == 0


def test_ai_label_required_enforced():
    cf = ComplianceFilter(config={"ai_label_required": {"us": True}})
    content_no_label = {"title": "AI video", "has_ai_label": False}
    content_with_label = {"title": "AI video", "has_ai_label": True}
    # 无标识 → reject
    r1 = cf.check(content_no_label, market="us")
    assert r1.compliant is False
    assert r1.violations[0].rule == "ai_label"
    # 有标识 → pass
    r2 = cf.check(content_with_label, market="us")
    assert r2.compliant is True


def test_gdpr_consent_required_in_eu():
    cf = ComplianceFilter()
    content_no_consent = {"title": "data video", "collects_personal_data": True, "has_consent": False, "has_ai_label": True}
    content_with_consent = {"title": "data video", "collects_personal_data": True, "has_consent": True, "has_ai_label": True}
    # EU, 无同意 → reject
    r1 = cf.check(content_no_consent, market="eu")
    assert r1.compliant is False
    assert any(v.rule == "gdpr_consent" for v in r1.violations)
    # EU, 有同意 → pass
    r2 = cf.check(content_with_consent, market="eu")
    assert r2.compliant is True


def test_dress_code_violation_in_gulf():
    cf = ComplianceFilter(config={
        "dress_blocklist": {"gulf": ["bikini", "透明"]},
        "ai_label_required": {"gulf": False},
    })
    content_bad = {"title": "summer", "description": " bikini swimwear"}
    content_good = {"title": "modest", "description": " fashion"}
    # 命中禁忌词 → reject
    r1 = cf.check(content_bad, market="gulf")
    assert r1.compliant is False
    assert any(v.rule == "dress_code" for v in r1.violations)
    # 未命中 → pass
    r2 = cf.check(content_good, market="gulf")
    assert r2.compliant is True


def test_religion_violation_in_gulf():
    cf = ComplianceFilter(config={
        "religion_blocklist": {"gulf": ["quran", "真主"]},
    })
    content_bad = {"title": "Quran study"}
    # 命中 → reject
    r = cf.check(content_bad, market="gulf")
    assert r.compliant is False
    assert any(v.rule == "religion" for v in r.violations)


def test_profanity_reject_any_market():
    cf = ComplianceFilter(config={
        "profanity_blocklist": ["暴力", "drug"],
    })
    content = {"title": "暴力场面"}
    r = cf.check(content, market="us")
    assert r.compliant is False
    assert any(v.rule == "profanity" for v in r.violations)


def test_compliant_result_aggregates_messages():
    r = ComplianceResult(
        market="us",
        compliant=False,
        violations=[
            ComplianceViolation(rule="ai_label", market="us", severity="reject", message="需AI标识"),
            ComplianceViolation(rule="gdpr", market="us", severity="warn", message="数据合规提示"),
        ],
    )
    assert r.messages == ["需AI标识", "数据合规提示"]


def test_collect_text_aggregates_fields():
    cf = ComplianceFilter()
    content = {
        "title": "TITLE",
        "description": "DESC",
        "script": ["line1", "line2"],
        "tags": ["tagA", "tagB"],
        "visual_tags": ["v1"],
    }
    blob = cf._collect_text(content)
    assert "title" in blob
    assert "desc" in blob
    assert "line1" in blob
    assert "taga" in blob
    assert "v1" in blob


def test_is_compliant_shortcut():
    cf = ComplianceFilter()
    content = {"title": "ok"}
    assert cf.is_compliant(content, market="sea") is True
    assert cf.is_compliant({"title": "bikini"}, market="gulf") is False


def test_custom_config_overrides_defaults():
    cf = ComplianceFilter(config={
        "ai_label_required": {"custom": True},
        "gdpr_markets": ["custom"],
        "dress_blocklist": {"custom": ["badword"]},
    })
    # custom 市场要求 AI 标识
    r1 = cf.check({"title": "ok", "has_ai_label": False}, market="custom")
    assert r1.compliant is False
    # custom 市场 GDPR
    r2 = cf.check({"title": "data", "collects_personal_data": True, "has_consent": False}, market="custom")
    assert r2.compliant is False
    # custom 着装词
    r3 = cf.check({"title": "badword"}, market="custom")
    assert r3.compliant is False